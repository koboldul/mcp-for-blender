"""Which Windows network shares a path leads to.

`look` runs this file in Blender's Python: it must stay self-contained and work on
Python 3.9, which Blender 3.0 ships. The addon and `safe_mode/guard.py` have to be
single files, so they hold copies of these functions. A test compares them.
"""

import os


def network_shares(path):
    """The network shares that Windows would contact to look for `path`. That alone
    sends the user's login there, so links are read here, never followed."""
    if os.name != "nt" or not path:
        return set()
    for _ in range(64):  # Windows itself gives up after 63 links
        full_path = os.path.abspath(path)
        shares = {_share(path), _share(full_path)} - {""}
        followed = None if shares else _without_first_link(full_path)
        if followed is None:
            return shares
        path = followed
    return set()


def _share(path):
    """The Windows network share that `path` is on, or "" for a local path."""
    path = path.replace("/", "\\").lower()
    if path.startswith("\\\\") and path[2:4] not in ("?\\", ".\\"):
        return os.path.splitdrive(path)[0] or path
    # The rest are special spellings, which can also lead to a share.
    return path if path.startswith(("\\\\", "\\??\\")) else ""


def _without_first_link(path):
    """`path` with its first link replaced by where that leads, or None without one."""
    drive, rest = os.path.splitdrive(path)
    place = drive + "\\"
    pieces = rest.strip("\\").split("\\")
    for index, piece in enumerate(pieces):
        target = _link_target(place + piece)
        if target:
            return "\\".join([os.path.join(place, target), *pieces[index + 1:]])
        place += piece + "\\"
    return None


def _link_target(place):
    """Where the link or junction at `place` leads, or "" if it isn't one."""
    try:
        target = os.readlink(place)
    except (OSError, ValueError):  # ValueError: special, but not a link
        if os.path.islink(place):
            raise  # it leads somewhere, but not even Windows says where
        return ""
    special = target.lower()
    if special.startswith("\\\\?\\unc\\"):
        return "\\\\" + target[8:]
    if special.startswith("\\\\?\\volume{") and special.endswith("}\\"):
        return ""  # a disk of this computer that has a folder instead of a letter
    return target[4:] if special[:4] == "\\\\?\\" and special[5:7] == ":\\" else target
