"""What a safe-mode script may use. `checker.py` applies these tables.

Everything here is an allow list unless its name says otherwise. The lists were
checked against Blender 3.0 to 5.x; a command or module function that is not
named here is refused, including ones that later versions add.
"""

from __future__ import annotations

from typing import Final


def _names(text: str) -> frozenset[str]:
    return frozenset(text.split())


# --- Python modules -------------------------------------------------------

#: Marks a module whose public names are all harmless: it is written in C, so
#: it does not hand out the modules it imported itself.
ANY_NAME: Final[None] = None

#: Every module a script may import, and what it may use from it. A module
#: written in Python also exposes whatever *it* imported (`uuid.os`,
#: `json.codecs`), so those get a written-out list. The server's Python and
#: Blender's Python differ, so the lists cannot be worked out at run time.
MODULES: Final[dict[str, frozenset[str] | None]] = {
    "bpy": _names("data context ops types app path utils"),
    "bmesh": _names("new from_edit_mesh update_edit_mesh"),
    "bmesh.ops": ANY_NAME,
    "bmesh.types": ANY_NAME,
    "bmesh.utils": ANY_NAME,
    "bmesh.geometry": ANY_NAME,
    "mathutils": _names("Vector Matrix Quaternion Euler Color"),
    "mathutils.noise": ANY_NAME,
    "mathutils.geometry": ANY_NAME,
    "mathutils.kdtree": ANY_NAME,
    "mathutils.bvhtree": ANY_NAME,
    "mathutils.interpolate": ANY_NAME,
    "bpy_extras": frozenset(),
    "bpy_extras.anim_utils": _names(
        "bake_action bake_action_objects BakeOptions "
        "action_get_channelbag_for_slot action_ensure_channelbag_for_slot "
        "action_get_first_suitable_slot"
    ),
    "bpy_extras.object_utils": _names(
        "add_object_align_init object_data_add world_to_camera_view "
        "object_report_if_active_shape_key_is_locked"
    ),
    "bpy_extras.view3d_utils": _names(
        "region_2d_to_vector_3d region_2d_to_origin_3d region_2d_to_location_3d "
        "location_3d_to_region_2d"
    ),
    "bpy_extras.mesh_utils": _names(
        "mesh_linked_uv_islands mesh_linked_triangles edge_face_count_dict "
        "edge_face_count edge_loops_from_edges ngon_tessellate "
        "triangle_random_points"
    ),
    "bpy_extras.node_shader_utils": _names("PrincipledBSDFWrapper"),
    "bpy_extras.io_utils": _names("axis_conversion"),
    "math": ANY_NAME,
    "cmath": ANY_NAME,
    "itertools": ANY_NAME,
    "unicodedata": ANY_NAME,
    "array": ANY_NAME,
    "random": _names(
        "Random seed random uniform randint randrange choice choices sample "
        "shuffle triangular gauss normalvariate lognormvariate expovariate "
        "betavariate gammavariate paretovariate weibullvariate vonmisesvariate "
        "binomialvariate getrandbits getstate setstate"
    ),
    "colorsys": _names(
        "rgb_to_hsv hsv_to_rgb rgb_to_hls hls_to_rgb rgb_to_yiq yiq_to_rgb"
    ),
    "json": _names("loads dumps JSONDecodeError"),
    "functools": _names("partial reduce cmp_to_key"),
    "collections": _names("defaultdict OrderedDict Counter deque ChainMap"),
    "statistics": _names(
        "mean fmean geometric_mean harmonic_mean median median_low median_high "
        "median_grouped mode multimode pstdev pvariance stdev variance "
        "quantiles covariance correlation linear_regression NormalDist "
        "StatisticsError"
    ),
    "string": _names(
        "ascii_letters ascii_lowercase ascii_uppercase digits hexdigits "
        "octdigits punctuation printable whitespace capwords"
    ),
    "re": _names(
        "compile search match fullmatch split findall finditer sub subn escape "
        "purge error Pattern Match A ASCII I IGNORECASE L LOCALE M MULTILINE "
        "S DOTALL U UNICODE X VERBOSE NOFLAG"
    ),
    "typing": _names(
        "Any Callable ClassVar Collection Dict Final FrozenSet Generator "
        "Hashable Iterable Iterator List Literal Mapping MutableMapping "
        "MutableSequence MutableSet NoReturn Optional Sequence Set "
        "Sized Tuple Type Union"
    ),
    "decimal": _names(
        "Decimal Context getcontext setcontext localcontext ROUND_CEILING "
        "ROUND_DOWN ROUND_FLOOR ROUND_HALF_DOWN ROUND_HALF_EVEN ROUND_HALF_UP "
        "ROUND_UP ROUND_05UP InvalidOperation DivisionByZero DecimalException"
    ),
    "fractions": _names("Fraction"),
    "textwrap": _names("dedent indent fill wrap shorten"),
    "uuid": _names(
        "uuid3 uuid4 uuid5 UUID NAMESPACE_DNS NAMESPACE_URL NAMESPACE_OID "
        "NAMESPACE_X500"
    ),
    "copy": _names("copy deepcopy error"),
    "heapq": _names(
        "heappush heappop heappushpop heapreplace heapify merge nlargest nsmallest"
    ),
    "bisect": _names("bisect bisect_left bisect_right insort insort_left insort_right"),
    # No sleep(): it would freeze Blender.
    "time": _names("time time_ns perf_counter perf_counter_ns monotonic strftime localtime gmtime"),
    "datetime": _names("datetime date time timedelta timezone"),
    # Nothing here changes or removes a file. See also `DIRECT_CALLS`.
    "os": _names("path sep makedirs mkdir listdir walk"),
    "os.path": _names(
        "join basename dirname split splitext normpath abspath relpath isabs "
        "expanduser commonpath sep exists isfile isdir getsize getmtime realpath"
    ),
    "tempfile": _names("gettempdir"),
    "traceback": _names("format_exc print_exc"),
}

