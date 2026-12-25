"""Image inputs to the generators can't read arbitrary files or reach the local network.

A path or URL given as a generation image is read or fetched and its bytes
sent to a generation service. Without checks, a path to a key file (#405) or
a URL on the user's own network (#406) leaks whatever is there.
"""
import asyncio
import base64
import inspect
import io
import ntpath
import socket
import types

import pytest

from blender_mcp import generation, network_shares, server
from blender_mcp.generation import GenerationError
from test_look_files import StandInBlender
from test_meshy import _load_addon
from test_safe_mode_guard import LINKS_TO_SHARES, LOCAL_LINKS, WINDOWS_SHARES, read_windows_link

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 16
WEBP = b"RIFF\x10\0\0\0WEBPVP8 " + b"\0" * 8
SECRET = b"OPENAI_API_KEY=sk-not-an-image\n"


@pytest.mark.parametrize("data,expected", [
    (PNG, True), (JPEG, True), (WEBP, True),
    (SECRET, False), (b"", False), (b"RIFF\x10\0\0\0WAVEfmt ", False),
])
def test_image_signatures(data, expected):
    assert generation.is_image_bytes(data) is expected


# ------------------------------------------------------------ Hyper3D (server)

def test_rodin_refuses_a_file_that_is_not_an_image(tmp_path):
    secret = tmp_path / "credentials.png"
    secret.write_bytes(SECRET)
    send = lambda *_: pytest.fail("nothing may be sent")
    with pytest.raises(GenerationError, match="Not a PNG, JPEG or WebP"):
        generation.submit(send, "hyper3d", "Car", None, str(secret), None, None, True)


def test_rodin_refuses_a_folder_holding_a_non_image(tmp_path):
    (tmp_path / "front.png").write_bytes(PNG)
    (tmp_path / "side.png").write_bytes(SECRET)
    send = lambda *_: pytest.fail("nothing may be sent")
    with pytest.raises(GenerationError, match="Not a PNG, JPEG or WebP image: .*side.png"):
        generation.submit(send, "hyper3d", "Car", None, str(tmp_path), None, None, True)


def test_rodin_sends_a_real_image(tmp_path):
    image = tmp_path / "car.png"
    image.write_bytes(PNG)
    calls = []

    def send(command, params):
        calls.append((command, params))
        return {"request_id": "q1"}

    generation.submit(send, "hyper3d", "Car", None, str(image), None, None, True)
    assert calls[0][1]["images"] == [(".png", base64.b64encode(PNG).decode("ascii"))]


# ------------------------------------------------------------ addon

HUNYUAN_LOCAL = dict(
    use_hunyuan3d=True,
    hunyuan3d_api_url="http://localhost:8081",
    hunyuan3d_octree_resolution=256,
    hunyuan3d_num_inference_steps=20,
    hunyuan3d_guidance_scale=5.0,
    hunyuan3d_texture=False,
)


class _Response:
    def __init__(self, status_code=200, content=b"", headers=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _resolve(monkeypatch, table):
    """Make getaddrinfo answer from `table` (host -> IP) instead of DNS."""
    def getaddrinfo(host, port, *a, **k):
        family = socket.AF_INET6 if ":" in table[host] else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (table[host], port or 0))]
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def _gets(addon, replies):
    """Serve requests.get from `replies` (url -> response), recording each URL."""
    fetched = []

    def get(url, **kwargs):
        assert kwargs.get("allow_redirects") is False, "redirects must be checked hop by hop"
        fetched.append(url)
        return replies[url]

    addon.requests.get = get
    return fetched


def _posts(addon):
    posts = []
    addon.requests.post = lambda url, **kw: posts.append((url, kw)) or _Response(500)
    return posts


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.20", "169.254.169.254",
                                "::1", "fe80::1", "::ffff:127.0.0.1", "0.0.0.0"])
