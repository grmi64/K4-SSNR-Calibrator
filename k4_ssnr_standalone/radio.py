"""Standalone CAT transport adapter and JSON bridge for the macOS app."""
import argparse
from contextlib import closing
import ipaddress
import json
import os
from pathlib import Path
import re
import select
import socket
import termios
from time import monotonic

from calibration import read_status, reset_here, scan_and_reset
from serial_transport import SerialTransport


class CAT:
    def __init__(self, send, receive):
        self.send = send
        self.receive = receive
        self.buffer = bytearray()

    def query(self, prefix, value_pattern):
        expected = re.compile(re.escape(prefix.encode("ascii")) + b"(" + value_pattern.encode("ascii") + b")")
        self.send(prefix + ";")
        deadline = monotonic() + 1.2
        while (remaining := deadline - monotonic()) > 0:
            end = self.buffer.find(b";")
            if end < 0:
                chunk = self.receive(remaining)
                if not chunk:
                    raise ConnectionError("The K4 connection closed.")
                self.buffer.extend(chunk)
                if len(self.buffer) > 8192:
                    raise ValueError("The K4 returned an oversized CAT response.")
                continue
            frame = bytes(self.buffer[:end]).strip()
            del self.buffer[:end + 1]
            if match := expected.fullmatch(frame):
                return match[1].decode("ascii")
            if frame in (b"?", prefix.encode("ascii") + b"?"):
                raise ValueError(f"The K4 rejected a CAT command while checking {prefix}.")
        raise TimeoutError(f"Timed out reading {prefix} from the K4.")


PRIVATE_NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
)))


def lan_address(value):
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        raise ValueError("Enter the K4’s local IPv4 address.") from None
    if not any(address in network for network in PRIVATE_NETWORKS):
        raise ValueError("Enter a private or link-local IPv4 address for K4 LAN.")
    return str(address)


def measure(args, cat):
    previous = cat.query("K4", "[01]")
    failure = False
    try:
        if previous != "1":
            cat.send("K41;")
            if cat.query("K4", "[01]") != "1":
                raise ValueError("The K4 did not enter advanced CAT mode.")
        if args.scan_cancel:
            return scan_and_reset(cat, args.expected_hz, args.scan_cancel.exists,
                                  lambda text: print(json.dumps({"progress": text}), flush=True))
        return reset_here(cat, args.expected_hz) if args.expected_hz else read_status(cat)
    except (OSError, ValueError):
        failure = True
        raise
    finally:
        if previous != "1" and args.transport == "usb":
            try:
                cat.send("K40;")
            except (OSError, ValueError):
                if not failure:
                    raise


def run(args):
    if args.transport == "lan":
        with socket.create_connection((lan_address(args.address), 9200), timeout=1.5) as connection:
            def receive(timeout):
                connection.settimeout(timeout)
                return connection.recv(2048)

            def send(command):
                connection.settimeout(1.2)
                connection.sendall(command.encode("ascii"))

            return measure(args, CAT(send, receive))

    if not re.fullmatch(r"/dev/cu\.(?:usbserial|usbmodem)[-\w.]*", args.address):
        raise ValueError("Choose a K4 USB serial device.")
    with closing(SerialTransport(args.address, args.baud)) as serial:
        termios.tcflush(serial.fd, termios.TCIFLUSH)

        def receive(timeout):
            if not select.select([serial.fd], [], [], timeout)[0]:
                raise TimeoutError("No response on USB. Check the K4 CAT baud rate and port.")
            return os.read(serial.fd, 2048)

        return measure(args, CAT(serial.send, receive))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("transport", choices=("lan", "usb"))
    parser.add_argument("address")
    parser.add_argument("--baud", type=int, choices=(9600, 19200, 38400, 57600, 115200), default=38400)
    parser.add_argument("--expected-hz", type=int)
    parser.add_argument("--scan-cancel", type=Path)
    args = parser.parse_args()
    if args.scan_cancel and not args.expected_hz:
        parser.error("--scan-cancel requires --expected-hz")
    try:
        result = run(args)
    except (OSError, ValueError) as error:
        result = {"error": str(error)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
