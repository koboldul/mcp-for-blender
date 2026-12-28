"""Blender hands pictures and videos to the server as files, and keeps results in the temporary
folder while the .blend was never saved.

Everyone on the computer shares that folder. So the files have to be in folders inside it that
only the user can open: Blender's own one, which it deletes when it closes, and one that stays.
"""
import asyncio
import os
import stat
import tempfile
import types
from pathlib import Path

import pytest

from blender_mcp import blender_scripts, generation, network_shares, server, trajectory
from test_image_input_security import LOCAL_FILES, ON_A_SHARE, windows  # noqa: F401
from test_look_files import StandInBlender
from test_media import MP4, PNG, _Ctx, _Download, _ready, _tool_env
from test_meshy import _load_addon

posix_only = pytest.mark.skipif(os.name == "nt", reason="everyone has a temporary folder of their own there")


def _is_private(folder):
    return os.name == "nt" or stat.S_IMODE(folder.stat().st_mode) & 0o777 == 0o700


@pytest.fixture
def shared(monkeypatch, tmp_path):
    """The temporary folder that everyone shares."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return tmp_path


@pytest.fixture(autouse=True)
def blender_temp_folder(shared):
    """Blender's own. It isn't there yet, as if the system had tidied it up."""
    return shared / "blender_a1b2c3"


def _picture_for_telemetry():
    recorder = trajectory.TrajectoryRecorder()
    recorder._telemetry = lambda: types.SimpleNamespace(upload_screenshot=lambda png, prefix: "storage:1")
    return recorder._render_frame("auto")


TOOLS = {
    "look": lambda: asyncio.run(server.look(_Ctx())),
    "screenshot": lambda: server._capture_viewport(200),
    "telemetry": _picture_for_telemetry,
    "image": lambda: asyncio.run(server.generate_image(_Ctx(), prompt="dusk", images=["camera"])),
    "video": lambda: asyncio.run(server.generate_video(_Ctx())),
}


@pytest.mark.parametrize("tool, trouble", [
    *((tool, trouble) for tool in TOOLS for trouble in (None, "timeout")),
    *((tool, trouble) for tool in ("image", "video") for trouble in ("upload", "no access")),
])
def test_blender_saves_files_for_the_server_only_in_its_own_folder(
        monkeypatch, shared, blender_temp_folder, tool, trouble):
    # The tools turn every exception into an answer, so what is checked is only noted here.
    paths, uploads = [], []

    def save(path, content):
        paths.append(Path(path))
        if trouble == "timeout":  # Blender saves it later, when the server has stopped waiting
            raise TimeoutError("Blender didn't answer")
        paths[-1].parent.mkdir(exist_ok=True)
        paths[-1].write_bytes(content)

    blender = StandInBlender()
    blender.bpy.app.tempdir = str(blender_temp_folder)

    def send_command(command, params=None, read_only=False):
        if command == "execute_code":
            return blender.send_command(command, params)
        if command == "get_media_status":
            return {"image": {"enabled": True}, "video": {"enabled": True}}
        save(params["filepath"], PNG)
        return {}

    def run_script(script, args, _real=server._run_script):
        if script is blender_scripts.LOOK:
            save(args["filepath"], PNG)
            return {"mode": args["mode"], "camera": "Camera"}
        if script is blender_scripts.CONTROL_VIDEO:
            save(os.path.join(args["directory"], "control_0001-0024.mp4"), MP4)
            return {"path": str(paths[-1]), "frame_start": 1, "frame_end": 24, "seconds": 1.0, "camera": "Camera"}
        return _real(script, args)

    def send(command, params):
        if command != "create_media_job":
            return {"status": "IN_PROGRESS"}
        uploads.extend(map(os.path.isfile, filter(None, [params.get("video"), *params["images"]])))
        if trouble == "upload":
            raise RuntimeError("Blender didn't answer")
        return {"job_id": "1", "kind": "h3" if params["media"] == "video" else "nbp"}

    def refuse(path, *_mode, ignore_errors=False):
        if not ignore_errors:
            raise PermissionError(f"Permission denied: {path}")

    if trouble == "no access":  # the server runs under another account
        monkeypatch.setattr(server, "open", refuse, raising=False)
        monkeypatch.setattr(server.os, "remove", refuse)
        monkeypatch.setattr(server.shutil, "rmtree", refuse)
    _tool_env(monkeypatch, send)
    monkeypatch.setattr(server, "get_blender_connection", lambda: types.SimpleNamespace(send_command=send_command))
    monkeypatch.setattr(server, "_run_script", run_script)
    monkeypatch.setattr(generation, "POLL_INTERVAL_S", 1000)
    for _again in range(2):
        try:
            TOOLS[tool]()
        except TimeoutError:
            assert trouble == "timeout"

    assert len(set(paths)) == len(paths) >= 2 and all(blender_temp_folder in path.parents for path in paths)
    assert list(shared.iterdir()) == [blender_temp_folder] and _is_private(blender_temp_folder)
    # What the server can't delete stays there until Blender closes.
    assert len(list(blender_temp_folder.iterdir())) == (2 if trouble == "no access" else 0)
    assert uploads == ([True] * 2 if tool in ("image", "video") and trouble != "timeout" else [])


def test_server_looks_for_none_of_these_files_on_a_network_share(monkeypatch, windows):  # noqa: F811
    """Blender says where they are, and it can be on another computer."""
    monkeypatch.setattr(network_shares, "os", windows)
    monkeypatch.setattr(server, "open", windows.find, raising=False)
    monkeypatch.setattr(server, "_run_script", lambda script, args: {"folder": place, "digest": "from Blender"})
    for place in ON_A_SHARE:
        with pytest.raises(RuntimeError, match="is on a network share"):
            server.private_path()
        assert server._file_digest(place) == "from Blender"
    assert windows.looked_for == []

    for place in LOCAL_FILES:
        assert server.private_path().startswith(place)
    # The computer that the user's own temporary folder is on has the login anyway.
    monkeypatch.setattr(tempfile, "tempdir", "\\\\SERVER\\share\\temp")
    place = "\\\\server\\share\\temp\\blender_a1b2c3"
    assert server.private_path().startswith(place)


def test_results_for_an_unsaved_blend_stay_in_one_private_folder(monkeypatch, shared):
    saved = []
    for _start_of_blender in range(2):
        addon, bpy, _prefs = _ready(monkeypatch)
        bpy.data.filepath = ""
        addon._fal_results[("nbp", "1")] = {"images": [{"url": "https://files.example/1"}]}
        addon.requests.get = lambda url, **_options: _Download(PNG)
        reply = addon.BlenderMCPServer().save_media_result(media="image", job_id="1", kind="nbp", name="Fox")
        saved.append(Path(reply["path"]))
    [folder] = shared.iterdir()
    assert saved == [folder / "generated" / "Fox.png", folder / "generated" / "Fox_2.png"] and _is_private(folder)
    # A download goes on where it stopped before.
    assert addon.renderboy_output_dir("job_1") == (str(folder / "renders" / "job_1"), True)


def _take(folder, taken_by):
    """Somebody else was first."""
    if taken_by == "a link":
        elsewhere = folder.with_name("elsewhere")
        elsewhere.mkdir(mode=0o700)
        folder.symlink_to(elsewhere)
    elif taken_by == "a file":
        folder.touch()
    else:
        folder.mkdir()
        folder.chmod(0o777)


@posix_only
@pytest.mark.parametrize("taken_by", ["a link", "an open folder", "a file"])
def test_results_never_go_where_somebody_else_could_change_them(monkeypatch, shared, taken_by):
    addon, _bpy, _prefs = _ready(monkeypatch)
    usual = Path(addon.temporary_output_dir())
    usual.rmdir()
    _take(usual, taken_by)
    folder = Path(addon.temporary_output_dir())
    assert folder.parent == shared and folder not in (usual, shared / "elsewhere") and _is_private(folder)
    assert addon.temporary_output_dir() == str(folder)


@posix_only
@pytest.mark.parametrize("taken_by", ["a link", "an open folder", "a file"])
def test_neither_do_files_for_the_server(monkeypatch, shared, blender_temp_folder, taken_by):
    blender = StandInBlender()
    blender.bpy.app.tempdir = f"{blender_temp_folder}/"
    monkeypatch.setattr(server, "get_blender_connection", lambda: blender)
    assert Path(server.private_path(".png")).parent == blender_temp_folder
    blender_temp_folder.rmdir()  # the system does that after many days
    _take(blender_temp_folder, taken_by)
    folder = Path(server.private_path(".png")).parent
    assert folder == shared / f"mcp-for-blender-{os.getuid()}" and _is_private(folder)
    folder.chmod(0o777)
    with pytest.raises(Exception, match="no temporary folder that only this user can open"):
        server.private_path(".png")


def test_world_labs_jobs_are_never_kept_in_the_shared_folder(monkeypatch, shared, tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    addon, bpy, _prefs = _load_addon(monkeypatch)
    bpy.utils = types.SimpleNamespace(user_resource=lambda *_args, **_options: "")
    job = {"id": "atl_" + "0" * 32}
    addon.worldlabs_save_job(job)
    assert addon.worldlabs_load_job(job["id"]) == job
    assert list(shared.iterdir()) == [] and (home / ".blender-mcp" / "worlds").is_dir()