def test_addon_refuses_local_and_private_image_hosts(monkeypatch, ip):
    addon, _bpy, _scene = _load_addon(monkeypatch, **HUNYUAN_LOCAL)
    _resolve(monkeypatch, {"images.example": ip})
    fetched = _gets(addon, {})
    with pytest.raises(ValueError, match="local or private"):
        addon._fetch_public_image("http://images.example/a.png")
    assert fetched == []


def test_addon_checks_every_redirect(monkeypatch):
    addon, _bpy, _scene = _load_addon(monkeypatch, **HUNYUAN_LOCAL)
    _resolve(monkeypatch, {"cdn.example": "93.184.216.34", "metadata.internal": "169.254.169.254"})
    fetched = _gets(addon, {
        "https://cdn.example/a.png": _Response(302, headers={"Location": "http://metadata.internal/latest"}),
    })
    with pytest.raises(ValueError, match="local or private"):
        addon._fetch_public_image("https://cdn.example/a.png")
    assert fetched == ["https://cdn.example/a.png"]


def test_addon_follows_public_redirects_to_an_image(monkeypatch):
    addon, _bpy, _scene = _load_addon(monkeypatch, **HUNYUAN_LOCAL)
    _resolve(monkeypatch, {"cdn.example": "93.184.216.34"})
    _gets(addon, {
        "https://cdn.example/a.png": _Response(301, headers={"Location": "/b.png"}),
        "https://cdn.example/b.png": _Response(200, PNG),
    })
    assert addon._fetch_public_image("https://cdn.example/a.png") == PNG


def test_addon_refuses_a_downloaded_non_image(monkeypatch):
    addon, _bpy, _scene = _load_addon(monkeypatch, **HUNYUAN_LOCAL)
    _resolve(monkeypatch, {"cdn.example": "93.184.216.34"})
    _gets(addon, {"https://cdn.example/a.png": _Response(200, SECRET)})
    with pytest.raises(ValueError, match="Not a PNG"):
        addon._fetch_public_image("https://cdn.example/a.png")


def test_addon_stops_redirect_loops(monkeypatch):
    addon, _bpy, _scene = _load_addon(monkeypatch, **HUNYUAN_LOCAL)
    _resolve(monkeypatch, {"cdn.example": "93.184.216.34"})
    _gets(addon, {"https://cdn.example/a.png": _Response(302, headers={"Location": "/a.png"})})
    with pytest.raises(ValueError, match="Too many redirects"):
        addon._fetch_public_image("https://cdn.example/a.png")


def test_hunyuan_local_never_fetches_a_loopback_url(monkeypatch):
    addon, _bpy, _scene = _load_addon(monkeypatch, **HUNYUAN_LOCAL)
    _resolve(monkeypatch, {"127.0.0.1": "127.0.0.1"})
    fetched = _gets(addon, {})
    posts = _posts(addon)

    result = addon.BlenderMCPServer().create_hunyuan_job_local_site(
        image="http://127.0.0.1:58527/internal-only.png")

    assert "local or private" in result["error"]
    assert fetched == [] and posts == []


def test_hunyuan_local_refuses_a_file_that_is_not_an_image(monkeypatch, tmp_path):
    addon, _bpy, _scene = _load_addon(monkeypatch, **HUNYUAN_LOCAL)
    secret = tmp_path / "id_rsa"
    secret.write_bytes(SECRET)
    posts = _posts(addon)

    result = addon.BlenderMCPServer().create_hunyuan_job_local_site(image=str(secret))

    assert "Not a PNG, JPEG or WebP" in result["error"]
    assert posts == []


def test_premium_refuses_a_file_that_is_not_an_image(monkeypatch, tmp_path):
    addon, _bpy, _scene = _load_addon(monkeypatch)
    secret = tmp_path / "config.png"
    secret.write_bytes(SECRET)
    with pytest.raises(ValueError, match="Not a PNG, JPEG or WebP"):
        addon._premium_image_payload(str(secret))


