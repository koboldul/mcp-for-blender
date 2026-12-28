"""
`mcp-for-blender setup`: configure the user's MCP clients and the Blender addon.

Detects installed clients, adds a `blender` server entry that runs uvx by its
absolute path (GUI apps don't inherit the terminal's PATH, hence `spawn uvx
ENOENT`), installs the addon, and enables it by running Blender headless.

Entries start the copy of the server that setup runs from (see launch.py). One
that starts another copy is pointed at this one and otherwise kept as it is.

Config files are merged, never replaced: other servers are kept and a .bak of
the previous file is written beside it. Claude Code and Codex are configured
through their own CLIs, which own those files.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

from . import launch
from .addon_manager import (
    blender_config_base,
    find_existing_addon_installs,
    install_addon,
)
from .launch import PACKAGE
from .programs import find_program

OLD_PACKAGE = "blender-mcp"
SERVER_NAME = "blender"
# What the Codex plugin sets, so a plain Codex entry gets the same viewport
# app and asset pickers.
CODEX_ENV = {"BLENDER_MCP_APPS": "1", "BLENDER_MCP_OPENAI_FORMS": "1"}
CODEX_PLUGIN_NAME = "mcp-for-blender"

_NEW_RE = re.compile(r"(?<![\w-])mcp-for-blender(?![\w-])")
_OLD_RE = re.compile(r"(?<![\w-])blender-mcp(?![\w-])")
# The program an entry asks uvx for: this package, maybe with a version.
_PROGRAM_RE = re.compile(rf"(?:{PACKAGE}|{OLD_PACKAGE})(?![\w-]).*")
# uvx's own options, to find the program among its arguments. These are followed by a value:
_VALUE_OPTIONS = frozenset("""
    --from --with -w --with-editable --with-requirements --constraints -c --build-constraints -b --overrides --env-file
    --python -p --python-platform --python-preference --torch-backend --directory --project --config-file --cache-dir
    --index --default-index --index-url -i --extra-index-url --find-links -f --index-strategy --keyring-provider
    --allow-insecure-host --upgrade-package -P --upgrade-group --reinstall-package --refresh-package --resolution
    --prerelease --prerelease-package --fork-strategy --exclude-newer --exclude-newer-package --no-sources-package
    --link-mode --config-setting -C --config-settings-package --no-build-isolation-package --no-build-package
    --no-binary-package --color --preview-features
""".split())
# These stand alone:
_LONE_OPTIONS = frozenset("""
    --isolated --no-env-file --lfs --no-index --upgrade -U --reinstall --refresh --no-cache -n --no-sources
    --compile-bytecode --no-build-isolation --no-build --no-binary --require-build-hashes --no-require-build-hashes
    --managed-python --no-managed-python --no-python-downloads --system-certs --native-tls --offline --no-config
    --no-progress --quiet -q --verbose -v --preview --no-preview
