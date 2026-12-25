"""The command that starts this same copy of the server again.

Plain `uvx mcp-for-blender` runs the package on PyPI, which the original project
publishes. A copy that came from anywhere else (a folder, a Git address, a wheel)
has to name that place in every command it saves or prints. Otherwise the next
start would quietly run other code, without this copy's changes.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

PACKAGE = "mcp-for-blender"

# Holds pyproject.toml when this code runs from its source folder.
_FOLDER = Path(__file__).resolve().parent.parent.parent


def _is_source_folder(folder: Path) -> bool:
    try:
        return f'name = "{PACKAGE}"' in (folder / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return False


def source() -> str | None:
    """What `uvx --from` needs to run this copy, or None when it came from PyPI."""
    from importlib.metadata import PackageNotFoundError, distribution

    # The source folder goes first: a build can leave package details in it that
    # don't say where they came from, just like a PyPI install.
    if _is_source_folder(_FOLDER):
        return str(_FOLDER)
    try:
        record = distribution(PACKAGE).read_text("direct_url.json")
    except PackageNotFoundError:
        # Unknown origin. uvx reports an error for this folder, which is better
        # than running somebody else's copy.
        return str(_FOLDER)
    return _address(json.loads(record)) if record else None


def _address(record: dict) -> str:
    """The place named by a direct_url.json, the file pip and uv leave beside
    every package that didn't come from a package index."""
    url, vcs = record["url"], record.get("vcs_info")
    # Set when the package is in a folder inside that place.
    inside = record.get("subdirectory")
    folder = f"#subdirectory={inside}" if inside else ""
    if vcs:
        # The commit rather than the branch, so the same code runs every time.
        return f"{vcs['vcs']}+{url}@{vcs['commit_id']}{folder}"
    parts = urlsplit(url)
    if parts.scheme != "file":
        return url + folder
    path = url2pathname(f"//{parts.netloc}{parts.path}" if parts.netloc else parts.path)
    return os.path.join(path, inside) if inside else path


def uvx_args(*command: str) -> list[str]:
    """What to pass to uvx to run this copy."""
    place = source()
    return [*(["--from", place] if place else []), PACKAGE, *command]


def shell_command(*command: str) -> str:
    """The line a user can type in a terminal to run this copy."""
    words = ["uvx", *uvx_args(*command)]
    return subprocess.list2cmdline(words) if sys.platform == "win32" else shlex.join(words)


INSTALL_ADDON = shell_command("install-addon")
