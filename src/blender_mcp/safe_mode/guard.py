"""Checks what a safe-mode script does with files, while the script runs.

`checker.py` reads a script before it is sent, but a path is often worked out
by the script itself, so its value is known only inside Blender. For a script
that uses files, `__init__.py` sends this file along and wraps each path in a
call to `Guard`. It does the same for commands that act on what the open file
already holds, such as rendering. A script cannot reach the guard: its name is
one the checker refuses.

This file runs in Blender's Python, not the server's. It must stay
self-contained and work on Python 3.9, which Blender 3.0 ships.
"""

import os
import re
import tempfile
import types

import bpy

#: Blender cuts paths off at 1,024 bytes, which could remove the ending that
#: was checked.
MAX_PATH_BYTES = 1000

#: What FFmpeg takes for a web address or another special source. A single
#: letter is a Windows drive.
SPECIAL_SOURCE = re.compile(r"[A-Za-z0-9+.-]{2,}:|subfile,")

#: Where a camera keeps shader code, from Blender 4.5 on.
CAMERA_CODE = ("custom_shader", "custom_filepath", "custom_bytecode")


class SafeModeError(Exception):
    """A script asked for something that safe mode does not let it do."""


class Guard:
    """One method per kind of value. Each returns the value, or raises."""

    def __init__(self, rules):
        self._rules = rules
        self._protected = _blender_folders()

    def file(self, value):
        """A file to read or write: only the kinds Blender itself works with."""
        if self._place(value):
            self._require_known_type(value)
        return value

    def output(self, value):
        """A render output. Blender adds the image or video ending itself."""
        self._place(value)
        return value

    def folder(self, value):
        self._place(value)
        return value

    def full_file(self, value):
        """`file` for a command: it gets the very path that was checked."""
        return _full_path(self.file(value))

    def full_folder(self, value):
        return _full_path(self.folder(value))

    def full_output(self, value):
        """The start of several file names. Blender adds the rest of each."""
        return _full_path(self.output(value))

    def frames(self, value):
        """`output` for a command that uses it as the render path of a scene. Any
        scene counts, because older Blenders let a script pick another one."""
        for scene in bpy.data.scenes:
            paths = {_filled_in(value, scene, scene, camera) for camera in _cameras(scene)}
            self._require_allowed_paths(scene, paths)
        return value

    def new_file(self, value):
        """`full_file`, where an empty path would mean the one already stored."""
        if value == "":
            raise SafeModeError("give the path to save to")
        return self.full_file(value)

    def cache(self, value):
        """A simulation cache. Clearing one deletes folders inside it."""
        path = self._place(value)
        if not path:
            return value
        # Blender changes these to "_", which could name another folder.
        if re.search(r"[?*:|<>\"']", os.path.splitdrive(value)[1]):
            raise SafeModeError("a cache folder's name may not contain quotes or any of ?*:|<>")
        # Saving the file somewhere else moves the folder that "//" stands for.
        stays = not value.startswith("//") and _is_inside(path, tempfile.gettempdir())
        if not stays and "cache" not in re.split(r"[\\/]", value.rstrip("\\/"))[-1].lower():
            raise SafeModeError(
                f"{value!r} is not allowed as a cache folder: clearing a cache deletes "
                "folders inside it. Use a folder with 'cache' in its name"
            )
        return value

    def part(self, value):
        """A name or subfolder that Blender adds to a folder checked elsewhere."""
        _require_text(value)
        pieces = re.split(r"[\\/]", value)
        if value[:1] in ("/", "\\") or ":" in value or _hidden(pieces) or ".." in pieces:
            raise SafeModeError(f"{value!r} must be a plain name inside its folder")
        return value

    def suffix(self, value):
        """Text that Blender puts between a file's name and its ending. The ending
        stays the one that was checked, so ".L" and ".R", which are common, are fine.
        `_require_named_stills` looks at the one case where it doesn't."""
        _require_text(value)
        if re.search(r"[\\/:]", value):
            raise SafeModeError(f"{value!r} may not contain a folder")
        return value

    def python_path(self, value):
        """A path for one of Python's own functions, such as `os.listdir`."""
        _require_text(value)
        if value.startswith("//"):
            raise SafeModeError(
                f"only Blender knows what '//' means; use bpy.path.abspath({value!r})"
            )
        self._place(value)
        return value

    def files(self, value):
        """The `files` option: names that Blender joins to `directory`."""
        checked = []
        for entry in value:
            name = entry["name"]
            self.part(name)
            if re.search(r"[\\/]", name):
                raise SafeModeError(f"{name!r} must be a file name without a folder")
            self._require_known_type(name)
            checked.append({"name": name})
        return checked

    def opening(self, command):
        """Stands in for a command that may open several `files` of one folder. Each
        can be a link that leads out of it."""

        def checked_command(*arguments, **options):
            folders = {options.get("directory"), os.path.dirname(options.get("filepath") or "")}
            for folder in folders - {None, ""}:  # which one counts depends on the command
                for entry in options.get("files") or ():
                    self.file(os.path.join(folder, entry["name"]))
            return command(*arguments, **options)

        return checked_command

    def options(self, values):
        """`**` options of a command: the same rules as written-out ones."""
        return self._options(values, self._rules["path_options"])

    def stored_options(self, values):
        """`options` for a command that keeps a path in the scene."""
        return self._options(values, self._rules["stored_path_options"])

    def _options(self, values, path_options):
        checked = dict(values)
        for name in self._rules["spelled_out_options"].intersection(checked):
            raise SafeModeError(f"write {name}= out in the call instead of using **")
        for name in set(path_options).intersection(checked):
            checked[name] = getattr(self, path_options[name])(checked[name])
        if "type" in checked:
            self.node(checked["type"])
        return checked

    def node(self, value):
        """What `.new()` is given: a node type, a name, or something harmless."""
        if not isinstance(value, str):
            return value
        if value in self._rules["forbidden_nodes"] or value.startswith(
            self._rules["forbidden_node_prefix"]
        ):
            raise SafeModeError(f"{value} nodes read files or run code")
        return _without_backslash(value)

    def setting(self, value):
        """What `.format` gives: a video setting, not the method of a text."""
        if callable(value):
            raise SafeModeError(
                "only text written out in the script can be formatted; use an f-string"
            )
        return value

    def rendering(self, command):
        """Stands in for a command that renders."""

        def checked_command(*arguments, **options):
            _require_harmless_scenes()
            self._require_allowed_outputs()
            if options.get("write_still") and not options.get("animation"):
                _require_named_stills()
            return _run_at_once(command, arguments, options)

        return checked_command

    def before_look(self):
        """For this package's own `look`, which renders without writing any files.
        Where they would go doesn't matter then, but what a render runs does."""
        try:
            _require_harmless_scenes()
        except SafeModeError as error:
            raise SafeModeError(
                f"safe mode refused the render: {error}. "
                'shading="material" shows the scene without rendering it'
            ) from None

    def exporting(self, command):
        """Stands in for an export that also writes the scene's images."""

        def checked_command(*arguments, **options):
            # Exporters with this option copy images only when it says so.
            is_optional = "path_mode" in command.get_rna_type().properties
            if not is_optional or options.get("path_mode") == "COPY":
                self._require_harmless_images()
            return _run_at_once(command, arguments, options)

        return checked_command

    def converting(self, command):
        """Stands in for an export that saves some images in another format first."""

        def checked_command(*arguments, **options):
            for image in bpy.data.images:
                _require_one_file(image)
            return _run_at_once(command, arguments, options)

        return checked_command

    def saving(self, command):
        """Stands in for a command that saves images. Without a path, they go to the
        ones stored for them. Which images depends on the window, so all must pass."""

        def checked_command(*arguments, **options):
            if not options.get("filepath"):
                # Before anything is read from one of these paths.
                for image in bpy.data.images:
                    self._require_stored_path(image)
            shown = getattr(bpy.context, "edit_image", None)
            if shown:
                _load(shown)
            self._require_plain_views()
            for image in bpy.data.images:
                _require_one_file(image)
            return _run_at_once(command, arguments, options)

        return checked_command

    def saved(self, image):
        """Stands in for what `.save()` or `.save_render()` is called on. An image is
        checked after the script worked out the path, which can still change a view."""
        if type(image).__name__ != "Image":
            return image

        def save(*arguments, **options):
            if not arguments and "filepath" not in options:
                self._require_stored_path(image)
            self._require_checked_names(image)
            return image.save(*arguments, **options)

        def save_render(*arguments, **options):
            self._require_checked_names(image)
            return image.save_render(*arguments, **options)

        return types.SimpleNamespace(save=save, save_render=save_render)

    def on(self, target):
        """Stands in for `target` while its name, path or a risky switch is written."""
        return _CheckedTarget(self, target)

    def assigned(self, target, name, value):
        """The value for `target.name`, checked by what `target` turned out to be."""
        kind = type(target).__name__
        if name in self._rules["harmless_values"]:
            harmless = self._rules["harmless_values"][name]
            if value is not harmless:
                raise SafeModeError(f"{name!r} may only be set to {harmless}")
            return value
        if name == "name":
            is_code = kind in ("ViewLayer", "FreestyleLineSet")
            return _without_backslash(value) if is_code else value
        if kind == "Library":
            raise SafeModeError("a linked .blend file may not be swapped for another")
        if kind == "RenderSettings" and name == "filepath" and target.use_file_extension:
            return self.output(value)
        if kind in self._rules["cache_owners"]:
            return self.cache(value)
        return getattr(self, self._rules["path_attributes"][name])(value)

    def _place(self, value):
        """The full path of `value`, or "" for an empty one."""
        _require_text(value)
        if not value:
            return ""
        expanded = _expanded(value)
        if "://" in value or SPECIAL_SOURCE.match(expanded):
            raise SafeModeError(f"{value!r} looks like a web address, not a file")
        path = os.path.abspath(expanded)
        _require_text(path)
        # Before anything looks at the file: that alone would contact a server.
        _require_local(value, expanded, path, _with_drive(expanded))
        for place in _readings(expanded):
            if _hidden(re.split(r"[\\/]", place)):
                raise SafeModeError(f"{value!r} is in a hidden folder or is a hidden file")
            if any(_is_inside(place, folder) for folder in self._protected):
                raise SafeModeError(f"{value!r} is inside Blender's own folders")
        return path

    def _require_known_type(self, value):
        ending = os.path.splitext(value)[1].lower()
        if ending in self._rules["file_types"] or re.fullmatch(r"\.blend\d+", ending):
            return
        raise SafeModeError(
            f"{value!r} needs the ending of a 3D, image, video, sound or font file"
            + (f"; {ending!r} is not one" if ending else "")
        )

    def _require_allowed_outputs(self):
        """Look at where a render will write, now that it is about to. The open
        file may hold any path, and a script can change what a path stands for:
        by saving the file elsewhere, or by renaming what a placeholder names."""
        for scene in bpy.data.scenes:
            try:
                self._require_allowed_paths(scene, _render_outputs(scene))
                self.output(scene.render.bake.filepath)
            except SafeModeError as error:
                raise SafeModeError(f"scene {scene.name!r} would render there: {error}") from None
        self._require_plain_views()

    def _require_plain_views(self):
        """A picture with several views becomes several files. Blender puts the suffix
        of a view into the name of its file, or the view's name if the scene that is
        open by then has no such view."""
        for scene in bpy.data.scenes:
            # Even if views are switched off now: an animation can change that.
            for view in scene.render.views:
                try:
                    self.suffix(view.name)
                    self.suffix(view.file_suffix)  # `camera_suffix` is the same text
                except SafeModeError as error:
                    raise SafeModeError(
                        f"a view of scene {scene.name!r} would be part of file names: {error}"
                    ) from None

    def _require_stored_path(self, image):
        """The path stored for an image can come from the open file, or mean another
        place since that file was moved."""
        try:
            self.file(_expanded(image.filepath, image.library))
        except SafeModeError as error:
            raise SafeModeError(
                f"image {image.name!r} would be saved there: {error}. "
                "Use image.save(filepath=...)"
            ) from None

    def _require_checked_names(self, image):
        """`image` is about to be saved to a path that was checked. Nothing else may
        become part of that path."""
        _load(image)
        self._require_plain_views()
        _require_one_file(image)

    def _require_allowed_paths(self, scene, paths):
        check = self.output if scene.render.use_file_extension else self.file
        for path in sorted(paths):
            check(path)

    def _require_harmless_images(self):
        """Some exporters name files after images and volumes, or copy an image's
        file whatever its kind. Both can come from the open file."""
        written = [(volume, []) for volume in bpy.data.volumes]
        written += [(image, _image_files(image)) for image in bpy.data.images]
        for item, files in written:
            try:
                self.part(item.name)
                for name in files:
                    self._require_known_type(name)
                    self.part(re.split(r"[\\/]", name)[-1])
            except SafeModeError as error:
                raise SafeModeError(
                    f"this export would also write {item.name!r} from the open file: {error}"
                ) from None


