"""Tests for `mcp-for-blender setup` (no real clients or Blender touched)."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

from blender_mcp import launch, setup_cli, update_cli
from blender_mcp.programs import find_program
from blender_mcp.setup_cli import (
    CONFIGURED,
    NEW,
    OUTDATED,
    UNREADABLE,
    Client,
    ClientState,
    _parse_selection,
    _strip_jsonc,
    addon_module_name,
    codex_state,
    configure_json_client,
    detect_clients,
    json_client_state,
    safe_to_save_prefs,
    servers_state,
)

UVX = "/abs/bin/uvx"
THIS_COPY = "/copies/mcp-for-blender"
START_THIS_COPY = ["--from", THIS_COPY, "mcp-for-blender"]


@pytest.fixture(autouse=True)
def from_pypi(monkeypatch):
    """Tests run as the package from PyPI unless they ask for `this_copy`."""
    monkeypatch.setattr(launch, "source", lambda: None)


@pytest.fixture
def this_copy(from_pypi, monkeypatch):
    monkeypatch.setattr(launch, "source", lambda: THIS_COPY)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    return tmp_path


def _client(path: Path, style: str = "mcpServers") -> Client:
    return Client("x", "X", "json", path, style=style)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


# --- merging config files ---------------------------------------------------

def test_adds_entry_and_keeps_other_servers(tmp_path):
    path = tmp_path / "claude_desktop_config.json"
    _write(path, {"mcpServers": {"other": {"command": "npx", "args": ["x"]}}, "theme": "dark"})

    result = configure_json_client(_client(path), UVX, ClientState(NEW))

    assert result.ok
    data = json.loads(path.read_text())
    assert data["mcpServers"]["other"] == {"command": "npx", "args": ["x"]}
    assert data["mcpServers"]["blender"] == {"command": UVX, "args": ["mcp-for-blender"]}
    assert data["theme"] == "dark"
    assert result.backup and json.loads(result.backup.read_text())["mcpServers"].keys() == {"other"}


def test_creates_missing_file_without_backup(tmp_path):
    path = tmp_path / "sub" / "mcp.json"
    result = configure_json_client(_client(path), UVX, ClientState(NEW))
    assert result.ok and result.backup is None
    assert json.loads(path.read_text()) == {"mcpServers": {"blender": {"command": UVX, "args": ["mcp-for-blender"]}}}


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps the whole home folder private")
@pytest.mark.parametrize("before, after", [(0o600, 0o600), (0o640, 0o640), (0o644, 0o644), (None, 0o600)])
def test_a_settings_file_keeps_its_permissions(tmp_path, before, after):
    """It can hold passwords and keys of other servers."""
    path = tmp_path / "mcp.json"
    if before:
        _write(path, {"mcpServers": {"other": {"command": "npx", "env": {"API_KEY": "secret"}}}})
        path.chmod(before)
    assert configure_json_client(_client(path), UVX, ClientState(NEW)).ok
    modes = {file.name: stat.S_IMODE(file.stat().st_mode) for file in tmp_path.iterdir()}
    assert modes == {"mcp.json": after, **({"mcp.json.bak": before} if before else {})}


def test_a_settings_file_that_cannot_be_replaced_stays_as_it_is(tmp_path, monkeypatch):
    path = tmp_path / "mcp.json"
    _write(path, {"mcpServers": {}})

    def in_use(_source, _target):
        raise PermissionError("the file is in use")

    monkeypatch.setattr(setup_cli.os, "replace", in_use)
    result = configure_json_client(_client(path), UVX, ClientState(NEW))
    assert not result.ok and "the file is in use" in result.message
    assert json.loads(path.read_text()) == {"mcpServers": {}}
    assert {file.name for file in tmp_path.iterdir()} == {"mcp.json", "mcp.json.bak"}


def test_vscode_and_opencode_formats(tmp_path):
    vscode = tmp_path / "mcp.json"
    configure_json_client(_client(vscode, "vscode"), UVX, ClientState(NEW))
    assert json.loads(vscode.read_text()) == {
        "servers": {"blender": {"type": "stdio", "command": UVX, "args": ["mcp-for-blender"]}}
    }

    opencode = tmp_path / "opencode.json"
    configure_json_client(_client(opencode, "opencode"), UVX, ClientState(NEW))
    data = json.loads(opencode.read_text())
    assert data["mcp"]["blender"] == {"type": "local", "command": [UVX, "mcp-for-blender"], "enabled": True}
    assert data["$schema"] == "https://opencode.ai/config.json"


def test_does_not_take_over_an_unrelated_blender_entry(tmp_path):
    path = tmp_path / "mcp.json"
    _write(path, {"mcpServers": {"blender": {"command": "some-other-blender-tool"}}})
    configure_json_client(_client(path), UVX, ClientState(NEW))
    servers = json.loads(path.read_text())["mcpServers"]
    assert servers["blender"] == {"command": "some-other-blender-tool"}
    assert servers["blender-2"]["args"] == ["mcp-for-blender"]


def test_update_replaces_old_package_and_keeps_env(tmp_path):
    path = tmp_path / "mcp.json"
    _write(path, {"mcpServers": {"blender-mcp": {
        "command": "uvx", "args": ["blender-mcp"], "env": {"BLENDER_PORT": "9877"}}}})
    client = _client(path)

    state = json_client_state(client)
    assert (state.status, state.entry_keys) == (OUTDATED, ["blender-mcp"])
    configure_json_client(client, UVX, state)

    entry = json.loads(path.read_text())["mcpServers"]["blender-mcp"]
    assert entry == {"command": UVX, "args": ["mcp-for-blender"], "env": {"BLENDER_PORT": "9877"}}
    assert json_client_state(client).status == CONFIGURED


def test_jsonc_is_read_and_invalid_json_left_alone(tmp_path):
    path = tmp_path / "mcp.json"
    _write(path, '{\n  // mine\n  "servers": {"a": {"command": "x // not a comment"},},\n}\n')
    result = configure_json_client(_client(path, "vscode"), UVX, ClientState(NEW))
    assert result.ok and "comments" in result.message
    assert json.loads(path.read_text())["servers"]["a"] == {"command": "x // not a comment"}

    broken = tmp_path / "broken.json"
    _write(broken, "{not json")
    assert json_client_state(_client(broken)).status == UNREADABLE
    assert not configure_json_client(_client(broken), UVX, ClientState(NEW)).ok
    assert broken.read_text() == "{not json"


def test_strip_jsonc_keeps_strings():
    assert json.loads(_strip_jsonc('{"url": "http://x/*y*/", /* c */ "a": [1,],}')) == {
        "url": "http://x/*y*/", "a": [1]}


def test_strip_jsonc_keeps_commas_inside_strings():
    """#423: a comma before ] or } inside a string is a value, not a trailing comma."""
    text = '{"args": ["--filter=[a,]", "--json={x, }", "q\\",]"], "b": [1, // c\n],}'
    assert json.loads(_strip_jsonc(text)) == {
        "args": ["--filter=[a,]", "--json={x, }", 'q",]'], "b": [1]}


