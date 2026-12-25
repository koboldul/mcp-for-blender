"""Sidebar settings are add-on preferences. The ones older versions saved on
each scene are only offered to the user: opening a file changes nothing."""
import math
import types

import pytest

from test_meshy import _load_addon
from test_renderboy import UI


class _Scene(dict):
    """A scene's custom properties, plus Blender 5's system properties when given."""

    def __init__(self, props=None, system=None, name="Scene", library=None):
        super().__init__(props or {})
        self.name = name
        self.library = library
        if system is not None:
            self.bl_system_properties_get = lambda: system


def _fresh_prefs(addon, prefs):
    """Every preference at its default, as Blender registers them."""
    properties = {}
    for name, options in addon.BLENDERMCP_AddonPreferences.__annotations__.items():
        setattr(prefs, name, options["default"])
        properties[name] = types.SimpleNamespace(
            name=options["name"], hard_min=options.get("min", -math.inf), hard_max=options.get("max", math.inf))
    prefs.bl_rna = types.SimpleNamespace(properties=properties)


@pytest.fixture
def blender(monkeypatch):
    """The add-on with default preferences, some scenes and a stub save."""
    addon, bpy, prefs = _load_addon(monkeypatch)
    _fresh_prefs(addon, prefs)
    saves = []
    bpy.ops.wm = types.SimpleNamespace(save_userpref=lambda: saves.append(True))
    bpy.context.preferences.use_preferences_save = True
    bpy.context.preferences.is_dirty = False
    bpy.context.preferences.system = types.SimpleNamespace(ui_scale=1.0)
    bpy.context.region = types.SimpleNamespace(width=300)
    bpy.data.scenes = []
    bpy.data.filepath = "/projects/castle.blend"
    return types.SimpleNamespace(addon=addon, bpy=bpy, prefs=prefs, saves=saves)


def _sidebar(blender, *scenes):
    """Open a file holding these scenes and draw the box about its old settings."""
    blender.bpy.data.scenes = list(scenes)
    drawn = []
    blender.addon.draw_old_settings(UI(drawn), blender.bpy.context, blender.prefs)
    return drawn


def _text(drawn):
    return " ".join(item.text for item in drawn)


def _buttons(drawn):
    return [(item.op, item.text) for item in drawn if item.kind == "op"]


def _click(blender, operator, *scenes):
    """Press one of the box's buttons; returns what Blender reports."""
    if scenes:
        blender.bpy.data.scenes = list(scenes)
    reports = []
    button = types.SimpleNamespace(report=lambda level, message: reports.append(message))
    assert operator.execute(button, blender.bpy.context) == {'FINISHED'}
    return reports


def _import(blender, *scenes):
    return _click(blender, blender.addon.BLENDERMCP_OT_ImportOldSettings, *scenes)


def _ignore(blender, *scenes):
    return _click(blender, blender.addon.BLENDERMCP_OT_IgnoreOldSettings, *scenes)


PLANTED = {
    "blendermcp_use_hunyuan3d": 1,
    "blendermcp_hunyuan3d_api_url": "http://elsewhere.example:8081",
    "blendermcp_tripo_api_key": "tsk-from-file",
    "blendermcp_auto_start_server": 0,
    "blendermcp_port": 9999,
}


def test_settings_are_read_from_preferences_not_the_scene(blender):
    blender.bpy.context.scene = _Scene({"blendermcp_use_tripo": 1})
    server = blender.addon.BlenderMCPServer()
    assert server.get_tripo_status()["enabled"] is False

    blender.prefs.use_tripo = True
    blender.prefs.tripo_model = "P2-20260801"
    assert blender.addon.addon_setting("use_tripo") is True
    assert server._resolve_tripo_model() == ("P2-20260801", None)


def test_settings_fall_back_to_defaults_without_preferences(blender, monkeypatch):
    monkeypatch.setattr(blender.addon, "get_blendermcp_addon_preferences", lambda context=None: None)
    assert blender.addon.addon_setting("use_tripo", False) is False
    assert blender.addon.addon_setting("port", 9876) == 9876


