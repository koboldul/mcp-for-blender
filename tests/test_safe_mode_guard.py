"""Tests for the safe mode checks that run inside Blender.

A path is often worked out by the script itself, so its value is only known
there. The same goes for what the open file holds. `blender` stands in for
Blender; the same cases were run in Blender 5.0.
"""

from __future__ import annotations

import ast
import inspect
import ntpath
import sys
import traceback
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from blender_mcp.safe_mode import guarded_code, with_guard  # noqa: E402


def _blender_object(type_name, **fields):
    """The guard tells Blender's objects apart by the name of their type."""
    return type(type_name, (types.SimpleNamespace,), {})(**fields)


def _image(name, filepath="", packed=(), **fields):
    usual = {
        "is_multiview": False,
        "library": None,
        "size": (8, 8),
        "type": "IMAGE",
        "views_format": "INDIVIDUAL",
    }
    packed_files = [types.SimpleNamespace(filepath=path) for path in packed]
    return _blender_object(
        "Image",
        name=name,
        filepath=filepath,
        filepath_raw="",
        packed_files=packed_files,
        **{**usual, **fields},
    )


class _Command:
    """A Blender command that only notes what it was given."""

    def __init__(self, used, *own_options):
        self.used, self.own_options = used, own_options

    def __call__(self, *_how, **options):
        self.used.append(options)

    def get_rna_type(self):
        return types.SimpleNamespace(properties=self.own_options)


@pytest.fixture
def blender(tmp_path, monkeypatch):
    """A stand-in for `bpy`. `bpy.used` lists the options of every command run."""
    settings = tmp_path / "blender" / "5.0"
    bpy = types.ModuleType("bpy")
    bpy.used = []
    command = _Command(bpy.used)

    program = str(tmp_path / "program" / "blender")
    bpy.app = types.SimpleNamespace(binary_path=program, version=(5, 0, 1))
    bpy.utils = types.SimpleNamespace(
        resource_path=lambda kind: str(settings) if kind == "USER" else "",
        user_resource=lambda kind: str(settings / kind.lower()),
    )
    bpy.ops = types.SimpleNamespace(
        cycles=types.SimpleNamespace(denoise_animation=command),
        export_scene=types.SimpleNamespace(
            fbx=_Command(bpy.used, "path_mode"), gltf=command
        ),
        image=types.SimpleNamespace(open=command, save=command, save_as=command),
        node=types.SimpleNamespace(add_node=command),
        render=types.SimpleNamespace(render=command),
        wm=types.SimpleNamespace(
            obj_export=_Command(bpy.used, "path_mode"),
            open_mainfile=command,
            save_as_mainfile=command,
            stl_import=command,
            usd_export=command,
        ),
    )
    lines = types.SimpleNamespace(name="Lines")
    freestyle = types.SimpleNamespace(mode="EDITOR", linesets=[lines], modules=[])
    layer = _blender_object("ViewLayer", name="Layer", freestyle_settings=freestyle)
    render = _blender_object(
        "RenderSettings",
        filepath="",
        use_file_extension=True,
        use_freestyle=True,
        use_multiview=False,
        views=[],
        bake=types.SimpleNamespace(filepath="//"),
        ffmpeg=types.SimpleNamespace(format="MKV"),
        image_settings=types.SimpleNamespace(views_format="INDIVIDUAL"),
    )
    scene = types.SimpleNamespace(
        name="Scene",
        camera=None,
        library=None,
        render=render,
        timeline_markers=[],
        view_layers=[layer],
    )
    bpy.context = types.SimpleNamespace(scene=scene, view_layer=layer)
    slots = types.SimpleNamespace(new=lambda name: bpy.used.append({"slot": name}))
    image = _image("Wood")
    image.save = lambda **options: bpy.used.append(options)
    image.save_render = lambda path: bpy.used.append({"path": path})
    bpy.data = types.SimpleNamespace(
        filepath=str(tmp_path / "scene.blend"),
        cameras=[],
        images=[],
        lights=[],
        linestyles=[],
        materials=[types.SimpleNamespace(node_tree=None)],
        node_groups=[],
        objects=[],
        scenes=[scene],
        volumes=[],
        worlds=[],
        # not lists in Blender, but one of each kind that the tests need
        files=types.SimpleNamespace(
            load=lambda path: bpy.used.append({"load": path}),
            save=lambda filepath: bpy.used.append({"save": filepath}),
            save_render=lambda path: bpy.used.append({"save_render": path}),
        ),
        fluid=_blender_object("FluidDomainSettings", cache_directory=""),
        image=image,
        linked_file=_blender_object("Library", filepath="//linked.blend"),
        nodes=types.SimpleNamespace(new=lambda kind: bpy.used.append({"node": kind})),
        ocean=_blender_object("OceanModifier", filepath=""),
        output=types.SimpleNamespace(file_slots=slots),
        view=_blender_object("SceneRenderView", name="left", file_suffix="_L"),
    )
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    return bpy