""".split())
# These name the packages that the program can use.
_PACKAGE_OPTIONS = {"--from", "--with", "-w", "--with-editable"}

# status values
NEW = "new"                # no entry yet: add one
CONFIGURED = "configured"  # already runs mcp-for-blender: leave it alone
OUTDATED = "outdated"      # runs the old blender-mcp package or another copy: offer to update
BY_HAND = "by hand"        # may run another copy, but setup can't change it without losing something
UNREADABLE = "unreadable"  # config exists but isn't valid JSON: don't touch


@dataclass
class Client:
    key: str
    name: str
    # json: we edit `config_path` ourselves; claude-code / codex: their CLI does
    kind: str
    config_path: Path | None = None
    # mcpServers | vscode | opencode
    style: str = "mcpServers"
    restart_hint: str = ""
    cli_path: str | None = None


@dataclass
class ClientState:
    status: str
    # The entries that have this status.
    entry_keys: list[str] = field(default_factory=list)
    detail: str = ""
    # Entries the user has to check, whatever the status.
    by_hand: list[str] = field(default_factory=list)


@dataclass
class ClientResult:
    client: Client
    ok: bool
    message: str
    backup: Path | None = None
    key: str = SERVER_NAME


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------


def _xdg_config(env) -> Path:
    xdg = env.get("XDG_CONFIG_HOME")
    return Path(xdg) if xdg else Path.home() / ".config"


def _appdata(env) -> Path:
    appdata = env.get("APPDATA")
    return Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"


def _claude_desktop_dir(platform, env) -> Path:
    if platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude"
    if platform == "win32":
        # The Microsoft Store (MSIX) build has its AppData redirected into its
        # package folder and never reads %APPDATA%\Claude.
        local = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        msix = sorted(glob.glob(os.path.join(local, "Packages", "Claude_*", "LocalCache", "Roaming", "Claude")))
        if msix:
            return Path(msix[0])
        return _appdata(env) / "Claude"
    return _xdg_config(env) / "Claude"


def _vscode_user_dir(platform, env) -> Path:
    if platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Code" / "User"
    if platform == "win32":
        return _appdata(env) / "Code" / "User"
    return _xdg_config(env) / "Code" / "User"


def _devin_config(platform, env) -> Path | None:
    """Devin Desktop (formerly Windsurf) config, or None if it isn't installed.

    It moved to ~/.config/devin in June 2026 and still reads the legacy
    ~/.codeium/windsurf folder, so write wherever the user's install lives.
    """
    new_dir = _appdata(env) / "devin" if platform == "win32" else _xdg_config(env) / "devin"
    legacy_dir = Path.home() / ".codeium" / "windsurf"
    if new_dir.is_dir():
        return new_dir / "mcp_config.json"
    if legacy_dir.is_dir():
        return legacy_dir / "mcp_config.json"
    return None


def _antigravity_config() -> Path | None:
    """Antigravity 2.0 shares ~/.gemini/config; earlier builds used ~/.gemini/antigravity."""
    gemini = Path.home() / ".gemini"
    if (gemini / "config").is_dir():
        return gemini / "config" / "mcp_config.json"
    if (gemini / "antigravity").is_dir():
        return gemini / "antigravity" / "mcp_config.json"
    return None


def _opencode_config(env, which) -> Path | None:
    config_dir = _xdg_config(env) / "opencode"
    if not config_dir.is_dir() and not which("opencode"):
        return None
    for name in ("opencode.json", "opencode.jsonc"):
        if (config_dir / name).is_file():
            return config_dir / name
    return config_dir / "opencode.json"


def detect_clients(platform: str | None = None, env=None, which=find_program) -> list[Client]:
    """Clients installed on this machine, in the order they're offered."""
    platform = platform or sys.platform
    env = os.environ if env is None else env
    quit_hint = (
        "quit it from the system tray (right-click → Quit)" if platform == "win32"
        else "press Cmd+Q" if platform == "darwin" else "quit it fully"
    )
    clients: list[Client] = []

    claude_dir = _claude_desktop_dir(platform, env)
    if claude_dir.is_dir():
        clients.append(Client(
            "claude-desktop", "Claude Desktop", "json",
            claude_dir / "claude_desktop_config.json",
            restart_hint=f"Fully quit Claude Desktop ({quit_hint}) and reopen it.",
        ))

    claude_cli = which("claude")
    if claude_cli:
        clients.append(Client(
            "claude-code", "Claude Code", "claude-code", cli_path=claude_cli,
            restart_hint="Start a new Claude Code session.",
        ))

    codex_cli = which("codex")
    if codex_cli:
        clients.append(Client(
            "codex", "Codex", "codex", cli_path=codex_cli,
            restart_hint="Restart Codex (CLI, desktop app and IDE extension share this setting).",
        ))

    if (Path.home() / ".cursor").is_dir():
        clients.append(Client(
            "cursor", "Cursor", "json", Path.home() / ".cursor" / "mcp.json",
            restart_hint="Restart Cursor.",
        ))

    vscode_dir = _vscode_user_dir(platform, env)
    if vscode_dir.is_dir():
        clients.append(Client(
            "vscode", "VS Code", "json", vscode_dir / "mcp.json", style="vscode",
            restart_hint="Restart VS Code. The first time, it may ask you to trust "
                         "and start the server (Command Palette → MCP: List Servers).",
        ))

    devin = _devin_config(platform, env)
    if devin:
        clients.append(Client(
            "devin", "Devin Desktop (Windsurf)", "json", devin,
            restart_hint="Restart Devin Desktop / Windsurf.",
        ))

    opencode = _opencode_config(env, which)
    if opencode:
        clients.append(Client(
            "opencode", "OpenCode", "json", opencode, style="opencode",
            restart_hint="Restart OpenCode.",
        ))

    antigravity = _antigravity_config()
    if antigravity:
        clients.append(Client(
            "antigravity", "Antigravity", "json", antigravity,
            restart_hint="Restart Antigravity.",
        ))

    return clients


def find_uvx(which=find_program) -> str | None:
    """Absolute path to uvx, including uv's default install folders not yet on PATH."""
    found = which("uvx")
    if found:
        # Not resolved: Homebrew's /opt/homebrew/bin/uvx is a symlink into a
        # versioned Cellar folder that disappears on the next `brew upgrade`.
        return os.path.abspath(found)
    home = Path.home()
    exe = "uvx.exe" if sys.platform == "win32" else "uvx"
    candidates = [home / ".local" / "bin" / exe, home / ".cargo" / "bin" / exe]
    if sys.platform != "win32":
        candidates += [Path("/opt/homebrew/bin/uvx"), Path("/usr/local/bin/uvx")]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


# ---------------------------------------------------------------------------
# JSON config files
# ---------------------------------------------------------------------------


class ConfigError(Exception):
    pass


def _string_end(text: str, i: int) -> int:
    """Index just past the string literal that opens at text[i]."""
    j = i + 1
    while j < len(text) and text[j] != '"':
        j += 2 if text[j] == "\\" else 1
    return j + 1