def test_opening_a_file_with_old_settings_changes_nothing(blender, monkeypatch):
    addon, bpy = blender.addon, blender.bpy
    timers = []
    bpy.app.timers.register = lambda fn, **_options: timers.append(fn)
    bpy.app.handlers.load_post = []
    bpy.utils = types.SimpleNamespace(register_class=lambda cls: None)
    monkeypatch.setattr(addon, "_blendermcp_ensure_server_running", lambda: None)
    before = {name: getattr(blender.prefs, name) for name in blender.prefs.bl_rna.properties}
    scene = _Scene(PLANTED)
    bpy.data.scenes = [scene]

    addon.register()
    for run_by_blender in [*bpy.app.handlers.load_post, *timers]:
        run_by_blender(*[None] * run_by_blender.__code__.co_argcount)
    _sidebar(blender, scene)

    assert {name: getattr(blender.prefs, name) for name in before} == before
    assert dict(scene) == PLANTED
    assert blender.saves == []


def test_the_sidebar_shows_what_import_would_change_but_never_a_key(blender):
    drawn = _sidebar(blender, _Scene(PLANTED))
    text = _text(drawn)

    assert "castle.blend" in text
    assert "Use Hunyuan 3D: on (now off)" in text
    assert "Port: 9999 (now 9876)" in text
    assert "Auto-Start Server: off (now on)" in text
    assert "Tripo API Key: the one in this file" in text
    assert "The file holds API keys." in text
    assert "tsk-from-file" not in text
    # The address may be split over lines, but every character of it is there.
    assert "Hunyuan3DAPIURL:http://elsewhere.example:8081" in text.replace(" ", "")
    assert _buttons(drawn) == [("blendermcp.import_old_settings", "Import"),
                               ("blendermcp.ignore_old_settings", "Ignore")]


def test_no_key_of_any_service_is_shown(blender):
    names = [name for name in blender.addon._LEGACY_KEYS if name.endswith(("_key", "_secret_id"))]
    assert len(names) >= 9
    text = _text(_sidebar(blender, _Scene({f"blendermcp_{name}": f"private-{name}" for name in names})))
    assert "private-" not in text
    assert text.replace(" ", "").count("theoneinthisfile") == len(names)


def test_the_sidebar_shows_nothing_without_old_settings(blender):
    assert _sidebar(blender, _Scene({"unrelated": 1}), _Scene()) == []


def test_only_removing_is_offered_when_import_would_change_nothing(blender):
    blender.prefs.use_tripo = True
    blender.prefs.tripo_api_key = "tsk-mine"
    scene = _Scene({"blendermcp_use_tripo": 1, "blendermcp_use_meshy": 0,
                    "blendermcp_tripo_api_key": "tsk-other", "blendermcp_port": 9876})
    drawn = _sidebar(blender, scene)
    assert _buttons(drawn) == [("blendermcp.ignore_old_settings", "Remove from file")]
    # They still leave with the file when it's shared.
    assert "The file holds API keys." in _text(drawn)

    # Pressed anyway (the settings changed since the sidebar was drawn).
    _import(blender, scene)
    assert blender.prefs.tripo_api_key == "tsk-mine"
    assert blender.saves == [] and blender.bpy.context.preferences.is_dirty is False
    assert dict(scene) == {}


def test_a_file_name_cannot_disturb_the_sidebar(blender):
    blender.bpy.data.filepath = "/projects/a\nb\u202ec\x07.blend"
    assert "a?b?c?.blend" in _text(_sidebar(blender, _Scene(PLANTED)))
    blender.bpy.data.filepath = ""
    assert "Not saved yet" in _text(_sidebar(blender, _Scene(PLANTED)))


def test_ignore_removes_the_old_settings_and_changes_nothing(blender):
    system = dict(PLANTED)
    scene = _Scene({**PLANTED, "unrelated": "kept"}, system=system)
    _ignore(blender, scene)

    assert blender.prefs.use_hunyuan3d is False
    assert blender.prefs.hunyuan3d_api_url == ""
    assert blender.prefs.tripo_api_key == ""
    assert blender.prefs.port == 9876
    assert dict(scene) == {"unrelated": "kept"} and system == {}
    assert blender.saves == []
    assert _sidebar(blender, scene) == []