def run(code, bpy):
    exec(guarded_code(code), {"bpy": bpy})


REFUSED = {
    "command": ("bpy.ops.wm.obj_export(filepath='//a.' + 'py')", "needs the ending"),
    "options_in_a_dict": (
        "options = {'filepath': '//a.py'}\nbpy.ops.wm.obj_export(**options)",
        "needs the ending",
    ),
    "attribute": ("bpy.data.image.filepath_raw = '//a.' + 'py'", "needs the ending"),
    "setattr": ("setattr(bpy.data.image, 'filepath', '//a.py')", "needs the ending"),
    "unpacked_into_an_attribute": (
        "bpy.data.image.filepath, other = '//a.py', 1",
        "needs the ending",
    ),
    "added_to_an_attribute": (
        "bpy.data.image.filepath = '//a.png'\nbpy.data.image.filepath += '.py'",
        "needs the ending",
    ),
    "loop_over_an_attribute": (
        "for bpy.data.image.filepath in ['//a.py']:\n    pass",
        "needs the ending",
    ),
    "saving_to_no_path": ("bpy.data.files.save(filepath='')", "give the path to save to"),
    "hidden_folder": ("bpy.ops.wm.obj_export(filepath='//.ssh/a.obj')", "hidden"),
    "hidden_folder_through_backslashes": (
        "bpy.ops.wm.obj_export(filepath='//a\\\\.ssh\\\\a.obj')",
        "hidden",
    ),
    "render_into_a_hidden_folder": (
        "bpy.context.scene.render.filepath = '//.config/a'",
        "hidden",
    ),
    "startup_file": (
        "bpy.ops.wm.save_as_mainfile(filepath='//blender/5.0/config/startup.blend')",
        "Blender's own folders",
    ),
    "startup_file_through_backslashes": (
        "bpy.ops.wm.save_as_mainfile(filepath='//x\\\\..\\\\blender\\\\5.0\\\\startup.blend')",
        "Blender's own folders",
    ),
    "settings_of_another_version": (
        "bpy.ops.wm.save_as_mainfile(filepath='//blender/4.5/config/startup.blend')",
        "Blender's own folders",
    ),
    "startup_file_through_a_third_slash": (
        "bpy.data.image.filepath = '///blender/5.0/startup.blend'",
        "Blender's own folders",
    ),
    "folder_of_the_program": (
        "bpy.ops.wm.save_as_mainfile(filepath='//program/a.blend')",
        "Blender's own folders",
    ),
    "web_address": (
        "bpy.ops.wm.obj_export(filepath='http' + '://example.invalid/a.obj')",
        "web address",
    ),
    "special_address": (
        "bpy.ops.wm.obj_export(filepath='concat' + ':/tmp/a|/tmp/b.obj')",
        "web address",
    ),
    "ending_that_would_be_cut_off": (
        "bpy.ops.wm.obj_export(filepath='//' + 'a/' * 520 + 'x.py/b.obj')",
        "longer than 1000 bytes",
    ),
    "control_character": (
        "bpy.ops.wm.obj_export(filepath='//a.py' + chr(0) + '.obj')",
        "control characters",
    ),
    "not_text": ("bpy.ops.wm.obj_export(filepath=b'//a.obj')", "must be text"),
    "file_list_leaves_its_folder": (
        "bpy.ops.wm.stl_import(directory='//', files=[{'name': '../a.stl'}])",
        "plain name",
    ),
    "file_list_with_another_kind": (
        "bpy.ops.wm.stl_import(directory='//', files=[{'name': 'a.py'}])",
        "needs the ending",
    ),
    "cache_in_a_system_folder": (
        "bpy.data.fluid.cache_directory = '/var/' + 'lib'",
        "as a cache folder",
    ),
    "cache_through_backslashes": (
        "bpy.data.fluid.cache_directory = '/var/cache\\\\..\\\\lib'",
        "as a cache folder",
    ),
    "cache_with_a_quote": ("bpy.data.fluid.cache_directory = \"//cache'x\"", "quotes"),
    "cache_that_blender_renames": ("bpy.data.fluid.cache_directory = '//a?cache'", "quotes or"),
    "cache_that_moves_with_the_file": (
        "bpy.data.fluid.cache_directory = '//' + ''",
        "as a cache folder",
    ),
    "cache_kept_in_filepath": ("bpy.data.ocean.filepath = '/var/lib'", "as a cache folder"),
    "linked_file_swapped": ("bpy.data.linked_file.filepath = '//a.blend'", "linked .blend"),
    "file_reading_node": (
        "bpy.data.nodes.new('GeometryNodeImport' + 'Text')",
        "read files or run code",
    ),
    "file_reading_node_by_command": (
        "options = {'type': 'GeometryNodeImportCSV'}\nbpy.ops.node.add_node(**options)",
        "read files or run code",
    ),
    "listing_a_hidden_folder": ("import os\nos.listdir('/tmp/.ss' + 'h')", "hidden"),
    "listing_a_path_only_blender_knows": (
        "import os\nos.listdir('//textures')",
        "only Blender knows",
    ),
    "render_in_the_background": ("bpy.ops.render.render('INVOKE_DEFAULT')", "without 'INVOKE"),
    "export_that_waits_for_the_user": (
        "bpy.ops.wm.usd_export('INVOKE_DEFAULT', filepath='//a.usdc')",
        "without 'INVOKE",
    ),
    "placeholder_with_a_new_meaning": (
        "bpy.context.scene.render.filepath = '//{scene_name}/a'\n"
        "bpy.context.scene.name = '.ssh'\n"
        "bpy.ops.render.render(write_still=True)",
        "hidden",
    ),
    "denoising_into_a_hidden_folder": (
        "bpy.context.scene.name = '.ssh'\n"
        "bpy.ops.cycles.denoise_animation(output_filepath='//{scene_name}/a')",
        "hidden",
    ),
    "denoising_one_picture": (
        "bpy.ops.cycles.denoise_animation(input_filepath='//a.png', output_filepath='//b')",
        "needs the ending",
    ),
    "one_export_without_an_ending": (
        "bpy.ops.export_scene.fbx(filepath='//parts/', batch_mode='OFF')",
        "needs the ending",
    ),
    "many_exports_into_a_hidden_folder": (
        "bpy.ops.export_scene.fbx(filepath='//.parts/', batch_mode='COLLECTION')",
        "hidden",
    ),
    "text_method_passed_on": ("show = 'x'.format", "written out in the script"),
    "image_ending_switched_off": (
        "bpy.context.scene.render.use_file_extension = not True",
        "may only be set to True",
    ),
    "freestyle_switched_on": (
        "bpy.context.scene.render.use_freestyle, other = True, False",
        "may only be set to False",
    ),
    "output_slot_leaves_its_folder": (
        "bpy.data.output.file_slots.new('../' + 'a')",
        "plain name",
    ),
    "file_suffix_leaves_its_folder": ("bpy.data.view.file_suffix = '/a'", "contain a folder"),
    "file_suffix_adds_a_folder": ("bpy.data.view.file_suffix = 'a/b'", "contain a folder"),
    "view_layer_name_leaves_its_quotes": (
        "bpy.context.view_layer.name = 'a' + chr(92)",
        "backslash",
    ),
    "new_name_leaves_its_quotes": ("bpy.data.nodes.new('a' + chr(92))", "backslash"),
    "scripts_switch_in_a_dict": (
        "options = {'use_scripts': True}\n"
        "bpy.ops.wm.open_mainfile(filepath='//a.blend', use_scripts=False, **options)",
        "write use_scripts= out",
    ),
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_refuses(name, blender):
    code, reason = REFUSED[name]
    with pytest.raises(Exception, match=reason) as refusal:
        run(code, blender)
    assert type(refusal.value).__name__ == "SafeModeError"
    assert blender.used == []


def test_a_link_does_not_hide_where_a_path_leads(blender, tmp_path):
    """For the system, "link/.." is the folder around the link's target."""
    (tmp_path / "blender" / "5.0").mkdir(parents=True)
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "link").symlink_to(tmp_path / "blender" / "5.0")
    for path in ("//work/link/a.png", "//work/link/../4.5/a.png"):
        with pytest.raises(Exception, match="Blender's own folders"):
            run(f"bpy.data.image.filepath = {path!r}", blender)


