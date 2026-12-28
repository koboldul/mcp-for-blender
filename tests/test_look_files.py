"""`look` is a read-only tool: it must not write the files a scene is set up to save,
and safe mode must stop it from running code that an opened file holds.

With several views (stereo), Blender saves a picture as several files, whose names are
partly stored in the open file. So these scripts must always end up with one file.

These tests run the package's own scripts against a stand-in for Blender. The same cases
were run in Blender 5.0.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import sys
import traceback
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from mcp.types import CallToolResult

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from blender_mcp import blender_scripts, server  # noqa: E402
from blender_mcp.safe_mode import SAFE_MODE_ENV  # noqa: E402


class _Vector(list):
    length = 0.0

    def __add__(self, other):
        return _Vector(a + b for a, b in zip(self, other))

    def __sub__(self, other):
        return _Vector(a - b for a, b in zip(self, other))

    def __truediv__(self, number):
        return _Vector(a / number for a in self)


class _ImageSettings:
    """What a scene saves its pictures as. As in Blender, a setting limits those after it."""

    def __init__(self, media_type, file_format, color_depth, views_format):
        vars(self).update(
            media_type=media_type,
            file_format=file_format,
            color_mode="RGB",
            color_depth=color_depth,
            views_format=views_format,
        )

    def choices(self, name):
        is_exr = self.file_format == "OPEN_EXR"
        return {
            "media_type": ["IMAGE", "VIDEO"],
            "file_format": ["PNG", "OPEN_EXR"] if self.media_type == "IMAGE" else ["FFMPEG"],
            "color_mode": ["RGB", "RGBA"],
            "color_depth": ["16", "32"] if is_exr else ["8", "16"],
            "views_format": ["INDIVIDUAL", "STEREO_3D", *(["MULTIVIEW"] if is_exr else [])],
        }[name]

    def __setattr__(self, name, value):
        if value not in self.choices(name):
            raise TypeError(f"enum {value!r} not found")
        vars(self)[name] = value
        for later in vars(self):
            if vars(self)[later] not in self.choices(later):
                vars(self)[later] = self.choices(later)[0]


class _Image(types.SimpleNamespace):
    """An image that saves its views the way Blender does."""

    def __init__(self, name, views=("",), **fields):
        usual = {"type": "IMAGE", "is_float": False, "size": (8, 8), "views_format": "INDIVIDUAL"}
        super().__init__(name=name, views=views, **{**usual, **fields})

    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        if name == "use_multiview" and not value:
            self.views = ("",)

    is_multiview = property(lambda self: self.views != ("",))

    def copy(self):
        return _Image(**vars(self))

    def save(self):
        self._save(self.filepath_raw, self.views_format)

    def save_render(self, path, scene):
        is_render = self.type == "RENDER_RESULT"
        self._save(path, (self if is_render else scene.render.image_settings).views_format)

    def _save(self, path, views_format):
        suffixes = self.views
        if views_format == "STEREO_3D":
            if self.views != ("left", "right"):
                raise RuntimeError("did not write, no left and right view")
            suffixes = ("",)
        for suffix in suffixes:
            Path(path.replace(".png", suffix + ".png")).write_bytes(b"picture")
        if len(suffixes) > 1:
            raise RuntimeError("could not be saved")


class _Images(list):
    def get(self, name):
        return next((image for image in self if image.name == name), None)

    def load(self, path, check_existing):
        assert Path(path).is_file()
        self.append(_Image(path))
        return self[-1]


class _Views(list):
    active_index = 0


class _RenderSettings(types.SimpleNamespace):
    def __setattr__(self, name, value):
        if name == "views_format" and value == "STEREO_3D":
            self.views.active_index = min(self.views.active_index, 1)
        super().__setattr__(name, value)


class StandInBlender:
    """The connection to a stand-in for Blender, which runs code like the add-on does."""

    def __init__(self):
        self.renders = []  # what the settings were at each render
        self.outputs = [
            types.SimpleNamespace(bl_idname="CompositorNodeOutputFile", name=name, mute=False)
            for name in ("Shared", "Own")
        ]
        self.scenes = [self._scene(), self._scene()]
        self.scenes[1].node_tree = types.SimpleNamespace(nodes=[self.outputs[1]])
        view = types.SimpleNamespace(view_perspective="CAMERA")
        window = types.SimpleNamespace(type="WINDOW", width=64, height=64)
        space = types.SimpleNamespace(
            region_3d=view, shading=types.SimpleNamespace(), overlay=types.SimpleNamespace()
        )
        area = types.SimpleNamespace(
            type="VIEW_3D", spaces=types.SimpleNamespace(active=space), regions=[window]
        )

        self.bpy = MagicMock()  # its lists are empty unless they are given here
        self.bpy.app.binary_path = "/usr/bin/blender"
        self.bpy.utils.resource_path.return_value = ""
        self.bpy.utils.user_resource.return_value = ""
        self.bpy.context.scene = self.scenes[0]
        self.bpy.context.screen.areas = [area]
        self.bpy.data.scenes = self.scenes
        self.bpy.data.node_groups = [types.SimpleNamespace(nodes=[self.outputs[0]])]
        self.bpy.data.images = _Images()
        self.bpy.ops.render.render = self.bpy.ops.render.opengl = self._render
        self.modules = {
            "bpy": self.bpy,
            "gpu": MagicMock(),
            "mathutils": types.SimpleNamespace(Vector=_Vector, Matrix=None),
            "numpy": MagicMock(),
        }

    @staticmethod
    def _scene():
        freestyle = types.SimpleNamespace(modules=[], linesets=[])
        render = _RenderSettings(
            engine="BLENDER_WORKBENCH",
            ffmpeg=types.SimpleNamespace(),
            fps=24,
            fps_base=1.0,
            image_settings=_ImageSettings("IMAGE", "PNG", "8", "INDIVIDUAL"),
            pixel_aspect_x=1.0,
            pixel_aspect_y=1.0,
            resolution_x=64,
            resolution_y=64,
            use_freestyle=True,
            use_multiview=True,
            use_render_cache=True,
            views=_Views(),
            views_format="STEREO_3D",
        )
        return types.SimpleNamespace(
            name="Scene",
            camera="Camera",
            frame_current=1,
            frame_end=48,
            frame_start=1,
            node_tree=None,
            objects=[],
            render=render,
            view_layers=[types.SimpleNamespace(name="Layer", freestyle_settings=freestyle)],
        )

    def writes_files(self):
        caches = [scene.render.use_render_cache for scene in self.scenes]
        return [not node.mute for node in self.outputs] + caches

    def _render(self, **options):
        self.renders.append((options, self.writes_files()))
        render = self.scenes[0].render
        owners = [*self.bpy.data.images, render.image_settings]
        self.rendered_as = (render.use_multiview, *(owner.views_format for owner in owners))
        used = [view for view in render.views if view.use]
        if render.views_format == "STEREO_3D":
            used = [view for view in used if view.name in ("left", "right")]
        self.views_if_stereo_returns = len(used)
        self.suffixes = {view.file_suffix for view in render.views}
        raise RuntimeError("stop here")

    def send_command(self, _command, params, read_only=False):
        printed = io.StringIO()
        try:
            with patch.dict(sys.modules, self.modules), contextlib.redirect_stdout(printed):
                exec(params["code"], {"bpy": self.bpy})
        except Exception as error:
            report = {
                "exception_type": type(error).__name__,
                "message": str(error),
                "traceback": traceback.format_exc(),
            }
            raise Exception(f"Communication error with Blender: {json.dumps(report)}") from None
        return {"executed": True, "result": printed.getvalue()}


@pytest.fixture(autouse=True)
def blender_temp_folder(tmp_path):
    return tmp_path


@pytest.fixture
def blender(monkeypatch, blender_temp_folder):
    connection = StandInBlender()
    connection.bpy.app.tempdir = str(blender_temp_folder)
    monkeypatch.delenv(SAFE_MODE_ENV, raising=False)
    monkeypatch.setattr(server, "get_blender_connection", lambda: connection)
    plain_viewport = lambda *_a, **_k: CallToolResult(content=[])  # noqa: E731
    monkeypatch.setattr(server, "_viewport_screenshot", plain_viewport)
    return connection


def _look(**arguments):
    result = asyncio.run(server.look(None, **arguments))
    return " ".join(getattr(content, "text", "") for content in result.content)


@pytest.mark.parametrize("safe_mode", ["1", "0"])
def test_a_quick_render_writes_none_of_the_scenes_files(blender, monkeypatch, safe_mode):
    monkeypatch.setenv(SAFE_MODE_ENV, safe_mode)
    before = blender.writes_files()
    assert "stop here" in _look()
    assert blender.renders == [({"write_still": False}, [False] * 4)]
    assert blender.writes_files() == before == [True] * 4


def test_no_render_if_an_output_cannot_be_switched_off(blender):
    fixed = type("Node", (), {"mute": property(lambda _self: False)})()
    fixed.bl_idname, fixed.name = "CompositorNodeOutputFile", "Linked"
    blender.outputs[0] = fixed
    blender.bpy.data.node_groups[0].nodes = [fixed]
    assert "save the files of the node 'Linked'" in _look()
    assert blender.renders == []


def test_no_render_if_the_render_cache_cannot_be_switched_off(blender):
    always_on = {"use_render_cache": property(lambda _self: True)}
    fields = vars(blender.scenes[1].render)
    blender.scenes[1].render = type("Render", (types.SimpleNamespace,), always_on)(**fields)
    assert "save the render cache of the scene 'Scene'" in _look()
    assert blender.renders == []


#: The output settings of a scene, some of which can't be put back in any order.
OUTPUTS = [
    ("IMAGE", "PNG", "16", "STEREO_3D"),
    ("IMAGE", "OPEN_EXR", "32", "MULTIVIEW"),
    ("VIDEO", "FFMPEG", "8", "INDIVIDUAL"),
]


@pytest.mark.parametrize("output", OUTPUTS)
@pytest.mark.parametrize(
    "script, arguments, rendered_as",
    [
        # As STEREO_3D, Blender wouldn't save a picture that has only one view.
        (
            "LOOK",
            {"mode": "viewport", "shading": "rendered"},
            (False, "INDIVIDUAL", "INDIVIDUAL"),
        ),
        ("CONTROL_VIDEO", {"max_seconds": 15}, (False,)),
    ],
)
def test_a_stereo_scene_is_rendered_as_one_picture(
    script, arguments, rendered_as, output, blender, tmp_path
):
    render = blender.scenes[0].render
    render.image_settings = _ImageSettings(*output)
    result = _Image("Render Result", type="RENDER_RESULT", views_format="STEREO_3D")
    result.render_slots = MagicMock()
    blender.bpy.data.images.append(result)

    arguments = {**arguments, "directory": str(tmp_path)}
    with pytest.raises(Exception, match="stop here"):
        server._run_script(getattr(blender_scripts, script), arguments)
    assert blender.rendered_as[: len(rendered_as)] == rendered_as
    assert render.use_multiview is True and result.views_format == "STEREO_3D"
    assert vars(render.image_settings) == vars(_ImageSettings(*output))


@pytest.mark.parametrize("views_format", ["STEREO_3D", "MULTIVIEW"])
@pytest.mark.parametrize("names", [("left", "right", "third"), ("Camera", "Other", "third")])
@pytest.mark.parametrize(
    "script, arguments, views_on",
    [
        # Blender then makes one picture that belongs to no view.
        ("LOOK", {"mode": "viewport", "shading": "rendered"}, 0),
        # Here it crashes unless exactly one view is on.
        ("CONTROL_VIDEO", {"max_seconds": 15}, 1),
    ],
)
def test_one_picture_even_if_an_animation_switches_stereo_on_again(
    script, arguments, views_on, names, views_format, blender, tmp_path
):
    views = [{"name": name, "use": True, "file_suffix": "/planted"} for name in names]
    render = blender.scenes[0].render
    render.views.extend(types.SimpleNamespace(**view) for view in views)
    render.views_format, render.views.active_index = views_format, 2

    arguments = {**arguments, "directory": str(tmp_path)}
    with pytest.raises(Exception, match="stop here"):
        server._run_script(getattr(blender_scripts, script), arguments)
    assert blender.views_if_stereo_returns == views_on
    assert blender.suffixes == {""}  # any other could make Blender pick another camera
    assert [vars(view) for view in render.views] == views
    assert (render.views_format, render.views.active_index) == (views_format, 2)


@pytest.mark.parametrize("output", OUTPUTS)
@pytest.mark.parametrize("kind", ["byte", "float", "render"])
@pytest.mark.parametrize("views", [("",), ("left", "right"), ("left", "/planted")])
def test_an_image_is_shown_without_leaving_files_behind(
    views, kind, output, blender, tmp_path
):
    """Blender would save a name such as "/planted" to another folder, if there is one."""
    settings = blender.scenes[0].render.image_settings = _ImageSettings(*output)
    image = _Image("Wood", views, is_float=kind == "float")
    if kind == "render":
        image.type = "RENDER_RESULT"
    images = blender.bpy.data.images
    images.append(image)

    seen = _look(image="Wood")
    if views == ("left", "/planted") and kind != "byte":
        assert "Couldn't read 'Wood': its views can't be shown as one picture" in seen
    else:
        assert "8x8" in seen
    assert list(tmp_path.iterdir()) == []
    assert images == [image] and image.views == views and image.views_format == "INDIVIDUAL"
    assert vars(settings) == vars(_ImageSettings(*output))


def test_a_file_that_runs_code_gets_the_plain_viewport(blender, monkeypatch):
    freestyle = blender.scenes[1].view_layers[0].freestyle_settings
    freestyle.modules.append(types.SimpleNamespace(script="text"))
    seen = _look()
    assert "safe mode refused the render: Freestyle in scene 'Scene' can run scripts" in seen
    assert "so this is the plain viewport" in seen and "raceback" not in seen
    assert blender.renders == []

    monkeypatch.setenv(SAFE_MODE_ENV, "0")
    _look()
    assert len(blender.renders) == 1