#: Module functions that may only be called on the spot, because of what they
#: are given: a path, checked by the named rule of `guard.py`. None means the
#: function may be given nothing (`print_exc(file=...)` writes to a file).
DIRECT_CALLS: Final[dict[str, str | None]] = {
    **dict.fromkeys(
        ("os.makedirs", "os.mkdir", "os.listdir", "os.walk", "os.path.exists",
         "os.path.isfile", "os.path.isdir", "os.path.getsize", "os.path.getmtime",
         "os.path.realpath"),
        "python_path",
    ),
    "traceback.print_exc": None,
}

#: The modules to list when an import is refused, without their submodules.
ALLOWED_MODULES: Final[frozenset[str]] = frozenset(
    name for name in MODULES if name.rpartition(".")[0] not in MODULES
)

#: What to use in place of the refused modules scripts ask for most.
IMPORT_HINTS: Final[dict[str, str]] = {
    "pathlib": "for file paths, use `import os` and os.path",
    "shutil": "scripts may not copy, move or delete files",
    "numpy": "use math, mathutils and lists",
}


# --- builtins -------------------------------------------------------------

#: Builtins a script may use. Anything absent is refused, so a dangerous
#: builtin added by a future Python is refused without a change here.
ALLOWED_BUILTINS: Final[frozenset[str]] = _names(
    "bool int float complex str bytes bytearray list tuple set frozenset dict "
    "slice abs round min max sum pow divmod hex oct bin ord chr len range "
    "enumerate zip map filter reversed sorted all any iter next isinstance "
    "issubclass callable repr format hash id print type Exception ValueError "
    "TypeError KeyError IndexError RuntimeError AttributeError "
    "ZeroDivisionError StopIteration NotImplementedError ArithmeticError "
    "OverflowError LookupError AssertionError FloatingPointError ImportError "
    "UnicodeError UnicodeDecodeError UnicodeEncodeError ReferenceError "
    "RecursionError MemoryError ModuleNotFoundError OSError IOError "
    "FileNotFoundError FileExistsError NotADirectoryError IsADirectoryError "
    "PermissionError True False None NotImplemented Ellipsis"
)

FORBIDDEN_BUILTINS: Final[dict[str, str]] = {
    "eval": "eval() runs any expression",
    "exec": "exec() runs any code",
    "compile": "compile() builds code to run",
    "__import__": "__import__() bypasses the import rules",
    "open": "open() reaches any file; use Blender's own commands for files",
    "input": "input() would freeze Blender waiting for a keyboard",
    "breakpoint": "breakpoint() opens a debugger",
    "exit": "exit() would close Blender",
    "quit": "quit() would close Blender",
    "globals": "globals() exposes the module namespace",
    "locals": "locals() exposes the enclosing namespace",
    "vars": "vars() exposes an object's internals",
    "dir": "dir() lists names for computed lookups",
    "help": "help() imports any module",
    "memoryview": "memoryview() gives raw access to memory",
    "super": "super() reaches base classes",
    "object": "object reaches every loaded class",
    "staticmethod": "scripts have no classes to use it in",
    "classmethod": "scripts have no classes to use it in",
    "property": "scripts have no classes to use it in",
    "copyright": "it exposes interpreter internals",
    "credits": "it exposes interpreter internals",
    "license": "it exposes interpreter internals",
}