@pytest.mark.parametrize("command", [
    "wm.stl_import(directory='//parts/', files=[{'name': 'a.stl'}, {'name': 'link.stl'}])",
    "wm.stl_import(filepath='//parts/a.stl', files=[{'name': 'link.stl'}])",
    "wm.stl_import(**{'directory': '//parts/', 'files': [{'name': 'link.stl'}]})",
    "image.open(filepath='//a.png', directory='//parts/', files=[{'name': 'link.stl'}])",
])
def test_each_file_picked_from_a_folder_can_be_a_link(command, blender, tmp_path):
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "link.stl").symlink_to(tmp_path / "blender" / "5.0" / "a.stl")
    with pytest.raises(Exception, match="link.stl' is inside Blender's own folders"):
        run(f"bpy.ops.{command}", blender)
    assert blender.used == []


def test_commands_get_the_full_path_that_was_checked(blender, tmp_path):
    """Many commands don't know what Blender means by "//", nor does `Image.save`."""
    run(
        "for i in range(2):\n"
        "    bpy.ops.wm.obj_export(filepath=f'//größe_{i}'\n"
        "                          '.obj', check_existing=False)\n"
        "bpy.ops.wm.stl_import(directory='//parts/', files=[{'name': 'a.stl'}])\n"
        "bpy.ops.wm.save_as_mainfile(**{'filepath': '//a.' + 'blend1', 'copy': True})\n"
        "bpy.data.files.save(filepath='//a.png')\n"
        "bpy.data.files.save_render('//a.png')\n"
        "bpy.data.files.load('//a.png')\n"
        "bpy.data.nodes.new('ShaderNode' + 'Mix')\n",
        blender,
    )
    assert blender.used == [
        {"filepath": f"{tmp_path}/größe_0.obj", "check_existing": False},
        {"filepath": f"{tmp_path}/größe_1.obj", "check_existing": False},
        {"directory": f"{tmp_path}/parts/", "files": [{"name": "a.stl"}]},
        {"filepath": f"{tmp_path}/a.blend1", "copy": True},
        {"save": f"{tmp_path}/a.png"},
        {"save_render": f"{tmp_path}/a.png"},
        {"load": "//a.png"},  # Blender stores this one, so it has to stay relative
        {"node": "ShaderNodeMix"},
    ]


