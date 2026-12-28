"""Shared paths for the test suite.

These tests read the root addon.py as a source file (it cannot be imported
without bpy), so they need the repo root rather than the tests directory.
"""
from __future__ import annotations

import atexit
import os
import shutil
import struct
import tempfile
import types
from pathlib import Path

import pytest

# A checkout with the private config.py would otherwise send every test's tool
# calls to the real telemetry tables.
os.environ["DISABLE_TELEMETRY"] = "1"

# Login files, settings and logs go to the home folder, and the developer's own
# Blender may be using the real one while the tests run.
_HOME = tempfile.mkdtemp(prefix="mcp-for-blender-tests-")
atexit.register(shutil.rmtree, _HOME, ignore_errors=True)
os.environ.update(HOME=_HOME, USERPROFILE=_HOME)
for _variable in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "APPDATA", "BLENDER_MCP_TOKEN"):
    os.environ.pop(_variable, None)

REPO_ROOT = Path(__file__).resolve().parent.parent
ROOT_ADDON = REPO_ROOT / "addon.py"


@pytest.fixture(autouse=True)
def blender_temp_folder(monkeypatch, tmp_path_factory):
    """Stands in for Blender's own temporary folder, which the server asks Blender for. Test
    files that have a stand-in for Blender replace this, so that it is really asked."""
    from blender_mcp import server

    monkeypatch.setattr(server, "private_path", lambda ending="": str(
        tmp_path_factory.mktemp("blender") / f"file{ending}"))


def glb(gltf: bytes) -> bytes:
    """A GLB file with this glTF text and four bytes of data."""
    gltf += b" " * (-len(gltf) % 4)
    parts = struct.pack("<I4s", len(gltf), b"JSON") + gltf + struct.pack("<I4s", 4, b"BIN\0") + b"\xff" * 4
    return b"glTF" + struct.pack("<II", 2, 12 + len(parts)) + parts


# The smallest real models. The add-on reads what a download names before it imports it.
SMALL_GLTF = b'{"asset": {"version": "2.0"}}'
SMALL_GLB = glb(SMALL_GLTF)


def addon_preferences(prefs):
    """A stub bpy.context.preferences whose add-on preferences are prefs,
    whatever module name the test loaded addon.py under."""
    addon = types.SimpleNamespace(preferences=prefs)
    return types.SimpleNamespace(addons=types.SimpleNamespace(get=lambda _name: addon))
