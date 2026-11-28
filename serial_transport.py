"""Shared exclusive serial transport; drivers own the CAT command protocols."""
import os
import select
import termios
import fcntl
import time
import struct

class SerialTransport:
    radio_name='Radio'
    def __init__(self,path,baud,stop_bits=1):
        self.baud=baud
        self.fd=os.open(path,os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK)
        try:
            fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if hasattr(termios,'TIOCEXCL'):fcntl.ioctl(self.fd,termios.TIOCEXCL)
            self.original=termios.tcgetattr(self.fd)
            attrs=termios.tcgetattr(self.fd)
            attrs[0]=0;attrs[1]=0;attrs[2]=termios.CS8|termios.CREAD|termios.CLOCAL;attrs[3]=0
            if stop_bits==2:attrs[2]|=termios.CSTOPB
            attrs[4]=attrs[5]=getattr(termios,'B'+str(baud));attrs[6][termios.VMIN]=0;attrs[6][termios.VTIME]=0
            termios.tcsetattr(self.fd,termios.TCSANOW,attrs)
            # Keep hardware PTT/keying lines deasserted; no hardware flow control.
            try:fcntl.ioctl(self.fd,termios.TIOCMBIC,struct.pack('I',termios.TIOCM_DTR|termios.TIOCM_RTS))
            except OSError as exc:
                if not path.startswith('/dev/pts/'):raise exc
        except Exception:
            os.close(self.fd);self.fd=None;raise
    def close(self):
        if self.fd is not None:
            try:termios.tcsetattr(self.fd,termios.TCSANOW,self.original)
            finally:
                if hasattr(termios,'TIOCNXCL'):
                    try:fcntl.ioctl(self.fd,termios.TIOCNXCL)
                    except OSError:pass
                os.close(self.fd);self.fd=None
    def send(self,command):
        data=command.encode('ascii');deadline=time.monotonic()+1.5
        while data:
            remaining=deadline-time.monotonic()
            if remaining<=0 or not select.select([], [self.fd], [], remaining)[1]:raise TimeoutError(self.radio_name+' serial write timed out.')
            try:count=os.write(self.fd,data)
            except BlockingIOError:continue
            if count<=0:raise OSError(self.radio_name+' serial write failed.')
            data=data[count:]
        # Leave time for the bytes to travel at the configured baud rate.
        # tcdrain can block indefinitely on macOS USB/PTY drivers.
        written_at=time.monotonic()
        time.sleep(len(command)*10/getattr(self,'baud',38400)+.01)
        return written_at

    def poll_status(self,should_yield):
        self.poll_interrupt=should_yield
        try:return self.read_status()
        finally:self.poll_interrupt=None

    def yield_poll(self):
        interrupt=getattr(self,'poll_interrupt',None)
        if interrupt and interrupt():
            from radio_drivers import PollInterrupted
            raise PollInterrupted()