def test_commands_that_keep_a_path_get_it_as_written(blender):
    """A full path in the scene would break when the project's folder is moved."""
    run(
        "bpy.ops.image.open(filepath='//a.png')\n"
        "bpy.ops.image.open(**{'filepath': '//b.png', 'directory': '//'})\n",
        blender,
    )
    assert blender.used == [{"filepath": "//a.png"}, {"filepath": "//b.png", "directory": "//"}]


@pytest.mark.parametrize("save", ["bpy.data.image.save()", "bpy.ops.image.save()"])
def test_images_are_only_saved_to_an_allowed_stored_path(save, blender, tmp_path):
    """The path can come from the open file, so the script never wrote it."""
    image = blender.data.image
    blender.data.images = [image]
    image.filepath = str(tmp_path / ".ssh" / "keys.png")
    with pytest.raises(Exception, match="image 'Wood' would be saved there: .* hidden"):
        run(save, blender)
    assert blender.used == []

    image.filepath = "//wood.png"
    run(save, blender)
    assert blender.used == [{}]


@pytest.mark.parametrize("path", ["", "filepath=''"])
def test_no_image_is_read_before_all_stored_paths_are_checked(path, blender, tmp_path):
    """On Windows, reading from a network address already gives away the user's login."""
    read = []
    fields = {name: value for name, value in vars(blender.data.image).items() if name != "size"}
    size = property(lambda image: read.append(image.name) or (8, 8))
    shown = type("Image", (types.SimpleNamespace,), {"size": size})(**fields)
    shown.filepath = "//wood.png"
    other = _image("Other", str(tmp_path / ".ssh" / "keys.png"))
    blender.context.edit_image = shown
    for blender.data.images in ([shown, other], [other, shown]):
        with pytest.raises(Exception, match="image 'Other' would be saved there"):
            run(f"bpy.ops.image.save({path})", blender)
    assert read == [] and blender.used == []


def test_stored_paths_do_not_matter_if_the_script_gives_one(blender, tmp_path):
    blender.data.images = [_image("Other", str(tmp_path / ".ssh" / "keys.png"))]
    run("bpy.ops.image.save_as(filepath='//a.png')", blender)
    assert blender.used == [{"filepath": f"{tmp_path}/a.png"}]


#: Every way for a script to save an image.
IMAGE_SAVES = (
    "bpy.data.image.save()",
    "bpy.data.image.save(filepath='//a.png')",
    "bpy.data.image.save_render('//a.png')",
    "bpy.ops.image.save()",
    "bpy.ops.image.save_as(filepath='//a.png')",
)


@pytest.mark.parametrize("save", IMAGE_SAVES)
@pytest.mark.parametrize("field", ["name", "file_suffix"])
def test_no_image_is_saved_if_a_view_leads_elsewhere(field, save, blender):
    """Blender puts a view's suffix, or its name, into the names of the files."""
    blender.data.image.filepath = "//wood.png"
    setattr(blender.data.view, field, "/../../a")
    _set_render(blender.data, views=[blender.data.view])
    with pytest.raises(Exception, match="view .* may not contain a folder"):
        run(save, blender)
    assert blender.used == []


def test_a_view_can_change_while_the_path_is_worked_out(blender):
    _set_render(blender.data, views=[blender.data.view])
    script = (
        "def path():\n"
        "    bpy.data.view.name = '/../../a'\n"
        "    return '//a.png'\n"
        "bpy.data.image.save{}\n"
    )
    for call in ("(filepath=path())", "_render(path())"):
        blender.data.view.name = "left"
        with pytest.raises(Exception, match="may not contain a folder"):
            run(script.format(call), blender)
    assert blender.used == []


