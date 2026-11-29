"""Tiny inotify wrapper (Linux), so the service can sleep until something actually changes.

Watches directories and reports which named groups had activity. No polling, no dependencies.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import struct

IN_ATTRIB, IN_CLOSE_WRITE, IN_MOVED_FROM, IN_MOVED_TO = 0x004, 0x008, 0x040, 0x080
IN_CREATE, IN_DELETE, IN_DELETE_SELF, IN_IGNORED = 0x100, 0x200, 0x400, 0x8000
IN_NONBLOCK, IN_CLOEXEC = 0o4000, 0o2000000
CHANGES = IN_CLOSE_WRITE | IN_MOVED_TO | IN_MOVED_FROM | IN_CREATE | IN_DELETE | IN_DELETE_SELF
_HEADER = struct.Struct("iIII")


class Watcher:
    """watch(path, group) a directory; read() -> set of groups that changed. fd is pollable."""

    def __init__(self):
        name = ctypes.util.find_library("c")
        self.libc = ctypes.CDLL(name or "libc.so.6", use_errno=True)
        self.fd = self.libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1 failed")
        self.groups: dict[int, str] = {}      # watch descriptor -> group
        self.paths: dict[str, int] = {}       # path -> watch descriptor

    def watch(self, path: str, group: str, mask: int = CHANGES) -> bool:
        path = str(path)
        if path in self.paths:
            return True
        wd = self.libc.inotify_add_watch(self.fd, os.fsencode(path), mask)
        if wd < 0:
            return False
        self.groups[wd] = group
        self.paths[path] = wd
        return True

    def read(self) -> set[str]:
        changed: set[str] = set()
        while True:
            try:
                buf = os.read(self.fd, 65536)
            except BlockingIOError:
                return changed
            off = 0
            while off + _HEADER.size <= len(buf):
                wd, mask, _cookie, length = _HEADER.unpack_from(buf, off)
                off += _HEADER.size + length
                if mask & IN_IGNORED:          # watched directory went away
                    for p, w in list(self.paths.items()):
                        if w == wd:
                            del self.paths[p]
                    changed.add(self.groups.pop(wd, ""))
                elif wd in self.groups:
                    changed.add(self.groups[wd])

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