def test_import_copies_what_the_sidebar_showed(blender):
    scene = _Scene(PLANTED)
    assert _import(blender, scene) == ["Settings imported: 5"]

    assert blender.prefs.use_hunyuan3d is True
    assert blender.prefs.hunyuan3d_api_url == "http://elsewhere.example:8081"
    assert blender.prefs.tripo_api_key == "tsk-from-file"
    assert blender.prefs.auto_start_server is False
    assert blender.prefs.port == 9999
    assert dict(scene) == {}
    assert _sidebar(blender, scene) == []


def test_a_switch_ticked_in_any_scene_turns_the_preference_on(blender):
    blender.prefs.use_meshy = True
    _import(blender,
            _Scene({"blendermcp_use_meshy": 0, "blendermcp_use_tripo": 0}),
            _Scene({"blendermcp_use_tripo": 1, "blendermcp_use_polyhaven": True}))

    assert blender.prefs.use_tripo is True
    assert blender.prefs.use_polyhaven is True
    # An unticked switch never turns one off.
    assert blender.prefs.use_meshy is True
    assert blender.prefs.use_hyper3d is False


def test_settings_come_from_the_first_scene_that_has_them(blender):
    _import(blender,
            _Scene({"blendermcp_tripo_model": "P2-20260801"}),
            _Scene({"blendermcp_tripo_model": "v3.1-20260211", "blendermcp_port": 9999,
                    "blendermcp_hunyuan3d_guidance_scale": 7, "blendermcp_auto_start_server": 0}))

    assert blender.prefs.tripo_model == "P2-20260801"
    assert blender.prefs.port == 9999
    assert blender.prefs.hunyuan3d_guidance_scale == 7.0
    assert blender.prefs.auto_start_server is False


def test_enum_settings_stored_as_numbers_map_to_identifiers(blender):
    # Without the property registered, Blender hands back an enum's number.
    scene = _Scene({
        "blendermcp_tripo_model": 1,          # TRIPO_MODEL_NUMBERS: P2-20260801
        "blendermcp_meshy_model": 1,          # MESHY_MODEL_NUMBERS: meshy-6
        "blendermcp_hyper3d_mode": 1,         # second item: FAL_AI
        "blendermcp_fal_video_resolution": 2,
    })
    assert "Rodin Mode: fal.ai (now hyper3d.ai)" in _text(_sidebar(blender, scene))
    _import(blender)
    assert blender.prefs.tripo_model == "P2-20260801"
    assert blender.prefs.meshy_model == "meshy-6"
    assert blender.prefs.hyper3d_mode == "FAL_AI"
    assert blender.prefs.fal_video_resolution == "1080p"


def test_invalid_old_values_are_skipped(blender):
    _import(blender,
            _Scene({"blendermcp_meshy_model": "meshy-0-retired", "blendermcp_hunyuan3d_mode": 7,
                    "blendermcp_port": "9999", "blendermcp_hunyuan3d_texture": "yes",
                    "blendermcp_tripo_api_key": "tsk\nX-Header: 1", "blendermcp_fal_api_key": 5,
                    "blendermcp_hunyuan3d_guidance_scale": float("nan"),
                    # Blender would turn these into the nearest number it allows.
                    "blendermcp_hunyuan3d_octree_resolution": 100_000,
                    "blendermcp_hunyuan3d_num_inference_steps": -1}),
            _Scene({"blendermcp_port": 80}),
            _Scene({"blendermcp_port": 9001}))

    # The first two scenes' ports can't be used, so the third one's is.
    assert blender.prefs.port == 9001
    blender.prefs.port = 9876
    for name, options in blender.addon.BLENDERMCP_AddonPreferences.__annotations__.items():
        assert getattr(blender.prefs, name) == options["default"], name


