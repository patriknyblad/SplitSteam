"""Talks to the broker. The protocol is described in broker/broker.py."""
import json
import select
import socket
import time

from .paths import BROKER_SOCKET, Problem

REPLY_SECONDS = 10


class BrokerGone(Problem):
    def __init__(self):
        super().__init__("the controller service stopped. See: splitsteam logs broker")


class BrokerClient:
    def __init__(self, path=BROKER_SOCKET):
        self.sock = socket.socket(socket.AF_UNIX)
        self.buffer = b""
        self.events = []
        try:
            self.sock.connect(path)
        except OSError as error:
            self.sock.close()
            raise Problem(f"can't reach the controller service ({error.strerror}).\n"
                          "Run the installer again to repair it") from None

    def close(self):
        self.sock.close()

    def _read(self, timeout):
        """Return the next message, or None after the timeout."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while b"\n" not in self.buffer:
            left = None if deadline is None else max(0, deadline - time.monotonic())
            if not select.select([self.sock], [], [], left)[0]:
                return None
            try:
                data = self.sock.recv(4096)
            except OSError:
                data = b""
            if not data:
                raise BrokerGone
            self.buffer += data
        line, self.buffer = self.buffer.split(b"\n", 1)
        return json.loads(line)

    def ask(self, command, **fields):
        """Send a command and return its reply. Events meanwhile are kept."""
        try:
            self.sock.sendall(json.dumps({"cmd": command, **fields}).encode() + b"\n")
        except OSError:
            raise BrokerGone from None
        while True:
            message = self._read(REPLY_SECONDS)
            if message is None:
                raise Problem("the controller service doesn't answer. "
                              "See: splitsteam logs broker")
            if "ok" not in message:
                self.events.append(message)
            elif message["ok"]:
                return message
            else:
                raise Problem(f"the controller service refused: {message['error']}")

    def event(self, timeout=None):
        """Return the next event, or None after the timeout."""
        return self.events.pop(0) if self.events else self._read(timeout)