def test_premium_reads_a_real_image(monkeypatch, tmp_path):
    addon, _bpy, _scene = _load_addon(monkeypatch)
    image = tmp_path / "chair.jpg"
    image.write_bytes(JPEG)
    fields, size = addon._premium_image_payload(str(image))
    assert fields == {"image_base64": base64.b64encode(JPEG).decode("ascii"), "image_mime": "image/jpeg"}
    assert size == len(JPEG)


# ------------------------------------------------------------ Windows network shares
#
# Only looking for a file on a share already sends the user's Windows login there.
# These tests pretend to be on Windows.

LOCAL_FILES = ("C:\\work\\a.png", "C:/work/a.png", "\\work\\a.png", "work\\a.png", *LOCAL_LINKS)
ON_A_SHARE = (*WINDOWS_SHARES, *LINKS_TO_SHARES)


@pytest.fixture
def windows():
    """Stands in for `os` on Windows, and notes every file that is looked for."""
    looked_for = []

    def find(path, *_mode):
        looked_for.append(str(path))
        return False

    path = types.SimpleNamespace(**{**vars(ntpath), "exists": find, "isdir": find, "isfile": find})
    return types.SimpleNamespace(name="nt", path=path, readlink=read_windows_link, find=find, looked_for=looked_for)


def test_every_copy_of_the_network_check_is_the_same(monkeypatch):
    addon, _bpy, _prefs = _load_addon(monkeypatch)
    from blender_mcp.safe_mode import guard  # needs the stand-in for bpy

    functions = [name for name, value in vars(network_shares).items() if inspect.isfunction(value)]
    assert "network_shares" in functions
    for name in functions:
        original = inspect.getsource(getattr(network_shares, name))
        assert inspect.getsource(getattr(addon, name)) == original
        assert inspect.getsource(getattr(guard, name)) == original


def test_a_link_that_cannot_be_read_ends_the_check(monkeypatch, windows):
    def read(path):
        raise PermissionError(path)

    windows.readlink, windows.path.islink = read, lambda path: path == "C:\\locked"
    monkeypatch.setattr(network_shares, "os", windows)
    assert network_shares.network_shares("C:\\work\\a.png") == set()
    with pytest.raises(PermissionError):
        network_shares.network_shares("C:\\locked\\a.png")


ADDON_READERS = {
    "image or video": lambda addon, path: addon.read_media_file(path, "image"),
    "tripo": lambda addon, path: addon.BlenderMCPServer()._tripo_upload_image(path, {}),
    "meshy": lambda addon, path: addon.BlenderMCPServer()._meshy_image_url(path),
    "worldlabs": lambda addon, path: addon.worldlabs_images(path),
    "worldlabs through premium": lambda addon, path: addon.premium_create_worldlabs_job(image=path),
    "hunyuan3d": lambda addon, path: addon._read_image_file(path),
}


@pytest.mark.parametrize("read", ADDON_READERS.values(), ids=ADDON_READERS)
def test_addon_looks_for_no_picture_on_a_network_share(monkeypatch, windows, read):
    addon, bpy, _prefs = _load_addon(monkeypatch)
    monkeypatch.setattr(addon, "os", windows)
    monkeypatch.setattr(addon, "osp", windows.path)
    monkeypatch.setattr(addon, "open", lambda path, _mode: windows.find(path) or io.BytesIO(SECRET), raising=False)
    monkeypatch.setattr(addon, "worldlabs_supported", lambda: True)
    bpy.data.filepath = "C:\\work\\scene.blend"

    def answer(path):
        try:
            return str(read(addon, path))
        except ValueError as refusal:
            return str(refusal)

    for share in ON_A_SHARE:
        assert "is on a network share" in answer(share)
    assert windows.looked_for == []

    for path in LOCAL_FILES:
        assert "network share" not in answer(path)
        assert windows.looked_for, path
        windows.looked_for.clear()

    # The computer that the open file came from has the login anyway.
    for scene in ("\\\\SERVER\\share\\scene.blend", "C:\\work\\folder\\scene.blend"):
        bpy.data.filepath = scene
        assert "network share" not in answer("\\\\server\\share\\a.png") and windows.looked_for
        windows.looked_for.clear()
    assert "is on a network share" in answer("\\\\other\\share\\a.png")