#: Attribute access spelled as a call. Allowed with a literal name, which then
#: has to clear the same rules as the dotted form.
ATTRIBUTE_CALLS: Final[frozenset[str]] = _names("getattr setattr delattr hasattr")


# --- attribute names ------------------------------------------------------

#: Internals of generators, frames, code and tracebacks. Their names carry no
#: underscore, so the rule for private names does not cover them. Listed in
#: full because Blender has harmless names with the same prefixes
#: (`gi_diffuse_bounces`, `co_object`).
_INTERPRETER_NAMES: Final[frozenset[str]] = _names(
    "mro gi_frame gi_code gi_yieldfrom gi_running gi_suspended cr_frame cr_code "
    "cr_await cr_origin cr_running cr_suspended ag_frame ag_code ag_await "
    "ag_running ag_suspended f_back f_builtins f_code f_globals f_lasti "
    "f_lineno f_locals f_trace f_trace_lines f_trace_opcodes f_generator "
    "tb_frame tb_lasti tb_lineno tb_next co_argcount co_code co_consts "
    "co_filename co_flags co_names co_varnames co_freevars co_cellvars "
    "co_positions co_lines co_linetable co_exceptiontable co_qualname "
    "func_globals func_code func_closure func_defaults func_dict obj"
)

_PERSISTS: Final[str] = "it would keep running after this script ends"
_RUNS_CODE: Final[str] = "it can run Python from text or a file"
_OTHER_BLEND: Final[str] = "it loads data from another .blend file, which can carry code"
_CALLBACK: Final[str] = "it hands Blender a function to call later"
_LAUNCHES: Final[str] = "it can start another program"
_SHORTCUTS: Final[str] = "it can bind a key or button to any command"
_COMMAND: Final[str] = "it can run or change a command without naming it"
_ADDONS: Final[str] = "it can install or reconfigure add-ons"
_STORED_PATH: Final[str] = "it writes files to paths this check cannot see"
_CLIPBOARD: Final[str] = "the clipboard can hold private text"

#: Attribute names refused wherever they appear. What an object is cannot be
#: known before the script runs (`d = bpy.data; d.texts`), so the name itself
#: is refused, whatever it hangs off.
FORBIDDEN_NAMES: Final[dict[str, str]] = {
    **dict.fromkeys(_INTERPRETER_NAMES, "it exposes Python internals"),
    **dict.fromkeys(
        _names(
            "handlers timers app_handlers driver_namespace register_class "
            "unregister_class register_classes_factory msgbus"
        ),
        _PERSISTS,
    ),
    **dict.fromkeys(
        _names(
            "texts scripts execfile load_scripts modules_from_path "
            "script_directories script_directory script_paths "
            "as_module as_string from_string write "
            "region_as_string region_from_string lines current_line "
            "select_end_line use_module custom_shader driver drivers driver_add "
            "driver_remove autoexec_paths history scrollback"
        ),
        _RUNS_CODE,
    ),
    **dict.fromkeys(
        _names(
            "keyconfigs keyconfig_set keyconfig_init keymaps keymap_items "
            "setup_keymap xr_session_state event_simulate"
        ),
        _SHORTCUTS,
    ),
    **dict.fromkeys(_names("libraries temp_data"), _OTHER_BLEND),
    **dict.fromkeys(
        _names(
            "draw_handler_add draw_handler_remove draw_cursor_add "
            "draw_cursor_remove modal_handler_add event_timer_add "
            "event_timer_remove fileselect_add popup_menu popup_menu_pie "
            "popover popover_begin__internal invoke_popup invoke_confirm "
            "invoke_props_popup invoke_props_dialog invoke_search_popup "
            "status_text_set"
        ),
        _CALLBACK,
    ),
    **dict.fromkeys(
        _names(
            "operator operators active_operator modal_operators macros execute invoke "
            "modal operator_properties operator_properties_last gizmo_group "
            "gizmos setup"
        ),
        _COMMAND,
    ),
    "binary_path": _LAUNCHES,
    **dict.fromkeys(_names("extensions asset_libraries studio_lights"), _ADDONS),
    "unpack": "it writes a stored file back to a path this check cannot see",
    "export_properties": "it sets export options, paths too, without a check",
    "file_path_foreach": "it changes stored paths without a check",
    "factory": "it hands out sound objects that can write files",
    "tofile": "it writes raw bytes",
    "fromfile": "it reads raw bytes",
    "window_managers": "use bpy.context.window_manager",
    "clipboard": _CLIPBOARD,
    "path_resolve": "it looks things up by text, which cannot be checked",
    "debug_relations_graphviz": "it writes a file of any type",
    "debug_stats_gnuplot": "it writes a file of any type",
    "user_resource": "it resolves Blender's own settings folders",
    "resource_path": "it resolves Blender's own settings folders",
    "format_map": "text formatting can read any attribute; use an f-string",
}