class _CheckedTarget:
    __slots__ = ("_guard", "_target")

    def __init__(self, guard, target):
        object.__setattr__(self, "_guard", guard)
        object.__setattr__(self, "_target", target)

    def __getattr__(self, name):
        return getattr(self._target, name)

    def __setattr__(self, name, value):
        setattr(self._target, name, self._guard.assigned(self._target, name, value))


def _without_backslash(name):
    """Freestyle puts the names of view layers and line sets into Python code,
    and a backslash lets a name break out of its quotes there."""
    if isinstance(name, str) and "\\" in name:
        raise SafeModeError(f"the name {name!r} may not contain a backslash")
    return name


def _image_files(image):
    """The file names that an export may take over from `image`."""
    names = [image.filepath, *(packed.filepath for packed in image.packed_files)]
    # Without a stored path, packed data is written under the image's name.
    numbered = re.fullmatch(r"(\.\d*)?", os.path.splitext(image.name)[1])
    if image.packed_files and not numbered:
        names.append(image.name)
    return [name for name in names if name]


def _load(image):
    """Have Blender read the file of `image`. Only then are all of its views known."""
    return tuple(image.size)


def _require_one_file(image):
    """Refuse an image that would become one file per view. Those get names stored in
    the image, which can come from the open file, and no script can see them.

    The views of a render are those of its scene, which `_require_plain_views` checks.
    """
    owners = [image, *(scene.render.image_settings for scene in bpy.data.scenes)]
    is_split = any(owner.views_format == "INDIVIDUAL" for owner in owners)
    if is_split and image.is_multiview and image.type != "RENDER_RESULT":
        raise SafeModeError(
            f"image {image.name!r} has several views (stereo). Blender would save each as a "
            "file of its own, named by the image. Copy its pixels to a new image and use that"
        )


