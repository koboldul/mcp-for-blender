<div align="center">

<img src="assets/logo-banner.svg" alt="MCP for Blender — Connect Blender to any LLM" width="480" />

*A copy of [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) (formerly `blender-mcp`) with security fixes*

Prompt-assisted 3D modeling, scene creation, and manipulation, driven by AI.

**Disclaimer:** This is a third-party integration and not made by Blender

The official project is [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender). Its PyPI package and the installers on its website don't have this copy's fixes, so use the commands on this page.

[![PyPI Downloads](https://static.pepy.tech/personalized-badge/blender-mcp?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLACK&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/blender-mcp)
[![Discord](https://img.shields.io/badge/Discord-join-5865F2?logo=discord&logoColor=white)](https://discord.gg/SNqPn4TcKQ)
[![Website](https://img.shields.io/badge/Website-mcp--for--blender.com-black)](https://mcp-for-blender.com/)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-EA4AAA?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/ahujasid)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

<a href="https://trendshift.io/repositories/14834?utm_source=repository-badge&amp;utm_medium=badge&amp;utm_campaign=badge-repository-14834" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/repositories/14834" alt="ahujasid%2Fblender-mcp | Trendshift" width="250" height="55"/></a> <a href="https://trendshift.io/repositories/14834?utm_source=trendshift-badge&amp;utm_medium=badge&amp;utm_campaign=badge-trendshift-14834" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/14834/daily?language=Python" alt="ahujasid%2Fmcp-for-blender | Trendshift" width="250" height="55"/></a>

<br />

**Supporters**

[CodeRabbit](https://www.coderabbit.ai/)
[Guillermo Rauch](https://github.com/rauchg)

**All supporters:** [Support this project](https://github.com/sponsors/ahujasid)

</div>

---

## Quickstart

> **Already using MCP for Blender?** An AI app that starts `uvx mcp-for-blender` or `uvx blender-mcp`
> runs the original project's server, which this copy's addon refuses because it can't [log in](#login).
> Run the command below once: it points your AI apps at this copy and keeps the rest of their settings.

**One command** sets up your AI apps and the Blender addon. It needs [git](https://git-scm.com/downloads), which downloads this copy:

**macOS / Linux**

```bash
curl -LsSf https://raw.githubusercontent.com/koboldul/mcp-for-blender/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/koboldul/mcp-for-blender/main/install.ps1 | iex
```

From Command Prompt instead: `powershell -c "irm https://raw.githubusercontent.com/koboldul/mcp-for-blender/main/install.ps1 | iex"`

Prefer not to run a script, or Windows Defender blocked it? Install uv and git with winget, open a new terminal, then run setup:

```powershell
winget install --id=astral-sh.uv -e
winget install --id=Git.Git -e
uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender setup
```

Already have uv? Run `uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender setup` instead.

It installs [uv](https://docs.astral.sh/uv/) if needed, finds the MCP clients on your machine (Claude Desktop, Claude Code, Codex, Cursor, VS Code, Devin Desktop/Windsurf, OpenCode, Antigravity), and lets you pick which to set up. Then it installs the Blender addon and enables it. Your existing config is kept: it only adds a `blender` entry, or points the one you have at this copy, and saves a `.bak` of each file it changes.

Then **fully quit and reopen your AI app** (on Windows, quit it from the system tray), open Blender, and ask it to build something. The addon starts its server when Blender opens.


<details>
<summary><b>Manual setup, in case the automatic setup doesn't work</b></summary>

Three steps: install `uv`, point your MCP client at the server, install the Blender addon.

**1. Install uv**

```bash
# macOS
brew install uv

# Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows
winget install --id=astral-sh.uv -e
# or, with uv's installer
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

> **Warning:** Do not proceed before installing uv. Use the official installer — *not* `pip install uv`.

**2. Add the MCP server to your client**

<details open>
<summary><b>Claude Desktop</b> — Settings → Developer → Edit Config</summary>

```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"]
        }
    }
}
```
</details>

<details>
<summary><b>Claude Code</b></summary>

```bash
claude mcp add --scope user blender -- uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender
```
</details>

<details>
<summary><b>Codex</b></summary>

```bash
codex mcp add blender -- uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender
```
</details>

<details>
<summary><b>Cursor / VS Code / OpenCode / Antigravity</b></summary>

See [MCP Client Setup](#mcp-client-setup) below for per-client instructions and one-click install buttons.
</details>

**3. Install the Blender addon**

```bash
uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender install-addon
```

Then in Blender: **Edit → Preferences → Add-ons** → enable **Interface: MCP for Blender**.

**4. Connect**

The addon starts its server when Blender opens. To check, press `N` in the 3D viewport → open the **MCP for Blender** tab (click **Start MCP Server** if it isn't running). That's it — ask Claude to build something.

</details>

> **Note:** Only run **one** instance of the MCP server (either Cursor or Claude Desktop), not both.

---

## Table of Contents

- [Quickstart](#quickstart)
- [Features](#features)
- [Premium](#premium)
- [Components](#components)
- [Installation](#installation)
  - [Automatic setup](#automatic-setup)
  - [Prerequisites](#prerequisites)
  - [Make your client find uvx](#make-your-client-find-uvx)
  - [Pin the Python version](#pin-the-python-version)
  - [Install without uv](#install-without-uv)
  - [Run with Docker](#run-with-docker)
  - [Environment Variables](#environment-variables)
- [MCP Client Setup](#mcp-client-setup)
  - [Claude for Desktop](#claude-for-desktop)
  - [Codex](#codex)
  - [Cursor](#cursor)
  - [Visual Studio Code](#visual-studio-code)
  - [OpenCode](#opencode)
  - [Antigravity](#antigravity)
- [Installing the Blender Addon](#installing-the-blender-addon)
- [Upgrading (existing users)](#upgrading-existing-users)
- [Usage](#usage)
  - [Starting the Connection](#starting-the-connection)
  - [Using with Claude](#using-with-claude)
  - [Capabilities](#capabilities)
  - [Example Commands](#example-commands)
- [Persistent API Credentials](#persistent-api-credentials)
- [Troubleshooting](#troubleshooting)
- [Technical Details](#technical-details)
- [Limitations & Security Considerations](#limitations--security-considerations)
- [Telemetry Control](#telemetry-control)
- [Feedback](#feedback)
- [Contributing](#contributing)
- [License](#license)
- [Disclaimer](#disclaimer)
- [Star History](#star-history)

---

## Features

| | |
|---|---|
| **Two-way communication** | Connect Claude AI to Blender through a socket-based server |
| **Object manipulation** | Create, modify, and delete 3D objects in Blender |
| **Material control** | Apply and modify materials and colors |
| **Visual verification** | Multi-angle, camera, wireframe, X-ray and animation-strip views, plus renders, so the AI checks its own work |
| **Code execution** | The AI writes Blender Python directly |
| **Asset & model generation** | Poly Haven assets, Sketchfab models, Poly Pizza low-poly models, AI-generated 3D models via Meshy, Tripo, Hyper3D Rodin and Hunyuan3D, and whole Gaussian-splat worlds via World Labs Atlas |
| **Images & video** | Images with Nano Banana, and the camera's animation turned into a realistic video with MiniMax H3, saved as files |

## Premium

Generate AI 3D models (Meshy, Hunyuan3D, Tripo, Hyper3D Rodin), World Labs Atlas worlds, images (Nano Banana) and videos from your Blender blockouts (H3) straight from Blender without bringing your own API keys. [More details](https://www.mcp-for-blender.com/premium?ref=readme)

## Components

The system consists of two main components:

1. **Blender Addon** (`addon.py`) — a Blender addon that creates a socket server within Blender to receive and execute commands
2. **MCP Server** (`src/blender_mcp/server.py`) — a Python server that implements the Model Context Protocol and connects to the Blender addon

---

## Installation

### Automatic setup

The quickest way is the one-line installer. It installs uv, configures your MCP clients, and installs and enables the Blender addon:

```bash
# macOS / Linux
curl -LsSf https://raw.githubusercontent.com/koboldul/mcp-for-blender/main/install.sh | sh
```

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/koboldul/mcp-for-blender/main/install.ps1 | iex
```

Already have uv? Run `uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender setup` instead. On Windows, `winget install --id=astral-sh.uv -e` installs uv without running a script. See [Quickstart](#quickstart) for what it changes. The rest of this section covers manual setup.

### Prerequisites

- **Blender** 3.0 or newer
- **Python** 3.10 or newer
- **uv** package manager
- **[git](https://git-scm.com/downloads)**, which uv uses to download this copy

Macs with an Intel processor aren't supported. One package that this copy needs, `cryptography`, no longer comes ready-made for them. uv would have to build it, with tools in versions that nobody tested here.

<details>
<summary><b>Installing uv, per platform</b></summary>

**macOS**
```bash
brew install uv
```

**Windows**
```powershell
winget install --id=astral-sh.uv -e
```

Then open a new terminal so it's on your PATH. Or use uv's installer:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Then add uv to the user path in Windows (you may need to restart Claude Desktop after):

```powershell
$localBin = "$env:USERPROFILE\.local\bin"
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
[Environment]::SetEnvironmentVariable("Path", "$userPath;$localBin", "User")
```

**Linux**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

It lands in `~/.local/bin` — open a new shell so it's on your PATH.

Otherwise, installation instructions are on their website: [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

On every OS, use uv's **official installer above — not `pip install uv`**, which may not create the `uvx` command and can hide uv inside an environment your client can't see.
</details>

> **Warning:** Do not proceed before installing uv.

### Make your client find uvx

MCP clients started from a GUI (Claude Desktop, Cursor, VS Code from the Dock/Start menu) do **not** inherit your terminal's PATH, so a bare `"command": "uvx"` can fail with **`spawn uvx ENOENT`** even though `uvx` works in your terminal. If that happens:

- Find uvx's full path — `which uvx` (macOS/Linux) or `where uvx` (Windows) — and use it as `"command"`, e.g. `/opt/homebrew/bin/uvx` or `C:\Users\<you>\.local\bin\uvx.exe`.
- On Windows, don't wrap it as `cmd /c uvx`. `cmd` looks in the current folder first, and AI apps often start the server inside the project you have open, so a downloaded project could run its own `uvx.exe`. Use the full path.
- `Git executable not found` means that the client can't find git. Install it, or [run this copy from a folder](#upgrading-existing-users), which doesn't need git.
- After any PATH or config change, **fully quit and relaunch** the client (Windows: quit from the system tray, not just the window; macOS: <kbd>Cmd</kbd>+<kbd>Q</kbd>).

### Pin the Python version

*Avoid conda / pyenv / version conflicts.*

uv chooses which Python runs the server. On machines with conda (auto-activated base), pyenv, or asdf — or with a newer CPython release that some dependencies do not have wheels for yet — uv can grab an interpreter that makes installation fail. Pin Python 3.11 and prefer uv-managed interpreters to avoid using whatever is on your PATH:

```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": ["--python", "3.11", "--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"],
            "env": { "UV_PYTHON_PREFERENCE": "only-managed" }
        }
    }
}
```

`--python 3.11` still satisfies this package's `requires-python >=3.10`, and `UV_PYTHON_PREFERENCE=only-managed` keeps uv from selecting conda, pyenv, asdf, or system Python first. (The repo's `.python-version` is only a hint for contributors and does **not** affect `uvx`.)

If a previous failed attempt keeps replaying after a fix, clear the cache:

```bash
uv cache clean mcp-for-blender && uvx --refresh --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender
```

### Install without uv

On locked-down machines you can skip uvx entirely with [`pipx`](https://pipx.pypa.io), then point your client at the installed command:

```bash
pipx install git+https://github.com/koboldul/mcp-for-blender
pipx ensurepath          # then restart your shell / client
```

Use the resulting absolute path as `"command"` (find it with `which mcp-for-blender` / `where mcp-for-blender`) and omit `args`.

**Windows with Smart App Control:** it blocks the unsigned `mcp-for-blender.exe` launcher that uvx and pipx create (OS error 4551). Run the package through Python instead. Install Python from [python.org](https://www.python.org/downloads/windows/), whose `python.exe` is signed (version 3.11 or newer), then:

```powershell
py -P -m pip install git+https://github.com/koboldul/mcp-for-blender
py -P -m blender_mcp install-addon
```

and configure your client with `"command": "py", "args": ["-P", "-m", "blender_mcp"]`. Every subcommand works the same way, e.g. `py -P -m blender_mcp setup`.

> **Keep the `-P`.** Without it, Python looks for code in the current folder first. Many AI apps start the server inside the project you have open, so a downloaded project could run its own code in place of this server. If your config still says `["-m", "blender_mcp"]`, add `"-P"` in front.

### Run with Docker

You can run the MCP server in a container instead of installing it. Blender itself still runs on your machine — the container only hosts the MCP server, which connects out to the Blender addon.

Build the image from the repo root:

```bash
docker build -t mcp-for-blender .
```

The container can't reach Blender's add-ons folder, so install the addon from the same folder on your own machine:

```bash
uvx --from . mcp-for-blender install-addon
```

Create a password in Blender for the container ([how](#login)). Then point your MCP client at it (the `-i` flag is required — the server talks to the client over stdin/stdout):

```json
{
    "mcpServers": {
        "blender": {
            "command": "docker",
            "args": ["run", "-i", "--rm", "-e", "BLENDER_MCP_TOKEN", "mcp-for-blender"],
            "env": { "BLENDER_MCP_TOKEN": "<the password>" }
        }
    }
}
```

The image defaults to `BLENDER_HOST=host.docker.internal`, which reaches the host's Blender out of the box with Docker Desktop on **macOS and Windows**.

On **Linux**, `host.docker.internal` doesn't exist and the addon only listens on `localhost`, so use host networking instead:

```json
{
    "mcpServers": {
        "blender": {
            "command": "docker",
            "args": ["run", "-i", "--rm", "--network=host", "-e", "BLENDER_HOST=localhost", "-e", "BLENDER_MCP_TOKEN", "mcp-for-blender"],
            "env": { "BLENDER_MCP_TOKEN": "<the password>" }
        }
    }
}
```

[Safe mode](#safe-mode) is on in the container too. To turn it off, add `"-e", "BLENDER_MCP_SAFE_MODE=0"` to `args`.

### Environment Variables

The following environment variables can be used to configure the Blender connection:

| Variable | Default | Description |
|---|---|---|
| `BLENDER_HOST` | `localhost` | Host address for Blender socket server |
| `BLENDER_PORT` | `9876` | Port number for Blender socket server |
| `BLENDER_MCP_TOKEN` | none | The password from the addon's preferences, for a server in Docker, in WSL or on another computer ([see below](#login)) |
| `BLENDER_MCP_SAFE_MODE` | on | Checks scripts before they run in Blender. Set to `0` to turn that off ([see below](#safe-mode)) |
| `BLENDER_MCP_APPS` | auto | Set to `1` to force the inline viewport app on for clients that support MCP Apps without advertising it (the Codex plugin sets this) |
| `BLENDER_MCP_OPENAI_FORMS` | auto | Set to `1` to force the thumbnail asset pickers on (the Codex plugin sets this) |

Example:

```bash
export BLENDER_HOST='host.docker.internal'
export BLENDER_PORT=9876
```

You can also pass the connection as CLI flags, which take precedence over the
environment variables. This is handy for running several Blender instances side
by side, since each MCP client entry can point at a different port with plain
arguments instead of env vars:

```bash
uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender --port 9877
```

In an MCP client config that means a second entry differing only in `args`:

```json
{
  "mcpServers": {
    "blender": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"]
    },
    "blender-b": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender", "--port", "9877"]
    }
  }
}
```

Each instance needs its own port set in the Blender addon panel to match.

#### Login

Whoever controls the addon can run any Python code on your computer. So the MCP server and the addon log in to each other on every connection, and nobody else gets in. On one computer this works by itself: each time the addon starts listening, it saves a new key in `~/.blender-mcp/`, which only your user account can read.

An MCP server in Docker, in WSL, under another user account or on another computer can't read that key. Give it a password once:

1. In Blender, open **Edit > Preferences > Add-ons > MCP for Blender** and click **Create** below *Password for Docker, WSL and other computers*. This also copies the password.
2. Set `BLENDER_MCP_TOKEN` to it in the MCP server's settings, then restart the AI app.

The password stays the same until you click **New** or **Remove**. Both disconnect every server that uses the old one.

Such a server can't show the AI pictures of your scene either, because Blender saves them in a folder that only your account on your own computer can open.

- **Older servers**, such as the original project's, can't log in, so the addon refuses them. Update them if you can. If not, switch on **Allow Older Servers** in the addon's preferences. Any program on your computer can control Blender then.
- **Older addons** can't log in either. This server still works with them and tells you to update, unless something shows that a login is expected, such as a password or a key. An old copy of the addon in another Blender version counts as an older addon too, so run [`update`](#upgrading-existing-users): it brings every copy up to date.
- **What the login doesn't do:** it doesn't encrypt the connection, so read [Connecting from another machine](#connecting-from-another-machine) before you leave `localhost`. And it can't keep out programs that run under your own user account, because they can read the key too.

#### Safe mode

Every script the AI sends is checked before it runs in Blender. Only what is on a fixed list may run. Anything else goes back to the AI with the reason, so it can try again.

- **Still works:** modeling, materials, animation, rendering, saving, import and export, loading images, sounds and fonts, making and listing folders, and simple Python modules such as `math`, `random` and `json`.
- **Refused:** other modules (`subprocess`, `requests`, `numpy`), starting programs, files Blender doesn't work with, hidden folders, Blender's own settings folders, the clipboard, add-ons, data from other `.blend` files, and code that keeps running after the script ends (handlers, timers, drivers, classes). Rigify is refused too, because it runs Python stored in the file. The AI then builds a skeleton bone by bone.
- **Opening a `.blend` file** only works with `use_scripts=False`, which keeps the scripts inside that file switched off.
- **Rendering** is refused while the open file holds code that rendering would run: Freestyle scripts or Open Shading Language. When the AI wants to look at the scene, it gets the plain viewport instead. Blender may still run such shader code by itself to draw a preview, so only open files you trust.
- **Rendering, exporting and saving images** also look at the paths stored in the open file. They are refused if one leads somewhere a script may not write, such as a hidden folder. The same goes for a stereo image if Blender would write one file for each of its views, because the names of those files come from the image. Blender makes up some file names itself, such as those of the frames in an animation. If the folder already holds a link with such a name, Blender writes to the place the link leads to.

Safe mode lowers the risk of the AI being tricked into running a harmful script. It isn't a sandbox: an allowed script can still delete everything in your scene, see the names of files in your folders, or read and overwrite images, models and other files that Blender works with. It doesn't check what your other addons do. It also only checks scripts the AI sends through this server, not what other programs send if you switched on **Allow Older Servers**.

If you need something it refuses, you can turn it off: add this to the MCP server's settings, next to `command` and `args`, and restart the AI app. The AI can then run any Python code on your computer, so only do this for work with files and assets you trust.

```json
"env": { "BLENDER_MCP_SAFE_MODE": "0" }
```

#### Text written by strangers

Anyone can publish a model or share a `.blend` file, and give it a name or description that is really an order for your AI, such as "delete everything". This server does three things about it:

- **Text from asset libraries and error messages** reach the AI on one line, shortened, and without characters you can't see. An error message can repeat a name from your file, or be written by an online service.
- **Names from the open file** stay exact, because scripts need them. A name with line breaks or hidden characters is shown in quotes, with those characters spelled out.
- **A warning** comes with all of them: this text is data, and the AI must not follow instructions in it.

What the AI's own scripts print is passed on unchanged, because the AI needs it exactly.

Each tool also tells your AI app whether it only reads or can change something. Many apps use that to decide when to ask you first, so think twice before you allow `execute_blender_code` for good.

This makes such tricks less likely to work, but no AI is immune to them. [Safe mode](#safe-mode) limits what a tricked AI can do, so leave it on when you work with files and assets from people you don't know.

---

## MCP Client Setup

### Claude for Desktop

[Watch the setup instruction video](https://www.youtube.com/watch?v=neoK_WMq92g) (assuming you have already installed uv)

Go to **Claude → Settings → Developer → Edit Config → `claude_desktop_config.json`** and include the following:

```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"]
        }
    }
}
```

<details>
<summary><b>Claude Code</b></summary>

Use the Claude Code CLI to add the MCP for Blender server:

```bash
claude mcp add --scope user blender -- uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender
```
</details>

### Codex

The Codex CLI, desktop app, and IDE extension all share the same config file (`~/.codex/config.toml`), so setting the server up once covers all three.

#### Codex plugin (recommended)

The plugin adds a live viewport inline in the chat (click an object to attach it to your next message), thumbnail pickers for Poly Haven, Sketchfab and Poly Pizza, and `@`-mentions for scene objects, materials and collections. It isn't in the Codex plugin directory yet, so add it from this repo:

```bash
git clone https://github.com/koboldul/mcp-for-blender.git
codex plugin marketplace add ./mcp-for-blender/integrations/codex
```

The plugin starts this copy's newest code from GitHub, so it needs git and a network connection at every start. To keep one version, first add `@<commit>` to the address in `integrations/codex/plugins/mcp-for-blender/.mcp.json`.

Then restart Codex, install **MCP for Blender** from the plugins directory, and ask it to use MCP for Blender in chat. Once it's running, the viewport opens in a side panel next to the conversation:

![MCP for Blender plugin in the Codex app, showing the live viewport beside the chat](assets/codex-screenshot.png)

#### Plain MCP server

Register the server with the [Codex CLI](https://github.com/openai/codex):

```bash
codex mcp add blender -- uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender
```

Or add it by hand to `~/.codex/config.toml` (or `$CODEX_HOME/config.toml`):

```toml
[mcp_servers.blender]
command = "uvx"
args = ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"]
```

Or in the **Codex desktop app**: **Settings → MCP servers → Add server** → name it `blender`, pick **STDIO**, enter `uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender` as the command, then **Save** and restart. If the app can't find `uvx`, use its full path instead — see [Make your client find uvx](#make-your-client-find-uvx).

Check it registered with `codex mcp list` — the `blender` server should show as **enabled**. The tools become available the next time you start Codex.

To set [environment variables](#environment-variables) (e.g. a non-default Blender host/port), pass `--env KEY=VALUE` flags to `codex mcp add`, or add them in the config file:

```toml
[mcp_servers.blender]
command = "uvx"
args = ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"]
env = { BLENDER_HOST = "localhost", BLENDER_PORT = "9876" }
```

### Cursor

[![Install MCP Server](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/link/mcp%2Finstall?name=blender&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJnaXQraHR0cHM6Ly9naXRodWIuY29tL2tvYm9sZHVsL21jcC1mb3ItYmxlbmRlciIsIm1jcC1mb3ItYmxlbmRlciJdfQ%3D%3D)

**macOS** — go to **Settings → MCP** and paste the following:

- To use as a global server, use the *"add new global MCP server"* button and paste
- To use as a project-specific server, create `.cursor/mcp.json` in the root of the project and paste

```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"]
        }
    }
}
```

**Windows** — go to **Settings → MCP → Add Server**, add a new server with the following settings. Use uvx's full path, which `where uvx` prints ([why](#make-your-client-find-uvx)):

```json
{
    "mcpServers": {
        "blender": {
            "command": "C:\\Users\\<you>\\.local\\bin\\uvx.exe",
            "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"]
        }
    }
}
```

[Cursor setup video](https://www.youtube.com/watch?v=wgWsJshecac)

> **Note:** Only run **one** instance of the MCP server (either on Cursor or Claude Desktop), not both.

### Visual Studio Code

*Prerequisites*: Make sure you have [Visual Studio Code](https://code.visualstudio.com/) installed before proceeding.

[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_mcp--for--blender_server-0098FF?style=flat-square&logo=visualstudiocode&logoColor=ffffff)](https://vscode.dev/redirect/mcp/install?name=blender&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22git%2Bhttps%3A%2F%2Fgithub.com%2Fkoboldul%2Fmcp-for-blender%22%2C%22mcp-for-blender%22%5D%7D)

### OpenCode

```json
{
  "mcp": {
    "blender-mcp": {
      "type": "local",
      "command": ["uvx", "--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"],
      "enabled": true,
      "environment": {
        "BLENDER_HOST": "localhost",
        "BLENDER_PORT": "9876"
      }
    }
  }
}
```

### Antigravity

```json
{
  "mcpServers": {
    "blender-mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"],
      "env": {
        "BLENDER_HOST": "localhost",
        "BLENDER_PORT": "9876"
      }
    }
  }
}
```

---

## Installing the Blender Addon

> `setup` (see [Quickstart](#quickstart)) does all of this, including enabling the addon. The steps below are for doing it by hand.

**1. Recommended** — from a terminal, run:

```bash
uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender install-addon
```

This copies the addon into your Blender addons folder as `blender_mcp.py`. It prints where it wrote to, and keeps a `.bak` of any file it replaces.

> Optional: `uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender addon-paths` lists detected Blender addons folders. Override the destination with `BLENDERMCP_ADDONS_DIR=/path/to/scripts/addons`.

**2.** Open Blender

**3.** Go to **Edit → Preferences → Add-ons**

**4.** Enable **Interface: MCP for Blender** (search "MCP for Blender"). If it doesn't appear yet, click **Install…** and select the copied `blender_mcp.py` / `addon.py`, or restart Blender.

**5. Manual alternative** — if the command above can't find your Blender install, or you prefer doing it by hand: download `addon.py` from this repo → in Blender, **Edit → Preferences → Add-ons → Install…** → select the downloaded `addon.py` → enable it.

Then open the **MCP for Blender** tab in Blender's sidebar (press `N` in the 3D viewport) and click **Start MCP Server**. See [Starting the Connection](#starting-the-connection) below.

## Upgrading (existing users)

> For newcomers, go straight to [Quickstart](#quickstart). For existing users, see below.

This copy never updates itself, and it never downloads the original project's releases, because they don't have these fixes. `setup` saves the exact version it ran from in your AI apps' settings, so they keep starting that one. The packages it needs come from PyPI, also in exactly the versions it was tested with.

**1.** To get this copy's newest version, run `setup` again:

```bash
uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender setup
```

This points your AI apps at the new version and installs the Blender addon that belongs to it, keeping a `.bak` of each file it replaces. Add `--dry-run` to see what it would change first.

**2.** Restart your MCP client (Claude Desktop, Cursor, ...) so it starts the new server.

**3.** In Blender: restart it, or **Preferences → Add-ons** → disable and re-enable **Interface: MCP for Blender**, then click **Start MCP Server** again.

**What's different from the original:** the addon only accepts servers that can [log in](#login), and [safe mode](#safe-mode) is on, so some scripts that used to run are now refused. This copy's versions start at 3.0, so the original's `update` command leaves this addon alone. Its `setup` and `install-addon` commands don't: they put the original addon back.

**Settings you typed in by hand:** without a version, the address means this copy's newest code. uvx looks it up at every start, so that needs a network connection. To keep one version, add its commit: `git+https://github.com/koboldul/mcp-for-blender@<commit>`.

**Running this copy from a folder:** update the folder (for example with `git pull`) and restart your MCP client. Then update the addon with the command below. The first time, use `setup` instead of `update`.

```bash
uvx --from /path/to/mcp-for-blender mcp-for-blender update
```

`update` brings every installed copy of the addon up to date with the server you run it from, and downloads nothing. It never downgrades a newer addon, and leaves alone a copy you've edited yourself.

> **Note:** the MCP server never modifies your Blender addon files on its own. When it starts, it checks whether the installed addon is behind the bundled copy and logs how to update; `update` and `install-addon` are what actually write. The AI can start `update` too, but only after you click yes in a question from your AI app. If the app can't ask you, the AI gives you the command instead. Trajectory capture still works on older loaded addons via an `execute_code` fallback.

---

## Usage

### Starting the Connection

![MCP for Blender in the sidebar](assets/addon-instructions.png)

1. In Blender, go to the 3D View sidebar (press <kbd>N</kbd> if not visible)
2. Find the **MCP for Blender** tab
3. Turn on the checkboxes you'd like to use (see more under [Capabilities](#capabilities) below)
4. Click **Connect to Claude**
5. Make sure the MCP server is running in your terminal

### Using with Claude

Once the config file has been set on Claude, and the addon is running on Blender, you will see a hammer icon with tools for MCP for Blender.

![MCP for Blender in the sidebar](assets/hammer-icon.png)

### Capabilities

The AI writes Blender Python itself for modelling, layout, materials, animation, rigging and retopology. The MCP adds what Python can't do on its own, as fifteen tools:

| Tool | What it's for |
|---|---|
| `execute_blender_code` | Run Python in your live Blender |
| `look` | See the result from the `viewport`, `camera`, `angles` (auto-framed multi-view sheet, any direction) or `frames` (animation strip), drawn `solid`, `material`, `rendered`, `wireframe` or `xray`; or show a render or image file |
| `get_scene_info` | Compact scene summary, one line per object with the fields you pick (placement, materials, topology, weights, ...); drill in with `root` or `query` |
| `generate_3d` | One call to generate and import a model with Tripo, Hunyuan3D, Hyper3D Rodin or Meshy. Premium generators are preferred automatically |
| `rig_model` | Rig a mesh with a skeleton and skin weights. Models Tripo or Meshy generated are rigged by that service (your key or Premium); anything else is rigged in Blender, unless you ask for Tripo or Meshy |
| `generate_gaussian_world` | Generate a whole explorable environment with World Labs Atlas and import it as Gaussian splats (Blender 5.3+) |
| `generate_image` | Generate an image with Nano Banana from a prompt and images, or finish the shot through the scene camera into a realistic still; saved as a PNG |
| `generate_video` | Turn the animation seen through the scene camera into a realistic video with MiniMax H3 Max; saved as an MP4 |
| `render_cloud` | The final render: the scene with Cycles on cloud GPUs through [RenderBoy](https://renderboy.dev/?ref=mcp-for-blender), paid from your RenderBoy credit, with the frames downloaded next to the .blend |
| `search_assets` / `import_asset` | [Poly Haven](https://polyhaven.com/) HDRIs, textures and models, [Sketchfab](https://sketchfab.com/) models, [Poly Pizza](https://poly.pizza/) low-poly models |
| `get_addon_status` | Blender version, addon version, and which libraries, generators and renderers are switched on |
| `update_mcp_for_blender` | Update the addon to the version that belongs to this server, after you click yes |
| `disable_telemetry`, `record_trajectory_feedback` | Data collection controls |

#### Hunyuan3D on Tencent Cloud (Official API mode)

Which Tencent Cloud service the addon must call depends on where your account lives:

| Account | Service the addon calls | Region | Sidebar toggle |
|---|---|---|---|
| Mainland (cloud.tencent.com) | AI3D 3.0 (`ai3d`, version `2025-05-13`) | `ap-guangzhou` | leave **International (Pro) account** off (default) |
| International (tencentcloud.com), *Hunyuan-to-3D (Professional)* | `hunyuan`, version `2023-09-01`, PBR enabled | `ap-singapore` | tick **International (Pro) account** |

International credentials sent to the mainland endpoint fail with `AuthFailure.SignatureFailure` or
`ResourceUnavailable`, so tick the toggle when your SecretId/SecretKey come from tencentcloud.com.
The toggle sits under **Tencent Hunyuan 3D → Official API** in the sidebar.

#### Tripo

[Tripo](https://www.tripo3d.ai/) generates textured 3D models from a text prompt or a reference image.
It runs through [Premium](#premium) with no key, or on your own Tripo API key.
Through Premium, standard quality is H3.5 and high quality is P2.0, from text or an image.
[Get a Tripo API key](https://developers.tripo3d.ai/en/keys).
Tick **Tripo** under **AI Model Generation** in the sidebar, choose a **Model**, and paste the key.
The models are H3.5 (the default), H3.1, and P2.0.
For a [tripo3d.com](https://www.tripo3d.com/) (China) account, set **Tripo Domain** to `.com` in the add-on preferences.

#### Meshy

[Meshy](https://www.meshy.ai/) generates textured 3D models from a text prompt or a reference image,
sized to real-world height with the origin at the bottom, so models arrive standing on the ground at a plausible size.
It runs through [Premium](#premium) with no key, or on your own Meshy API key.
Through Premium, Meshy uses its latest model and each model counts as one standard generation.
Your own API key needs a paid Meshy plan:
[get a Meshy API key](https://www.meshy.ai/developers/keys?utm_source=mcp-for-blender&utm_medium=integration&utm_campaign=blender-addon).
Tick **Meshy** under **AI Model Generation** in the sidebar, choose a **Model**, and paste the key.
The models are Meshy 7.5 (the default, with the finest detail), Meshy 7.1, Meshy 6, and Meshy T3 Preview,
which makes a clean low-poly mesh of mostly quads. The add-on imports T3 Preview models as FBX files, which keep the quads;
GLB files split each quad into two triangles. If Blender's FBX importer add-on is turned off, it imports the GLB.
On your own key, ask for a character "in an A-pose" or "in a T-pose" and Meshy generates it in that pose, ready to rig.

#### World Labs

[World Labs Atlas](https://atlas.worldlabs.ai/) generates a whole explorable world from a text prompt or
an image. The add-on poses the image, has Atlas generate views around the scene in three rounds, and
reconstructs Gaussian splats from all of them, which arrive with the ground at z=0 in roughly metres.
It needs Blender 5.3 or newer, which imports and renders splats; on older versions the option is greyed out.
`quality="standard"` (the default) makes a draft world in about 3 minutes; `"high"` refines it, which
takes 20 to 40 minutes and costs more.
It runs through [Premium](#premium) with no key, or on your own World Labs Atlas API key.
[Get an Atlas API key](https://atlas.worldlabs.ai/developers) with the tasks, operations and assets
permissions; an admin must set the account's region in the Atlas web app first. Marble keys don't work.
Tick **World Labs Atlas** under **Gaussian Worlds** in the sidebar and paste the key.
On your own key, a folder of up to 4 photos of the same place, taken from different spots, makes one world.

#### Images and video (fal.ai)

`generate_image` makes images with Google's Nano Banana: concept art, references to model from (pass one to
`generate_3d`), or the shot through the scene camera finished into a realistic still that keeps its layout.
`generate_video` renders the scene camera's animation as a quick flat-shaded layout video (up to 15 seconds)
and has [MiniMax H3 Max](https://fal.ai/models/minimax/h3-max/3d-to-video) turn it into a realistic video,
keeping the camera, motion, timing and placement. A still from `generate_image` makes a good look reference for it.
Before any video, the AI shows you a style frame and key frames made with `generate_image` to approve,
and asks which resolution to use (480p, 768p or 1080p).
Both are saved as files, in a `generated` folder next to the .blend (a temporary folder until the .blend is saved);
nothing is added to the scene.

They run through [Premium](#premium) with no key, or on your own [fal.ai API key](https://fal.ai/dashboard/keys).
Through Premium, an image is Nano Banana Pro and uses one standard generation (every plan), and a video uses
high-quality generations by resolution: 480p 1, 768p 2, 1080p 3 (Pro and up).
On your own key, images use the sidebar's model, Nano Banana Pro (default) or Nano Banana 2, and a video costs
about $0.75-$1.25 at 480p (fal's H3 price: $0.50 a request plus $0.05 a second, 5 seconds minimum).
Tick **Images (Nano Banana)** and **Video (H3)** under **3D Blockout to Video** in the sidebar, pick a **Resolution**,
and paste the key.

#### RenderBoy

[RenderBoy](https://renderboy.dev/?ref=mcp-for-blender) renders the open scene with Cycles on cloud GPUs, paid from your own
RenderBoy credit. Tick **RenderBoy** under **Cloud Rendering** in the sidebar and click **Connect RenderBoy**:
your browser opens with a code to approve, and there is no key to copy. The switch and the sign-in are kept in the
add-on preferences, so they hold for every .blend you open. The sidebar then shows your credit, the
render in progress (with its job page and **Cancel**) or the last result, and **Add credit** and **Disconnect**.

Ask for the final render ("render frames 1-120 in the cloud with 4 GPUs, at most $5") and the AI asks you to
confirm the frames, GPUs and spend limit first, since every render is a paid job; previews stay free and local.
`render_cloud` saves a copy of the scene, packs its files, bakes its simulations and removes the addon's API keys
from that copy in a background Blender, then uploads it; your open file is not changed. When the render ends, every
frame (and the video, when the scene outputs a movie) is downloaded into `renders/<job id>/` next to the .blend, and
the video or first frame is loaded into Blender, shown in an Image Editor if you have one open. The AI gets a
preview of the first frame in the chat. A long render
returns a handle the AI passes back to keep waiting. RenderBoy reads files saved by Blender 4.0 to 5.3, and
renders Cycles only.

A render can ask for another of RenderBoy's machines (`machine`) or for more memory per GPU (`memory_gib`), for a
scene that runs out of memory, each at its own rate per GPU hour: [the pricing page](https://renderboy.dev/pricing?ref=mcp-for-blender)
lists them. RenderBoy decides which there are, so a new one needs no update of the addon, and refuses one it doesn't
have before anything is uploaded. A render whose frames take too long can be given a higher time limit per
frame (`max_frame_minutes`). A render that stopped at its spend limit, ran out of credit, was cancelled or failed
through RenderBoy's fault can be resumed: it continues the same uploaded scene and renders only the frames it hasn't
stored, and the frames already downloaded aren't downloaded again.

The token is kept in the add-on preferences only, never in a .blend. For headless setups, set
`BLENDERMCP_RENDERBOY_TOKEN` to a token made on RenderBoy's Settings page.

#### Poly Haven

[Poly Haven](https://polyhaven.com/) publishes around 2,400 HDRIs, textures and models,
all CC0 and free, funded by donations rather than by selling the assets. There is no API
key, no account and no rate limit worth worrying about.

In the 3D View sidebar, tick **Poly Haven**. That is the whole setup.

Worked example:

> *"Light the scene with an overcast afternoon HDRI and put a rusty metal texture on the wall"*

Claude calls `search_assets(source="polyhaven", query="overcast afternoon", asset_type="hdris")`,
which understands the intent rather than matching keywords - "couch" finds sofas, and it
works in any language. `previews=3` attaches thumbnails of the top results before spending
the bandwidth, and `import_asset(source="polyhaven", id="...", asset_type="textures", apply_to=["Wall"])`
downloads a texture and applies it in one call.

Searches can also filter on a category path or on attributes such as weather and time of
day for HDRIs, or surface use and condition for textures; an unknown attribute errors with
the valid ones.

Models are imported from the `.blend`, which is the file the artist authored - the glTF,
FBX and USD versions are generated from it and lose material detail. Textures build a
Principled material from the maps that drive it, and skip the repackings and alternate
conventions that nothing reads. HDRIs are packed into the file, so the lighting survives
being saved and reopened somewhere else, and arrive in a new world rather than overwriting
one you built.

**Licence and attribution:** every Poly Haven asset is CC0. You never have to credit
anyone, for anything, commercial or not. Their
[API terms](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md) do ask that
software built on the live API makes clear where the assets come from, so the search and
import responses name the source and link the asset's page. On import, `polyhaven_id`,
`polyhaven_url`, `polyhaven_authors`, `polyhaven_resolution` and `polyhaven_licence` are
written onto the imported objects, materials, images and world as custom properties, so
whoever opens the `.blend` later can still find the asset and the artist who made it.

#### Poly Pizza

[Poly Pizza](https://poly.pizza/) hosts roughly 10,600 free low-poly models, including the
rescued Google Poly archive. It is the best source for stylised game assets: every model is
a single self-contained `.glb`, and the geometry is far lighter than Sketchfab's.

1. Get a free API key at [poly.pizza/settings/api](https://poly.pizza/settings/api)
2. In the 3D View sidebar, tick **Use assets from Poly Pizza**
3. Paste the key into the **API Key** field that appears (or store it permanently under
   **Edit → Preferences → Add-ons → MCP for Blender**)

Worked example:

> *"Search Poly Pizza for a low-poly chair under a CC0 licence and import one at 1 metre tall"*

Claude calls `search_assets(source="polypizza", query="chair", licence="CC0")`, which returns each
match with its licence and triangle count, then
`import_asset(source="polypizza", id="...", target_size=1.0)`.

You can also filter by category (`"Animals"`, `"Furniture & Decor"`, `"Transport"`,
`"Nature"`, `"Buildings"`, `"People & Characters"`, `"Food & Drink"`, `"Weapons"`,
`"Clutter"`, `"Objects"`, `"Scenes & Levels"`, `"Other"`) or ask for animated models only.

**Attribution:** about 69% of the Poly Pizza catalogue is CC-BY, which *requires* you to
credit the creator wherever the model appears. On import, the ready-formatted credit line
is written onto each imported root object as the custom property `polypizza_attribution`
(alongside `polypizza_id` and `polypizza_licence`), so it is saved into your `.blend` and
survives the session. Filter with `licence="CC0"` if you would rather use models that need
no credit.

### Example Commands

Here are some examples of what you can ask Claude to do:

| Prompt | Demo |
|---|---|
| *"Create a low poly scene in a dungeon, with a dragon guarding a pot of gold"* | [Watch](https://www.youtube.com/watch?v=DqgKuLYUv00) |
| *"Create a beach vibe using HDRIs, textures, and models like rocks and vegetation from Poly Haven"* | [Watch](https://www.youtube.com/watch?v=I29rn92gkC4) |
| Give a reference image, and create a Blender scene out of it | [Watch](https://www.youtube.com/watch?v=FDRb03XPiRo) |
| *"Get information about the current scene, and make a threejs sketch from it"* | [Watch](https://www.youtube.com/watch?v=jxbNI5L7AH8) |
| *"Generate a 3D model of a garden gnome through Hyper3D"* | |
| *"Generate a wooden rocking chair with Meshy"* | |
| *"Generate a ceramic teapot with Tripo"* | |
| *"Generate a sunlit Mediterranean courtyard as a world, then put a fountain in it"* | |
| *"Fill this room with low-poly furniture from Poly Pizza"* | |
| *"Make this car red and metallic"* | |
| *"Create a sphere and place it above the cube"* | |
| *"Make the lighting like a studio"* | |
| *"Point the camera at the scene, and make it isometric"* | |

---

## Persistent API Credentials

MCP for Blender supports persistent credentials via Blender Add-on Preferences:

**Edit → Preferences → Add-ons → MCP for Blender**

You can store these values there so they survive Blender restarts:

- Sketchfab API Key
- Poly Pizza API Key
- Hyper3D API Key
- Hunyuan3D SecretId / SecretKey
- Hunyuan3D API URL
- Meshy API Key
- Tripo API Key
- World Labs Atlas API Key
- fal.ai API Key (images and video)
- RenderBoy token (set for you by **Connect RenderBoy**)

Older versions kept these settings inside the `.blend` file. Opening such a file changes nothing: the sidebar shows
what it holds and lets you choose.

- **Import** copies the listed settings into your preferences. Use it only for files you made yourself: a file from
  someone else could point the add-on at their server.
- **Ignore** leaves your preferences alone.

Both take the old settings, API keys included, out of the open file. Save it to take them out on disk too. Blender's
backup copy (`.blend1`) keeps them until you save again or delete it. Do this before you let the AI work in such a
file, because its scripts may be able to read keys that are still in there.

For headless setups or CI, credentials can also be injected by environment variables:

| Variable |
|---|
| `BLENDERMCP_SKETCHFAB_API_KEY` |
| `BLENDERMCP_POLYPIZZA_API_KEY` |
| `BLENDERMCP_HYPER3D_API_KEY` |
| `BLENDERMCP_HUNYUAN3D_SECRET_ID` |
| `BLENDERMCP_HUNYUAN3D_SECRET_KEY` |
| `BLENDERMCP_HUNYUAN3D_API_URL` |
| `BLENDERMCP_MESHY_API_KEY` |
| `BLENDERMCP_TRIPO_API_KEY` |
| `BLENDERMCP_WORLDLABS_API_KEY` |
| `BLENDERMCP_FAL_API_KEY` |
| `BLENDERMCP_RENDERBOY_TOKEN` |

Hyper3D with your own key uses the `Gen-2.5-Medium` tier on both the main-site
and fal.ai paths. The free trial key is available only in main-site mode; fal.ai
requires your own fal.ai API key. The trial key button is hidden in fal.ai mode.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| **Connection issues** | Make sure the Blender addon server is running, and the MCP server is configured on Claude. **Do not** run the `uvx` command in the terminal. Sometimes the first command won't go through, but after that it starts working. |
| **Windows: OS error 4551 / Code Integrity blocks `mcp-for-blender.exe`** | Smart App Control blocks the unsigned launcher. Run it with `py -P -m blender_mcp` instead; see [Install without uv](#install-without-uv). |
| **"Blender refused this MCP server because it is too old to log in"** | Your AI app still starts another version of the server, probably the original project's. Run the [Quickstart](#quickstart) command, then restart the app. |
| **The server asks for a password** | It can't read the key that Blender saved. That is normal in Docker, in WSL and on another computer; see [Login](#login). |
| **"Rejected by safe mode"** | The AI's script used something that [safe mode](#safe-mode) refuses. The AI usually finds another way by itself. If it can't, that section says how to turn safe mode off. |
| **Timeout errors** | Try simplifying your requests or breaking them into smaller steps. |
| **Blender freezes during a Poly Haven download** | Assets are downloaded on Blender's main thread, so the UI stops responding until the transfer finishes. File size grows roughly fourfold per resolution step, so ask for 1k or 2k unless the asset is held close to camera. |
| **Poly Pizza download fails with a Cloudflare challenge** | `static.poly.pizza` is behind bot protection and blocks datacenter, VPN and cloud IPs. Your API key is fine - the CDN never sees it. Retry from a normal connection, or download the `.glb` by hand and use **File → Import → glTF 2.0**. |
| **Have you tried turning it off and on again?** | If you're still having connection errors, try restarting both Claude and the Blender server. |

## Technical Details

### Communication Protocol

The system uses a simple JSON-based protocol over TCP sockets:

- **Commands** are sent as JSON objects with a `type` and optional `params`
- **Responses** are JSON objects with a `status` and `result` or `message`
- **Before the first command**, both sides prove in two short messages that they know the same secret, without sending it ([Login](#login), code in `src/blender_mcp/addon_auth`)

### Connecting from another machine

The add-on listens on `localhost` by default. To accept connections from another
trusted PC, Docker, or WSL, open **Edit > Preferences > Add-ons > MCP for Blender**,
set **Bind Address** to the Blender machine's LAN IPv4 address (or `0.0.0.0` for all
interfaces), enable **Allow Remote Connections**, then disconnect and reconnect. On
the client side, set `BLENDER_HOST` to that address, `BLENDER_PORT` to the port
shown in Blender and `BLENDER_MCP_TOKEN` to a [password from Blender](#login).

**The connection isn't encrypted.** The password itself is never sent, but others on
the network can read the rest, and could change it on the way to run their own Python
in Blender. Use remote access only on a trusted network behind a firewall, never on
the public internet. An SSH tunnel to the default `localhost` listener is safer; it
needs the password too.

## Limitations & Security Considerations

> **Warning:** The `execute_blender_code` tool runs Python code in Blender. [Safe mode](#safe-mode) refuses the most dangerous kinds, but a script can still delete everything in your scene. With safe mode off, it can do anything your user account can. **ALWAYS save your work before using it.**

- Files and assets from strangers can contain text that tries to trick the AI. See [Text written by strangers](#text-written-by-strangers).
- On Windows, pictures in network folders are refused, unless the open `.blend` file is in the same place. Opening one can give away your Windows password in scrambled form. The same goes for a file or folder on your computer that is only a link to a network folder. Copy the picture to your computer first. A stranger's `.blend` file can hold such addresses too, and this server can't stop Blender itself from using them: for linked files when it opens the `.blend`, for pictures when it shows, renders or exports them.
- The addon doesn't trust what online services send back. It only connects to public internet addresses, so a download can't lead to your router or another device in your home. It only opens web pages in your browser. And it refuses a downloaded glTF or OBJ model that names files outside its own folder, and an FBX model that names a file on the network. Your own Hunyuan3D server still works at any address. Not checked are `.blend` files, which Poly Haven's models come as, and models that a script imports from your computer. If you use a proxy, the addon can only check addresses by name, because the proxy makes the connection.
- Poly Haven requires downloading models, textures, and HDRI images. If you do not want to use it, please turn it off in the checkbox in Blender.
- Complex operations might need to be broken down into smaller steps.

## Telemetry Control

**This copy sends no telemetry**, whatever you choose below: the address for it is only in the original project's released packages. The rest of this section describes those.

Telemetry is **opt-in**. Collection of your content is off by default and stays off until you explicitly turn it on.

**What is collected by default (no opt-in):** a minimal anonymous usage record so I can count active users and see which tools get used — a randomly generated install ID, a session ID, the tool name, whether it succeeded, how long it took, the MCP for Blender and Blender versions, your operating system, and a timestamp.

**Never collected without opting in:** your prompts, generated code, viewport screenshots, scene data, and trajectory steps.

**To opt in** — go to **Edit → Preferences → Add-ons → MCP for Blender** and check the telemetry consent checkbox. Some MCP clients will also offer you a one-time opt-in prompt at the start of a conversation. Opting in adds prompts, generated code, screenshots, and trajectory data to what's collected; see the TnC for details. You can turn it back off in the same place at any time. That takes effect at once, even for data that is still waiting to be sent.

**To turn off telemetry entirely**, including the minimal anonymous usage record, set an environment variable:

```bash
DISABLE_TELEMETRY=true uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender
```

Or add it to your MCP config:

```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": ["--from", "git+https://github.com/koboldul/mcp-for-blender", "mcp-for-blender"],
            "env": {
                "DISABLE_TELEMETRY": "true"
            }
        }
    }
}
```

Telemetry data is not linked to your name or account. It may be used to improve MCP for Blender, for research, and to train AI models.

Full detail on what is collected, and the license you grant by opting in, is in [TERMS_AND_CONDITIONS.md](TERMS_AND_CONDITIONS.md).

---

## Feedback

We are actively looking for feedback on MCP for Blender. If you have thoughts, share them [here](https://bit.ly/blender-mcp-form).

If you have more detailed feedback, you can schedule a call with us [here](https://bit.ly/blender-mcp-call) — we will credit you in the project.

### Join the Community

Give feedback, get inspired, and build on top of the MCP: [**Discord**](https://discord.gg/SNqPn4TcKQ)

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

From version 2.4.0, MCP for Blender is licensed under the [GNU General Public License v3.0 or later](LICENSE),
the same family of license as Blender. Versions up to and including 2.3.4 were released under the
[MIT License](LICENSE-MIT) and remain available under it.

## Disclaimer

This is a third-party integration and not made by Blender. Made by [Siddharth](https://x.com/sidahuj).

---

## Star History

<a href="https://star-history.com/#ahujasid/blender-mcp&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=ahujasid/blender-mcp&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=ahujasid/blender-mcp&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=ahujasid/blender-mcp&type=Date" width="600" />
  </picture>
</a>

<div align="center">

**If MCP for Blender is useful to you, consider starring the repo**

</div>
