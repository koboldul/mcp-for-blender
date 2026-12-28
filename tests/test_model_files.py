"""A model from an online service may only name files that came with it.

Blender opens whatever a model names. On Windows, opening a file on a network share sends the
user's login there. The names are read the way Windows does on every system, so these tests work
anywhere.
"""
import ast
import io
import json
import types
import zipfile

import pytest

from conftest import ROOT_ADDON, SMALL_GLB, glb
from test_meshy import _load_addon

ON_A_SHARE = (
    "//server/share/wood.png", "\\\\öffice\\share\\wood.png", "\\\\server\\share\\wood.png", "/\\server/share/wood.png",
    "\\\\?\\UNC\\server\\share\\wood.png", "\\\\server@80\\share\\wood.png", "\\??\\UNC\\server\\share\\wood.png",
)
OUTSIDE = (*ON_A_SHARE, "/etc/wood.png", "\\wood.png", "C:\\wood.png", "C:wood.png", "../wood.png",
           "..\\wood.png", "textures/../../wood.png")
INSIDE = ("wood.png", "textures/wood.png", "textures\\wood.png", "./wood.png", "textures/../wood.png",
          "..wood.png", "wood..png")


@pytest.fixture
def addon(monkeypatch):
    """The add-on, with Blender's importers replaced by ones that note what they are given."""
    module, bpy, _prefs = _load_addon(monkeypatch)
    module.imported = []

    def importer(name):
        return lambda filepath: module.imported.append((name, filepath))

    bpy.ops = types.SimpleNamespace(
        import_scene=types.SimpleNamespace(gltf=importer("gltf"), fbx=importer("fbx"), obj=importer("old obj")),
        wm=types.SimpleNamespace(obj_import=importer("obj")),
    )
    return module


def _file(folder, name, content):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return str(path)


# ------------------------------------------------------------------ glTF and GLB

def _percent(name):
    return "".join(f"%{ord(character):02X}" if character in "\\/:." else character for character in name)


def _gltf(uri, where="images"):
    parts = {"images": {"images": [{"name": "Wood"}, {"uri": uri}]}, "buffers": {"buffers": [{"uri": uri}]},
             "an extension": {"extensions": {"EXT_lights": {"lights": [{"profile": {"uri": uri}}]}}}}
    return json.dumps({"asset": {"version": "2.0"}, **parts[where]}).encode("utf-8")


@pytest.mark.parametrize("pack", [bytes, glb], ids=["gltf", "glb"])
@pytest.mark.parametrize("name", [*OUTSIDE, *map(_percent, OUTSIDE), "data:,/../../wood.png"])
def test_a_gltf_that_names_a_file_elsewhere_is_refused(addon, tmp_path, name, pack):
    for where in ("images", "buffers", "an extension"):
        with pytest.raises(addon.Refused, match="names a file outside its own folder"):
            addon.import_gltf(_file(tmp_path, "a.glb", pack(_gltf(name, where))))
    assert addon.imported == []


@pytest.mark.parametrize("pack", [bytes, glb], ids=["gltf", "glb"])
@pytest.mark.parametrize("name", [*INSIDE, "white%20oak.png", "data:image/png;base64,//8A/..+C:/", 7, None])
def test_a_gltf_with_its_own_files_is_imported(addon, tmp_path, name, pack):
    path = _file(tmp_path, "a.glb", pack(_gltf(name)))
    addon.import_gltf(path)
    assert addon.imported == [("gltf", path)]


@pytest.mark.parametrize("content", [
    b"", b"[" * 200_000, b"<html>Sign in</html>", b"glTF", SMALL_GLB[:30], b"\xff\xfe" + '{"asset": {}}'.encode("utf-16-le")])
def test_what_cannot_be_read_is_refused(addon, tmp_path, content):
    with pytest.raises(addon.Refused, match="isn't a glTF model"):
        addon.import_gltf(_file(tmp_path, "a.glb", content))
    assert addon.imported == []


# ------------------------------------------------------------------ OBJ and its material files

OBJ = "# made by a service\nmtllib model.mtl\no Chair\nv 0 0 0\nvn 0 0 1\nusemtl Wood\nf 1//1 1//1 1//1\n"
MTL = "# C:\\work\\chair.blend, //render/farm\nnewmtl Wood\nKd 0.8 0.8 0.8\nillum 2\nmap_Kd {}\n"


def _obj(folder, obj=OBJ, **materials):
    for name, content in materials.items():
        _file(folder, name.replace("__", "/").replace("_", "."), content)
    return _file(folder, "model.obj", obj)