def _strip_jsonc(text: str) -> str:
    """Drop // and /* */ comments and trailing commas, leaving strings intact."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = _string_end(text, i)
            out.append(text[i:j])
            i = j
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(ch)
            i += 1

    # Trailing commas go in a second pass, once comments are gone, so a comma
    # followed by a comment and then a bracket still counts. It skips strings:
    # a regex over the whole text also ate the comma in values like "[a,]",
    # rewriting another server's args (#423).
    text, out = "".join(out), []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = _string_end(text, i)
            out.append(text[i:j])
            i = j
            continue
        if ch == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def read_json_config(path: Path) -> tuple[dict, bool]:
    """(config, had_comments). A missing or empty file is an empty config."""
    if not path.is_file():
        return {}, False
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        return {}, False
    try:
        data, had_comments = json.loads(text), False
    except json.JSONDecodeError:
        try:
            data, had_comments = json.loads(_strip_jsonc(text)), True
        except json.JSONDecodeError as e:
            raise ConfigError(f"{path} isn't valid JSON ({e}); left it unchanged") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path} doesn't hold a JSON object; left it unchanged")
    return data, had_comments


def _servers_key(style: str) -> str:
    return {"vscode": "servers", "opencode": "mcp"}.get(style, "mcpServers")


def server_entry(style: str, uvx: str, args: list[str] | None = None) -> dict:
    args = args or launch.uvx_args()
    if style == "vscode":
        return {"type": "stdio", "command": uvx, "args": args}
    if style == "opencode":
        return {"type": "local", "command": [uvx, *args], "enabled": True}
    return {"command": uvx, "args": args}


def _entry_words(entry) -> list[str]:
    """The command line an entry runs, word by word."""
    if isinstance(entry, str):  # a Codex entry as text, on Python 3.10
        return [entry]
    if not isinstance(entry, dict):
        return []
    parts = entry.get("command")
    parts = list(parts) if isinstance(parts, list) else [parts]
    args = entry.get("args")
    if isinstance(args, list):
        parts += args
    return [str(p) for p in parts if p]


def _program_name(word: str) -> str:
    return re.split(r"[\\/]", word)[-1].lower().removesuffix(".exe")


def _uvx_arguments(entry) -> list[str] | None:
    """What an entry passes to uvx, or None when something else starts it."""
    words = _entry_words(entry)
    if len(words) > 2 and _program_name(words[0]) == "cmd" and words[1].lower() == "/c":
        words = words[2:]
    return words[1:] if words and _program_name(words[0]) == "uvx" else None


def _split_uvx_arguments(args: list[str]) -> tuple[list[tuple[str, list[str]]], list[str]] | None:
    """uvx's own options, each as its name and all its words, then the program with
    its arguments. None when an option is unknown: the word after it may be its value."""
    options: list[tuple[str, list[str]]] = []
    while args and args[0].startswith("-"):
        name, equals, _ = args[0].partition("=")
        if not equals and name not in _VALUE_OPTIONS | _LONE_OPTIONS:
            return None
        size = 2 if name in _VALUE_OPTIONS and not equals else 1
        options.append((name, args[:size]))
        args = args[size:]
    return options, args


def _with_this_copy(args: list[str]) -> list[str] | None:
    """uvx's arguments changed to run this copy. The user's other options stay.
    None when the arguments don't ask for this package's program."""
    options, run = _split_uvx_arguments(args) or ([], [])
    if not run or not _PROGRAM_RE.fullmatch(run[0]):
        return None
    kept = [word for name, words in options if name != "--from" for word in words]
    return [*kept, *launch.uvx_args(), *run[1:]]


def _what_it_runs(entry) -> str:
    """The words of an entry that say what it runs. Another program's arguments, or
    the folder it works in, can have this package's name too."""
    args = _uvx_arguments(entry)
    options, run = _split_uvx_arguments(args or []) or ([], [])
    # A wrapper, such as mcp-proxy, is given the command that it runs.
    if not run or any(_program_name(word) in ("uv", "uvx") for word in run[1:]):
        return " ".join(_entry_words(entry))
    return " ".join([*(word for name, words in options if name in _PACKAGE_OPTIONS for word in words), run[0]])


def _updated_entry(style: str, uvx: str, entry) -> dict:
    """The user's entry, running this copy. Only its command line changes."""
    entry = entry if isinstance(entry, dict) else {}
    fresh = server_entry(style, uvx, _with_this_copy(_uvx_arguments(entry) or []))
    return {**fresh, **entry, **{k: fresh[k] for k in ("command", "args") if k in fresh}}


def _entry_status(entry) -> str | None:
    """Whether an entry runs this copy; None when it's an unrelated server."""
    text = _what_it_runs(entry)
    is_new = _NEW_RE.search(text)
    if not is_new and not _OLD_RE.search(text):
        return None
    if launch.source() is None:
        return CONFIGURED if is_new else OUTDATED
    args = _uvx_arguments(entry)
    updated = _with_this_copy(args) if args else None
    if updated is None:
        return BY_HAND
    return CONFIGURED if updated == args else OUTDATED


def servers_state(servers: dict) -> ClientState:
    """Whether a client's server map already runs this copy of the package."""
    found: dict[str, list[str]] = {}
    for key, entry in servers.items():
        found.setdefault(_entry_status(entry), []).append(key)
    by_hand = found.get(BY_HAND, [])
    # With the package from PyPI, one entry under the new name is enough.
    if OUTDATED in found and not (CONFIGURED in found and launch.source() is None):
        return ClientState(OUTDATED, found[OUTDATED], by_hand=by_hand)
    if CONFIGURED in found or by_hand:
        return ClientState(CONFIGURED, found.get(CONFIGURED, by_hand), by_hand=by_hand)
    return ClientState(NEW)


