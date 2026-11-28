import unittest
from unittest.mock import patch

from calibration import read_status, reset_here
from radio import CAT, lan_address


class Radio:
    replies = {"FA": "00014250000", "MD": "2", "NRS": "151", "TQ": "0"}

    def __init__(self, **replies):
        self.replies = self.replies | replies
        self.meter = iter(("-109", "-085", "-110"))
        self.writes = []

    def query(self, prefix, pattern):
        try:
            return next(self.meter) if prefix == "SMH" else self.replies[prefix]
        except StopIteration:
            raise TimeoutError from None

    def send(self, command):
        self.writes.append(command)


@patch("calibration.sleep")
class CalibrationTests(unittest.TestCase):
    def test_median_and_check_are_read_only(self, _sleep):
        radio = Radio()
        self.assertEqual(read_status(radio)["dbm"], -109)
        self.assertEqual(radio.writes, [])

    def test_reset_only_writes_documented_command(self, _sleep):
        radio = Radio()
        reset_here(radio, 14_250_000)
        self.assertEqual(radio.writes, ["NRS~;"])

    def test_guard_conditions(self, _sleep):
        for status in ({"TQ": "1"}, {"MD": "3"}, {"NRS": "152"}, {"FA": "00014255000"}):
            radio = Radio(**status)
            with self.assertRaises(ValueError):
                reset_here(radio, 14_250_000)
            self.assertEqual(radio.writes, [])

    def test_changed_frequency_during_sampling(self, _sleep):
        radio = Radio()
        query = radio.query
        frequencies = iter(("00014250000", "00014255000"))
        radio.query = lambda prefix, pattern: next(frequencies) if prefix == "FA" else query(prefix, pattern)
        with self.assertRaisesRegex(ValueError, "changed frequency"):
            reset_here(radio, 14_250_000)
        self.assertEqual(radio.writes, [])


class TransportTests(unittest.TestCase):
    def test_fragmented_cat_and_unsolicited_reply(self):
        messages = iter((b"FA00014250000;S", b"MH-109;"))
        commands = []
        cat = CAT(commands.append, lambda timeout: next(messages))
        self.assertEqual(cat.query("SMH", "[+-][0-9]{3}"), "-109")
        self.assertEqual(commands, ["SMH;"])

    def test_rejection_is_not_success(self):
        cat = CAT(lambda command: None, lambda timeout: b"?;")
        with self.assertRaisesRegex(ValueError, "rejected"):
            cat.query("TQ", "[01]")

    def test_lan_rejects_public_addresses(self):
        self.assertEqual(lan_address("192.168.0.16"), "192.168.0.16")
        with self.assertRaises(ValueError):
            lan_address("8.8.8.8")


if __name__ == "__main__":
    unittest.main()
