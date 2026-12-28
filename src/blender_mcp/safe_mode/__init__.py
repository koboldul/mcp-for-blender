"""Checks for scripts sent through `execute_blender_code`.

`execute_code` on the Blender socket runs any Python inside the user's Blender.
The MCP server checks each script before sending it, unless the user turned that
off with BLENDER_MCP_SAFE_MODE=0.

The danger it addresses is an AI model being talked into something: text from
strangers (asset names and descriptions from Poly Haven, Sketchfab, Hyper3D)
reaches the model, and could steer it into writing a harmful script that the
user approves without reading.

* `policy.py` lists what a script may use.
* `checker.py` reads the script and refuses whatever is not on those lists.
* `guard.py` travels with the script and checks its file paths in Blender,
  where their values are known, and what the open file holds before rendering,
  exporting or saving images. It also travels with `look` when that renders.

Allowed: editing the scene, rendering, saving and opening .blend files, import
and export, loading images, sounds and fonts, making and listing folders,
simple Python modules.
Refused: running other code or programs, leaving something behind that runs
later (handlers, timers, drivers, classes), loading data from other .blend
files, add-ons, Blender's settings folders, private names.

What it does not do:

* It is not a sandbox. Only `execute_blender_code` and the renders of `look`
  are checked, not other programs that connect to the add-on.
* An allowed script can still overwrite or read files of the allowed kinds
  (3D, image, video, sound, font), see the names of files in your folders,
  delete everything in the scene, or keep Blender busy forever.
* Blender makes up some file names itself, such as those of rendered frames and
  of files it writes next to an export. If the folder already holds a link with
  such a name, Blender writes to where the link leads.
* Simulations keep their cache in the folder stored in the open .blend file, and
  clearing a cache deletes folders in it. Saving the file writes to where it is.
* A .blend file can hold shader code (Open Shading Language). Rendering is
  refused then, but Blender may still run it to draw a preview or a viewport
  that shows the Cycles render, even right after the file is opened.
* Other add-ons are not reviewed. A script can use commands they put into
  Blender's own groups, and change settings they keep in the scene.
* API keys that an older version of this add-on saved in the open .blend file
  may be read by a script that lists the properties of a scene.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Final

from . import policy
from .checker import GuardedValue, SandboxViolation, check
from .policy import ALLOWED_BUILTINS, ALLOWED_MODULES

__all__ = [
    "SAFE_MODE_ENV",
    "SAFE_MODE_LIMITS",
    "safe_mode_enabled",
    "SandboxViolation",
    "validate_code",
    "guarded_code",
    "with_guard",
    "is_safe",
    "ALLOWED_MODULES",
    "ALLOWED_BUILTINS",
]

SAFE_MODE_ENV: Final[str] = "BLENDER_MCP_SAFE_MODE"

#: What the AI is told along with the reason a script was refused.
SAFE_MODE_LIMITS: Final[str] = (
    "Safe mode is on. Allowed: editing the scene, rendering, saving, "
    "importing and exporting, making and listing folders, and these modules: "
    f"{', '.join(sorted(ALLOWED_MODULES))}. Refused: other modules, files Blender "
    "does not work with, starting programs, eval/exec/open, classes, handlers, "
    "timers, drivers, add-ons, data from other .blend files, private names, and "
    "modules or commands stored in a variable. Rewrite the script within these "
    "limits. If the task can't be done that way, tell the user what was refused "
    "and what you need it for. Only they can turn safe mode off, by setting "
    f"{SAFE_MODE_ENV}=0 for this server and restarting the AI app. Never change "
    "that setting yourself."
)

#: What the script calls its guard. The checker refuses names that start with
#: two underscores, so a script can neither use nor replace it.
_GUARD: Final[str] = "__mcp_guard__"

#: Blender types whose folder holds a cache that Blender may clear.
_CACHE_OWNERS: Final[tuple[str, ...]] = (
    "NodesModifierBake",
    "OceanModifier",
    "PointCache",
    "PointCacheItem",
)


def safe_mode_enabled() -> bool:
    """False only if BLENDER_MCP_SAFE_MODE clearly says so. A typing mistake
    leaves the checks on."""
    return os.environ.get(SAFE_MODE_ENV, "").strip().lower() not in ("false", "0", "no", "off")


def validate_code(code: str) -> None:
    """Raise `SandboxViolation` unless `code` is allowed.

    This cannot judge paths the script works out itself. To run a script, send
    `guarded_code(code)`, which has them checked in Blender.
    """
    check(code)


def is_safe(code: str) -> tuple[bool, str]:
    """`validate_code` without raising: `(ok, reason)`, with no reason when ok."""
    try:
        validate_code(code)
    except SandboxViolation as exc:
        return False, str(exc)
    return True, ""


def guarded_code(code: str) -> str:
    """Check `code` and return what to send to Blender in its place.

    A script without paths comes back unchanged. Otherwise the guard is sent
    along, and runs the script as separate text so its line numbers stay right.
    """
    guarded = check(code)
    return with_guard(_wrap(code, guarded)) if guarded else code


def with_guard(script: str) -> str:
    """Send the guard along with `script`, which has to call it by itself.

    This checks nothing. Only use it for scripts that are part of this package.
    """
    guard_source = Path(__file__).with_name("guard.py").read_text(encoding="utf-8")
    return (
        f"{guard_source}\n\n"
        f"exec(compile({script!r}, '<script>', 'exec'), "
        f"{{'bpy': bpy, {_GUARD!r}: Guard({_guard_rules()!r})}})\n"
    )


def _guard_rules() -> dict[str, object]:
    return {
        "file_types": set(policy.FILE_TYPES),
        "path_options": policy.PATH_OPTIONS,
        "stored_path_options": policy.STORED_PATH_OPTIONS,
        "path_attributes": policy.PATH_ATTRIBUTES,
        "cache_owners": _CACHE_OWNERS,
        "harmless_values": policy.HARMLESS_VALUES,
        "forbidden_nodes": set(policy.FORBIDDEN_NODES),
        "forbidden_node_prefix": policy.FORBIDDEN_NODE_PREFIX,
        "spelled_out_options": {
            *policy.REFUSED_OPTIONS,
            *(option for option, _ in policy.REQUIRED_OPTIONS.values()),
        },
    }


def _wrap(code: str, guarded: list[GuardedValue]) -> str:
    """Put `__mcp_guard__.check(...)` around each guarded expression."""
    source = code.encode("utf-8")
    line_starts = [0]
    for line in source.splitlines(keepends=True):
        line_starts.append(line_starts[-1] + len(line))
    #: (position, 0 to close or 1 to open, order at the same position, text)
    insertions: list[tuple[int, int, int, str]] = []
    for node, check_name in guarded:
        start = line_starts[node.lineno - 1] + node.col_offset
        end = line_starts[(node.end_lineno or node.lineno) - 1] + (node.end_col_offset or 0)
        # Of two that start together, the longer one goes around the other.
        insertions.append((start, 1, -end, f"{_GUARD}.{check_name}("))
        insertions.append((end, 0, 0, ")"))
    pieces: list[bytes] = []
    done = 0
    for position, _, _, text in sorted(insertions):
        pieces += [source[done:position], text.encode("ascii")]
        done = position
    wrapped = b"".join([*pieces, source[done:]]).decode("utf-8")
    _require_same_script(code, wrapped, guarded)
    return wrapped


class _Unwrap(ast.NodeTransformer):
    """Take the guard calls back out, and note what each one checked."""

    def __init__(self) -> None:
        self.found: list[tuple[str, str]] = []

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == _GUARD
        ):
            self.found.append((func.attr, ast.dump(node.args[0])))
            return node.args[0]
        return node


def _require_same_script(code: str, wrapped: str, guarded: list[GuardedValue]) -> None:
    """Prove that each check went around its own expression, and that wrapping
    changed nothing else."""
    unwrap = _Unwrap()
    try:
        unwrapped = ast.dump(unwrap.visit(ast.parse(wrapped)))
    except SyntaxError:
        unwrapped = ""
    expected = sorted((check_name, ast.dump(node)) for node, check_name in guarded)
    if sorted(unwrap.found) != expected or unwrapped != ast.dump(ast.parse(code)):
        raise SandboxViolation(
            "the file paths in this script are written in a way that cannot be "
            "checked; put each on a line of its own"
        )