def json_client_state(client: Client) -> ClientState:
    try:
        config, _ = read_json_config(client.config_path)
    except (ConfigError, OSError) as e:
        return ClientState(UNREADABLE, detail=str(e))
    servers = config.get(_servers_key(client.style))
    return servers_state(servers if isinstance(servers, dict) else {})


def _quoted(keys: list[str]) -> str:
    return ", ".join(f'"{key}"' for key in keys)


def _free_key(servers: dict) -> str:
    """`blender`, unless a different server already uses that name."""
    key, n = SERVER_NAME, 2
    while key in servers:
        key, n = f"{SERVER_NAME}-{n}", n + 1
    return key


def _replace_file(path: Path, text: str) -> None:
    """Write a settings file in one step. It can hold passwords and keys, so the new file keeps
    the old one's permissions, and is only for this user if there was none."""
    handle, staged = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.")
    try:
        with open(handle, "w", encoding="utf-8") as file:
            file.write(text)
        if path.is_file():
            with suppress(OSError):  # some drives have no permissions
                shutil.copymode(path, staged)
        os.replace(staged, path)
    except BaseException:
        with suppress(OSError):
            os.remove(staged)
        raise


def configure_json_client(client: Client, uvx: str, state: ClientState) -> ClientResult:
    path = client.config_path
    try:
        config, had_comments = read_json_config(path)
    except (ConfigError, OSError) as e:
        return ClientResult(client, False, str(e))

    servers_key = _servers_key(client.style)
    servers = config.get(servers_key)
    if servers is None:
        servers = config[servers_key] = {}
    elif not isinstance(servers, dict):
        return ClientResult(client, False, f'"{servers_key}" in {path} isn\'t an object; left it unchanged')

    keys = state.entry_keys if state.status == OUTDATED else [_free_key(servers)]
    for key in keys:
        servers[key] = _updated_entry(client.style, uvx, servers.get(key))
    if client.style == "opencode":
        config.setdefault("$schema", "https://opencode.ai/config.json")

    backup = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            backup = path.with_name(path.name + ".bak")
            shutil.copy2(path, backup)
        _replace_file(path, json.dumps(config, indent=2) + "\n")
    except OSError as e:
        return ClientResult(client, False, f"Couldn't write {path}: {e}")

    verb = "Updated" if state.status == OUTDATED else "Added"
    message = f"{verb} {_quoted(keys)} in {path}"
    if had_comments:
        message += " (comments in that file were removed; the original is in the .bak)"
    return ClientResult(client, True, message, backup)


# ---------------------------------------------------------------------------
# Claude Code and Codex (configured through their CLIs)
# ---------------------------------------------------------------------------


def _claude_json_path(env) -> Path:
    config_dir = env.get("CLAUDE_CONFIG_DIR")
    return Path(config_dir) / ".claude.json" if config_dir else Path.home() / ".claude.json"


def claude_code_state(env=None) -> ClientState:
    """User-scope servers live in the top-level mcpServers of ~/.claude.json."""
    env = os.environ if env is None else env
    try:
        config, _ = read_json_config(_claude_json_path(env))
    except (ConfigError, OSError) as e:
        return ClientState(UNREADABLE, detail=str(e))
    servers = config.get("mcpServers")
    return servers_state(servers if isinstance(servers, dict) else {})


def _codex_home(env) -> Path:
    home = env.get("CODEX_HOME")
    return Path(home) if home else Path.home() / ".codex"


_TOML_HEADER_RE = re.compile(r"^\s*\[\s*([^\]]+?)\s*\]\s*(?:#.*)?$", re.MULTILINE)
_TOML_KEY = r"""(?:"[^"]*"|'[^']*'|[A-Za-z0-9_-]+)"""
# `blender = { ... }` or `blender.command = ...` under [mcp_servers], and
# `mcp_servers.blender... = ...` before the first table.
_TOML_SERVER_KEY_RE = re.compile(rf"^[ \t]*({_TOML_KEY})[ \t]*(?:\.|=[ \t]*\{{)", re.MULTILINE)
_TOML_ROOT_SERVER_KEY_RE = re.compile(rf"^[ \t]*mcp_servers[ \t]*\.[ \t]*({_TOML_KEY})[ \t]*[.=]", re.MULTILINE)