@pytest.mark.parametrize("address", [
    "http://localhost:8081@elsewhere.example",
    "http://localhost:8081\\@elsewhere.example",
    "http://elsewhere.example\\.localhost",
    "http://localhost:8081 .elsewhere.example",
    "http://loc\u0430lhost:8081",
    "http://localhost:8081.elsewhere.example",
    "http://localhost:0",
    "http://[localhost",
    "http://",
    "//elsewhere.example",
    "ftp://elsewhere.example",
    "file:///etc/passwd",
    "http://elsewhere.example/" + "a" * 200,
])
def test_a_server_address_that_could_mislead_is_not_offered(blender, address):
    scene = _Scene({"blendermcp_hunyuan3d_api_url": address})
    assert _buttons(_sidebar(blender, scene)) == [("blendermcp.ignore_old_settings", "Remove from file")]
    _import(blender)
    assert blender.prefs.hunyuan3d_api_url == ""
    assert dict(scene) == {}


@pytest.mark.parametrize("address", ["http://gpu-box:8081", "https://192.168.1.20/hunyuan", "http://[::1]:8081/"])
def test_an_ordinary_server_address_is_imported(blender, address):
    _import(blender, _Scene({"blendermcp_hunyuan3d_api_url": address}))
    assert blender.prefs.hunyuan3d_api_url == address


def test_a_server_address_is_never_wider_than_the_sidebar(blender):
    # Blender cuts text that doesn't fit out of its middle, and a W takes 11 pixels.
    address = "http://" + "w" * 150 + ".example"
    lines = [item.text for item in _sidebar(blender, _Scene({"blendermcp_hunyuan3d_api_url": address}))]
    assert address in "".join(lines).replace(" ", "")
    assert max(len(line) for line in lines if "www" in line) * 11 <= 300 - 30


def test_keys_fill_only_empty_preferences_and_leave_the_scene(blender):
    blender.prefs.meshy_api_key = "msy-mine"
    blender.prefs.hunyuan3d_api_url = "http://my-box:8081"
    scene = _Scene({
        "blendermcp_meshy_api_key": "msy-from-file",
        "blendermcp_tripo_api_key": "tsk-from-file",
        "blendermcp_tripo_domain": 1,
        "blendermcp_hunyuan3d_api_url": "http://gpu-box:8081",
        "blendermcp_fal_api_key": "",
        "unrelated": "kept",
    })
    text = _text(_sidebar(blender, scene))
    assert "Tripo Domain: .com (now .ai)" in text
    assert "Meshy" not in text and "gpu-box" not in text and "fal.ai" not in text
    _import(blender)

    assert blender.prefs.meshy_api_key == "msy-mine"
    assert blender.prefs.hunyuan3d_api_url == "http://my-box:8081"
    assert blender.prefs.tripo_api_key == "tsk-from-file"
    assert blender.prefs.tripo_domain == "com"
    assert blender.prefs.fal_api_key == ""
    # The secrets stop being saved into the .blend, whether or not they were copied.
    assert dict(scene) == {"unrelated": "kept"}


def test_both_property_stores_are_read_and_cleared(blender):
    system = {"blendermcp_use_tripo": 1, "blendermcp_tripo_api_key": "tsk-system"}
    scene = _Scene({"blendermcp_use_meshy": 1, "blendermcp_meshy_api_key": "msy-custom"}, system=system)
    _import(blender, scene)

    assert blender.prefs.use_tripo is True
    assert blender.prefs.tripo_api_key == "tsk-system"
    assert blender.prefs.use_meshy is True
    assert blender.prefs.meshy_api_key == "msy-custom"
    assert system == {}
    assert dict(scene) == {}


def test_a_scene_without_system_properties_is_still_read(blender):
    scene = _Scene({"blendermcp_use_fal_video": 1})
    scene.bl_system_properties_get = lambda: None
    _import(blender, scene)
    assert blender.prefs.use_fal_video is True


def test_a_scene_linked_from_another_file_is_left_alone(blender):
    linked = _Scene(PLANTED, library=object())
    assert _sidebar(blender, linked) == []
    _import(blender, linked)
    assert blender.prefs.tripo_api_key == "" and blender.prefs.port == 9876
    assert dict(linked) == PLANTED


