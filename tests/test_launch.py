"""Every command the server saves or prints starts the copy it came from."""

import importlib.metadata
import json
import re
import types
from pathlib import Path

import pytest

from blender_mcp import launch, server
from conftest import REPO_ROOT

COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def installed(monkeypatch, tmp_path):
    """Pretend the package was installed, leaving this direct_url.json (or none, as from PyPI)."""
    def install(record):
        text = json.dumps(record) if record else None
        found = types.SimpleNamespace(read_text=lambda name: text if name == "direct_url.json" else None)
        monkeypatch.setattr(importlib.metadata, "distribution", lambda name: found)
    monkeypatch.setattr(launch, "_FOLDER", tmp_path)
    return install


@pytest.mark.parametrize("record, arguments", [
    (None, ["mcp-for-blender", "setup"]),
    ({"url": "file:///home/me/my%20tools/mcp-for-blender", "dir_info": {}},
     ["--from", "/home/me/my tools/mcp-for-blender", "mcp-for-blender", "setup"]),
    ({"url": "https://github.com/koboldul/mcp-for-blender",
      "vcs_info": {"vcs": "git", "requested_revision": "main", "commit_id": COMMIT}},
     ["--from", f"git+https://github.com/koboldul/mcp-for-blender@{COMMIT}", "mcp-for-blender", "setup"]),
    ({"url": "file:///plugin/vendor/mcp_for_blender-2.7.0-py3-none-any.whl", "archive_info": {}},
     ["--from", "/plugin/vendor/mcp_for_blender-2.7.0-py3-none-any.whl", "mcp-for-blender", "setup"]),
    ({"url": "https://example.com/mcp_for_blender-2.7.0-py3-none-any.whl", "archive_info": {}},
     ["--from", "https://example.com/mcp_for_blender-2.7.0-py3-none-any.whl", "mcp-for-blender", "setup"]),
    ({"url": "file:///home/me/tools", "dir_info": {}, "subdirectory": "blender/mcp"},
     ["--from", "/home/me/tools/blender/mcp", "mcp-for-blender", "setup"]),
    ({"url": "https://github.com/me/tools", "vcs_info": {"vcs": "git", "commit_id": COMMIT},
      "subdirectory": "blender/mcp"},
     ["--from", f"git+https://github.com/me/tools@{COMMIT}#subdirectory=blender/mcp", "mcp-for-blender", "setup"]),
    ({"url": "https://example.com/tools.tar.gz", "archive_info": {}, "subdirectory": "blender/mcp"},
     ["--from", "https://example.com/tools.tar.gz#subdirectory=blender/mcp", "mcp-for-blender", "setup"]),
], ids=["pypi", "folder", "git", "wheel", "wheel-online", "inside-folder", "inside-git", "inside-archive"])
def test_each_install_is_started_from_where_it_came(installed, record, arguments):
    installed(record)
    assert launch.uvx_args("setup") == arguments


def test_a_source_folder_is_never_taken_for_a_pypi_install(installed, monkeypatch):
    # A build leaves package details in the folder without saying where they came from.
    installed(None)
    monkeypatch.setattr(launch, "_FOLDER", REPO_ROOT)
    assert launch.source() == str(REPO_ROOT)


def test_another_projects_folder_is_not_the_source(installed, tmp_path):
    # As with `pip install --target vendor` inside a project.
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "somebody-elses-game"\n')
    installed(None)
    assert launch.source() is None


def test_an_unknown_copy_does_not_fall_back_to_pypi(installed, monkeypatch):
    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "distribution", missing)
    assert launch.source() is not None


@pytest.mark.parametrize("platform, line", [
    ("linux", "uvx --from '/my tools/mcp' mcp-for-blender install-addon"),
    ("win32", 'uvx --from "/my tools/mcp" mcp-for-blender install-addon'),
])
def test_commands_can_be_pasted_when_the_folder_has_a_space(monkeypatch, platform, line):
    monkeypatch.setattr(launch, "source", lambda: "/my tools/mcp")
    monkeypatch.setattr(launch.sys, "platform", platform)
    assert launch.shell_command("install-addon") == line


def test_the_addon_sends_people_to_this_copy():
    addon = (REPO_ROOT / "addon.py").read_text(encoding="utf-8")
    command = re.search(r'LOGIN_SETUP_COMMAND = \(\s*"([^"]+)"', addon).group(1)
    assert f"```bash\n{command}\n```" in (REPO_ROOT / "README.md").read_text(encoding="utf-8")


def test_no_message_sends_people_to_another_copy():
    assert launch.INSTALL_ADDON in server.ADDON_UPDATE_HINT
    package = Path(launch.__file__).parent
    texts = {path: path.read_text(encoding="utf-8") for pattern in ("*.py", "*.html", "*.md")
             for path in package.rglob(pattern)}
    assert len(texts) > 20
    plain = re.compile(r"uvx mcp-for-blender(?:@\S+)? (?:setup|update|install-addon)")
    assert [str(path) for path, text in texts.items() if plain.search(text)] == []


@pytest.mark.parametrize("name", [
    "README.md", "install.sh", "install.ps1",
    "integrations/claude/mcp-for-blender/README.md", "integrations/codex/plugins/mcp-for-blender/.mcp.json",
])
def test_every_documented_start_names_this_copy(name):
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    if name.endswith(".md"):
        text = " ".join(re.findall(r"```.*?```", text, re.DOTALL))
    # Without quotes and brackets, a client's config reads like a command.
    words = re.sub(r"""[\s"',\[\]]+""", " ", text)
    assert "--from" in words
    assert re.findall(r"(?i)uvx(?:\.exe)?(?: args ?[:=])?(?: --python [\d.]+)? (?:mcp-for-blender|blender-mcp)\b", words) == []