def _run_at_once(command, arguments, options):
    """One that waits for the user or goes on in the background would act on
    what is in the file later, not on what was checked."""
    if any(isinstance(item, str) and item.startswith("INVOKE") for item in arguments):
        raise SafeModeError("run this command without 'INVOKE_...', so it finishes right away")
    return command(*arguments, **options)


def _require_harmless_scenes():
    """Refuse to render while the open file holds something rendering would run.

    A script cannot put it there, but it may have opened the file. All scenes
    count, because rendering one can render others.
    """
    for scene in bpy.data.scenes:
        if scene.render.use_freestyle:
            _require_harmless_freestyle(scene)
    for camera in bpy.data.cameras:
        if any(getattr(camera, name, None) for name in CAMERA_CODE):
            raise SafeModeError(f"camera {camera.name!r} runs shader code from the open file")
    for node in (node for tree in _shader_trees() for node in tree.nodes):
        if node.bl_idname == "ShaderNodeScript":
            raise SafeModeError(f"node {node.name!r} runs shader code from the open file")


def _require_harmless_freestyle(scene):
    for layer in scene.view_layers:
        settings = layer.freestyle_settings
        # Whatever its mode is now: an animation can switch it.
        if any(module.script for module in settings.modules):
            raise SafeModeError(
                f"Freestyle in scene {scene.name!r} can run scripts from the open file"
            )
        for name in (layer.name, *(line_set.name for line_set in settings.linesets)):
            _without_backslash(name)


