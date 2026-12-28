"""`uvx` doesn't read uv.lock. So pyproject.toml names the exact version of every package that
starting the server installs. One that is missing there would come in its newest version, untested.
"""
import re

import pytest
from packaging.markers import default_environment
from packaging.requirements import Requirement

from conftest import REPO_ROOT

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

PROJECT = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
LOCKED = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
SYSTEMS = {"linux": ("Linux", "posix"), "darwin": ("Darwin", "posix"), "win32": ("Windows", "nt")}


def _applies(marker, environment):
    return marker is None or Requirement(f"any; {marker}").marker.evaluate(environment)


def _installed(environment):
    """Name and version of every package that uv.lock installs for the server on such a computer."""
    found, waiting = set(), [("mcp-for-blender", PROJECT["project"]["version"], ())]
    while waiting:
        name, version, extras = waiting.pop()
        [package] = [p for p in LOCKED if p["name"] == name and version in (None, p["version"])]
        if (name, package["version"], extras) in found:
            continue
        found.add((name, package["version"], extras))
        needs = [*package.get("dependencies", []), *(n for extra in extras for n in package["optional-dependencies"][extra])]
        waiting += [(need["name"], need.get("version"), tuple(need.get("extra", ())))
                    for need in needs if _applies(need.get("marker"), environment)]
    return {(name, version) for name, version, _extras in found} - {("mcp-for-blender", PROJECT["project"]["version"])}


@pytest.mark.parametrize("system", SYSTEMS)
@pytest.mark.parametrize("python", ["3.10", "3.11", "3.12", "3.15"])
def test_every_package_comes_in_the_version_that_was_tested(python, system):
    platform, os_name = SYSTEMS[system]
    environment = {**default_environment(), "python_version": python, "python_full_version": f"{python}.1",
                   "sys_platform": system, "platform_system": platform, "os_name": os_name,
                   "implementation_name": "cpython", "platform_python_implementation": "CPython", "extra": ""}
    pinned = [Requirement(line) for line in PROJECT["project"]["dependencies"]]
    here = [(pin.name, str(pin.specifier)) for pin in pinned if pin.marker is None or pin.marker.evaluate(environment)]
    assert sorted(here) == sorted((name, f"=={version}") for name, version in _installed(environment))


def test_so_does_what_builds_the_package():
    assert [bool(re.fullmatch(r"[a-z-]+==[\d.]+", tool)) for tool in PROJECT["build-system"]["requires"]] == [True]