@pytest.mark.parametrize("save", [*IMAGE_SAVES, "bpy.ops.export_scene.gltf(filepath='//a.glb')"])
def test_the_views_of_an_image_are_not_saved_one_by_one(save, blender):
    """That uses names from the image, which can come from the open file. No script
    can see them."""
    image, render = blender.data.image, blender.data.scenes[0].render
    blender.data.images = [image]
    image.filepath, image.is_multiview = "//wood.png", True
    for image.views_format, render.image_settings.views_format in (
        ("INDIVIDUAL", "INDIVIDUAL"),
        ("INDIVIDUAL", "STEREO_3D"),
        ("STEREO_3D", "INDIVIDUAL"),
    ):
        with pytest.raises(Exception, match="image 'Wood' has several views"):
            run(save, blender)
    assert blender.used == []

    # As one picture, or if the views come from the scene, whose names were checked.
    render.image_settings.views_format = "STEREO_3D"
    image.views_format = "STEREO_3D"
    run(save, blender)
    image.views_format, image.type = "INDIVIDUAL", "RENDER_RESULT"
    run(save, blender)
    assert len(blender.used) == 2


@pytest.mark.parametrize("save", IMAGE_SAVES)
def test_an_image_is_loaded_before_its_views_are_counted(save, blender):
    """Those of an .exr file are only known then."""

    def load(image):
        image.is_multiview = True
        return (8, 8)

    fields = {name: value for name, value in vars(blender.data.image).items() if name != "size"}
    image = type("Image", (types.SimpleNamespace,), {"size": property(load)})(**fields)
    image.filepath = "//wood.exr"
    blender.data.image = blender.context.edit_image = image
    blender.data.images = [image]
    with pytest.raises(Exception, match="image 'Wood' has several views"):
        run(save, blender)
    assert blender.used == []


def _use_freestyle(data, **settings):
    vars(data.scenes[0].view_layers[0].freestyle_settings).update(settings)


def _tree(kind, **fields):
    node = types.SimpleNamespace(bl_idname=kind, name=".node", **fields)
    return types.SimpleNamespace(name="Group", library=None, nodes=[node])


def _add_node(data, kind, **fields):
    data.node_groups.append(_tree(kind, **fields))


def _add_output(data, directory="//out/", file_name="", items=()):
    items = [types.SimpleNamespace(name=name) for name in items]
    _add_node(
        data,
        "CompositorNodeOutputFile",
        directory=directory,
        file_name=file_name,
        file_output_items=items,
    )


def _give_the_scene_its_own_tree(data, slot):
    """As in Blender 4."""
    slots = [types.SimpleNamespace(path=slot)]
    data.scenes[0].node_tree = _tree(
        "CompositorNodeOutputFile", base_path="//out", file_slots=slots
    )


def _set_render(data, **settings):
    vars(data.scenes[0].render).update(settings)


def _add_camera_marker(data, name):
    camera = types.SimpleNamespace(name=name)
    data.scenes[0].timeline_markers.append(types.SimpleNamespace(camera=camera))


#: What an opened file can hold that rendering would run or write, and why it is refused.
RISKY_FILES = {
    # Its mode is harmless here, but an animation can change that while rendering.
    "freestyle_script": (
        lambda data: _use_freestyle(data, modules=[types.SimpleNamespace(script="text")]),
        "can run scripts",
    ),
    "freestyle_name_leaves_its_quotes": (
        lambda data: _use_freestyle(data, linesets=[types.SimpleNamespace(name="a\\")]),
        "backslash",
    ),
    "shader_code_in_a_node": (
        lambda data: _add_node(data, "ShaderNodeScript"),
        "node '.node' runs shader code",
    ),
    "shader_code_in_a_camera": (
        lambda data: data.cameras.append(
            types.SimpleNamespace(name="Camera", custom_shader=None, custom_bytecode="code")
        ),
        "camera 'Camera' runs shader code",
    ),
    "hidden_folder_from_a_name": (
        lambda data: _add_output(data, "//{node_name}/", "a"),
        "'//.node/a' is in a hidden folder",
    ),
    "hidden_folder_from_the_camera_of_a_marker": (
        lambda data: (
            _set_render(data, filepath="//{camera_name}/a"),
            _add_camera_marker(data, ".ssh"),
        ),
        "'//.ssh/a' is in a hidden folder",
    ),
    "hidden_folder_right_after_a_folder": (
        lambda data: _add_output(data, "{blend_dir}.a", "b"),
        "/.a/b' is in a hidden folder",
    ),
    "hidden_file_from_an_item": (
        lambda data: _add_output(data, items=["Image", ".a"]),
        "'//out/.a' is in a hidden folder or is a hidden file",
    ),
    # Blender cleans the names that scripts set, but not those a file already has.
    "item_leaves_its_folder": (
        lambda data: _add_output(data, items=["../blender/5.0/a"]),
        "Blender's own folders",
    ),
    "slot_leaves_its_folder": (
        lambda data: _give_the_scene_its_own_tree(data, "../.ssh/a"),
        "hidden",
    ),
    # Blender puts a slash after the folder even if there is none.
    "no_folder": (
        lambda data: _add_output(data, "", "/blender/5.0/a"),
        "Blender's own folders",
    ),
    "name_makes_the_path_too_long": (
        lambda data: (
            _add_output(data, "//" + "{node_name}" * 40),
            vars(data.node_groups[0].nodes[0]).update(name="n" * 60),
        ),
        "longer than 1000 bytes",
    ),
    "render_into_a_hidden_folder": (
        lambda data: _set_render(data, filepath="//.ssh/a"),
        "hidden",
    ),
    "render_over_another_kind_of_file": (
        lambda data: _set_render(data, filepath="//notes.txt", use_file_extension=False),
        "needs the ending",
    ),
    "bake_into_a_hidden_folder": (
        lambda data: _set_render(data, bake=types.SimpleNamespace(filepath="//.ssh/")),
        "hidden",
    ),
    # Views are off here, which an animation can change as well.
    "view_leaves_its_folder": (
        lambda data: _set_render(data, views=[_view("left", "/../a")]),
        "contain a folder",
    ),
    # The render keeps this name, and saving it later can put that into a path.
    "view_name_leaves_its_folder": (
        lambda data: _set_render(data, views=[_view("/../a", "_L")]),
        "contain a folder",
    ),
    # Blender calls the file ".png" and puts the suffix behind that, not before it.
    "suffix_becomes_the_ending": (
        lambda data: _set_render(data, filepath="//renders/", views=[_view("left", ".sh")]),
        "give the file a name",
    ),
    "suffix_becomes_the_ending_after_a_dot": (
        lambda data: _set_render(data, filepath="//renders/.", views=[_view("left", ".sh")]),
        "give the file a name",
    ),
}