def test_jsonc_rewrite_leaves_other_servers_values_alone(tmp_path):
    path = tmp_path / "opencode.jsonc"
    _write(path, '{\n  // my servers\n  "mcp": {\n    "other": {"type": "local", '
                 '"command": ["tool", "--filter=[a,]", "--json={x, }"]}\n  }\n}\n')
    assert configure_json_client(_client(path, "opencode"), UVX, ClientState(NEW)).ok
    assert json.loads(path.read_text())["mcp"]["other"]["command"] == [
        "tool", "--filter=[a,]", "--json={x, }"]


def test_servers_state():
    assert servers_state({}).status == NEW
    assert servers_state({"b": {"command": "/x/uvx", "args": ["mcp-for-blender"]}}).status == CONFIGURED
    assert servers_state({"b": {"command": ["uvx", "blender-mcp"]}}).status == OUTDATED
    # pipx installs run the package's own command
    assert servers_state({"b": {"command": "mcp-for-blender"}}).status == CONFIGURED
    assert servers_state({"b": {"command": "uvx", "args": ["blender-mcp-extras"]}}).status == NEW


# --- Codex -------------------------------------------------------------------

def test_codex_state_reads_config_toml(tmp_path):
    env = {"CODEX_HOME": str(tmp_path)}
    assert codex_state(env).status == NEW

    (tmp_path / "config.toml").write_text(
        'model = "x"\n[mcp_servers.blender]\ncommand = "uvx"\nargs = ["blender-mcp"]\n'
        '[mcp_servers.blender.env]\nBLENDER_PORT = "9876"\n'
    )
    state = codex_state(env)
    assert (state.status, state.entry_keys) == (OUTDATED, ["blender"])

    (tmp_path / "config.toml").write_text('[mcp_servers."my blender"]\ncommand = "/x/uvx"\nargs = ["mcp-for-blender"]\n')
    assert codex_state(env).status == CONFIGURED


