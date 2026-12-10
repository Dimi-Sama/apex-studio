# SPDX-License-Identifier: GPL-3.0-or-later
"""Non-blocking UDP capture, polled from the main thread (no bpy, no threads).
It runs only between start() and stop(); nothing listens otherwise."""
import socket
import time

from . import protocols, recording


class Capture:
    def __init__(self, game, host="127.0.0.1", port=0, ac_host="127.0.0.1"):
        if game not in ("AC", "FH6"):
            raise ValueError(f"Unknown game {game}")
        self.game, self.host = game, host
        self.port = port or (0 if game == "AC" else 5606)
        self.ac_address = (ac_host, protocols.AC_PORT if game == "AC" else 0)
        self.socket = None
        self.samples = []
        self.packets = self.rejected = 0
        self.vehicle = ""
        self._last_handshake = 0.0

    def start(self):
        self.stop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind((self.host, self.port))
        except OSError:
            sock.close()
            raise
        sock.setblocking(False)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        self.socket = sock
        self.port = sock.getsockname()[1]
        self.samples, self.packets, self.rejected = [], 0, 0
        if self.game == "AC":
            self._handshake()

    def _handshake(self):
        self._last_handshake = time.monotonic()
        try:
            self.socket.sendto(protocols.ac_handshake(0), self.ac_address)
        except OSError:
            pass

    def poll(self, limit=2000):
        """Drain pending packets. Returns the number of new samples."""
        if self.socket is None:
            return 0
        added = 0
        for _ in range(limit):
            try:
                data, address = self.socket.recvfrom(2048)
            except (BlockingIOError, ConnectionError):
                break
            except OSError:
                break
            self.packets += 1
            if self.game == "AC" and len(data) == 408:  # handshake reply: subscribe to updates
                self.vehicle = data[:100].decode("utf-16-le", "replace").split("%")[0].split("\0")[0]
                self.socket.sendto(protocols.ac_handshake(protocols.AC_SUBSCRIBE), address)
                continue
            sample = protocols.parse_ac(data) if self.game == "AC" else protocols.parse_fh(data)
            if sample is None:
                self.rejected += 1
                continue
            if self.game == "FH6":
                self.vehicle = f"ordinal {sample.pop('car_ordinal', 0)}"
                stamp = sample.pop("time_ms") / 1000.0
            else:
                stamp = time.monotonic()
            if not self.samples or stamp > self.samples[-1][0]:
                self.samples.append((stamp, sample))
                added += 1
        if self.game == "AC" and not self.samples and time.monotonic() - self._last_handshake > 2.0:
            self._handshake()
        return added

    def status(self):
        if self.socket is None:
            return "stopped"
        if not self.packets:
            return f"waiting for packets on {self.host}:{self.port}"
        if not self.samples:
            return f"{self.packets} packets received, none usable ({self.rejected} rejected)"
        return f"{len(self.samples)} samples from {self.vehicle or self.game}"

    def stop(self):
        if self.socket is None:
            return
        if self.game == "AC":
            try:
                self.socket.sendto(protocols.ac_handshake(protocols.AC_DISMISS), self.ac_address)
            except OSError:
                pass
        self.socket.close()
        self.socket = None

    def recording(self):
        return recording.make(self.game, self.vehicle, self.samples)