#: Names whose value may only be compared, tested or counted.
CONDITION_ONLY: Final[dict[str, str]] = dict.fromkeys(
    _names("packed_file packed_files"), "it hands out the raw bytes of a file"
)

#: The only `bl_...` names a script may read. The rest describe or hold
#: Blender's own classes, and `bl_system_properties_get` hands out raw settings.
ALLOWED_BL_NAMES: Final[frozenset[str]] = _names("bl_rna bl_idname bl_label bl_description")

#: This add-on's own settings, which include the user's API keys.
OWN_SETTINGS_PREFIX: Final[str] = "blendermcp"

#: Names a script may read but not write.
FORBIDDEN_ASSIGN: Final[dict[str, str]] = {
    "expression": "Blender runs driver expressions as Python",
    "script": "Blender runs the script a node or Freestyle module points to",
    "bytecode": "it is shader code, which can write files",
    "custom_bytecode": "it is shader code, which can write files",
    "app_template": "templates carry Python code",
    "active_keyconfig": "key maps are Python files",
    "use_scripts": "it lets an opened file run its scripts",
    "use_scripts_auto_execute": "it lets opened files run their scripts",
    "use_online_access": "only the user may let Blender go online",
    "use_file_extension": (
        "Blender would stop adding the image ending, so a render could "
        "overwrite any file"
    ),
    "use_freestyle": "Freestyle draws its lines by running Python",
    "shading_system": "it turns on shader code, which can write files",
    "use_live_edit": "the text editor would run its text after every change",
    "export_manta_script": "a fluid bake would write a Python file",
    "language": "it picks the module that runs what is typed in the console",
    "sequencer_disk_cache_dir": "it is a saved setting that picks where Blender writes",
    **dict.fromkeys(
        _names("module bl_idname bl_label bl_description"),
        "Blender loads add-ons by names that are saved here",
    ),
}

#: The one value of a `FORBIDDEN_ASSIGN` name that is always fine. A value that
#: is not written out, such as one saved earlier, is checked by `guard.py`.
HARMLESS_VALUES: Final[dict[str, bool]] = {
    "use_file_extension": True,
    "use_freestyle": False,
    "shading_system": False,
    "use_live_edit": False,
    "export_manta_script": False,
}


# --- bpy ------------------------------------------------------------------

#: What may follow each fixed part of `bpy`. `data` and `context` lead to
#: objects, so the attribute names above decide there.
BPY_MEMBERS: Final[dict[str, frozenset[str]]] = {
    "bpy.app": _names(
        "version version_string version_file version_cycle background tempdir "
        "online_access factory_startup is_job_running"
    ),
    "bpy.path": _names(
        "abspath relpath basename clean_name display_name "
        "display_name_from_filepath display_name_to_filepath ensure_ext "
        "is_subdir native_pathsep extensions_image extensions_movie "
        "extensions_audio"
    ),
    "bpy.utils": _names(
        "units flip_name escape_identifier unescape_identifier blend_paths "
        "smpte_from_frame smpte_from_seconds time_from_frame time_to_frame"
    ),
    # Not `to_value`: it evaluates the text it is given.
    "bpy.utils.units": _names("to_string systems categories"),
}