def _codex_servers(text: str) -> dict:
    """{server name: its settings} for the mcp_servers in config.toml.

    Read with tomllib where there is one (Python 3.11+). Python 3.10 falls back
    to a regex that knows the forms a hand-written config uses: [mcp_servers.<name>]
    tables, and inline tables or dotted keys under [mcp_servers] or at the top.
    It gives each server's settings as text.
    """
    if tomllib is not None:
        try:
            servers = tomllib.loads(text).get("mcp_servers")
        except tomllib.TOMLDecodeError:
            pass
        else:
            return servers if isinstance(servers, dict) else {}

    sections: dict[str, str] = {}

    def add(name: str, body: str) -> None:
        name = name.strip().strip('"\'')
        sections[name] = sections.get(name, "") + body

    def add_keys(pattern: re.Pattern, body: str) -> None:
        for m in pattern.finditer(body):
            line_end = body.find("\n", m.end())
            add(m.group(1), body[m.start():line_end if line_end >= 0 else len(body)] + "\n")

    headers = list(_TOML_HEADER_RE.finditer(text))
    add_keys(_TOML_ROOT_SERVER_KEY_RE, text[:headers[0].start()] if headers else text)
    for i, match in enumerate(headers):
        parts = [p.strip().strip('"\'') for p in re.split(r"\.(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", match.group(1))]
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        if parts == ["mcp_servers"]:
            add_keys(_TOML_SERVER_KEY_RE, text[match.end():end])
        elif len(parts) >= 2 and parts[0] == "mcp_servers":
            add(parts[1], text[match.end():end])
    return sections


def codex_plugin_installed(env=None) -> bool:
    env = os.environ if env is None else env
    home = _codex_home(env)
    if glob.glob(str(home / "plugins" / "cache" / "*" / CODEX_PLUGIN_NAME)):
        return True
    try:
        text = (home / "config.toml").read_text(encoding="utf-8")
    except OSError:
        return False
    return re.search(r'^\s*\[\s*plugins\.\s*"' + re.escape(CODEX_PLUGIN_NAME) + "@", text, re.MULTILINE) is not None


def codex_state(env=None) -> ClientState:
    env = os.environ if env is None else env
    if codex_plugin_installed(env):
        whose = "; it must be this copy's plugin" if launch.source() else ""
        return ClientState(CONFIGURED, [CODEX_PLUGIN_NAME], detail=f"MCP for Blender plugin installed{whose}")
    try:
        text = (_codex_home(env) / "config.toml").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ClientState(NEW)
    except OSError as e:
        return ClientState(UNREADABLE, detail=str(e))
    servers = _codex_servers(text)
    state = servers_state(servers)
    if state.status == OUTDATED and launch.source():
        # `codex mcp add` writes the entry anew, so the user's own settings would be lost.
        state.by_hand += [key for key in state.entry_keys if not _is_plain_codex_entry(servers[key])]
        state.entry_keys = [key for key in state.entry_keys if key not in state.by_hand]
        state.status = OUTDATED if state.entry_keys else CONFIGURED
    return state


def _is_plain_codex_entry(entry) -> bool:
    """Whether an entry holds nothing but a command and what setup itself adds."""
    if not isinstance(entry, dict) or not set(entry) <= {"command", "args", "env"}:
        return False
    env = entry.get("env", {})
    return isinstance(env, dict) and env.items() <= CODEX_ENV.items()