def _require_named_stills():
    """Blender calls a still image ".png" if the render path is only a folder. It puts
    the suffix of a view behind that, where it would be the ending of the file."""
    for scene in bpy.data.scenes:
        if not any("." in view.file_suffix for view in scene.render.views):
            continue
        for camera in _cameras(scene):
            path = _filled_in(scene.render.filepath, scene, scene, camera)
            if not re.split(r"[\\/]", path)[-1].strip("."):
                raise SafeModeError(
                    f"scene {scene.name!r} would render to {path!r}, which is only a folder, "
                    "and its views have suffixes with a dot; give the file a name"
                )


def _render_outputs(scene):
    """The paths that rendering `scene` may write to, without frame and ending."""
    outputs = [(scene.render.filepath, scene, None), *_compositor_outputs(scene)]
    return {
        _filled_in(path, owner, scene, camera, node)
        for camera in _cameras(scene)
        for path, owner, node in outputs
    }


def _compositor_outputs(scene):
    # Before Blender 5, each scene had its own tree instead of a node group.
    own_tree = getattr(scene, "node_tree", None)
    trees = [*bpy.data.node_groups, *([own_tree] if own_tree else [])]
    for tree, node in ((tree, node) for tree in trees for node in tree.nodes):
        if node.bl_idname == "CompositorNodeOutputFile":
            yield from ((path, tree, node) for path in _node_outputs(node))