#: The preference fields under `.filepaths` a script may read. The others hold
#: script folders, asset libraries and the programs Blender starts.
READABLE_FILE_PREFERENCES: Final[frozenset[str]] = _names(
    "temporary_directory render_output_directory render_cache_directory "
    "texture_directory font_directory sound_directory use_relative_paths "
    "use_file_compression save_version auto_save_time "
    "use_auto_save_temporary_files"
)

#: The only add-on whose preferences a script may reach (render devices).
#: Others, this one included, keep API keys there.
READABLE_ADDON: Final[str] = "cycles"


# --- bpy.ops --------------------------------------------------------------

#: Command groups that only edit the open scene. A command in one of these is
#: allowed unless `REFUSED_OPERATORS` or `REFUSED_OPERATOR_WORDS` says no.
SCENE_GROUPS: Final[frozenset[str]] = _names(
    "action anim armature boid camera cachefile clip cloth collection "
    "constraint curve curves cycles dpaint ed fluid font geometry gpencil graph "
    "grease_pencil lattice marker mask material mball mesh nla object paint "
    "paintcurve palette particle pointcloud pose poselib ptcache rigidbody "
    "sculpt sculpt_curves sequencer sound surface texture transform uv view3d "
    "world import_scene import_anim import_curve import_mesh import_image "
    "export_scene export_anim export_mesh"
)

#: Groups that mix scene editing with files, programs or settings. Only the
#: commands named here are allowed.
MIXED_GROUPS: Final[dict[str, frozenset[str]]] = {
    "wm": _names(
        "save_mainfile save_as_mainfile open_mainfile revert_mainfile "
        "recover_auto_save recover_last_session read_homefile redraw_timer "
        "tool_set_by_id tool_set_by_index "
        "obj_import obj_export stl_import stl_export ply_import ply_export "
        "fbx_import usd_import usd_export alembic_import alembic_export "
        "collada_import collada_export gpencil_import_svg gpencil_export_svg "
        "gpencil_export_pdf grease_pencil_import_svg grease_pencil_export_svg "
        "grease_pencil_export_pdf set_working_color_space"
    ),
    "image": _names(
        "add_render_slot clear_render_border clear_render_slot "
        "convert_to_mesh_plane curves_point_set cycle_render_slot flip "
        "import_as_mesh_planes invert match_movie_length new open open_images "
        "pack read_viewlayers reload remove_render_slot render_border resize "
        "rotate_orthogonal save save_all_modified save_as save_sequence "
        "tile_add tile_fill tile_remove view_all view_selected replace"
    ),
    "file": _names(
        "autopack_toggle pack_all make_paths_absolute make_paths_relative "
        "report_missing_files find_missing_files"
    ),
    "render": _names("render opengl view_show view_cancel"),
    "scene": _names(
        "new new_sequencer delete render_view_add render_view_remove "
        "view_layer_add view_layer_remove view_layer_add_aov "
        "view_layer_remove_aov view_layer_add_lightgroup "
        "view_layer_remove_lightgroup view_layer_add_used_lightgroups "
        "view_layer_remove_unused_lightgroups freestyle_add_edge_marks_to_keying_set "
        "freestyle_add_face_marks_to_keying_set freestyle_alpha_modifier_add "
        "freestyle_color_modifier_add freestyle_fill_range_by_selection "
        "freestyle_geometry_modifier_add freestyle_lineset_add "
        "freestyle_lineset_copy freestyle_lineset_move freestyle_lineset_paste "
        "freestyle_lineset_remove freestyle_linestyle_new "
        "freestyle_modifier_copy freestyle_modifier_move "
        "freestyle_modifier_remove freestyle_stroke_material_create "
        "freestyle_thickness_modifier_add light_cache_bake light_cache_free"
    ),
    "node": _names(
        "activate_viewer deactivate_viewer add_node add_group add_group_asset "
        "add_group_input_node add_collection add_color add_image add_mask "
        "add_material add_object add_reroute attach clear_viewer_border "
        "clipboard_copy clipboard_paste connect_to_output "
        "cryptomatte_layer_add cryptomatte_layer_remove delete "
        "delete_reconnect detach detach_translate_attach duplicate "
        "duplicate_move duplicate_move_keep_inputs duplicate_move_linked "
        "group_edit group_enter_exit group_insert group_make group_separate "
        "group_ungroup hide_socket_toggle hide_toggle insert_offset "
        "interface_item_duplicate interface_item_new interface_item_remove "
        "join join_named join_nodes link link_make link_viewer links_cut "
        "links_detach links_mute move_detach_links move_detach_links_release "
        "mute_toggle new_geometry_node_group_assign new_geometry_node_group_tool "
        "new_geometry_nodes_modifier new_node_tree new_compositing_node_group "
        "options_toggle parent_set preview_toggle read_viewlayers render_changed "
        "resize select select_all select_box select_circle select_grouped "
        "select_lasso select_link_viewer select_linked_from select_linked_to "
        "select_same_type_step sockets_sync toggle_viewer translate_attach "
        "translate_attach_remove_on_cancel tree_path_parent view_all "
        "view_selected viewer_border tree_socket_add tree_socket_remove "
        "tree_socket_move output_file_add_socket "
        "output_file_remove_active_socket output_file_move_active_socket "
        "add_simulation_zone add_repeat_zone add_foreach_geometry_element_zone "
        "add_closure_zone add_empty_group"
    ),
    "screen": _names(
        "animation_cancel animation_play animation_step area_close area_dupli "
        "area_join area_move area_options area_split area_swap "
        "back_to_previous delete frame_jump frame_offset keyframe_jump "
        "marker_jump new region_blend region_flip region_quadview region_scale "
        "region_toggle screen_full_area screen_set screenshot screenshot_area "
        "space_context_cycle "
        "space_type_set_or_cycle spacedata_cleanup time_jump workspace_cycle"
    ),
    "outliner": _names(
        "clear_filter collection_color_tag_set collection_disable "
        "collection_disable_render collection_duplicate "
        "collection_duplicate_linked collection_enable collection_enable_render "
        "collection_exclude_clear collection_exclude_set collection_hide "
        "collection_hide_inside collection_hierarchy_delete "
        "collection_holdout_clear collection_holdout_set "
        "collection_indirect_only_clear collection_indirect_only_set "
        "collection_instance collection_isolate collection_link collection_new "
        "collection_objects_deselect collection_objects_select collection_show "
        "collection_show_inside delete expanded_toggle hide highlight_update "
        "item_activate item_openclose item_rename keyingset_add_selected "
        "keyingset_remove_selected object_operation orphans_purge scene_operation "
        "scroll_page select_all select_box select_walk show_active "
        "show_hierarchy show_one_level unhide_all"
    ),
    "asset": _names("mark mark_single clear clear_single tag_add tag_remove"),
    "brush": _names(
        "add add_gpencil asset_activate curve_preset reset scale_size stencil_control "
        "stencil_fit_image_aspect stencil_reset_transform"
    ),
    "workspace": _names(
        "add delete duplicate reorder_to_back reorder_to_front scene_pin_toggle"
    ),
}

