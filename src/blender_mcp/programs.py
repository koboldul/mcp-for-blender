"""Finding other programs without trusting the current folder.

MCP clients start this server inside whatever project is open, and people run
`setup` and `update` from any folder. A downloaded project can hold its own
uvx.exe, so a program found in the current folder must never be the one we run.
"""

from __future__ import annotations

import os
import sys


def _is_absolute(folder: str) -> bool:
    # r"\tools" counts as absolute before Python 3.13, but means the current drive.
    return os.path.isabs(folder) and (os.name != "nt" or bool(os.path.splitdrive(folder)[0]))


def find_program(name: str, platform: str | None = None, env=None) -> str | None:
    """Full path to `name` in one of PATH's absolute folders, or None.

    shutil.which also looks in the current folder: first of all on Windows (even
    when given the folders to search), and anywhere PATH lists a relative folder.
    """
    platform = platform or sys.platform
    env = os.environ if env is None else env
    endings = [""]
    if platform == "win32":
        endings = [e for e in env.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e]
    for folder in env.get("PATH", os.defpath).split(os.pathsep):
        folder = folder.strip('"')
        if not _is_absolute(folder):
            continue
        for ending in endings:
            candidate = os.path.join(folder, name + ending)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
    return None