def _node_outputs(node):
    """The paths of a File Output node, put together the way Blender does it."""
    if hasattr(node, "file_output_items"):  # Blender 5 uses every text as it is
        start = _with_slash(node.directory) + node.file_name
        return [start, *(start + item.name for item in node.file_output_items)]
    folder = _with_slash(node.base_path) if node.base_path else ""
    return [folder, *(folder + slot.path.lstrip("\\/") for slot in node.file_slots)]


def _with_slash(folder):
    return folder if folder.endswith(("\\", "/")) else folder + "/"


def _cameras(scene):
    """The cameras `scene` may use. A marker switches to its own while rendering."""
    return [scene.camera, *(marker.camera for marker in scene.timeline_markers if marker.camera)]


def _filled_in(path, owner, scene, camera, node=None):
    """`path` after Blender has replaced `{scene_name}` and the like. It belongs to
    `owner`, which may come from another file."""
    _require_text(path)  # Blender cuts it off before it fills anything in
    if bpy.app.version < (4, 5):
        return path
    own_file = bpy.data.filepath
    library = _expanded(owner.library.filepath) if owner.library else own_file
    values = {
        "scene_name": _as_file_name(scene.name),
        "camera_name": _as_file_name(camera.name if camera else ""),
        "node_name": _as_file_name(node.name if node else ""),
    }
    for ending, file in (("", own_file), ("_lib", library)):
        folder, name = os.path.split(file)
        values[f"blend_dir{ending}"] = os.path.join(folder or ".", "")
        values[f"blend_name{ending}"] = os.path.splitext(name)[0] or "Unsaved"

    def value(found):
        if found[1] is None:  # "{{" stands for "{"
            return found[0][0]
        # The others are numbers, about as long as their placeholders.
        return values.get(found[1], "0" * len(found[0]))

    return re.sub(r"\{\{|\}\}|\{(\w+)[^{}]*\}", value, path)


def _as_file_name(name):
    """`name` as Blender cleans it for use in a path."""
    name = re.sub(r'[\x01-\x1f/\\?*:|"<>]', "_", name)
    return name if name.strip(".") else "_" * len(name)


def _shader_trees():
    owners = [*bpy.data.materials, *bpy.data.worlds, *bpy.data.lights, *bpy.data.linestyles]
    trees = [owner.node_tree for owner in owners if owner.node_tree]
    return trees + list(bpy.data.node_groups)


def _require_text(value):
    if type(value) is not str:
        raise SafeModeError(f"a path must be text, not {type(value).__name__}")
    if len(value.encode("utf-8", "surrogatepass")) > MAX_PATH_BYTES:
        raise SafeModeError(f"a path may not be longer than {MAX_PATH_BYTES} bytes")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise SafeModeError("a path may not contain control characters")


def _require_local(value, *spellings):
    """Refuse Windows network shares, which would send the user's login there."""
    if os.name != "nt":
        return
    # The open file may be on a share itself.
    if set().union(*map(network_shares, spellings)) - network_shares(bpy.data.filepath):
        raise SafeModeError(f"{value!r} is on a network share")
    # "script.py:x.png" writes into script.py.
    if any(":" in os.path.splitdrive(path)[1] for path in spellings):
        raise SafeModeError(f"{value!r} may not contain ':'")


def network_shares(path):
    """The network shares that Windows would contact to look for `path`. That alone
    sends the user's login there, so links are read here, never followed."""
    if os.name != "nt" or not path:
        return set()
    for _ in range(64):  # Windows itself gives up after 63 links
        full_path = os.path.abspath(path)
        shares = {_share(path), _share(full_path)} - {""}
        followed = None if shares else _without_first_link(full_path)
        if followed is None:
            return shares
        path = followed
    return set()