#: Commands refused by name: those in `SCENE_GROUPS` that reach outside the
#: scene, and those from `wm` that deserve a better reason than "not listed".
REFUSED_OPERATORS: Final[dict[str, str]] = {
    "wm.append": _OTHER_BLEND,
    "wm.link": _OTHER_BLEND,
    "wm.path_open": _LAUNCHES,
    "wm.url_open": _LAUNCHES,
    "wm.quit_blender": "it closes Blender",
    "wm.read_factory_settings": (
        "it turns this add-on off; use bpy.ops.wm.read_homefile(use_empty=True)"
    ),
    "wm.save_homefile": "it overwrites the user's startup file",
    "wm.save_userpref": "it overwrites the user's settings",
    "anim.keying_set_export": "it writes a Python file",
    "anim.update_animated_transform_constraints": "it runs animation paths as Python",
    "clip.delete_proxy": "it deletes folders",
    "collection.export_all": _STORED_PATH,
    "collection.exporter_export": _STORED_PATH,
    "poselib.asset_delete": "it deletes a file from an asset library",
    "poselib.asset_modify": "it overwrites a file in an asset library",
    "font.text_paste_from_file": "it reads any file into the scene",
    "sequencer.add_scene_strip_from_scene_asset": _OTHER_BLEND,
    # Copying between Blender windows goes through a .blend in the shared
    # temporary folder, which any program can replace.
    "material.paste": _OTHER_BLEND,
    "poselib.paste_asset": _OTHER_BLEND,
    "sequencer.paste": _OTHER_BLEND,
    "view3d.pastebuffer": _OTHER_BLEND,
    "font.text_paste": _CLIPBOARD,
    "object.paste_transform": _CLIPBOARD,
    "pose.selection_set_paste": _CLIPBOARD,
    "sequencer.text_edit_paste": _CLIPBOARD,
    # From add-ons that came with Blender until 4.1.
    "import_scene.x3d": _LAUNCHES,
    "object.edit_linked": _LAUNCHES,
    **dict.fromkeys(
        ("mesh.primitive_xyz_function_surface", "mesh.primitive_z_function_surface",
         "object.color_rules_assign", "object.color_rules_select",
         "object.update_weight_formula", "object.weight_formula"),
        "it runs a formula as Python",
    ),
}

