"""Which secret this server shares with the add-on in Blender."""

from __future__ import annotations

import ipaddress
import os
import socket
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path

PASSWORD_VARIABLE = "BLENDER_MCP_TOKEN"

# The add-on writes 64 characters. Less than half of that is a broken file.
_SHORTEST_KEY = 32


@dataclass(frozen=True)
class Place:
    """Where the connected add-on listens, as this connection sees it."""

    address: str
    port: int
    on_this_computer: bool

    @classmethod
    def of(cls, sock: socket.socket) -> Place:
        address, port = sock.getpeername()
        # A program on this computer can also be reached through the computer's
        # own network address; then both ends have the same one.
        here = ipaddress.ip_address(address).is_loopback or address == sock.getsockname()[0]
        return cls(address, port, here)

    def __str__(self) -> str:
        return f"{self.address}:{self.port}"

    @property
    def key_file(self) -> Path:
        # Spelled as in the add-on, so that both always mean the same folder.
        return Path(os.path.expanduser("~"), ".blender-mcp", "sessions", f"{self.port}.key")


@dataclass(frozen=True)
class Secret:
    """`kind` is "password", "session" (the key the add-on makes at each start)
    or "none"; then `problem` says why: "elsewhere", "missing" or "unusable"."""

    kind: str
    value: str = field(default="", repr=False)
    problem: str = ""

    @property
    def login_expected(self) -> bool:
        """Whether an add-on that can't log in would be a surprise here."""
        return self.kind != "none" or self.problem == "unusable"


def find_secret(place: Place) -> Secret:
    password = os.environ.get(PASSWORD_VARIABLE, "").strip()
    if password:
        return Secret("password", password)
    if not place.on_this_computer:
        return Secret("none", problem="elsewhere")
    return _read_key(place.key_file)


def _read_key(path: Path) -> Secret:
    try:
        with open(path, encoding="ascii") as file:
            private = _is_private(os.fstat(file.fileno()))
            key = file.read(1024).strip()
    except FileNotFoundError:
        return Secret("none", problem="missing")
    except (OSError, ValueError):
        return Secret("none", problem="unusable")
    if not private or len(key) < _SHORTEST_KEY:
        return Secret("none", problem="unusable")
    return Secret("session", key)


def _is_private(file: os.stat_result) -> bool:
    """Whether the file is this user's own and closed to everybody else."""
    if sys.platform == "win32":
        return True  # Windows keeps the whole home folder private.
    return file.st_uid == os.getuid() and not file.st_mode & (stat.S_IRWXG | stat.S_IRWXO)