@pytest.mark.parametrize("version, importer", [((3, 6, 0), "old obj"), ((4, 0, 0), "obj")])
@pytest.mark.parametrize("name", [*INSIDE, "white oak.png", '"white oak.png"', "-s 1 1 1 -o 0 -0.5 0 -bm 0.3 wood.png"])
def test_an_obj_with_its_own_files_is_imported(addon, tmp_path, name, version, importer):
    addon.bpy.app.version = version
    path = _obj(tmp_path, model_mtl=MTL.format(name))
    addon.import_obj(path)
    assert addon.imported == [(importer, path)]


@pytest.mark.parametrize("statement", [
    "map_Kd {}", "\tMAP_KD {}", "bump -bm 0.3 {}", "map_Bump {}", "refl -type sphere {}", "disp {}", "norm {}",
    'map_Kd "{}"', "map_Kd white oak {}", "Kd 1 1 1\\\nmap_Kd {}", "map_Kd \\ \r\n {}",
])
def test_a_material_that_names_a_file_elsewhere_is_refused(addon, tmp_path, statement):
    for name in OUTSIDE:
        path = _obj(tmp_path, model_mtl=f"newmtl Wood\n{statement.format(name)}\n")
        with pytest.raises(addon.Refused, match="names a file outside its own folder"):
            addon.import_obj(path)
    assert addon.imported == []


@pytest.mark.parametrize("name", [
    '/"/server/share/wood.png', '"/"/server/share/wood.png', "1//server/share/wood.png", '."./wood.png', 'oak"/etc/wood.png"'])
def test_quotes_and_numbers_hide_no_name(addon, tmp_path, name):
    """Blender's versions drop quotes inside a name, take what is between them, or take a number
    off its start."""
    with pytest.raises(addon.Refused):
        addon.import_obj(_obj(tmp_path, model_mtl=MTL.format(name)))


@pytest.mark.parametrize("library, reason", [
    *((library, "names a file outside its own folder") for library in (
        "../model.mtl", "//server/share/model.mtl", '"C:/model.mtl"', "a.mtl /b.mtl", "\\\n../model.mtl")),
    *((library, "aren't in an .mtl file") for library in ("notes.txt", "model.mtl notes", "model")),
])
def test_a_material_file_elsewhere_or_of_another_kind_is_refused(addon, tmp_path, library, reason):
    with pytest.raises(addon.Refused, match=reason):
        addon.import_obj(_obj(tmp_path, OBJ.replace("model.mtl", library), notes_txt=MTL.format("wood.png")))
    assert addon.imported == []


def test_every_material_file_of_the_download_counts(addon, tmp_path):
    """Blender also takes the one that has the model's name, even if the model doesn't mention it."""
    path = _obj(tmp_path, "mtllib materials/wood.mtl\nv 0 0 0\n", materials__wood_mtl=MTL.format("../textures/wood.png"))
    addon.import_obj(path)
    assert addon.imported == [("obj", path)]
    for name in ("model.mtl", "materials/OAK.MTL"):
        _file(tmp_path, name, MTL.format("../../wood.png"))
        with pytest.raises(addon.Refused):
            addon.import_obj(path)
        (tmp_path / name).unlink()


# ------------------------------------------------------------------ FBX

def _fbx(field, name):
    """A piece of a binary FBX file: a field with a text in it."""
    text = name.encode("utf-8")
    return b"Kaydara FBX Binary  \0" + bytes([len(field)]) + field + b"S" + len(text).to_bytes(4, "little") + text


@pytest.mark.parametrize("field", [b"RelativeFilename", b"FileName", b"Filename", b"Texture"])
def test_an_fbx_that_names_a_file_on_the_network_is_refused(addon, tmp_path, field):
    for name in (*ON_A_SHARE, "/\\\\server\\share\\wood.png"):
        with pytest.raises(addon.Refused, match="on a network share"):
            addon.import_fbx(_file(tmp_path, "a.fbx", _fbx(field, name)))
    assert addon.imported == []


@pytest.mark.parametrize("name", ["wood.png", "model.fbm\\wood.png", "C:\\Users\\artist\\wood.png", "/tmp/job/wood.png", ""])
def test_an_fbx_may_hold_the_paths_of_the_computer_that_made_it(addon, tmp_path, name):
    path = _file(tmp_path, "a.fbx", _fbx(b"FileName", name))
    addon.import_fbx(path)
    assert addon.imported == [("fbx", path)]


# ------------------------------------------------------------------ what uses it

def _zip(**files):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name, content in files.items():
            archive.writestr(name.replace("_", "."), content)
    return packed.getvalue()


def _serve(addon, content, **answer):
    """Every address answers with this file, and with `answer` as JSON."""
    addon.requests.get = addon.requests.post = lambda url, **_options: types.SimpleNamespace(
        status_code=200, headers={}, content=content, json=lambda: answer, raise_for_status=lambda: None,
        iter_content=lambda chunk_size: [content])


