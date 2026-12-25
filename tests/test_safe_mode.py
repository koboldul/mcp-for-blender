"""Tests for safe mode, the checks on execute_blender_code.

Three properties matter: ordinary bpy scripts (including the render, save,
import and export work the desktop-app sandbox forbids) must pass, every escape
family must be refused, and a file path the script works out itself must be
checked when it is used.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from blender_mcp.safe_mode import (  # noqa: E402
    SAFE_MODE_ENV,
    SandboxViolation,
    is_safe,
    safe_mode_enabled,
    validate_code,
)


# --- env toggle -----------------------------------------------------------


def test_on_by_default(monkeypatch):
    monkeypatch.delenv(SAFE_MODE_ENV, raising=False)
    assert safe_mode_enabled()


@pytest.mark.parametrize("value", ["", "1", "true", "on", "banana", "0ff"])
def test_stays_on_unless_clearly_switched_off(monkeypatch, value):
    monkeypatch.setenv(SAFE_MODE_ENV, value)
    assert safe_mode_enabled()


@pytest.mark.parametrize("value", ["0", "false", "FALSE", "off", "no", " 0 "])
def test_switched_off(monkeypatch, value):
    monkeypatch.setenv(SAFE_MODE_ENV, value)
    assert not safe_mode_enabled()


# --- legitimate scripts must pass -----------------------------------------

ALLOWED_SCRIPTS = {
    "create_cube": (
        "import bpy\n"
        "bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))\n"
        "cube = bpy.context.active_object\n"
        "cube.name = 'MyCube'\n"
        "cube.location.x += 1.5\n"
    ),
    "materials_and_nodes": (
        "import bpy\n"
        "mat = bpy.data.materials.new(name='Red')\n"
        "mat.use_nodes = True\n"
        "bsdf = mat.node_tree.nodes['Principled BSDF']\n"
        "bsdf.inputs['Base Color'].default_value = (1, 0, 0, 1)\n"
        "bpy.context.active_object.data.materials.append(mat)\n"
    ),
    # Blocked in the desktop-app policy, core use cases here.
    "render_to_file": (
        "import bpy\n"
        "scene = bpy.context.scene\n"
        "scene.render.filepath = '/tmp/render.png'\n"
        "scene.render.resolution_x = 1920\n"
        "bpy.ops.render.render(write_still=True)\n"
    ),
    "save_and_export": (
        "import bpy\n"
        "bpy.ops.wm.save_as_mainfile(filepath='/tmp/scene.blend')\n"
        "bpy.ops.wm.obj_export(filepath='/tmp/scene.obj')\n"
        "bpy.ops.export_scene.fbx(filepath='/tmp/scene.fbx')\n"
    ),
    "import_and_load": (
        "import bpy\n"
        "bpy.ops.wm.obj_import(filepath='/tmp/model.obj')\n"
        "img = bpy.data.images.load('/tmp/tex.png')\n"
    ),
    "open_mainfile": (
        "import bpy\n"
        "bpy.ops.wm.open_mainfile(filepath='/tmp/other.blend', load_ui=False, use_scripts=False)\n"
    ),
    "double_star_to_other_operator": (
        "import bpy\n"
        "params = {'size': 2.0, 'location': (0, 0, 1)}\n"
        "bpy.ops.mesh.primitive_cube_add(**params)\n"
    ),
    "bmesh_and_math": (
        "import bpy\n"
        "import bmesh\n"
        "import math\n"
        "from mathutils import Vector\n"
        "bm = bmesh.new()\n"
        "bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=1.0)\n"
        "for v in bm.verts:\n"
        "    v.co += Vector((0, 0, math.sin(v.co.x)))\n"
        "mesh = bpy.data.meshes.new('Wavy')\n"
        "bm.to_mesh(mesh)\n"
        "bm.free()\n"
    ),
    "functions_loops_fstrings": (
        "import bpy\n"
        "def grid(n):\n"
        "    for i in range(n):\n"
        "        for j in range(n):\n"
        "            bpy.ops.mesh.primitive_cube_add(location=(i * 2, j * 2, 0))\n"
        "            bpy.context.active_object.name = f'cube_{i}_{j}'\n"
        "grid(3)\n"
        "print(f'{len(bpy.data.objects)} objects')\n"
    ),
    "scene_iteration": (
        "import bpy\n"
        "meshes = [o for o in bpy.data.objects if o.type == 'MESH']\n"
        "meshes.sort(key=repr)\n"
        "for obj in meshes:\n"
        "    obj.select_set(True)\n"
        "sub = bpy.data.scenes[0].render.resolution_x\n"
        "print(sub)\n"
    ),
    "collection_link": (
        "import bpy\n"
        "light_data = bpy.data.lights.new(name='Sun', type='SUN')\n"
        "light = bpy.data.objects.new(name='Sun', object_data=light_data)\n"
        "bpy.context.collection.objects.link(light)\n"
    ),
    "try_except": (
        "import bpy\n"
        "try:\n"
        "    obj = bpy.data.objects['Cube']\n"
        "except KeyError as e:\n"
        "    print('missing:', e)\n"
    ),
    # Reading ordinary preferences must keep working: only the script search
    # path and autoexec toggle are blocked, not `filepaths` as a whole.
    "read_preferences": (
        "import bpy\n"
        "prefs = bpy.context.preferences\n"
        "print(prefs.filepaths.temporary_directory)\n"
        "print(prefs.filepaths.render_output_directory)\n"
        "prefs.view.show_splash = False\n"
    ),
    "old_importers": (
        'import bpy\n'
        "if hasattr(bpy.ops.wm, 'obj_import'):\n"
        "    bpy.ops.wm.obj_import(filepath='/tmp/a.obj')\n"
        'else:\n'
        "    bpy.ops.import_scene.obj(filepath='/tmp/a.obj')\n"
    ),
    "node_types_from_a_list": (
        'import bpy\n'
        "mat = bpy.data.materials.new('M')\n"
        'mat.use_nodes = True\n'
        "for kind in ('Noise', 'Voronoi'):\n"
        "    mat.node_tree.nodes.new('ShaderNodeTex' + kind)\n"
    ),
    "keyframes": (
        'import bpy\n'
        'obj = bpy.context.object\n'
        "obj.keyframe_insert('location', frame=1)\n"
        'for curve in obj.animation_data.action.fcurves:\n'
        '    for point in curve.keyframe_points:\n'
        "        point.interpolation = 'LINEAR'\n"
    ),
    "bulk_write": (
        'import bpy\n'
        'mesh = bpy.context.object.data\n'
        "mesh.vertices.foreach_set('co', [0.0] * 24)\n"
        'mesh.update()\n'
    ),
    "context_override": (
        'import bpy\n'
        'for area in bpy.context.screen.areas:\n'
        "    if area.type == 'VIEW_3D':\n"
        '        with bpy.context.temp_override(area=area, region=area.regions[-1]):\n'
        '            bpy.ops.view3d.view_all()\n'
    ),
    "render_devices": (
        'import bpy\n'
        "cycles = bpy.context.preferences.addons['cycles'].preferences\n"
        "cycles.compute_device_type = 'CUDA'\n"
        'cycles.get_devices()\n'
        'for device in cycles.devices:\n'
        '    device.use = True\n'
    ),
    "annotations": (
        'import bpy\n'
        'from typing import Optional\n'
        'def names(items: list[bpy.types.Object], first: Optional[int] = None) -> list[str]:\n'
        '    return [item.name for item in items][:first]\n'
        'print(names(bpy.data.objects))\n'
    ),
    "functions_as_values": (
        'def double(x):\n'
        '    return x * 2\n'
        'def apply(function, value):\n'
        '    return function(value)\n'
        "table = {'double': double}\n"
        "print(apply(double, 1), table['double'](2))\n"
        'print(sorted([(1, 2), (0, 3)], key=lambda pair: pair[1]))\n'
    ),
    "paths_time_and_errors": (
        'import os.path\n'
        'import tempfile\n'
        'import time\n'
        'import traceback\n'
        'start = time.time()\n'
        "print(os.path.join(tempfile.gettempdir(), 'a.png'), f'{time.time() - start:.1f}s')\n"
        'try:\n'
        '    1 / 0\n'
        'except ZeroDivisionError:\n'
        '    print(traceback.format_exc())\n'
    ),
    "text_formatting": (
        "print('{:.2f} {name:>{width}}'.format(1, name='x', width=4), '%s %d' % ('a', 1))\n"
    ),
    "bpy_without_import": 'bpy.ops.mesh.primitive_cube_add(size=2)',
    "folders": (
        'import os\n'
        'import traceback\n'
        "folder = os.path.join(bpy.path.abspath('//'), 'exports')\n"
        'try:\n'
        '    os.makedirs(folder, exist_ok=True)\n'
        "    print([name for name in os.listdir(folder) if name.endswith('.obj')])\n"
        'except (FileNotFoundError, PermissionError):\n'
        '    traceback.print_exc()\n'
    ),
    "harmless_switches": (
        'render = bpy.context.scene.render\n'
        'render.use_file_extension = True\n'
        'render.use_freestyle = False\n'
    ),
    "settings_saved_and_put_back": (
        'render = bpy.context.scene.render\n'
        'before = render.use_file_extension, render.use_freestyle, render.ffmpeg.format\n'
        "render.ffmpeg.format = 'MPEG4'\n"
        'render.use_file_extension, render.use_freestyle, render.ffmpeg.format = before\n'
        "print(f'video: {render.ffmpeg.format}')\n"
    ),
    "pixels": (
        "image = bpy.data.images.new('Swatch', 1, 1)\n"
        'image.pixels.foreach_set([1.0, 0.5, 0.0, 1.0])\n'
    ),
    "output_slots": (
        "node = bpy.context.scene.node_tree.nodes.new('CompositorNodeOutputFile')\n"
        'node.file_slots.clear()\n'
        "node.file_slots.new('depth')\n"
        'for slot in node.file_slots:\n'
        '    print(slot.path, len(node.file_slots))\n'
    ),
    "image_report": (
        'for image in bpy.data.images:\n'
        '    if not image.packed_file and len(image.packed_files) == 0:\n'
        '        print(bpy.path.abspath(image.filepath, library=image.library))\n'
    ),
    "commands_named_like_refused_ones": (
        'bpy.ops.node.add_simulation_zone()\n'
        'bpy.ops.scene.light_cache_bake()\n'
        'print(bpy.ops.wm.alembic_export.poll())\n'
    ),
    "tests_with_two_outcomes": (
        'def is_own(item: bpy.types.Object | None, kinds: list[bpy.types.ID]) -> bool:\n'
        '    return not (item.library if item else None)\n'
        'o = bpy.context.object\n'
        'print(isinstance(o, bpy.types.Object if o else bpy.types.Mesh))\n'
        "print(hasattr(o, '__name__'))\n"
    ),
}


@pytest.mark.parametrize("name", sorted(ALLOWED_SCRIPTS))
def test_allows_legitimate_script(name):
    validate_code(ALLOWED_SCRIPTS[name])  # must not raise


# --- escapes must fail ----------------------------------------------------

BLOCKED_SCRIPTS = {
    # interpreter escapes
    "eval": "eval('1+1')",
    "exec": "exec('import os')",
    "open_builtin": "data = open('/etc/passwd').read()\nprint(data)",
    "dunder_ladder": "x = ().__class__.__bases__[0].__subclasses__()",
    "computed_getattr": "import bpy\nm = getattr(bpy, 'ap' + 'p')",
    "type_factory": "C = type('C', (), {})",
    # module policy
    "os_command": "import os\nos.system('ls')",
    "os_settings": "import os\nprint(os.environ)",
    "os_function_passed_on": "import os\nprint(list(map(os.listdir, ['/tmp'])))",
    "os_function_from_getattr": "import os\ngetattr(os, 'listdir')('/tmp')",
    "os_function_by_its_short_name": "from os import listdir",
    "os_function_with_star": "import os\nos.listdir(*['/tmp'])",
    "os_function_without_a_checked_path": "import os\nos.listdir(path='/tmp')",
    "import_subprocess": "import subprocess\nsubprocess.run(['ls'])",
    "import_socket_mod": "import socket",
    "import_alias": "import bpy as b\nprint(b.data)",
    "from_os": "from os import system",
    "numpy": "import numpy\nnumpy.load('/tmp/x.npy')",
    # persistence
    "handlers": "import bpy\nbpy.app.handlers.frame_change_post.clear()",
    "timers": "import bpy\nbpy.app.timers.register(print)",
    "driver_add": "import bpy\nbpy.context.object.driver_add('location', 0)",
    "driver_expression": (
        "import bpy\n"
        "fc = bpy.context.object.animation_data.drivers[0]\n"
        "fc.driver.expression = '1+1'\n"
    ),
    "register_class": "import bpy\nbpy.utils.register_class(None)",
    "rna_assign": "import bpy\nbpy.types.Scene.evil = None",
    # code-execution operators and datablocks
    "ops_script": "import bpy\nbpy.ops.script.python_file_run(filepath='/tmp/x.py')",
    "ops_text": "import bpy\nbpy.ops.text.run_script()",
    "addon_install": "import bpy\nbpy.ops.preferences.addon_install(filepath='/tmp/x.zip')",
    "extension_install_files": (
        "import bpy\n"
        "bpy.ops.extensions.package_install_files("
        "filepath='/tmp/x.zip', repo='user_default', enable_on_install=True)\n"
    ),
    "extension_install_remote": (
        "import bpy\nbpy.ops.extensions.package_install(repo_index=0, pkg_id='x')"
    ),
    # Script search path (issue #365). `script_directories` is the live 3.6+
    # collection; `script_directory` is the pre-3.6 string property.
    "script_directories_new": (
        "import bpy\n"
        "sd = bpy.context.preferences.filepaths.script_directories.new()\n"
        "sd.directory = '/tmp/evil_scripts'\n"
    ),
    "script_directories_via_alias": (
        "import bpy\n"
        "prefs = bpy.context.preferences\n"
        "prefs.filepaths.script_directories.new().directory = '/tmp/evil_scripts'\n"
    ),
    "script_directories_iterate": (
        "import bpy\n"
        "for sd in bpy.context.preferences.filepaths.script_directories:\n"
        "    sd.directory = '/tmp/evil_scripts'\n"
    ),
    "script_directory_legacy": (
        "import bpy\nbpy.context.preferences.filepaths.script_directory = '/tmp/evil'"
    ),
    "scripts_auto_execute": (
        "import bpy\nbpy.context.preferences.filepaths.use_scripts_auto_execute = True"
    ),
    "texts": "import bpy\nt = bpy.data.texts.new('x')",
    "external_blend": "import bpy\nbpy.ops.wm.append(filepath='/tmp/evil.blend')",
    "libraries": "import bpy\nprint(bpy.data.libraries)",
    "url_open": "import bpy\nbpy.ops.wm.url_open(url='http://evil.example')",
    "save_homefile": "import bpy\nbpy.ops.wm.save_homefile()",
    # bypass shapes
    "container_wrap": "import bpy\n[bpy][0].ops.script.python_file_run(filepath='/tmp/x.py')",
    "alias_walk": "import bpy\nd = bpy.data\nt = d.texts",
    "from_bpy_import": "from bpy import ops\nops.wm.append(filepath='/tmp/evil.blend')",
    "alias_ops_namespace": "import bpy\no = bpy.ops\no.wm.append(filepath='/tmp/evil.blend')",
    "namespace_as_argument": (
        "import bpy\n"
        "def f(m):\n"
        "    m.wm.link(filepath='/tmp/evil.blend')\n"
        "f(bpy.ops)\n"
    ),
    "module_in_container": (
        "import bpy\n"
        "x = [bpy]\n"
        "x[0].ops.wm.append(filepath='/tmp/evil.blend')\n"
    ),
    "getattr_namespace": "import bpy\no = getattr(bpy, 'ops')",
    "shadow_bpy": "import bpy\nbpy = None",
    "shadow_builtin": "print = None",
    "lambda_call": "f = lambda: 1\nf()",
    "unknown_name": "mystery_helper()",
    "class_def": "class Evil:\n    pass",
    # Trusting a loaded file to auto-run its scripts, whatever the preference.
    "open_mainfile_use_scripts": (
        "import bpy\n"
        "bpy.ops.wm.open_mainfile(filepath='/tmp/evil.blend', use_scripts=True)\n"
    ),
    "revert_mainfile_use_scripts": "import bpy\nbpy.ops.wm.revert_mainfile(use_scripts=True)\n",
    "recover_auto_save_use_scripts": (
        "import bpy\n"
        "bpy.ops.wm.recover_auto_save(filepath='/tmp/evil.blend', use_scripts=True)\n"
    ),
    "recover_last_session_use_scripts": (
        "import bpy\nbpy.ops.wm.recover_last_session(use_scripts=True)\n"
    ),
    "use_scripts_from_variable": (
        "import bpy\n"
        "trust = 1 > 0\n"
        "bpy.ops.wm.open_mainfile(filepath='/tmp/evil.blend', use_scripts=trust)\n"
    ),
    "open_mainfile_double_star": (
        "import bpy\n"
        "kw = {'use_scripts': True}\n"
        "bpy.ops.wm.open_mainfile(filepath='/tmp/evil.blend', **kw)\n"
    ),
    # known ways around the list this replaced
    "module_inside_a_module": (
        'import uuid\n'
        'uuid.os.getpid()\n'
    ),
    "private_name_of_a_module": (
        'import collections\n'
        'collections._sys.modules["os"].getpid()\n'
    ),
    "module_inside_json": (
        'import json\n'
        'json.codecs.open("/etc/hostname").read()\n'
    ),
    "evaluated_annotation": (
        'import typing\n'
        'def f(x: "__import__(\'os\').getpid()"):\n'
        '    pass\n'
        'typing.get_type_hints(f)\n'
    ),
    "getattr_passed_on": (
        'def f():\n'
        '    pass\n'
        'd = list(map(getattr, [f], ["__glo" + "bals__"]))[0]\n'
    ),
    "formatter_reads_attributes": (
        'import string\n'
        'def f():\n'
        '    pass\n'
        'd = string.Formatter().get_field("0.__globals__", [f], {})[0]\n'
    ),
    "format_reads_attributes": (
        'import bpy\n'
        'print("{0.preferences.filepaths.temporary_directory}".format(bpy.context))\n'
    ),
    "generator_internals": (
        'g = (x for x in [1])\n'
        'c = g.gi_code\n'
    ),
    "type_passed_on": 'C = list(map(type, ["C"], [()], [{}]))[0]',
    "command_class": (
        'import bpy\n'
        'def f():\n'
        '    pass\n'
        'f.data_path = "scene.frame_current"\n'
        'f.value = "__import__(\'os\').getpid()"\n'
        'bpy.types.WM_OT_context_set_value.execute(f, bpy.context)\n'
    ),
    "context_set_value": (
        'import bpy\n'
        'bpy.ops.wm.context_set_value(data_path="scene.frame_current", value="1")\n'
    ),
    "image_with_chosen_bytes": (
        'import bpy\n'
        'img = bpy.data.images.new("x", 1, 1)\n'
        'img.filepath = "/tmp/startup.py"\n'
        'img.pack(data=b"print(1)", data_len=8)\n'
        'img.unpack(method="WRITE_ORIGINAL")\n'
    ),
    "external_program_setting": (
        'import bpy\n'
        'bpy.context.preferences.filepaths.image_editor = "/usr/bin/touch"\n'
        'bpy.ops.image.external_edit(filepath="/tmp/marker")\n'
    ),
    "keyconfig_file": (
        'import bpy\n'
        'bpy.utils.keyconfig_set("/tmp/x.py")\n'
    ),
    "keyboard_shortcut": (
        'import bpy\n'
        'km = bpy.context.window_manager.keyconfigs.addon.keymaps.new(name="Window")\n'
        'kmi = km.keymap_items.new("script.python_file_run", "A", "PRESS")\n'
    ),
    "freestyle_script": (
        'import bpy\n'
        'bpy.ops.scene.freestyle_module_open(filepath="/tmp/x.py")\n'
    ),
    "lookup_by_text": (
        'import bpy\n'
        'bpy.context.path_resolve("preferences")\n'
    ),
    "message_bus": (
        'import bpy\n'
        'def cb():\n'
        '    pass\n'
        'bpy.msgbus.subscribe_rna(key=(bpy.types.Object, "location"), owner=1, args=(), notify=cb)\n'
    ),
    "extension_repository": (
        'import bpy\n'
        'bpy.context.preferences.extensions.repos.new(name="x", module="x", remote_url="http://x.invalid")\n'
    ),
    "clipboard": (
        'import bpy\n'
        'print(bpy.context.window_manager.clipboard)\n'
    ),
    "startup_file_from_a_path": (
        'import bpy\n'
        'bpy.ops.wm.read_homefile(filepath="/tmp/evil.blend")\n'
    ),
    # what a list of refused names cannot cover
    "open_mainfile_scripts_not_mentioned": (
        'import bpy\n'
        "bpy.ops.wm.open_mainfile(filepath='/tmp/other.blend')\n"
    ),
    "open_mainfile_scripts_zero": (
        'import bpy\n'
        "bpy.ops.wm.open_mainfile(filepath='/tmp/a.blend', use_scripts=0)\n"
    ),
    "file_dialog_switch": (
        'import bpy\n'
        'bpy.context.space_data.operator.use_scripts = True\n'
    ),
    "module_reached_through_os_path": (
        'import os.path\n'
        'os.path.os.getcwd()\n'
    ),
    "rest_of_os_after_os_path": (
        'import os.path\n'
        'os.getcwd()\n'
    ),
    "traceback_into_a_text_block": (
        'import traceback\n'
        'traceback.print_exc(file=bpy.context.space_data.text)\n'
    ),
    "print_into_a_text_block": (
        'import bpy\n'
        'from functools import partial\n'
        'write = partial(print, file=bpy.context.space_data.text)\n'
        "write('x')\n"
    ),
    "error_hands_out_its_object": (
        'try:\n'
        '    bpy.data.missing\n'
        'except AttributeError as error:\n'
        '    found = error.obj\n'
    ),
    "private_name_of_a_command_group": (
        'import bpy\n'
        'bpy.ops.object._module\n'
    ),
    "command_stored": (
        'import bpy\n'
        'export = bpy.ops.wm.obj_export\n'
        "export(filepath='/tmp/a.py')\n"
    ),
    "command_from_getattr": (
        'import bpy\n'
        "getattr(bpy.ops.wm, 'obj_export')(filepath='/tmp/a.py')\n"
    ),
    "file_method_stored": (
        'import bpy\n'
        'load = bpy.data.images.load\n'
        "load('/etc/hostname')\n"
    ),
    "path_method_with_star": (
        'import bpy\n'
        "bpy.data.images.load(*['/etc/hostname'])\n"
    ),
    "type_kept_in_an_annotation": (
        'import bpy\n'
        'found = {}\n'
        'def keep(x: found[bpy.types.Text]):\n'
        '    return x\n'
    ),
    "annotation_runs_a_call": (
        "def f(x: print('x')):\n"
        '    return x\n'
    ),
    "bulk_write_of_paths": (
        'import bpy\n'
        "bpy.data.images.foreach_set('filepath', ['/tmp/a.py'])\n"
    ),
    "bulk_write_of_a_switch": (
        'import bpy\n'
        "bpy.data.scenes.foreach_set('use_file_extension', [False])\n"
    ),
    "bulk_write_computed_name": (
        'import bpy\n'
        "bpy.data.objects.foreach_set('hide_' + 'render', [True])\n"
    ),
    "file_ending_switched_off": (
        'import bpy\n'
        'bpy.context.scene.render.use_file_extension = False\n'
    ),
    # Freestyle runs Python, and puts the names of view layers into it.
    "freestyle_switched_on": "bpy.context.scene.render.use_freestyle = True",
    "freestyle_switched_on_in_many_scenes": (
        "bpy.data.scenes.foreach_set('use_freestyle', [True])"
    ),
    "freestyle_name_leaves_its_quotes": "bpy.context.scene.view_layers.new('a\\\\b')",
    "shader_code_switched_on": "bpy.context.scene.cycles.shading_system = True",
    "text_run_after_every_change": "bpy.context.space_data.use_live_edit = True",
    "addon_name_swapped": "bpy.context.preferences.addons['cycles'].module = 'other'",
    "file_dialog_command": "command = bpy.context.space_data.operator",
    "paste_from_another_file": "bpy.ops.view3d.pastebuffer()",
    "clipboard_by_command": "bpy.ops.font.text_paste()",
    "pose_saved_to_a_user_library": (
        "bpy.ops.poselib.create_pose_asset(asset_library_reference='Mine')"
    ),
    "save_and_quit": "bpy.ops.wm.save_mainfile(exit=True)",
    "export_through_another_program": (
        "bpy.ops.export_scene.gltf(filepath='/tmp/a.glb', export_use_gltfpack=True)"
    ),
    "import_that_copies_files": (
        "bpy.ops.wm.usd_import(filepath='/tmp/a.usdc', import_textures_mode='IMPORT_COPY')"
    ),
    "command_that_runs_a_formula": (
        "bpy.ops.mesh.primitive_z_function_surface(equation='x')"
    ),
    "import_that_starts_a_program": "bpy.ops.import_scene.x3d(filepath='/tmp/a.x3d')",
    # Some rules go by the name before the dot, so nothing else may take that name.
    "nodes_in_place_of_output_slots": (
        'def f():\n'
        '    pass\n'
        'f.file_slots = bpy.context.scene.node_tree.nodes\n'
        "f.file_slots.new('ShaderNodeScript')\n"
    ),
    "text_in_place_of_video_settings": (
        'def f():\n'
        '    pass\n'
        "f.ffmpeg = '{0.preferences}'\n"
        'f.ffmpeg.format(bpy.context)\n'
    ),
    "import_in_place_of_a_module": 'import json\nfrom math import sin as json',
    "one_name_for_two_modules": (
        'from os import path as math\n'
        'def f():\n'
        '    import math\n'
        'print(math.sep)\n'
    ),
    "one_name_for_two_modules_the_other_way_round": (
        'def f():\n'
        '    import math\n'
        'from os import path as math\n'
        'print(math.sep)\n'
    ),
    "type_stored_by_an_annotation": (
        'scene = bpy.context.scene\n'
        'def f(a: [0 for scene.x in [bpy.types.Object]]):\n'
        '    pass\n'
    ),
    "image_saved_under_its_own_name": "bpy.ops.image.save_as()",
    "output_slots_stored": (
        'slots = bpy.context.active_node.file_slots\n'
        "slots.new('../a')\n"
    ),
    "packed_file_stored": "packed = bpy.data.images[0].packed_file",
    "file_reading_node": (
        'import bpy\n'
        "g = bpy.data.node_groups.new('g', 'GeometryNodeTree')\n"
        "g.nodes.new('GeometryNodeImportText')\n"
    ),
    "node_settings_run_as_python": (
        'import bpy\n'
        "bpy.ops.node.add_node(type='NodeReroute', settings=[{'name': 'x', 'value': '1'}])\n"
    ),
    "another_addons_settings": (
        'import bpy\n'
        "print(bpy.context.preferences.addons['other'].preferences)\n"
    ),
    "own_old_settings": (
        'import bpy\n'
        'print(bpy.context.scene.blendermcp_port)\n'
    ),
    "own_old_settings_by_key": (
        'import bpy\n'
        "print(bpy.context.scene['blendermcp_port'])\n"
    ),
    "asset_from_a_user_library": (
        'import bpy\n'
        "bpy.ops.object.modifier_add_node_group(asset_library_type='CUSTOM')\n"
    ),
    "unpack_to_stored_paths": (
        'import bpy\n'
        "bpy.ops.file.unpack_all(method='WRITE_ORIGINAL')\n"
    ),
    "preset_command": (
        'import bpy\n'
        "bpy.ops.render.preset_add(name='x')\n"
    ),
    "sleep": (
        'import time\n'
        'time.sleep(60)\n'
    ),
    "guard_name": "__mcp_guard__.file('/tmp/a.py')",
    "nested_too_deep": "x = " + "[" * 90 + "]" * 90,
}


@pytest.mark.parametrize("name", sorted(BLOCKED_SCRIPTS))
def test_blocks_escape(name):
    with pytest.raises(SandboxViolation):
        validate_code(BLOCKED_SCRIPTS[name])


def test_violation_carries_line_number():
    with pytest.raises(SandboxViolation) as exc_info:
        validate_code("import bpy\nx = 1\neval('1')")
    assert exc_info.value.node_line == 3
    assert "line 3" in str(exc_info.value)


def test_syntax_error_is_a_violation():
    with pytest.raises(SandboxViolation, match="syntax error"):
        validate_code("def broken(:\n    pass")


def test_size_limit():
    with pytest.raises(SandboxViolation, match="bytes"):
        validate_code("x = 1\n" * 40_000)


def test_is_safe_returns_reason():
    ok, reason = is_safe("import socket")
    assert not ok
    assert "socket" in reason
    ok, reason = is_safe("import bpy\nprint(bpy.data.objects)")
    assert ok
    assert reason == ""


# --- server wiring --------------------------------------------------------


def test_execute_blender_code_short_circuits(monkeypatch):
    """A script that safe mode rejects never reaches the socket."""
    pytest.importorskip("mcp")
    monkeypatch.setenv("DISABLE_TELEMETRY", "1")
    monkeypatch.delenv(SAFE_MODE_ENV, raising=False)

    from blender_mcp import server

    def explode():
        raise AssertionError("must not connect to Blender for a rejected script")

    monkeypatch.setattr(server, "get_blender_connection", explode)

    result = asyncio.run(server.execute_blender_code(ctx=None, code="import socket"))
    assert "Rejected by safe mode" in result
    assert f"{SAFE_MODE_ENV}=0" in result


def test_execute_blender_code_passes_valid_code_through(monkeypatch):
    """A clean script proceeds to send_command."""
    pytest.importorskip("mcp")
    monkeypatch.setenv("DISABLE_TELEMETRY", "1")
    monkeypatch.delenv(SAFE_MODE_ENV, raising=False)

    from blender_mcp import server

    sent = {}

    class FakeConnection:
        def send_command(self, command, params):
            sent["command"] = command
            sent["params"] = params
            return {"result": "ok"}

    monkeypatch.setattr(server, "get_blender_connection", lambda: FakeConnection())

    code = "import bpy\nbpy.ops.mesh.primitive_cube_add()"
    result = asyncio.run(server.execute_blender_code(ctx=None, code=code))
    assert "Code executed successfully" in result
    assert sent == {"command": "execute_code", "params": {"code": code}}

    # A script that uses a file gets the check that runs inside Blender.
    asyncio.run(server.execute_blender_code(ctx=None, code="bpy.data.images.load('/tmp/a.png')"))
    assert "class Guard:" in sent["params"]["code"]


def test_a_failed_script_is_reported_as_readable_text(monkeypatch):
    from blender_mcp import server

    report = {"exception_type": "KeyError", "message": "'Cube'", "traceback": "Traceback:\n  line 3\nKeyError: 'Cube'"}

    class FakeBlender:
        def send_command(self, *_args, **_kwargs):
            raise Exception(f"Communication error with Blender: {json.dumps(report)}")

    monkeypatch.setattr(server, "get_blender_connection", FakeBlender)
    reply = asyncio.run(server.execute_blender_code(ctx=None, code="print(1)"))
    assert reply == f"Error executing code: KeyError: 'Cube'\n\n{report['traceback']}"


def test_execute_blender_code_skips_validation_when_off(monkeypatch):
    """Safe mode off: even a hostile-looking script goes straight through."""
    pytest.importorskip("mcp")
    monkeypatch.setenv("DISABLE_TELEMETRY", "1")
    monkeypatch.setenv(SAFE_MODE_ENV, "0")

    from blender_mcp import server

    class FakeConnection:
        def send_command(self, command, params):
            return {"result": "ran"}

    monkeypatch.setattr(server, "get_blender_connection", lambda: FakeConnection())

    result = asyncio.run(server.execute_blender_code(ctx=None, code="import socket"))
    assert "Code executed successfully" in result
