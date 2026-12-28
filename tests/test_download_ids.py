"""An id only names a model. It must not lead a download to another address or folder.

The AI passes these ids on, and it may have read them in a stranger's text.
"""
import os
import types

import pytest

from test_meshy import _load_addon

ELSEWHERE = ("../../me", "..", "a/b", "a\\b", "a?b", "a#b", "a%2fb", "a.b", "a\n", "")


@pytest.mark.parametrize("command, address", [
    ("get_sketchfab_model_preview", "https://api.sketchfab.com/v3/models/4f1D"),
    ("download_sketchfab_model", "https://api.sketchfab.com/v3/models/4f1D/download"),
])
def test_a_sketchfab_id_is_only_letters_and_digits(monkeypatch, command, address):
    addon, _bpy, _prefs = _load_addon(monkeypatch, use_sketchfab=True, sketchfab_api_key="key")
    asked = []
    addon.requests.get = lambda url, **_options: asked.append(url) or types.SimpleNamespace(status_code=500)
    run = getattr(addon.BlenderMCPServer(), command)
    for uid in ELSEWHERE:
        assert "isn't the id of a Sketchfab model" in run(uid)["error"]
    assert asked == []
    run("4f1D")
    assert asked == [address]


@pytest.mark.parametrize("command", ["import_generated_asset_fal_ai", "import_generated_asset_main_site"])
def test_a_hyper3d_id_stays_out_of_the_file_name(monkeypatch, tmp_path, command):
    addon, _bpy, _prefs = _load_addon(monkeypatch, use_hyper3d=True, hyper3d_api_key="key", hyper3d_mode="FAL_AI")
    folder = tmp_path / "temp"
    folder.mkdir()
    monkeypatch.setattr(addon.tempfile, "tempdir", str(folder))
    model = {"name": "a.glb", "url": "https://files.example/a.glb"}
    reply = types.SimpleNamespace(
        json=lambda: {"model_mesh": model, "list": [model]},
        raise_for_status=lambda: None,
        iter_content=lambda chunk_size: [b"glTF"],
    )
    asked, saved = [], []
    addon.requests.get = lambda url, **_options: asked.append(url) or reply
    addon.requests.post = lambda url, **_options: asked.append(url) or reply
    monkeypatch.setattr(addon.BlenderMCPServer, "_clean_imported_glb", lambda _self, filepath, **_o: saved.append(filepath))

    server = addon.BlenderMCPServer()
    getattr(server, command)("../outside?x", "Car")
    assert [os.path.dirname(path) for path in saved] == [str(folder)]
    assert not list(tmp_path.glob("outside*"))
    assert not any("outside" in url and "..%2Foutside%3Fx" not in url for url in asked)


def test_a_hyper3d_id_stays_one_part_of_the_address(monkeypatch):
    addon, _bpy, _prefs = _load_addon(monkeypatch, use_hyper3d=True, hyper3d_api_key="key", hyper3d_mode="FAL_AI")
    asked = []
    addon.requests.get = lambda url, **_options: asked.append(url) or types.SimpleNamespace(json=dict)
    addon.BlenderMCPServer().poll_rodin_job_status_fal_ai("../me?a#b")
    assert asked == ["https://queue.fal.run/fal-ai/hyper3d/requests/..%2Fme%3Fa%23b/status"]


@pytest.mark.parametrize("named", [
    {"role": "../../outside", "format": "glb"}, {"role": "{folder}/outside", "format": "glb"},
    {"role": "..\\..\\outside", "format": "glb"}, {"role": "model", "format": "/../../outside"},
    {"role": "../..", "format": "/.."}, {"file_name": "..", "role": "../outside"}, {"file_name": "../../outside.glb"}, {},
])
def test_what_premium_calls_a_file_leads_to_no_other_folder(monkeypatch, tmp_path, named):
    addon, _bpy, _prefs = _load_addon(monkeypatch)
    folder = tmp_path / "a" / "download"
    folder.mkdir(parents=True)
    named = {key: value.format(folder=tmp_path) for key, value in named.items()}
    addon.requests.get = lambda url, **_options: types.SimpleNamespace(
        raise_for_status=lambda: None, iter_content=lambda chunk_size: [b"glTF"])
    files = [{"role": "model", "format": "glb", "url": "https://files.example/1"}, {**named, "url": "https://files.example/2"}]
    addon._download_model_files(files, str(folder))
    saved = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert len(saved) == 2 and {path.parent for path in saved} == {folder}
    assert all("\\" not in path.name for path in saved)


@pytest.mark.parametrize("names, tells_a_from_big_a", [
    (("2_chair.glb", "chair.glb", "chair.glb"), True), (("Chair.glb", "chair.glb"), False),
])
def test_downloaded_files_with_the_same_name_do_not_replace_each_other(monkeypatch, tmp_path, names, tells_a_from_big_a):
    addon, _bpy, _prefs = _load_addon(monkeypatch)
    if not tells_a_from_big_a:  # as on Windows and macOS
        monkeypatch.setattr(addon.osp, "lexists", lambda path: path.lower() in {
            str(file).lower() for file in tmp_path.iterdir()})
    addon.requests.get = lambda url, **_options: types.SimpleNamespace(
        raise_for_status=lambda: None, iter_content=lambda chunk_size: [url.encode()])
    urls = [f"https://files.example/{number}" for number in range(len(names))]
    path, _format = addon._download_model_files(
        [{"role": "model", "file_name": name, "url": url} for name, url in zip(names, urls)], str(tmp_path))
    assert open(path).read() == urls[0]
    assert sorted(file.read_text() for file in tmp_path.iterdir()) == urls
    assert tells_a_from_big_a or len({file.name.lower() for file in tmp_path.iterdir()}) == len(names)


SERVICES = {
    "use_hyper3d": True, "hyper3d_api_key": "key", "hyper3d_mode": "FAL_AI", "polypizza_api_key": "key",
    "tripo_api_key": "key", "meshy_api_key": "key", "fal_api_key": "key",
}


@pytest.mark.parametrize("command, options", [
    ("poll_rodin_job_status_fal_ai", {"request_id": ".."}),
    ("import_generated_asset_fal_ai", {"request_id": "..", "name": "Car"}),
    ("search_polypizza_models", {"query": ".."}),
    ("download_polypizza_model", {"model_id": ".."}),
    ("poll_tripo_job_status", {"task_id": ".."}),
    ("poll_meshy_job_status", {"task_id": "..", "kind": "i2m"}),
    ("poll_rig_job", {"job_id": "..", "kind": "meshy"}),
    ("poll_media_job", {"media": "video", "job_id": "..", "kind": "h3"}),
    ("poll_media_job", {"media": "image", "job_id": "..", "kind": "prm"}),
])
def test_an_id_of_dots_asks_no_other_address(monkeypatch, command, options):
    """Escaping can't help here: `requests` reads "%2E%2E" as ".." too."""
    addon, _bpy, _prefs = _load_addon(monkeypatch, **SERVICES)
    asked = []
    for method in ("get", "post", "request"):
        setattr(addon.requests, method, lambda *address, **_options: asked.append(address))
    server = addon.BlenderMCPServer()
    for dots in ("..", "."):
        given = {name: dots if value == ".." else value for name, value in options.items()}
        try:
            answer = getattr(server, command)(**given)
        except ValueError as refusal:
            answer = {"error": str(refusal)}
        assert f"{dots!r} isn't an id or a name" in answer["error"]
    assert asked == []