BAD_GLB = glb(_gltf(ON_A_SHARE[0]))
SERVICES = {
    "hyper3d": (BAD_GLB, lambda server: server.import_generated_asset_main_site("1", "A")),
    "hyper3d on fal": (BAD_GLB, lambda server: server.import_generated_asset_fal_ai("1", "A")),
    "sketchfab": (_zip(scene_gltf=_gltf(ON_A_SHARE[0])), lambda server: server.download_sketchfab_model("4f1D")),
    "poly pizza": (BAD_GLB, lambda server: server.download_polypizza_model("4f1D")),
    "tripo": (BAD_GLB, lambda server: server.import_generated_asset_tripo("A", model_url="https://a.example/a.glb")),
    "meshy": (BAD_GLB, lambda server: server.import_generated_asset_meshy("A", model_url="https://a.example/a.glb")),
    "meshy fbx": (_fbx(b"FileName", ON_A_SHARE[0]),
                  lambda server: server.import_generated_asset_meshy("A", model_url="https://a.example/a.fbx")),
    "hunyuan": (BAD_GLB, lambda server: server.import_generated_asset_hunyuan_ai("A", "https://a.example/a.glb")),
    "hunyuan zip": (_zip(model_obj=OBJ, model_mtl=MTL.format(ON_A_SHARE[0])),
                    lambda server: server.import_generated_asset_hunyuan_ai("A", "https://a.example/a.zip")),
}


@pytest.mark.parametrize("content, download", SERVICES.values(), ids=SERVICES)
def test_the_user_is_told_why_and_nothing_stays_behind(addon, monkeypatch, tmp_path, content, download):
    monkeypatch.setattr(addon.tempfile, "tempdir", str(tmp_path))
    addon.bpy.data = types.SimpleNamespace(**{kind: [] for kind in ("objects", "meshes", "materials", "images")})
    for service in ("sketchfab", "polypizza", "hyper3d"):
        monkeypatch.setattr(addon.BlenderMCPServer, f"_get_{service}_api_key", lambda _self: "key")
    _serve(addon, content, gltf={"url": "https://a.example/a.zip"}, Download="https://a.example/a.glb",
           model_mesh={"url": "https://a.example/a.glb"}, list=[{"name": "a.glb", "url": "https://a.example/a.glb"}])
    answer = download(addon.BlenderMCPServer())
    assert "The model names a file" in answer["error"] and "wasn't imported" in answer["error"]
    assert addon.imported == [] and list(tmp_path.iterdir()) == []


def test_the_users_own_hunyuan_server_gets_the_same_check(addon, monkeypatch, tmp_path):
    monkeypatch.setattr(addon.tempfile, "tempdir", str(tmp_path))
    waiting = []
    addon.bpy.app.timers.register = waiting.append
    addon.requests.post = lambda url, **_options: types.SimpleNamespace(status_code=200, content=reply)
    server = addon.BlenderMCPServer()
    reply = BAD_GLB
    assert "names a file outside" in server.create_hunyuan_job_local_site(text_prompt="a chair")["error"]
    assert waiting == [] and list(tmp_path.iterdir()) == []
    reply = SMALL_GLB
    assert server.create_hunyuan_job_local_site(text_prompt="a chair")["status"] == "DONE"
    waiting[0]()
    assert [name for name, _path in addon.imported] == ["gltf"] and list(tmp_path.iterdir()) == []

    addon.bpy.app.timers.register = lambda _import: 1 / 0
    assert "division" in server.create_hunyuan_job_local_site(text_prompt="a chair")["error"]
    assert list(tmp_path.iterdir()) == []


def test_nothing_else_uses_blenders_importers():
    """Fails when new code, perhaps from the original project, goes around the check. SPZ files hold
    only points, no names."""
    users = {}
    for part in ast.parse(ROOT_ADDON.read_text(encoding="utf-8")).body:
        for node in ast.walk(part):
            if isinstance(node, ast.Attribute) and ast.unparse(node).startswith("bpy.ops.") and "import" in ast.unparse(node):
                users.setdefault(ast.unparse(node), set()).add(part.name)
    users.pop("bpy.ops.import_scene")
    assert users == {
        "bpy.ops.import_scene.gltf": {"import_gltf"}, "bpy.ops.import_scene.fbx": {"import_fbx"},
        "bpy.ops.import_scene.obj": {"import_obj"}, "bpy.ops.wm.obj_import": {"import_obj"},
        "bpy.ops.wm.spz_import": {"import_world_assets"},
    }