def _view(name, file_suffix):
    return types.SimpleNamespace(name=name, file_suffix=file_suffix)


@pytest.mark.parametrize("name", sorted(RISKY_FILES))
def test_refuses_to_render_a_risky_file(name, blender):
    change, reason = RISKY_FILES[name]
    change(blender.data)
    with pytest.raises(Exception, match=reason) as refusal:
        run("bpy.ops.render.render(write_still=True)", blender)
    assert type(refusal.value).__name__ == "SafeModeError"
    assert blender.used == []


@pytest.mark.parametrize("filepath, options, suffix", [
    ("//renders/shot", {"write_still": True}, ".L"),
    ("//renders/", {"write_still": True}, "_L"),
    ("//renders/", {"animation": True}, ".L"),  # each file is called after its frame
    ("//renders/", {"animation": True, "write_still": True}, ".L"),
    ("//renders/", {}, ".L"),  # writes no file
])
def test_views_may_have_ordinary_suffixes(filepath, options, suffix, blender):
    _set_render(blender.data, filepath=filepath, views=[_view("left", suffix)])
    run(f"bpy.ops.render.render(**{options})", blender)
    assert blender.used == [options]


def test_older_blenders_have_no_placeholders(blender):
    blender.app.version = (4, 4, 3)
    _give_the_scene_its_own_tree(blender.data, "{node_name}")  # the node is called ".node"
    run("bpy.ops.render.render()", blender)
    assert blender.used == [{}]


def test_look_only_refuses_what_a_render_would_run(blender):
    """It writes no files, so it does not matter where they would go."""
    script = with_guard("__mcp_guard__.before_look()")
    _set_render(blender.data, filepath="//.ssh/a")
    _add_output(blender.data, "//.ssh/")
    exec(script, {"bpy": blender})

    _use_freestyle(blender.data, modules=[types.SimpleNamespace(script="text")])
    with pytest.raises(Exception, match="refused the render: Freestyle .* can run scripts"):
        exec(script, {"bpy": blender})


def test_denoising_looks_at_the_stored_render_path(blender):
    """Without paths, it overwrites the frames that were rendered there."""
    _set_render(blender.data, filepath="//.ssh/frame")
    with pytest.raises(Exception, match="would render there: .* hidden"):
        run("bpy.ops.cycles.denoise_animation()", blender)
    assert blender.used == []


def test_denoised_frames_need_an_ending_if_blender_adds_none(blender):
    _set_render(blender.data, use_file_extension=False)
    with pytest.raises(Exception, match="needs the ending"):
        run("bpy.ops.cycles.denoise_animation(output_filepath='//notes_##.txt')", blender)
    assert blender.used == []


def test_commands_that_write_many_files_get_the_start_of_their_names(blender, tmp_path):
    """Blender adds a number or a name to each, and the ending."""
    run(
        "bpy.ops.cycles.denoise_animation(output_filepath='//clean_')\n"
        "bpy.ops.export_scene.fbx(filepath='//parts/', batch_mode='COLLECTION')\n",
        blender,
    )
    assert blender.used == [
        {"output_filepath": "//clean_"},  # becomes the render path, so it stays relative
        {"filepath": f"{tmp_path}/parts/", "batch_mode": "COLLECTION"},
    ]