#: Words that mark a refused command, unless `MIXED_GROUPS` names it: presets
#: and drivers are stored Python, Rigify and Node Wrangler run text they are
#: given, and unpacking writes files to paths stored in the scene.
REFUSED_OPERATOR_WORDS: Final[dict[str, str]] = {
    "preset": "presets are Python files",
    "driver": "drivers run Python expressions",
    "rigify": "Rigify runs Python stored in the scene",
    "unpack": _STORED_PATH,
}

#: What may be asked of a command without running it.
OPERATOR_QUERIES: Final[frozenset[str]] = _names("poll get_rna_type idname idname_py bl_rna")

#: Options that must be written out, and the values they may have. A command
#: listed here with an option must also be given that option.
REQUIRED_OPTIONS: Final[dict[str, tuple[str, tuple[object, ...]]]] = {
    **dict.fromkeys(
        ("wm.open_mainfile", "wm.revert_mainfile", "wm.recover_auto_save",
         "wm.recover_last_session"),
        ("use_scripts", (False,)),
    ),
    **dict.fromkeys(
        ("brush.asset_activate", "geometry.execute_node_group",
         "node.add_group_asset", "node.swap_group_asset",
         "object.modifier_add_node_group", "poselib.apply_pose_asset",
         "poselib.blend_pose_asset"),
        ("asset_library_type", ("ESSENTIALS", "LOCAL")),
    ),
    "poselib.create_pose_asset": ("asset_library_reference", ("LOCAL",)),
}

#: Options refused on every command.
REFUSED_OPTIONS: Final[dict[str, str]] = {
    "settings": "node commands run this text as Python",
    "app_template": "templates carry Python code",
    "script": "it names code to run",
    "import_textures_dir": "it copies files of any kind out of the imported file",
    "import_textures_mode": "it copies files of any kind out of the imported file",
    "export_use_gltfpack": _LAUNCHES,
}

#: Options refused on one command.
REFUSED_COMMAND_OPTIONS: Final[dict[str, dict[str, str]]] = {
    "wm.read_homefile": {"filepath": "it can load any file"},
    "wm.save_mainfile": {"exit": "it closes Blender"},
}

#: Commands that act on what is already in the open file, and the rule of
#: `guard.py` that looks at the file right before they run.
COMMAND_CHECKS: Final[dict[str, str]] = {
    **dict.fromkeys(
        ("render.render", "render.opengl", "node.render_changed", "object.bake",
         "object.bake_image", "cycles.denoise_animation"),
        "rendering",
    ),
    **dict.fromkeys(
        ("wm.usd_export", "wm.collada_export", "wm.obj_export", "export_scene.fbx",
         "export_scene.obj", "export_scene.x3d"),
        "exporting",
    ),
    "export_scene.gltf": "converting",
    **dict.fromkeys(
        ("image.save", "image.save_all_modified", "image.save_as", "image.save_sequence"),
        "saving",
    ),
}

#: Commands that keep a path in the scene. Blender's own file browser hands them
#: paths starting with "//", so they get the text the way the script wrote it.
STORES_PATHS: Final[frozenset[str]] = _names(
    "cachefile.layer_add cachefile.open clip.open font.open image.open "
    "image.open_images image.replace node.add_image object.empty_image_add "
    "object.load_background_image object.load_reference_image "
    "object.multires_external_save object.volume_import sequencer.change_path "
    "sequencer.image_strip_add sequencer.movie_strip_add "
    "sequencer.sound_strip_add sound.open sound.open_mono "
    "view3d.background_image_add view3d.camera_background_image_add "
    "wm.alembic_import wm.usd_import"
)


# --- nodes ----------------------------------------------------------------

