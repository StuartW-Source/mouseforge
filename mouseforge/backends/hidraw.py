"""Minimal hidraw feature-report access (no external dependencies)."""

from __future__ import annotations

import fcntl
import os
import time


def _ioc(direction: int, type_: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (type_ << 8) | nr


_IOC_RW = 3  # _IOC_READ | _IOC_WRITE


def HIDIOCSFEATURE(length: int) -> int:
    return _ioc(_IOC_RW, ord("H"), 0x06, length)


def HIDIOCGFEATURE(length: int) -> int:
    return _ioc(_IOC_RW, ord("H"), 0x07, length)


def _lock_path(path: str) -> str:
    run = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/mouseforge-{os.getuid()}"
    os.makedirs(run, exist_ok=True)
    return os.path.join(run, f"mouseforge-{os.path.basename(path)}.lock")


class HidRaw:
    """An open hidraw node, plus an exclusive lock shared by every MouseForge process.

    The GUI/tray (battery polls) and the remap daemon (DPI buttons, per-app switching) can
    all talk to the mouse; the lock stops their request/reply pairs from interleaving.
    """

    LOCK_TIMEOUT = 5.0

    def __init__(self, path: str):
        self.path = path
        self.fd = None
        self.lock_fd = os.open(_lock_path(path), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        deadline = time.monotonic() + self.LOCK_TIMEOUT
        while True:
            try:
                fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    os.close(self.lock_fd)
                    raise TimeoutError(f"{path} is busy (another MouseForge process is using it)")
                time.sleep(0.02)
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
        except BaseException:
            os.close(self.lock_fd)  # closing releases the flock
            raise

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        if self.lock_fd is not None:
            os.close(self.lock_fd)
            self.lock_fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def set_feature(self, report_id: int, data: bytes) -> int:
        buf = bytearray([report_id]) + bytearray(data)
        return fcntl.ioctl(self.fd, HIDIOCSFEATURE(len(buf)), buf, True)

    def get_feature(self, report_id: int, length: int) -> bytes:
        """Return the report payload (without the report ID byte).

        The kernel puts the report number first for numbered reports, but for
        unnumbered reports (ID 0) the data starts at byte 0. We ask for one extra
        byte and use the ioctl's return value to tell which one happened.
        """
        buf = bytearray(length + 1)
        buf[0] = report_id
        n = fcntl.ioctl(self.fd, HIDIOCGFEATURE(len(buf)), buf, True)
        if report_id == 0 and n == length:
            return bytes(buf[:length])
        return bytes(buf[1:n]) if n > length else bytes(buf[:n])


def can_open(path: str) -> bool:
    return os.access(path, os.R_OK | os.W_OK)