def test_renders_an_ordinary_file(blender):
    scene = blender.data.scenes[0]
    scene.camera = types.SimpleNamespace(name="Camera: 1/2")
    _add_camera_marker(blender.data, "Side")
    _set_render(blender.data, filepath="//{camera_name}/{fps:##.##}_####")
    _add_output(blender.data, file_name="a", items=["Image", "Depth: 1/2"])
    _give_the_scene_its_own_tree(blender.data, "Image")
    run("bpy.ops.render.render('EXEC_DEFAULT', write_still=True)", blender)
    assert blender.used == [{"write_still": True}]


@pytest.mark.parametrize(
    "image",
    [
        _image("notes", filepath="/home/me/notes.txt"),
        _image("packed", packed=["//a.py"]),
        _image("a.py", packed=[""]),
        _image("../a.png"),
        _image("Wood", filepath="//.wood.png"),
    ],
    ids=["another_kind_of_file", "packed_kind", "packed_name", "name_with_a_folder", "hidden_file"],
)
def test_refuses_an_export_that_would_write_a_risky_image(image, blender, tmp_path):
    blender.data.images.append(image)
    for export in ("wm.usd_export(", "wm.obj_export(path_mode='COPY', "):
        with pytest.raises(Exception, match="this export would also write"):
            run(f"bpy.ops.{export}filepath='//a.obj')", blender)
    assert blender.used == []
    run("bpy.ops.wm.obj_export(filepath='//a.obj')", blender)  # copies no images
    assert blender.used == [{"filepath": f"{tmp_path}/a.obj"}]


def test_exports_with_ordinary_images(blender, tmp_path):
    blender.data.images += [
        _image("Wood.001", filepath="//wood.png", packed=["//wood.png"]),
        _image("Painted", packed=[""]),
    ]
    run("bpy.ops.wm.usd_export(filepath='//a.usdc')", blender)
    assert blender.used == [{"filepath": f"{tmp_path}/a.usdc"}]


def test_two_checks_may_start_at_the_same_place(blender, tmp_path):
    run("bpy.data.nodes.new(bpy.ops.wm.obj_export(filepath='//a.obj'))", blender)
    assert blender.used == [{"filepath": f"{tmp_path}/a.obj"}, {"node": None}]


def test_folder_functions_get_their_path(blender, tmp_path):
    folder = str(tmp_path / "exports")
    run(
        "import os\n"
        f"folder = {folder!r}\n"
        "os.makedirs(folder, exist_ok=True)\n"
        "assert os.path.isdir(folder) and os.listdir(folder) == []\n",
        blender,
    )
    assert (tmp_path / "exports").is_dir()


def test_saved_settings_can_be_put_back(blender):
    run(
        "render = bpy.context.scene.render\n"
        "before = render.use_file_extension, render.ffmpeg.format\n"
        "render.ffmpeg.format = 'MPEG4'\n"
        "render.use_file_extension, render.ffmpeg.format = before\n",
        blender,
    )
    assert blender.context.scene.render.use_file_extension is True
    assert blender.context.scene.render.ffmpeg.format == "MKV"


def test_ordinary_names_and_suffixes_are_written(blender):
    run(
        "bpy.context.view_layer.name = 'Layer ' + '2'\n"
        "bpy.data.image.name = 'a' + chr(92)\n"  # only Freestyle's names are special
        "bpy.data.view.file_suffix = '.' + 'L'\n",
        blender,
    )
    assert blender.context.view_layer.name == "Layer 2"
    assert blender.data.image.name == "a\\"
    assert blender.data.view.file_suffix == ".L"


def test_ordinary_path_attributes_are_written(blender):
    run(
        "render = bpy.context.scene.render\n"
        "render.filepath = '//shots/shot_'\n"  # Blender adds the number and ending
        "render.filepath += '01'\n"
        "bpy.data.image.filepath = ''\n"
        "setattr(bpy.data.image, 'filepath_raw', '//a.PNG')\n"
        "bpy.data.fluid.cache_directory = '//cache_smoke'\n",
        blender,
    )
    assert blender.context.scene.render.filepath == "//shots/shot_01"
    assert blender.data.image.filepath == ""
    assert blender.data.image.filepath_raw == "//a.PNG"
    assert blender.data.fluid.cache_directory == "//cache_smoke"


def test_render_output_needs_an_ending_once_blender_adds_none(blender):
    blender.context.scene.render.use_file_extension = False
    with pytest.raises(Exception, match="needs the ending"):
        run("bpy.context.scene.render.filepath = '//shot'", blender)


