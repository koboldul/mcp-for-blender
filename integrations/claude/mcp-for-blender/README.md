# MCP for Blender

A community-built, open-source project. Not affiliated with or endorsed by the Blender Foundation.

MCP for Blender connects Claude to the Blender running on your computer. Claude can read your scene, write and run Blender Python to create and edit objects, materials, lighting and animation, and look at the result from any angle to check its own work. It can also pull free models, textures and HDRIs from Poly Haven, Sketchfab and Poly Pizza, and generate new 3D models or Gaussian-splat worlds with services you choose to switch on.

The plugin runs the open-source `mcp-for-blender` server on your machine. It comes from [koboldul/mcp-for-blender](https://github.com/koboldul/mcp-for-blender), a copy of [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) with security fixes.

## Where it works

- **Claude Code**: terminal, IDE extensions and the desktop app's Code tab
- **Cowork**, when the session runs on your computer

The server talks to Blender on your machine, so it doesn't run in Claude chat on the web or mobile.

## Setup

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), which runs the server.
2. Install the Blender addon. From a terminal (this needs [git](https://git-scm.com/downloads)):

   ```bash
   uvx --from git+https://github.com/koboldul/mcp-for-blender mcp-for-blender install-addon
   ```

   Or download [`addon.py`](https://github.com/koboldul/mcp-for-blender/blob/main/addon.py) and install it in Blender under **Edit → Preferences → Add-ons → Install…**.
3. In Blender, enable **Interface: MCP for Blender**, open the **MCP for Blender** tab in the 3D viewport's sidebar (press <kbd>N</kbd>) and click **Connect to Claude**.
4. Install the plugin. In Claude Code:

   ```
   /plugin install mcp-for-blender --marketplace koboldul/mcp-for-blender
   ```

   Already have the original project's plugin? Switch it over from a terminal instead:

   ```bash
   claude plugin marketplace add koboldul/mcp-for-blender
   claude plugin update mcp-for-blender@mcp-for-blender
   ```

5. Ask Claude to build something.

If you added the server by hand before (`claude mcp add blender …`), remove that entry so Claude doesn't see the tools twice.

## Tools

| Tool | What it does |
|---|---|
| `get_addon_status` | Blender version, addon version, and which libraries, generators and renderers are switched on |
| `update_mcp_for_blender` | Updates the addon to the one shipped with this plugin, after you say yes in a question from Claude |
| `get_scene_info` | Objects in the scene with their positions and sizes |
| `execute_blender_code` | Runs Python inside Blender with the `bpy` API. Safe mode checks each script first |
| `look` | Viewport screenshots from any angle, and renders |
| `search_assets`, `import_asset` | Find and import models, textures and HDRIs from Poly Haven, Sketchfab and Poly Pizza |
| `generate_3d` | Generates one textured model from text or an image (Hyper3D Rodin, Hunyuan3D, Meshy, Tripo) |
| `rig_model` | Rigs a mesh with a skeleton and skin weights: with Tripo or Meshy for models they generated, otherwise in Blender, unless you ask for Tripo or Meshy |
| `generate_gaussian_world` | Generates a Gaussian-splat world with World Labs Atlas |
| `generate_image` | Generates an image with Nano Banana, or finishes the camera's shot into a realistic still, saved as a file |
| `generate_video` | Turns the camera's animation into a realistic video with MiniMax H3, saved as a file |
| `render_cloud` | Renders the scene with Cycles on RenderBoy's cloud GPUs, paid from your RenderBoy credit, and downloads the frames next to the .blend. It can ask for another machine, more memory or a longer time limit per frame, and resume a render that stopped, rendering only its missing frames |
| `record_trajectory_feedback` | Records your feedback on a session, only if you opted in to sharing |
| `disable_telemetry` | Stops sharing prompts, code, screenshots and scene data, if you opted in |

## What it runs, sends and fetches

- **Runs**: the server from the wheel shipped in this plugin (`vendor/mcp_for_blender-3.0.1-py3-none-any.whl`, built from this repository), started with `uvx`. uv installs the packages it needs from PyPI, in exactly the versions it was tested with.
- **Blender**: the server connects to the addon over a local socket (`localhost:9876` by default). `execute_blender_code` runs Python in Blender. [Safe mode](https://github.com/koboldul/mcp-for-blender#safe-mode) checks each script and refuses the most dangerous kinds, but a script can still delete everything in your scene, so save your work. To let Claude run any Python code, set the environment variable `BLENDER_MCP_SAFE_MODE=0` before you start Claude. The server and the addon log in to each other with a key that only your user account can read, so other people and websites can't use the connection. It isn't encrypted, so keep it on `localhost`.
- **Asset libraries**: when you switch them on in the addon, Blender searches and downloads from Poly Haven (`api.polyhaven.com`), Sketchfab (`api.sketchfab.com`, with your API key) and Poly Pizza (`api.poly.pizza`, with your API key). Search results show thumbnails from those services.
- **3D generation**: when you switch a generator on, Blender sends your prompt or image to that provider with your own API key: Hyper3D Rodin (`hyperhuman.deemos.com`, or `queue.fal.run` in fal.ai mode), Hunyuan3D (Tencent Cloud), Meshy (`api.meshy.ai`), Tripo (`openapi.tripo3d.ai`, or `openapi.tripo3d.com` for China accounts) or World Labs Atlas (`api.atlas.worldlabs.ai`). Image and video generation upload their inputs (your images, and a quick render of the camera's view) to fal.ai storage (`rest.fal.ai`) and run on `queue.fal.run` with your fal.ai key. With an MCP for Blender Premium subscription, the request goes through the MCP for Blender backend (hosted on Supabase) instead, which calls the provider for you.
- **Cloud rendering**: when you switch RenderBoy on and connect your account, `render_cloud` uploads a packed copy of your scene (its textures and baked simulations included, the addon's API keys removed) to RenderBoy (`api.renderboy.dev`), which renders it and sends the frames back. The sign-in token is kept in Blender's add-on preferences.
- **Updates**: neither the server nor the addon looks for or downloads new versions of itself.
- **Telemetry**: none. The address it would go to is only in the original project's releases, so this server sends no usage data, whatever the addon's telemetry setting says.
- **Local files**: the server keeps a list of pending generations in your user data folder. It never modifies your Blender addon files unless you say yes when Claude asks whether to update the addon. It then copies in the addon shipped with this plugin. The plugin itself updates from this repository, through Claude's plugin system.

API keys are stored in Blender's add-on preferences, not in this plugin.

## Privacy Policy

The [privacy policy](https://www.mcp-for-blender.com/privacy) covers what is collected, how it's used and stored, who it's shared with, how long it's kept, and how to reach us. Full terms for opt-in data are in [TERMS_AND_CONDITIONS.md](https://github.com/koboldul/mcp-for-blender/blob/main/TERMS_AND_CONDITIONS.md). Contact: ahujasid@gmail.com.

## Support

[mcp-for-blender.com/support](https://www.mcp-for-blender.com/support), [the original project's issues](https://github.com/ahujasid/mcp-for-blender/issues) or [Discord](https://discord.gg/SNqPn4TcKQ).

## License

MIT. See [LICENSE](LICENSE).