def _share(path):
    """The Windows network share that `path` is on, or "" for a local path."""
    path = path.replace("/", "\\").lower()
    if path.startswith("\\\\") and path[2:4] not in ("?\\", ".\\"):
        return os.path.splitdrive(path)[0] or path
    # The rest are special spellings, which can also lead to a share.
    return path if path.startswith(("\\\\", "\\??\\")) else ""


def _without_first_link(path):
    """`path` with its first link replaced by where that leads, or None without one."""
    drive, rest = os.path.splitdrive(path)
    place = drive + "\\"
    pieces = rest.strip("\\").split("\\")
    for index, piece in enumerate(pieces):
        target = _link_target(place + piece)
        if target:
            return "\\".join([os.path.join(place, target), *pieces[index + 1:]])
        place += piece + "\\"
    return None


def _link_target(place):
    """Where the link or junction at `place` leads, or "" if it isn't one."""
    try:
        target = os.readlink(place)
    except (OSError, ValueError):  # ValueError: special, but not a link
        if os.path.islink(place):
            raise  # it leads somewhere, but not even Windows says where
        return ""
    special = target.lower()
    if special.startswith("\\\\?\\unc\\"):
        return "\\\\" + target[8:]
    if special.startswith("\\\\?\\volume{") and special.endswith("}\\"):
        return ""  # a disk of this computer that has a folder instead of a letter
    return target[4:] if special[:4] == "\\\\?\\" and special[5:7] == ":\\" else target


def _expanded(value, library=None):
    """`value` with the "//" at its start replaced, the way Blender's own code does
    it. `bpy.path.abspath` takes "///x" for "/x" instead."""
    if not value.startswith("//"):
        return value
    source = _expanded(library.filepath) if library else bpy.data.filepath
    return os.path.join(os.path.dirname(source), "") + value[2:]


def _full_path(value):
    """What `value` stands for. Many commands don't know Blender's "//" and would
    take it for the top folder, or on Windows for a network share."""
    if not value:
        return value
    path = os.path.abspath(_expanded(value))
    return os.path.join(path, "") if value.endswith(("/", os.sep)) else path


def _readings(path):
    """Every place `path` can lead to. On every system, some of Blender reads a
    backslash as "/" and some does not. And "link/.." is the folder around the
    link's target for the system, but the folder around the link for Blender."""
    places = set()
    for spelling in (path, path.replace("\\", "/"), _with_drive(path).replace("\\", "/")):
        shortened = os.path.abspath(spelling)
        places |= {shortened, os.path.realpath(shortened), os.path.realpath(spelling)}
    return places


def _with_drive(path):
    """`path` on the drive that some of Blender takes it to be on."""
    if os.name == "nt":  # without a drive, the one that Windows itself is on
        return os.path.join(os.environ.get("SystemDrive", "C:") + "\\", path)
    # Elsewhere, "C:/x" is "/c/x".
    return re.sub(r"^([A-Za-z]):(?=[\\/])", lambda drive: "/" + drive[1].lower(), path)


def _hidden(pieces):
    return any(piece.startswith(".") and piece not in (".", "..") for piece in pieces)


def _is_inside(path, folder):
    path = os.path.normcase(os.path.realpath(path))
    folder = os.path.normcase(os.path.realpath(folder))
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # different Windows drives
        return False


def _blender_folders():
    """Where Blender keeps its settings, startup file, add-ons and own scripts,
    and the program itself."""
    program = os.path.dirname(bpy.app.binary_path)
    # On a Mac, the program is a few folders deep in "Blender.app".
    folders = [re.sub(r"(\.app)/Contents/MacOS$", r"\1", program)]
    folders += [bpy.utils.resource_path(kind) for kind in ("USER", "LOCAL", "SYSTEM")]
    folders += [bpy.utils.user_resource(kind) for kind in ("CONFIG", "SCRIPTS")]
    versions = [
        os.path.dirname(folder)
        for folder in folders
        if re.fullmatch(r"\d+\.\d+", os.path.basename(folder))
        and "blender" in os.path.dirname(folder).lower()
    ]
    return [folder for folder in folders + versions if folder]