#: Nodes that read a file or run code. Their path or code can arrive through a
#: link, a socket or a node group, so the node itself is refused.
FORBIDDEN_NODES: Final[frozenset[str]] = _names(
    "ShaderNodeScript ShaderNodeTexIES GeometryNodeImportCSV "
    "GeometryNodeImportOBJ GeometryNodeImportPLY GeometryNodeImportSTL "
    "GeometryNodeImportText GeometryNodeImportVDB"
)

#: A node id starting with this is refused too, so a later Blender's file
#: readers are covered.
FORBIDDEN_NODE_PREFIX: Final[str] = "GeometryNodeImport"


# --- files ----------------------------------------------------------------

#: Methods that read or write a file, with the position of their path and the
#: rule it gets. They may only be called directly, so the path can be checked
#: where it is passed.
FILE_METHODS: Final[dict[str, tuple[int, str]]] = {
    "load": (0, "file"),
    "save": (0, "new_file"),
    "save_render": (0, "full_file"),
    "new_image": (1, "file"),
    "new_movie": (1, "file"),
    "new_sound": (1, "file"),
    "alembic_export": (0, "full_file"),
}

#: The lists of a File Output node. `.new(name)` on one makes `name` part of a
#: file's path, so a script may not store these lists, pass them on or put
#: another list in their place, where `.new()` could no longer be told apart.
OUTPUT_SLOTS: Final[frozenset[str]] = _names("file_slots layer_slots")

#: Command options holding a path, and the rule each one gets.
PATH_OPTIONS: Final[dict[str, str]] = {
    "filepath": "full_file",
    "input_filepath": "full_file",
    "input_filepath1": "full_file",
    "input_filepath2": "full_file",
    "output_filepath": "full_file",
    "directory": "full_folder",
    "export_texture_dir": "part",
    "file_path": "part",
    "filename": "part",
    "files": "files",
}

#: The same for the commands in `STORES_PATHS`.
STORED_PATH_OPTIONS: Final[dict[str, str]] = {
    **PATH_OPTIONS,
    "filepath": "file",
    "directory": "folder",
}

#: The same for commands that can write several files. The path is then only the
#: start of each name: Blender adds a number or a name, and the ending.
MANY_FILES_OPTIONS: Final[dict[str, dict[str, str]]] = {
    "cycles.denoise_animation": {**PATH_OPTIONS, "output_filepath": "frames"},
    "export_scene.fbx": {**PATH_OPTIONS, "filepath": "full_output"},
}

#: Attributes holding a path, and the rule each one gets when written.
PATH_ATTRIBUTES: Final[dict[str, str]] = {
    "filepath": "file",
    "filepath_raw": "file",
    "custom_filepath": "file",
    "font_path_ui": "file",
    "font_path_ui_mono": "file",
    "icon_filepath": "file",
    "directory": "folder",
    "base_path": "folder",
    "custom_directory": "folder",
    "cache_directory": "cache",
    "bake_directory": "cache",
    "simulation_bake_directory": "cache",
    "image_output_path": "folder",
    "proxy_dir": "cache",
    "file_name": "part",
    "filename": "part",
    "output_name_a": "part",
    "output_name_b": "part",
    "path": "part",
    "camera_suffix": "suffix",
    "file_suffix": "suffix",
}

#: File endings a script may read or write: what Blender's importers, exporters
#: and media loaders use. No ending here belongs to a program or a script, which
#: is why `.ts` and `.mts` (also TypeScript) and `.avs` (AviSynth) are missing.
FILE_TYPES: Final[frozenset[str]] = _names(
    ".blend .obj .mtl .fbx .gltf .glb .usd .usda .usdc .usdz .abc .stl .ply .dae "
    ".x3d .wrl .3ds .dxf .svg .pdf .bvh .vdb .mdd .pc2 .btx .srt "
    ".bmp .cin .dds .dpx .exr .hdr .j2c .jp2 .jpeg .jpg .pdd .png .psb .psd .rgb "
    ".rgba .sgi .tga .tif .tiff .tx .webp "
    ".avi .divx .dv .flc .flv .gif .m2t .m2ts .m2v .m4v .mkv .mov .movie .mp4 "
    ".mpeg .mpg .mpg2 .mv .mxf .ogg .ogv .r3d .vob .webm .wmv .xvid "
    ".aac .ac3 .aif .aiff .eac3 .flac .m4a .mka .mp2 .mp3 .oga .opus .wav .wma "
    ".ttf .ttc .otf .pfb .woff .woff2"
)