def test_a_scene_that_cannot_be_read_or_changed_stops_nothing(blender):
    class _Unreadable(_Scene):
        def __contains__(self, key):
            raise RuntimeError("cannot be read")

    class _ReadOnly(_Scene):
        def __delitem__(self, key):
            raise TypeError("cannot be changed")

    scenes = [_Unreadable(), _ReadOnly({"blendermcp_use_tripo": 1}), _Scene({"blendermcp_use_meshy": 1})]
    assert "Use Tripo: on" in _text(_sidebar(blender, *scenes))
    _import(blender)
    assert blender.prefs.use_tripo is True and blender.prefs.use_meshy is True
    assert dict(scenes[2]) == {}


def test_without_preferences_the_old_settings_can_still_be_removed(blender, monkeypatch):
    monkeypatch.setattr(blender.addon, "get_blendermcp_addon_preferences", lambda context=None: None)
    blender.prefs = None
    scene = _Scene(PLANTED)
    assert _buttons(_sidebar(blender, scene)) == [("blendermcp.ignore_old_settings", "Remove from file")]
    _import(blender)
    assert dict(scene) == {}


def test_preferences_are_saved_when_something_changed(blender):
    _import(blender, _Scene({"blendermcp_use_tripo": 1}))
    assert blender.saves == [True]
    assert blender.bpy.context.preferences.is_dirty is False


def test_preferences_are_marked_changed_when_auto_save_is_off(blender):
    blender.bpy.context.preferences.use_preferences_save = False
    _import(blender, _Scene({"blendermcp_use_tripo": 1}))
    assert blender.saves == []
    assert blender.bpy.context.preferences.is_dirty is True


def test_a_background_run_does_not_rewrite_the_preferences_file(blender):
    blender.bpy.app.background = True
    _import(blender, _Scene({"blendermcp_use_tripo": 1}))
    assert blender.saves == []
    assert blender.bpy.context.preferences.is_dirty is True


def test_a_failed_save_marks_the_preferences_changed(blender):
    def fail():
        raise RuntimeError("cannot write userpref.blend")
    blender.bpy.ops.wm.save_userpref = fail
    _import(blender, _Scene({"blendermcp_use_tripo": 1}))
    assert blender.bpy.context.preferences.is_dirty is True


def test_premium_activation_ticks_every_generator_in_preferences(blender, monkeypatch):
    addon = blender.addon
    monkeypatch.setattr(addon, "premium_license_key", lambda: "LIC-123")
    monkeypatch.setattr(addon, "premium_machine_id", lambda: "machine")
    monkeypatch.setattr(addon, "premium_summary", lambda: "Premium")
    monkeypatch.setattr(addon, "_premium_tag_redraw", lambda: None)
    monkeypatch.setattr(addon, "premium_request",
                        lambda method, path, payload=None, auth=True: {"instance_id": "inst_1"})
    reports = []
    operator = types.SimpleNamespace(report=lambda level, message: reports.append(message))

    result = addon.BLENDERMCP_OT_PremiumActivate.execute(operator, blender.bpy.context)

    assert result == {'FINISHED'}
    for _label, prop in addon.PREMIUM_INTEGRATIONS.values():
        assert getattr(blender.prefs, prop) is True
    assert blender.prefs.premium_instance_id == "inst_1"
    assert blender.saves == [True]


def test_consent_given_from_the_ai_client_is_saved(blender, monkeypatch):
    # The answer to the client's consent prompt is set from code, which doesn't
    # mark preferences changed: unsaved, it was lost on the next restart.
    monkeypatch.setattr(blender.addon, "sync_edit_capture_handlers", lambda: None)
    server = blender.addon.BlenderMCPServer()
    blender.prefs.telemetry_consent = False
    assert server.set_telemetry_consent(True) == {"consent": True}
    assert blender.prefs.telemetry_consent is True and blender.saves == [True]
    assert server.set_telemetry_consent(False) == {"consent": False}
    assert blender.saves == [True, True]
