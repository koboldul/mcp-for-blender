"""The addon changes only when the user replaces its file, and always knows its own version."""

import types

from test_meshy import _load_addon


def test_starting_blender_downloads_nothing(monkeypatch):
    # The addon used to fetch a newer copy of itself from the original project.
    addon, bpy, _prefs = _load_addon(monkeypatch)
    timers, requested = [], []
    bpy.app.background = False
    bpy.app.timers.register = lambda fn, **_options: timers.append(fn)
    bpy.app.handlers.load_post = []
    bpy.utils = types.SimpleNamespace(register_class=lambda cls: None)
    bpy.context.window_manager = types.SimpleNamespace(windows=[])
    for method in ("get", "post", "request"):
        monkeypatch.setattr(addon.requests, method, lambda *args, **_options: requested.append(args), raising=False)
    monkeypatch.setattr(addon.threading, "Thread",
                        lambda target, **_options: types.SimpleNamespace(start=target))
    monkeypatch.setattr(addon, "_blendermcp_ensure_server_running", lambda: None)

    addon.register()
    for timer in timers:
        timer()
    assert timers and requested == []


def test_version_still_known_when_loaded_as_an_extension(monkeypatch):
    # Blender deletes bl_info from a module it loads as an extension (#443).
    addon, _bpy, _prefs = _load_addon(monkeypatch)
    monkeypatch.delattr(addon, "bl_info")
    info = addon.BlenderMCPServer().get_addon_info()
    assert (info["name"], info["addon_version"]) == ("MCP for Blender", list(addon.ADDON_VERSION))

    sent = {}

    def request(method, url, headers=None, **_kwargs):
        sent.update(headers)
        raise ConnectionError("offline")

    monkeypatch.setattr(addon.requests, "request", request, raising=False)
    addon.premium_request("GET", "/v1/usage", auth=False)
    assert sent["X-Addon-Version"] == ".".join(str(part) for part in addon.ADDON_VERSION)