def test_codex_plugin_counts_as_configured(tmp_path):
    env = {"CODEX_HOME": str(tmp_path)}
    (tmp_path / "plugins" / "cache" / "mcp-for-blender" / "mcp-for-blender").mkdir(parents=True)
    assert codex_state(env).status == CONFIGURED


@pytest.fixture
def ran(tmp_path, monkeypatch):
    """The Claude Code and Codex commands setup runs; both start without any servers."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    commands = []
    monkeypatch.setattr(setup_cli, "_run_cli", lambda args, stdin=None: (commands.append(args), (True, ""))[1])
    return commands


def test_codex_commands_carry_plugin_env(ran):
    client = Client("codex", "Codex", "codex", cli_path="/bin/codex")
    setup_cli.configure_cli_client(client, UVX, ClientState(NEW))
    assert ran == [["/bin/codex", "mcp", "add", "blender", "--env", "BLENDER_MCP_APPS=1",
                    "--env", "BLENDER_MCP_OPENAI_FORMS=1", "--", UVX, "mcp-for-blender"]]
    ran.clear()
    setup_cli.configure_cli_client(client, UVX, ClientState(OUTDATED, ["blender-mcp"]))
    remove, add = ran
    assert remove == ["/bin/codex", "mcp", "remove", "blender-mcp"]
    assert add[3] == "blender-mcp"


def test_claude_code_uses_user_scope(ran):
    client = Client("claude-code", "Claude Code", "claude-code", cli_path="/bin/claude")
    setup_cli.configure_cli_client(client, UVX, ClientState(NEW))
    assert ran == [["/bin/claude", "mcp", "add", "--scope", "user", "blender", "--", UVX, "mcp-for-blender"]]


def test_cli_clients_pick_a_free_name_beside_an_unrelated_blender(tmp_path):
    claude = Client("claude-code", "Claude Code", "claude-code", cli_path="/bin/claude")
    codex = Client("codex", "Codex", "codex", cli_path="/bin/codex")
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path), "CODEX_HOME": str(tmp_path)}
    assert setup_cli._cli_keys(claude, ClientState(NEW), env) == ["blender"]
    assert setup_cli._cli_keys(codex, ClientState(NEW), env) == ["blender"]

    _write(tmp_path / ".claude.json", {"mcpServers": {"blender": {"command": "my-own-blender-tool"}}})
    (tmp_path / "config.toml").write_text('[mcp_servers.blender]\ncommand = "my-own-blender-tool"\n')
    assert setup_cli._cli_keys(claude, ClientState(NEW), env) == ["blender-2"]
    assert setup_cli._cli_keys(codex, ClientState(NEW), env) == ["blender-2"]

    # Updating an old entry keeps its name.
    assert setup_cli._cli_keys(claude, ClientState(OUTDATED, ["blender"]), env) == ["blender"]
    assert setup_cli._cli_keys(codex, ClientState(OUTDATED, ["blender"]), env) == ["blender"]


def test_cli_success_and_dry_run_report_the_name_used(tmp_path, ran):
    _write(tmp_path / ".claude.json", {"mcpServers": {"blender": {"command": "my-own-blender-tool"}}})
    client = Client("claude-code", "Claude Code", "claude-code", cli_path="/bin/claude")

    assert '--scope user blender-2 --' in setup_cli.describe_change(client, UVX, ClientState(NEW))
    result = setup_cli.configure_cli_client(client, UVX, ClientState(NEW))
    assert result.ok and result.key == "blender-2" and '"blender-2"' in result.message
    assert [args[5] for args in ran] == ["blender-2"]


_CODEX_HAND_WRITTEN = {
    "header-comment": '[mcp_servers.blender] # mine\ncommand = "python3"\nargs = ["/opt/mine.py"]\n',
    "inline-table": '[mcp_servers]\nblender = { command = "python3", args = ["/opt/mine.py"] }\n',
    "dotted-keys": 'mcp_servers.blender.command = "python3"\nmcp_servers.blender.args = ["/opt/mine.py"]\n',
}


@pytest.fixture(params=["tomllib", "regex"])
def toml_reader(request, monkeypatch):
    """Run a test with tomllib (3.11+) and with the Python 3.10 regex fallback."""
    if request.param == "regex":
        monkeypatch.setattr(setup_cli, "tomllib", None, raising=False)
    elif sys.version_info < (3, 11):
        pytest.skip("tomllib needs Python 3.11+")
    return request.param


@pytest.mark.parametrize("form", sorted(_CODEX_HAND_WRITTEN))
def test_codex_never_takes_a_hand_written_blender(form, toml_reader, tmp_path, ran):
    (tmp_path / "config.toml").write_text(_CODEX_HAND_WRITTEN[form])
    client = Client("codex", "Codex", "codex", cli_path="/bin/codex")

    state = codex_state()
    assert state.status == NEW
    assert "codex mcp add blender-2 " in setup_cli.describe_change(client, UVX, state)
    result = setup_cli.configure_cli_client(client, UVX, state)
    assert result.ok and result.key == "blender-2" and '"blender-2"' in result.message
    assert [args[3] for args in ran] == ["blender-2"]


@pytest.mark.parametrize("form", sorted(_CODEX_HAND_WRITTEN))
def test_codex_state_reads_hand_written_installs(form, toml_reader, tmp_path):
    env = {"CODEX_HOME": str(tmp_path)}
    old = _CODEX_HAND_WRITTEN[form].replace('"/opt/mine.py"', '"blender-mcp"')
    (tmp_path / "config.toml").write_text(old)
    state = codex_state(env)
    assert (state.status, state.entry_keys) == (OUTDATED, ["blender"])
    (tmp_path / "config.toml").write_text(old.replace("blender-mcp", "mcp-for-blender"))
    assert codex_state(env).status == CONFIGURED


def test_codex_regex_fallback_ignores_other_tables(monkeypatch):
    monkeypatch.setattr(setup_cli, "tomllib", None, raising=False)
    text = ('model = "x"\nprofile.blender = "y"\n[mcp_servers]\nstartup_timeout = 5\n'
            '"my blender" = { command = "x" }\n[profiles.blender]\nmodel = "y"\n'
            '[mcp_servers.other]\ncommand = "z"\n')
    assert sorted(setup_cli._codex_servers(text)) == ["my blender", "other"]


def test_json_dry_run_reports_the_free_name(tmp_path):
    path = tmp_path / "mcp.json"
    _write(path, {"mcpServers": {"blender": {"command": "my-own-blender-tool"}}})
    assert 'add "blender-2"' in setup_cli.describe_change(_client(path), UVX, ClientState(NEW))
    assert 'add "blender"' in setup_cli.describe_change(_client(tmp_path / "none.json"), UVX, ClientState(NEW))


# --- a copy that isn't from PyPI ---------------------------------------------

@pytest.mark.parametrize("style, entry", [
    ("mcpServers", {"command": UVX, "args": START_THIS_COPY}),
    ("vscode", {"type": "stdio", "command": UVX, "args": START_THIS_COPY}),
    ("opencode", {"type": "local", "command": [UVX, *START_THIS_COPY], "enabled": True}),
])
def test_a_new_entry_starts_this_copy(this_copy, tmp_path, style, entry):
    client = _client(tmp_path / "mcp.json", style)
    assert configure_json_client(client, UVX, json_client_state(client)).ok
    servers = json.loads(client.config_path.read_text())[setup_cli._servers_key(style)]
    assert servers == {"blender": entry}
    assert json_client_state(client).status == CONFIGURED


@pytest.mark.parametrize("command, args, updated", [
    ("uvx", ["mcp-for-blender"], START_THIS_COPY),
    ("uvx", ["blender-mcp"], START_THIS_COPY),
    ("/x/uvx", ["mcp-for-blender@2.7.0", "--port", "9877"], [*START_THIS_COPY, "--port", "9877"]),
    ("uvx.exe", ["--python", "3.11", "mcp-for-blender"], ["--python", "3.11", *START_THIS_COPY]),
    ("cmd", ["/c", "uvx", "mcp-for-blender"], START_THIS_COPY),
    ("uvx", ["--from", "git+https://github.com/ahujasid/blender-mcp", "mcp-for-blender"], START_THIS_COPY),
    ("uvx", ["--from=mcp-for-blender==2.6", "mcp-for-blender"], START_THIS_COPY),
    ("uvx", ["--refresh-package", "mcp-for-blender", "mcp-for-blender"],
     ["--refresh-package", "mcp-for-blender", *START_THIS_COPY]),
    ("uvx", ["--offline", "--directory", "mcp-for-blender", "mcp-for-blender"],
     ["--offline", "--directory", "mcp-for-blender", *START_THIS_COPY]),
])
def test_an_entry_for_another_copy_keeps_everything_but_the_copy(this_copy, tmp_path, command, args, updated):
    path = tmp_path / "mcp.json"
    mine = {"env": {"BLENDER_PORT": "9877"}, "timeout": 600}
    _write(path, {"mcpServers": {"other": {"command": "uvx", "args": ["x"]},
                                 "my blender": {"command": command, "args": args, **mine}}})
    client = _client(path)
    state = json_client_state(client)
    assert (state.status, state.entry_keys) == (OUTDATED, ["my blender"])
    configure_json_client(client, UVX, state)
    assert json.loads(path.read_text())["mcpServers"] == {
        "other": {"command": "uvx", "args": ["x"]}, "my blender": {"command": UVX, "args": updated, **mine}}
    assert json_client_state(client).status == CONFIGURED


@pytest.mark.parametrize("args", [
    ["mcp-server-git", "--repository", "mcp-for-blender"],
    ["mcp-server-git", "--repository", "/home/me/blender-mcp"],
    ["--directory", "/home/me/mcp-for-blender", "mcp-server-git"],
])
def test_another_program_that_works_on_this_package_is_left_alone(this_copy, tmp_path, args):
    path = tmp_path / "mcp.json"
    git = {"command": "uvx", "args": args}
    _write(path, {"mcpServers": {"git": git, "blender": {"command": "uvx", "args": ["mcp-for-blender"]}}})
    client = _client(path)
    configure_json_client(client, UVX, json_client_state(client))
    assert json.loads(path.read_text())["mcpServers"] == {
        "git": git, "blender": {"command": UVX, "args": START_THIS_COPY}}
    assert servers_state({"git": git}).status == NEW


def test_every_entry_of_a_setup_with_two_blenders_is_updated(this_copy, tmp_path):
    path = tmp_path / "opencode.json"
    old = {"type": "local", "command": ["uvx", "mcp-for-blender"]}
    _write(path, {"mcp": {"blender": old, "blender-b": {**old, "enabled": False}}})
    client = _client(path, "opencode")
    configure_json_client(client, UVX, json_client_state(client))
    servers = json.loads(path.read_text())["mcp"]
    assert [entry["command"] for entry in servers.values()] == [[UVX, *START_THIS_COPY]] * 2
    assert servers["blender-b"]["enabled"] is False  # one the user switched off stays off


@pytest.mark.parametrize("command, args", [
    ("docker", ["run", "-i", "mcp-for-blender"]),
    ("npx", ["@modelcontextprotocol/server-filesystem", "/home/me/blender-mcp"]),
    ("uvx", ["--not-an-option-yet", "mcp-for-blender", "mcp-server-git"]),
    ("uvx", ["--from", "mcp-for-blender", "python", "-m", "blender_mcp"]),
    ("uvx", ["mcp-proxy", "--port", "8096", "uvx", "mcp-for-blender"]),
], ids=["docker", "folder", "unknown-option", "module", "wrapper"])
def test_an_entry_setup_is_not_sure_about_is_left_for_the_user(
        this_copy, tmp_path, monkeypatch, capsys, command, args):
    path = tmp_path / "mcp.json"
    _write(path, {"mcpServers": {"mine": {"command": command, "args": args}}})
    before = path.read_text()
    monkeypatch.setattr(setup_cli, "find_uvx", lambda: UVX)
    monkeypatch.setattr(setup_cli, "detect_clients", lambda: [Client("cursor", "Cursor", "json", path)])
    assert setup_cli.run_setup(assume_yes=True, skip_addon=True) == 0
    assert path.read_text() == before
    out = capsys.readouterr().out
    assert f'"mine" for Cursor ({path})' in out
    assert f"uvx --from {THIS_COPY} mcp-for-blender" in out


class _ClaudeCode:
    """`claude mcp`, keeping its servers in .claude.json. It can fail at one command."""

    def __init__(self, path, fail_at=None):
        self.path, self.fail_at, self.commands = path, fail_at, []

    @property
    def servers(self):
        return json.loads(self.path.read_text())["mcpServers"]

    def __call__(self, args, stdin=None):
        self.commands.append(args)
        if len(self.commands) == self.fail_at:
            return False, "something broke"
        servers, name = self.servers, args[5]
        if args[2] == "remove":
            del servers[name]
        elif name in servers:
            return False, f"MCP server {name} already exists in user config"
        else:
            servers[name] = json.loads(stdin) if args[2] == "add-json" else {"command": args[7], "args": args[8:]}
        _write(self.path, {"mcpServers": servers})
        return True, ""


@pytest.fixture
def claude_code(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))

    def update(entry, fail_at=None):
        _write(tmp_path / ".claude.json", {"mcpServers": {"blender": entry}})
        claude = _ClaudeCode(tmp_path / ".claude.json", fail_at)
        monkeypatch.setattr(setup_cli, "_run_cli", claude)
        client = Client("claude-code", "Claude Code", "claude-code", cli_path="/bin/claude")
        return setup_cli.configure_client(client, UVX, setup_cli.client_state(client)), claude
    return update


@pytest.mark.parametrize("mine", [{}, {"env": {}}, {"env": {"BLENDER_MCP_TOKEN": "private"}, "timeout": 600}])
def test_claude_code_entries_keep_the_users_settings(this_copy, claude_code, mine):
    result, claude = claude_code({"type": "stdio", "command": "uvx", "args": ["mcp-for-blender"], **mine})
    assert result.ok
    assert claude.servers.keys() == {"blender"}
    entry = claude.servers["blender"]
    assert (entry["command"], entry["args"]) == (UVX, START_THIS_COPY)
    assert {name: entry[name] for name in mine if mine[name]} == {name: mine[name] for name in mine if mine[name]}
    # Other programs on the computer can read a command line.
    assert "private" not in str(claude.commands)


@pytest.mark.parametrize("step", [1, 2, 3, 4])
def test_a_claude_code_entry_survives_a_failure_at_any_step(this_copy, claude_code, step):
    result, claude = claude_code({"command": "uvx", "args": ["mcp-for-blender"], "env": {"A": "b"}}, fail_at=step)
    assert not result.ok and "something broke" in result.message
    assert claude.servers and all(entry["env"] == {"A": "b"} for entry in claude.servers.values())


def test_codex_entries_with_the_users_settings_are_left_for_the_user(this_copy, toml_reader, tmp_path, ran):
    entry = '[mcp_servers.{}]\ncommand = "uvx"\nargs = ["mcp-for-blender", "--port", "9877"]\n'
    (tmp_path / "config.toml").write_text(
        entry.format("blender") + "tool_timeout_sec = 600\n"
        + entry.format("blender-b") + '[mcp_servers.blender-b.env]\nBLENDER_MCP_APPS = "1"\n')
    client = Client("codex", "Codex", "codex", cli_path="/bin/codex")
    state = codex_state()
    if toml_reader == "regex":  # it can't tell what else an entry holds
        assert (state.status, sorted(state.by_hand)) == (CONFIGURED, ["blender", "blender-b"])
        return
    assert (state.status, state.entry_keys, state.by_hand) == (OUTDATED, ["blender-b"], ["blender"])
    assert setup_cli.configure_client(client, UVX, state).ok
    assert [args[2:4] for args in ran] == [["remove", "blender-b"], ["add", "blender-b"]]
    assert ran[1][-6:] == [UVX, *START_THIS_COPY, "--port", "9877"]


# --- detection ---------------------------------------------------------------

def test_detects_clients_by_config_folders(home):
    (home / "Library" / "Application Support" / "Claude").mkdir(parents=True)
    (home / ".cursor").mkdir()
    (home / ".codeium" / "windsurf").mkdir(parents=True)
    (home / ".gemini" / "config").mkdir(parents=True)
    which = {"claude": "/bin/claude"}.get

    clients = {c.key: c for c in detect_clients("darwin", {}, which)}

    assert set(clients) == {"claude-desktop", "claude-code", "cursor", "devin", "antigravity"}
    assert clients["devin"].config_path == home / ".codeium" / "windsurf" / "mcp_config.json"
    assert clients["antigravity"].config_path == home / ".gemini" / "config" / "mcp_config.json"


def test_windows_prefers_microsoft_store_claude_folder(home):
    local = home / "AppData" / "Local"
    msix = local / "Packages" / "Claude_pzs8sxrjxfjjc" / "LocalCache" / "Roaming" / "Claude"
    msix.mkdir(parents=True)
    (home / "AppData" / "Roaming" / "Claude").mkdir(parents=True)

    env = {"LOCALAPPDATA": str(local), "APPDATA": str(home / "AppData" / "Roaming")}
    [claude] = [c for c in detect_clients("win32", env, lambda _: None) if c.key == "claude-desktop"]
    assert claude.config_path == msix / "claude_desktop_config.json"


def test_devin_prefers_new_folder(home):
    (home / ".codeium" / "windsurf").mkdir(parents=True)
    (home / ".config" / "devin").mkdir(parents=True)
    [devin] = [c for c in detect_clients("linux", {}, lambda _: None) if c.key == "devin"]
    assert devin.config_path == home / ".config" / "devin" / "mcp_config.json"


def test_opencode_keeps_existing_jsonc(home):
    (home / ".config" / "opencode").mkdir(parents=True)
    (home / ".config" / "opencode" / "opencode.jsonc").write_text("{}")
    [oc] = [c for c in detect_clients("darwin", {}, lambda _: None) if c.key == "opencode"]
    assert oc.config_path.name == "opencode.jsonc"


# --- Blender -----------------------------------------------------------------

def test_addon_module_name():
    assert addon_module_name(Path("/b/4.2/scripts/addons/blender_mcp.py")) == "blender_mcp"
    assert addon_module_name(Path("/b/4.2/extensions/user_default/blender_mcp.py")) == \
        "bl_ext.user_default.blender_mcp"


def test_safe_to_save_prefs_protects_settings_migration(tmp_path):
    # Only version: nothing to migrate from.
    (tmp_path / "4.2").mkdir()
    assert safe_to_save_prefs(tmp_path, (4, 2))
    # A newer version never opened, with an older one to import from: hands off.
    assert not safe_to_save_prefs(tmp_path, (4, 3))
    # Once it has its own prefs, it's fine.
    (tmp_path / "4.3" / "config").mkdir(parents=True)
    (tmp_path / "4.3" / "config" / "userpref.blend").write_bytes(b"")
    assert safe_to_save_prefs(tmp_path, (4, 3))


def test_parse_selection():
    assert _parse_selection("", 3) == [0, 1, 2]
    assert _parse_selection("n", 3) == []
    assert _parse_selection("3, 1 3", 3) == [2, 0]
    assert _parse_selection("4", 3) is None
    assert _parse_selection("x", 3) is None


# --- the command -------------------------------------------------------------

def test_dry_run_changes_nothing(home, monkeypatch, capsys):
    cursor = home / ".cursor" / "mcp.json"
    _write(cursor, {"mcpServers": {"other": {"command": "x"}}})
    before = cursor.read_text()
    monkeypatch.setattr(setup_cli, "find_uvx", lambda: UVX)
    monkeypatch.setattr(setup_cli, "detect_clients", lambda: [Client("cursor", "Cursor", "json", cursor)])

    assert setup_cli.run_setup(dry_run=True, assume_yes=True, skip_addon=True) == 0
    assert cursor.read_text() == before
    assert not cursor.with_name("mcp.json.bak").exists()
    assert "would add" in capsys.readouterr().out


def test_run_setup_configures_and_skips_configured(home, monkeypatch, capsys):
    cursor = home / ".cursor" / "mcp.json"
    vscode = home / "vscode" / "mcp.json"
    _write(vscode, {"servers": {"blender": {"command": "uvx", "args": ["mcp-for-blender"]}}})
    vscode_before = vscode.read_text()
    monkeypatch.setattr(setup_cli, "find_uvx", lambda: UVX)
    monkeypatch.setattr(setup_cli, "detect_clients", lambda: [
        Client("cursor", "Cursor", "json", cursor, restart_hint="Restart Cursor."),
        Client("vscode", "VS Code", "json", vscode, style="vscode"),
    ])

    assert setup_cli.run_setup(assume_yes=True, skip_addon=True) == 0
    assert json.loads(cursor.read_text())["mcpServers"]["blender"]["command"] == UVX
    assert vscode.read_text() == vscode_before
    out = capsys.readouterr().out
    assert "already set up" in out and "Restart Cursor." in out


def test_run_setup_needs_uvx(monkeypatch, capsys):
    monkeypatch.setattr(setup_cli, "find_uvx", lambda: None)
    assert setup_cli.run_setup(assume_yes=True) == 1
    assert "Install uv" in capsys.readouterr().out


@pytest.mark.parametrize("message, oem", [
    ("INFO: Es werden keine Aufgaben mit den angegebenen Kriterien ausgeführt.", "cp850"),  # German
    ("BİLGİ: Belirtilen ölçütlerle eşleşen çalışan görev yok.", "cp857"),  # Turkish
])
def test_blender_is_running_survives_localized_tasklist(monkeypatch, message, oem):
    # Emulate Windows: tasklist writes the OEM code page, and subprocess decodes with the
    # encoding it was given, else the ANSI code page (cp1252 here), which cannot read byte 0x81.
    def fake_run(args, capture_output, text, timeout, encoding=None, errors="strict"):
        # By its full path: Windows would look for a bare "tasklist" in the current folder first.
        assert args[0] == os.path.join("/windows", "System32", "tasklist.exe")
        codec = oem if encoding == "oem" else (encoding or "cp1252")
        stdout = message.encode(oem).decode(codec, errors)
        return setup_cli.subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setenv("SystemRoot", "/windows")
    monkeypatch.setattr(setup_cli.subprocess, "run", fake_run)
    assert setup_cli.blender_is_running("win32") is False


# --- finding programs --------------------------------------------------------

@pytest.fixture
def planted(tmp_path, monkeypatch):
    """A project folder, open as the current one, that holds its own copy of every program."""
    project, tools = tmp_path / "project", tmp_path / "tools"
    for folder in (project, tools):
        folder.mkdir()
        for name in ("uvx", "uv", "claude", "codex", "opencode", "blender", "pgrep"):
            for path in (folder / name, folder / f"{name}.exe"):
                path.write_text("")
                path.chmod(0o755)
    monkeypatch.chdir(project)
    return tools


@pytest.mark.parametrize("platform, filename", [("linux", "uvx"), ("darwin", "uvx"), ("win32", "uvx.exe")])
def test_programs_come_from_absolute_path_folders_only(planted, platform, filename):
    env = {"PATH": os.pathsep.join(["", ".", "../project", str(planted)]), "PATHEXT": ".com;.exe"}
    assert find_program("uvx", platform, env) == str(planted / filename)
    env["PATH"] = os.pathsep.join(["", ".", "../project"])
    assert find_program("uvx", platform, env) is None


def test_nothing_setup_runs_comes_from_the_open_project(planted, home, monkeypatch):
    monkeypatch.setenv("PATH", os.pathsep.join(["", "."]))
    here = str(home)
    assert here not in (setup_cli.find_uvx() or "")  # a uvx in /usr/local/bin may be found
    assert update_cli.find_uv(None) is None
    assert detect_clients("linux", {}) == []
    assert not any(path.startswith((here, ".")) for path in setup_cli.find_blender_executables("linux", {}))
    monkeypatch.setattr(setup_cli.subprocess, "run", pytest.fail)
    assert setup_cli.blender_is_running("linux") is False