def _run_cli(args: list[str], stdin: str | None = None) -> tuple[bool, str]:
    # On Windows these are often npm's .cmd launchers, whose cmd.exe would look
    # for node in the current folder first.
    env = {**os.environ, "NoDefaultCurrentDirectoryInExePath": "1"}
    try:
        proc = subprocess.run(args, input=stdin, capture_output=True, text=True, errors="replace", timeout=60, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, output


def _cli_servers(client: Client, env=None) -> dict:
    """The servers Claude Code or Codex already has at user scope, by name."""
    env = os.environ if env is None else env
    try:
        if client.kind == "claude-code":
            config, _ = read_json_config(_claude_json_path(env))
            servers = config.get("mcpServers")
            return servers if isinstance(servers, dict) else {}
        return _codex_servers((_codex_home(env) / "config.toml").read_text(encoding="utf-8"))
    except (ConfigError, OSError):
        return {}


def _cli_keys(client: Client, state: ClientState, env=None) -> list[str]:
    """The names to configure under. A new entry mustn't reuse the name of an
    unrelated server: `claude mcp add` refuses it and `codex mcp add` overwrites it."""
    if state.status == OUTDATED:
        return state.entry_keys
    return [_free_key(_cli_servers(client, env))]


def _add_command(client: Client, uvx: str, key: str, args: list[str] | None = None) -> list[str]:
    run = [uvx, *(args or launch.uvx_args())]
    if client.kind == "claude-code":
        return [client.cli_path, "mcp", "add", "--scope", "user", key, "--", *run]
    env_flags = [flag for k, v in CODEX_ENV.items() for flag in ("--env", f"{k}={v}")]
    return [client.cli_path, "mcp", "add", key, *env_flags, "--", *run]


def _run_commands(*commands: list[str], stdin: str | None = None) -> str:
    """Run each in turn, stopping at a failure. Returns what went wrong, if anything."""
    for command in commands:
        ok, output = _run_cli(command, stdin)
        if not ok:
            return f"`{_shown(command)}` failed: {output or 'no output'}"
    return ""


def _shown(command: list[str]) -> str:
    return " ".join([Path(command[0]).name, *command[1:]])


def _update_cli_entry(client: Client, uvx: str, key: str, entry) -> str:
    """Make one entry run this copy. Returns what went wrong, if anything."""
    scope = ["--scope", "user"] if client.kind == "claude-code" else []
    remove = [client.cli_path, "mcp", "remove", *scope]
    if client.kind != "claude-code" or not _has_own_settings(entry):
        args = _with_this_copy(_uvx_arguments(entry) or [])
        return _run_commands([*remove, key], _add_command(client, uvx, key, args))

    # `claude mcp add` can't set everything an entry may hold; `add-json` can. It reads the
    # entry from stdin, so the user's values don't show up in the list of running programs.
    # It refuses a name in use. The spare name makes sure one working entry always exists.
    add = [client.cli_path, "mcp", "add-json", *scope]
    spare = _free_key(_cli_servers(client))
    problem = _run_commands([*add, spare, "-"], [*remove, key], [*add, key, "-"], [*remove, spare],
                            stdin=json.dumps(_updated_entry("mcpServers", uvx, entry)))
    return problem and f"{problem} (this needs Claude Code 2.1.327 or newer)"


def _has_own_settings(entry) -> bool:
    """Whether an entry holds anything besides what it starts, such as env."""
    return isinstance(entry, dict) and any(entry[name] for name in entry.keys() - {"type", "command", "args"})


def configure_cli_client(client: Client, uvx: str, state: ClientState) -> ClientResult:
    keys = _cli_keys(client, state)
    if state.status == OUTDATED:
        entries = _cli_servers(client)
        problems = [problem for key in keys if (problem := _update_cli_entry(client, uvx, key, entries.get(key)))]
    else:
        problems = [problem for key in keys if (problem := _run_commands(_add_command(client, uvx, key)))]
    if problems:
        return ClientResult(client, False, "; ".join(problems))
    verb = "Updated" if state.status == OUTDATED else "Added"
    return ClientResult(client, True, f"{verb} {_quoted(keys)} ({_where(client)})", key=keys[0])


def _where(client: Client) -> str:
    """Where a client keeps its entries, for people to find them."""
    return {"claude-code": "user scope, all projects", "codex": "~/.codex/config.toml"}.get(
        client.kind, str(client.config_path))


def client_state(client: Client) -> ClientState:
    if client.kind == "claude-code":
        return claude_code_state()
    if client.kind == "codex":
        return codex_state()
    return json_client_state(client)


def configure_client(client: Client, uvx: str, state: ClientState) -> ClientResult:
    if client.kind == "json":
        return configure_json_client(client, uvx, state)
    return configure_cli_client(client, uvx, state)


def describe_change(client: Client, uvx: str, state: ClientState) -> str:
    """What configure_client would do, for --dry-run."""
    if state.status == OUTDATED:
        return f"would update {_quoted(state.entry_keys)} ({_where(client)})"
    if client.kind != "json":
        return "would run: " + _shown(_add_command(client, uvx, _cli_keys(client, state)[0]))
    try:
        servers = read_json_config(client.config_path)[0].get(_servers_key(client.style))
    except (ConfigError, OSError):
        servers = None
    return f'would add "{_free_key(servers if isinstance(servers, dict) else {})}" in {client.config_path}'


# ---------------------------------------------------------------------------
# Blender
# ---------------------------------------------------------------------------

_VERSION_RE = re.compile(r"Blender\s+(\d+)\.(\d+)")

# Runs inside Blender. Leaves things alone if the addon is already enabled
# under some module name (e.g. one installed by hand as addon.py), since
# enabling a second copy would clash on class registration.
_ENABLE_SCRIPT = r"""
import json, sys
import addon_utils, bpy
module = sys.argv[sys.argv.index("--") + 1]
names = {"MCP for Blender", "Blender MCP"}
result = {"already": [], "enabled": False, "error": None}
try:
    enabled = {a.module for a in bpy.context.preferences.addons}
    for mod in addon_utils.modules(refresh=True):
        if mod.__name__ in enabled and addon_utils.module_bl_info(mod).get("name") in names:
            result["already"].append(mod.__name__)
    if not result["already"]:
        result["enabled"] = addon_utils.enable(module, default_set=True) is not None
        if result["enabled"]:
            bpy.ops.wm.save_userpref()
        else:
            result["error"] = "Blender couldn't load " + module
except Exception as e:
    result["error"] = str(e)
print("MCPFB_RESULT " + json.dumps(result))
"""


def find_blender_executables(platform: str | None = None, env=None, which=find_program) -> list[str]:
    platform = platform or sys.platform
    env = os.environ if env is None else env
    found: list[str] = []
    on_path = which("blender")
    if on_path:
        found.append(on_path)
    if platform == "darwin":
        for apps in (Path("/Applications"), Path.home() / "Applications"):
            found += sorted(glob.glob(str(apps / "Blender*.app" / "Contents" / "MacOS" / "Blender")))
    elif platform == "win32":
        for root in {env.get("ProgramFiles", r"C:\Program Files"), env.get("ProgramFiles(x86)", "")}:
            if root:
                found += sorted(glob.glob(os.path.join(root, "Blender Foundation", "Blender*", "blender.exe")))
        steam = os.path.join(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                             "Steam", "steamapps", "common", "Blender", "blender.exe")
        if os.path.isfile(steam):
            found.append(steam)
    else:
        for path in ("/snap/bin/blender", "/usr/bin/blender", "/usr/local/bin/blender"):
            if os.path.isfile(path):
                found.append(path)
    unique: list[str] = []
    for path in found:
        if path not in unique:
            unique.append(path)
    return unique


def blender_version(executable: str) -> tuple[int, int] | None:
    try:
        proc = subprocess.run([executable, "--version"], capture_output=True, text=True, errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = _VERSION_RE.search(proc.stdout or "")
    return (int(match.group(1)), int(match.group(2))) if match else None


def newest_blender(executables: list[str]) -> tuple[str, tuple[int, int]] | None:
    versions = [(v, exe) for exe in executables if (v := blender_version(exe))]
    if not versions:
        return None
    version, exe = max(versions)
    return exe, version


def blender_is_running(platform: str | None = None) -> bool:
    platform = platform or sys.platform
    try:
        if platform == "win32":
            # tasklist writes the OEM code page (cp850 on German, cp857 on Turkish Windows), not the
            # ANSI one text=True assumes; its localized "no tasks" message used to crash the decode.
            # By its full path, because Windows looks for a bare name in the current folder first.
            tasklist = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tasklist.exe")
            proc = subprocess.run([tasklist, "/FI", "IMAGENAME eq blender.exe", "/NH"],
                                  capture_output=True, text=True, encoding="oem", errors="replace", timeout=15)
            return "blender.exe" in (proc.stdout or "").lower()
        pgrep = find_program("pgrep")
        if not pgrep:
            return False
        proc = subprocess.run([pgrep, "-xi", "blender"], capture_output=True, text=True, timeout=15)
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def addon_module_name(target: Path) -> str:
    """The module name Blender loads an installed addon file under."""
    if target.parent.name == "user_default" and target.parent.parent.name == "extensions":
        return f"bl_ext.user_default.{target.stem}"
    return target.stem


def safe_to_save_prefs(base: Path, version: tuple[int, int]) -> bool:
    """False when saving prefs would cost the user Blender's settings migration.

    The first time a new Blender version opens, it offers to copy settings from
    the previous one, but only if that version has no saved preferences yet.
    Writing them headlessly would silently take that choice away.
    """
    version_dir = base / f"{version[0]}.{version[1]}"
    if (version_dir / "config" / "userpref.blend").is_file():
        return True
    others = [p for p in base.glob("*.*") if p.is_dir() and p.name != version_dir.name
              and re.match(r"^\d+\.\d+$", p.name)] if base.is_dir() else []
    return not others


def enable_addon_headless(executable: str, module: str) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [executable, "--background", "--python-expr", _ENABLE_SCRIPT, "--", module],
            capture_output=True, text=True, errors="replace", timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Couldn't run Blender: {e}"
    for line in (proc.stdout or "").splitlines():
        if line.startswith("MCPFB_RESULT "):
            result = json.loads(line[len("MCPFB_RESULT "):])
            if result.get("already"):
                return True, "Addon was already enabled in Blender"
            if result.get("enabled"):
                return True, "Enabled the addon in Blender"
            return False, result.get("error") or "Blender didn't enable the addon"
    return False, "Blender exited without reporting a result"


@dataclass
class AddonOutcome:
    installed: bool = False
    enabled: bool = False
    lines: list[str] = field(default_factory=list)


_MANUAL_ENABLE = (
    "In Blender: Edit → Preferences → Add-ons → search \"MCP for Blender\" → tick the box."
)


def setup_addon(dry_run: bool) -> AddonOutcome:
    outcome = AddonOutcome()
    executables = find_blender_executables()
    newest = newest_blender(executables) if executables else None
    base = blender_config_base()

    addons_dir = None
    if newest and base and not os.environ.get("BLENDERMCP_ADDONS_DIR"):
        # Install into the folder of the Blender we'll enable it in.
        version_dir = base / f"{newest[1][0]}.{newest[1][1]}"
        candidates = [version_dir / "scripts" / "addons", version_dir / "extensions" / "user_default"]
        existing = find_existing_addon_installs(candidates)
        addons_dir = existing[0].parent if existing else candidates[0]

    if dry_run:
        where = addons_dir or "the newest Blender addons folder"
        outcome.lines.append(f"would install the addon into {where}")
        if newest:
            outcome.lines.append(f"would enable it with {newest[0]} (Blender {newest[1][0]}.{newest[1][1]})")
        else:
            outcome.lines.append("Blender not found: would print the manual enable step")
        return outcome

    result = install_addon(addons_dir)
    if not result.success:
        outcome.lines.append(result.message)
        return outcome
    outcome.installed = True
    outcome.lines.append(f"Installed the addon to {result.target_path}")

    if not newest:
        outcome.lines.append("Couldn't find Blender to enable the addon. " + _MANUAL_ENABLE)
        return outcome
    if blender_is_running():
        outcome.lines.append("Blender is open, so the addon wasn't enabled automatically. "
                             "Quit Blender and run setup again, or: " + _MANUAL_ENABLE)
        return outcome
    if base and not safe_to_save_prefs(base, newest[1]):
        outcome.lines.append(
            f"Blender {newest[1][0]}.{newest[1][1]} hasn't been opened yet. Open it once "
            "(choose whether to import your old settings), then: " + _MANUAL_ENABLE)
        return outcome

    ok, message = enable_addon_headless(newest[0], addon_module_name(Path(result.target_path)))
    outcome.enabled = ok
    outcome.lines.append(message if ok else f"{message}. " + _MANUAL_ENABLE)
    return outcome


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------

_STATUS_LABEL = {
    NEW: "will add",
    OUTDATED: "will update from the old blender-mcp name",
    CONFIGURED: "already set up",
    UNREADABLE: "config isn't valid JSON, skipping",
}


def _status_label(state: ClientState) -> str:
    if state.status == OUTDATED and launch.source():
        return "will update to start this copy"
    detail = "check what it starts, see below" if state.by_hand else state.detail
    return _STATUS_LABEL[state.status] + (f" ({detail})" if state.status == CONFIGURED and detail else "")


def _parse_selection(answer: str, count: int) -> list[int] | None:
    """Indexes chosen by an answer like '', 'all', 'n', '1 3' or '1,3'."""
    answer = answer.strip().lower()
    if answer in ("", "a", "all", "y", "yes"):
        return list(range(count))
    if answer in ("n", "no", "none"):
        return []
    picked: list[int] = []
    for token in re.split(r"[\s,]+", answer):
        if not token.isdigit() or not 1 <= int(token) <= count:
            return None
        if int(token) - 1 not in picked:
            picked.append(int(token) - 1)
    return picked


def _ask(prompt: str) -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def run_setup(dry_run: bool = False, assume_yes: bool = False, skip_addon: bool = False) -> int:
    print("MCP for Blender setup" + (" (dry run: nothing will be changed)" if dry_run else ""))
    print()

    uvx = find_uvx()
    if not uvx:
        print("Couldn't find uvx. Install uv first: https://docs.astral.sh/uv/getting-started/installation/")
        return 1

    interactive = not assume_yes and sys.stdin is not None and sys.stdin.isatty()

    clients = detect_clients()
    states = [(c, client_state(c)) for c in clients]
    if not states:
        print("No MCP clients found (Claude Desktop, Claude Code, Codex, Cursor, VS Code,")
        print("Devin Desktop/Windsurf, OpenCode, Antigravity). See the README for other clients.")
    else:
        print("Found:")
        width = max(len(c.name) for c, _ in states)
        for c, s in states:
            print(f"  {c.name.ljust(width)}  {_status_label(s)}")
        print()

    to_check = [f"{_quoted(s.by_hand)} for {c.name} ({_where(c)})" for c, s in states if s.by_hand]
    if to_check:
        print("Setup can't change these without risking your own settings, so check them yourself:")
        for entry in to_check:
            print(f"  {entry}")
        print(f"  One that runs MCP for Blender has to start this copy: {launch.shell_command()}")
        print("  If none of them does, add that command as a new server.")
        print()

    actionable = [(c, s) for c, s in states if s.status in (NEW, OUTDATED)]
    chosen = actionable
    if actionable and interactive:
        for i, (c, s) in enumerate(actionable, 1):
            print(f"  {i}. {c.name}" + ("  (update)" if s.status == OUTDATED else ""))
        while True:
            picked = _parse_selection(
                _ask("Configure which? [Enter = all, numbers like 1 3, n = none]: "), len(actionable))
            if picked is not None:
                break
            print("  Type numbers from the list, Enter for all, or n for none.")
        chosen = [actionable[i] for i in picked]
        print()

    results: list[ClientResult] = []
    for client, state in chosen:
        if dry_run:
            print(f"  {client.name}: {describe_change(client, uvx, state)}")
            continue
        result = configure_client(client, uvx, state)
        results.append(result)
        print(f"  {'✓' if result.ok else '✗'} {client.name}: {result.message}")
    if chosen:
        print()

    addon = None
    if not skip_addon:
        print("Blender addon:")
        addon = setup_addon(dry_run)
        for line in addon.lines:
            print(f"  {line}")
        print()

    if dry_run:
        return 0

    backups = [r.backup for r in results if r.backup]
    if backups:
        print("Backups of the files changed:")
        for b in backups:
            print(f"  {b}")
        print()

    print("Next:")
    for r in results:
        if r.ok:
            print(f"  • {r.client.restart_hint}")
    codex = next((r for r in results if r.ok and r.client.kind == "codex"), None)
    if codex:
        print("  • Codex: the MCP for Blender plugin adds viewport branding and suggested prompts;")
        print("    see the README. Model generation can outlast Codex's 60s tool timeout; to raise it,")
        print(f"    add `tool_timeout_sec = 600` under [mcp_servers.{codex.key}] in ~/.codex/config.toml.")
    if addon and addon.installed:
        print("  • Open Blender. The addon starts its server on launch (MCP for Blender tab, press N).")
    print("  • Then ask your assistant to build something in Blender.")

    failed = [r for r in results if not r.ok]
    return 1 if failed or (addon is not None and not addon.installed) else 0