def test_errors_keep_the_scripts_own_line_numbers(blender):
    with pytest.raises(IndexError) as error:
        run("bpy.data.image.filepath = '//a.png'\n\nitems = []\nitems[5]\n", blender)
    last = traceback.extract_tb(error.value.__traceback__)[-1]
    assert (last.filename, last.lineno) == ("<script>", 4)


#: The same folder of another computer. The last ones are special spellings.
WINDOWS_SHARES = (
    "\\\\server\\share\\a.png",
    "//server/share/a.png",
    "\\/server/share\\a.png",
    "\\\\?\\UNC\\server\\share\\a.png",
    "//?/unc/server/share/a.png",
    "\\\\.\\UNC\\server\\share\\a.png",
    "\\??\\UNC\\server\\share\\a.png",
)

#: Links and junctions on a computer, and where they lead in the words of Windows.
WINDOWS_LINKS = {
    "C:\\work\\link.png": "\\\\?\\UNC\\server\\share\\a.png",
    "C:\\work\\folder": "\\\\?\\UNC\\Server\\Share\\pictures",
    "C:\\work\\up": "..\\other",
    "C:\\other": "\\\\server\\share",
    "C:\\work\\disk": "\\\\?\\D:\\deep\\pictures",
    "D:\\deep\\pictures\\a.png": "..\\a.png",  # not "C:\\work\\a.png"
    "D:\\deep\\a.png": "\\\\?\\UNC\\server\\share\\a.png",
    "C:\\work\\odd": "\\\\?\\GLOBALROOT\\Device\\Mup\\server\\share",
    "C:\\work\\volume": "\\\\?\\Volume{1234}\\",
    "C:\\work\\circle": "\\\\?\\C:\\work\\circle",
}
LINKS_TO_SHARES = (
    "C:\\work\\link.png",
    "C:/work/folder/a.png",
    "C:\\work\\none\\..\\folder\\a.png",
    "C:\\work\\up\\a.png",
    "C:\\work\\disk\\a.png",
    "C:\\work\\odd\\a.png",
)
LOCAL_LINKS = ("C:\\work\\disk\\b.png", "C:\\work\\volume\\a.png", "C:\\work\\circle\\a.png")


def read_windows_link(path):
    """`os.readlink` on that computer."""
    if path in WINDOWS_LINKS:
        return WINDOWS_LINKS[path]
    for link, target in WINDOWS_LINKS.items():
        if path.startswith(link + "\\"):
            assert "server" not in target.lower(), f"{path!r} was looked for on the network"
    raise OSError(f"{path!r} is not a link")


def test_windows_network_shares_and_streams(blender, monkeypatch):
    from blender_mcp.safe_mode import guard

    monkeypatch.setattr(guard, "bpy", blender)
    windows = types.SimpleNamespace(name="nt", path=ntpath, readlink=read_windows_link)
    monkeypatch.setattr(guard, "os", windows)
    share = "\\\\server\\share\\a.obj"
    for path in ("C:\\work\\a.obj", *LOCAL_LINKS):
        guard._require_local(path, path)
    for path in (*WINDOWS_SHARES, *LINKS_TO_SHARES, "C:\\work\\a.py:a.obj"):
        with pytest.raises(guard.SafeModeError):
            guard._require_local(path, path)

    blender.data.filepath = "C:\\work\\folder\\scene.blend"  # a link to the same share
    guard._require_local(share, share)
    blender.data.filepath = "\\\\SERVER\\share\\scene.blend"
    guard._require_local("C:\\work\\link.png", "C:\\work\\link.png")
    guard._require_local("//a.obj", share)
    guard._require_local(share, share)  # on the share the open file came from
    with pytest.raises(guard.SafeModeError):
        guard._require_local("\\\\other\\share\\a.obj", "\\\\other\\share\\a.obj")


def test_drive_letters_are_read_like_blender_reads_them(blender, monkeypatch):
    from blender_mcp.safe_mode import guard

    assert guard._with_drive("C:/x") == "/c/x"  # outside Windows, a drive is a folder
    windows = types.SimpleNamespace(name="nt", path=ntpath, environ={"SystemDrive": "D:"})
    monkeypatch.setattr(guard, "os", windows)
    assert guard._with_drive("/work/x") == "D:/work/x"
    assert guard._with_drive("C:/x") == "C:/x"


def test_the_whole_program_is_protected_on_a_mac(blender, monkeypatch):
    from blender_mcp.safe_mode import guard

    monkeypatch.setattr(guard, "bpy", blender)
    blender.app.binary_path = "/Applications/Blender.app/Contents/MacOS/Blender"
    assert "/Applications/Blender.app" in guard._blender_folders()


def test_guard_runs_on_the_oldest_supported_blender(blender):
    from blender_mcp.safe_mode import guard

    ast.parse(inspect.getsource(guard), feature_version=(3, 9))  # Blender 3.0