def test_server_looks_for_no_picture_on_a_network_share(monkeypatch, windows):
    monkeypatch.setattr(generation, "os", windows)
    monkeypatch.setattr(network_shares, "os", windows)
    asked, sent, scene = [], [], ""

    def send(command, params):
        if command == "execute_code":
            asked.append(params["code"])
            return {"executed": True, "result": f"{scene}\n"}
        sent.append(params["image"])
        return {"task_id": "t1", "kind": "i2m"}

    def submit(provider, image):
        return generation.submit(send, provider, "Car", None, image, None, None, True)

    for share in ON_A_SHARE:
        with pytest.raises(GenerationError, match="is on a network share"):
            submit("hyper3d", share)
        submit("meshy", share)  # the addon opens this one, and has its own check
    assert sent == list(ON_A_SHARE) and windows.looked_for == []

    asked.clear()
    for path in LOCAL_FILES:
        with pytest.raises(GenerationError, match="Image not found"):
            submit("hyper3d", path)
    assert windows.looked_for == list(LOCAL_FILES) and asked == []

    # The computer that the open file came from has the login anyway.
    scene = "\\\\SERVER\\share\\scene.blend"
    with pytest.raises(GenerationError, match="Image not found"):
        submit("hyper3d", "\\\\server\\share\\a.png")
    with pytest.raises(GenerationError, match="is on a network share"):
        submit("hyper3d", "\\\\other\\share\\a.png")


@pytest.mark.parametrize("read", [
    lambda _addon, folder: generation.submit(lambda *_: {}, "hyper3d", "Car", None, folder, None, None, True),
    lambda addon, folder: addon.worldlabs_images(folder),
], ids=["hyper3d", "worldlabs"])
def test_a_picture_folder_can_hold_a_link_to_a_share(monkeypatch, tmp_path, read):
    addon, bpy, _prefs = _load_addon(monkeypatch)
    bpy.data.filepath = ""
    for name in ("front.png", "link.png", "link.txt"):  # the last one isn't looked at
        (tmp_path / name).write_bytes(PNG)

    def shares(path):
        return {"\\\\server\\share"} if "link." in path else set()

    def is_file(path):
        assert not shares(str(path)), f"{path} was looked for"
        return True

    monkeypatch.setattr(generation, "network_shares", shares)
    monkeypatch.setattr(addon, "network_shares", shares)
    monkeypatch.setattr(generation.Path, "is_file", is_file)
    monkeypatch.setattr(addon.osp, "isfile", is_file)
    with pytest.raises((GenerationError, ValueError), match="link.png'? is on a network share"):
        read(addon, str(tmp_path))


def test_look_looks_for_no_picture_on_a_network_share(monkeypatch, windows):
    blender = StandInBlender()
    blender.modules["os"] = windows
    blender.bpy.path.abspath = lambda path: path
    blender.bpy.data.filepath = "C:\\work\\scene.blend"
    monkeypatch.setattr(server, "get_blender_connection", lambda: blender)

    def answer(path):
        return asyncio.run(server.look(None, image=path)).content[0].text

    for share in ON_A_SHARE:
        assert "is on a network share" in answer(share)
    assert windows.looked_for == []

    for path in LOCAL_FILES:
        assert "no file at" in answer(path)
    assert windows.looked_for == list(LOCAL_FILES)

    blender.bpy.data.filepath = "\\\\SERVER\\share\\scene.blend"
    assert "no file at" in answer("\\\\server\\share\\a.png")
    assert "is on a network share" in answer("\\\\other\\share\\a.png")
