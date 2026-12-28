"""The add-on's network calls only reach public addresses.

Online services say where to download a file from, the AI says where a picture is, and any of them
can redirect. What counts is whether something on the user's network gets asked, so these tests use
the real `requests` library and a small web server of their own.
"""
import ast
import datetime
import http.server
import socket
import ssl
import threading

import pytest
import requests
import urllib3
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from conftest import ROOT_ADDON
from test_meshy import _load_addon

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
PUBLIC = "93.184.216.34"
UNKNOWN = None  # a name that can't be looked up


class Site:
    """A web server on this computer. `replies` holds (status, headers, body) by address, `asked`
    every request that arrived."""

    def __init__(self, certificate=None):
        self.replies, self.asked = {}, []
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def answer(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                site.asked.append(f"{self.command} {self.path}")
                status, headers, body = site.replies.get(self.path, (404, {}, b""))
                self.send_response(status)
                for name, value in {**headers, "Content-Length": len(body)}.items():
                    self.send_header(name, str(value))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_PUT = answer

            def log_message(self, *_arguments):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if certificate:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certificate)
            self._server.socket = context.wrap_socket(self._server.socket, server_side=True)
        self.port = self._server.server_port
        self.address = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def site():
    server = Site()
    yield server
    server.close()


@pytest.fixture
def addon(monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "BLENDERMCP_PREMIUM_API_URL",
                 "BLENDERMCP_RENDERBOY_API_URL"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    # Not the proxy that this Mac or Windows computer may be set to use.
    monkeypatch.setattr(requests.utils, "getproxies", requests.utils.getproxies_environment)
    monkeypatch.setattr(requests.utils, "proxy_bypass", requests.utils.proxy_bypass_environment)
    module, _bpy, _prefs = _load_addon(monkeypatch)
    monkeypatch.setattr(module, "requests_library", requests)
    return module


@pytest.fixture
def test_site_is_public(monkeypatch, addon):
    """The test's own server counts as public, and nothing else does."""
    monkeypatch.setattr(addon, "is_public_address", lambda address: address == "127.0.0.1")


def _names(monkeypatch, table):
    """Look names up in `table`, which holds the answers of one lookup after the other. An answer is
    one address, or several with spaces between them."""
    look_up = socket.getaddrinfo

    def answer(host, *arguments, **options):
        if host not in table:
            return look_up(host, *arguments, **options)
        answers = table[host]
        address = answers.pop(0) if len(answers) > 1 else answers[0]
        if address is UNKNOWN:
            raise socket.gaierror("no such name")
        return [found for part in address.split() for found in look_up(part, *arguments, **options)]

    monkeypatch.setattr(socket, "getaddrinfo", answer)


# ------------------------------------------------------------------ which addresses

@pytest.mark.parametrize("address, public", [
    (PUBLIC, True), ("2606:4700::1111", True), ("64:ff9b::5db8:d822", True), ("64:ff9b:1::5db8:d822", True),
    ("127.0.0.1", False), ("10.0.0.5", False), ("192.168.1.20", False), ("169.254.169.254", False),
    ("100.64.0.1", False), ("0.0.0.0", False), ("::1", False), ("fe80::1%eth0", False), ("fd12:3456::1", False),
    ("fec0::1", False),
    ("::ffff:93.184.216.34", True), ("::ffff:127.0.0.1", False), ("64:ff9b::c0a8:114", False), ("64:ff9b:1::c0a8:114", False),
    # What proxy programs answer for every name. Without these, their users could download nothing.
    ("198.18.0.7", True), ("fc00::7", True), ("fdfe:dcba:9876::7", True),
])
def test_which_addresses_are_public(addon, address, public):
    assert addon.is_public_address(address) is public


# ------------------------------------------------------------------ connections

@pytest.mark.parametrize("method", ["get", "post", "put"])
def test_a_local_address_is_not_asked(addon, site, monkeypatch, method):
    _names(monkeypatch, {"files.example": ["127.0.0.1"]})
    for host in ("127.0.0.1", "localhost", "files.example"):
        with pytest.raises(addon.Refused, match=f"{host} is a local or private address"):
            getattr(addon.requests, method)(f"http://{host}:{site.port}/a.glb", timeout=5)
    assert site.asked == []


def test_a_name_that_leads_elsewhere_after_the_check_is_not_asked(addon, site, monkeypatch):
    _names(monkeypatch, {"files.example": [PUBLIC, "127.0.0.1"]})
    with pytest.raises(addon.Refused, match="files.example is a local or private address"):
        addon.requests.get(f"http://files.example:{site.port}/a.glb", timeout=5)
    assert site.asked == []


@pytest.fixture
def certificate(tmp_path):
    """The path of a certificate, with its key, for files.example."""
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([])
    now = datetime.datetime.now(datetime.timezone.utc)
    day = datetime.timedelta(days=1)
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - day).not_valid_after(now + day)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("files.example")]), critical=True)
            .sign(key, hashes.SHA256()))
    path = tmp_path / "files.example.pem"
    path.write_bytes(made.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(path)


def test_the_same_goes_for_https_even_with_a_valid_certificate(addon, monkeypatch, certificate):
    site = Site(certificate)
    try:
        address = f"https://files.example:{site.port}/a.glb"
        _names(monkeypatch, {"files.example": [PUBLIC, "127.0.0.1"]})
        with pytest.raises(addon.Refused, match="files.example is a local or private address"):
            addon.requests.get(address, timeout=5, verify=certificate)
        assert site.asked == []
        # The certificate is fine: the plain library gets an answer.
        assert requests.get(address, timeout=5, verify=certificate).status_code == 404
    finally:
        site.close()


def test_a_redirect_to_a_local_address_is_not_followed(addon, site, test_site_is_public):
    site.replies["/a.glb"] = (302, {"Location": "http://169.254.169.254/latest"}, b"")
    with pytest.raises(addon.Refused, match="169.254.169.254 is a local or private address"):
        addon.requests.get(site.address + "/a.glb", timeout=5)
    assert site.asked == ["GET /a.glb"]


def test_a_public_file_arrives(addon, site, test_site_is_public):
    site.replies["/a.glb"] = (302, {"Location": "/b.glb"}, b"")
    site.replies["/b.glb"] = (200, {}, b"model" * 20_000)
    reply = addon.requests.get(site.address + "/a.glb", stream=True, timeout=5)
    assert b"".join(reply.iter_content(chunk_size=8192)) == b"model" * 20_000


def test_the_plain_library_stays_as_it_is(addon, site):
    """Blender's other add-ons use the same library."""
    with pytest.raises(addon.Refused):
        addon.requests.get(site.address + "/a.glb", timeout=5)
    assert urllib3.PoolManager().pool_classes_by_scheme == {
        "http": urllib3.HTTPConnectionPool, "https": urllib3.HTTPSConnectionPool}
    assert requests.get(site.address + "/a.glb", timeout=5).status_code == 404


def test_through_a_proxy(addon, site, monkeypatch):
    """The proxy may be on this computer and know names that this computer doesn't."""
    monkeypatch.setenv("http_proxy", site.address)
    _names(monkeypatch, {"files.example": [UNKNOWN], "printer.example": ["192.168.1.20"],
                         "both.example": [f"{PUBLIC} 192.168.1.20"]})
    site.replies["http://files.example/a.glb"] = (200, {}, b"model")
    assert addon.requests.get("http://files.example/a.glb", timeout=5).content == b"model"
    for host in ("192.168.1.20", "printer.example", "both.example"):
        with pytest.raises(addon.Refused):
            addon.requests.get(f"http://{host}/a.glb", timeout=5)
    assert site.asked == ["GET http://files.example/a.glb"]


# ------------------------------------------------------------------ the user's own servers

def test_a_server_that_the_user_set_can_be_anywhere(addon, site):
    other = Site()
    try:
        site.replies["/generate"] = (307, {"Location": "/generate/"}, b"")
        site.replies["/generate/"] = (200, {}, b"model")
        site.replies["/moved"] = (307, {"Location": other.address + "/generate"}, b"")
        assert addon.requests.post(site.address + "/generate", own_server=site.address, timeout=5).content == b"model"
        with pytest.raises(addon.Refused):
            addon.requests.post(site.address + "/moved", own_server=site.address, timeout=5)
        with pytest.raises(addon.Refused):  # that holds for this one call only
            addon.requests.get(site.address + "/generate/", timeout=5)
        assert other.asked == []
    finally:
        other.close()


def test_a_server_without_a_port_has_the_usual_one(addon):
    assert addon._host_and_port("https://GPU.example/api") == ("gpu.example", 443)
    assert addon._host_and_port("http://[::1]/api") == ("::1", 80)


@pytest.mark.parametrize("variable", ["BLENDERMCP_PREMIUM_API_URL", "BLENDERMCP_RENDERBOY_API_URL"])
def test_a_developer_can_try_a_service_on_this_computer(addon, site, monkeypatch, variable):
    monkeypatch.setenv(variable, site.address + "/api")
    assert addon.requests.get(site.address + "/files/a.glb", timeout=5).status_code == 404
    with pytest.raises(addon.Refused):
        addon.requests.get(f"http://127.0.0.1:{site.port + 1}/a.glb", timeout=5)


# ------------------------------------------------------------------ what uses it

DOWNLOADS = {
    "poly haven": lambda addon, url, folder: addon._polyhaven_download({"url": url}, f"{folder}/a.gltf"),
    "hunyuan glb": lambda addon, url, _: addon.BlenderMCPServer().import_generated_asset_hunyuan_ai("A", url + ".glb"),
    "hunyuan zip": lambda addon, url, _: addon.BlenderMCPServer().import_generated_asset_hunyuan_ai("A", url + ".zip"),
    "tripo": lambda addon, url, _: addon.BlenderMCPServer().import_generated_asset_tripo("A", model_url=url),
    "meshy": lambda addon, url, _: addon.BlenderMCPServer().import_generated_asset_meshy("A", model_url=url),
    "premium": lambda addon, url, folder: addon._download_model_files([{"role": "model", "url": url}], str(folder)),
    "rig": lambda addon, url, _: addon.import_rigged_url(url, None),
    "world": lambda addon, url, folder: addon._download_world_file(url, str(folder), "a.spz"),
    "renderboy": lambda addon, url, folder: addon._renderboy_download(
        addon.RenderBoyClient("https://api.example")._http(), url, f"{folder}/a.png", None),
}


@pytest.mark.parametrize("download", DOWNLOADS.values(), ids=DOWNLOADS)
def test_no_service_can_send_a_download_to_a_local_address(addon, site, tmp_path, download):
    try:
        answer = download(addon, site.address + "/a", tmp_path)
    except addon.Refused as refusal:
        answer = {"error": str(refusal)}
    assert "127.0.0.1 is a local or private address" in answer["error"]
    assert site.asked == []


def test_nothing_else_uses_the_plain_library():
    """Fails when new code, perhaps from the original project, goes around the check."""
    users = {getattr(part, "name", None)
             for part in ast.parse(ROOT_ADDON.read_text(encoding="utf-8")).body
             for node in ast.walk(part)
             if (isinstance(node, ast.Name) and node.id == "requests_library")
             or (isinstance(node, (ast.Import, ast.ImportFrom)) and any(
                 name.name.split(".")[0] in {"urllib3", "httpx", "http"} or name.name == "urllib.request"
                 for name in node.names))}
    assert users == {"_internet_session", "InternetOnly"}


# ------------------------------------------------------------------ pictures the AI gives by address

@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "fe80::1"])
def test_a_picture_is_not_fetched_from_a_local_address(addon, monkeypatch, address):
    _names(monkeypatch, {"images.example": [address]})
    with pytest.raises(ValueError, match="images.example is a local or private address.*Give a public image URL"):
        addon._fetch_public_image("http://images.example/a.png")


def test_a_public_picture_is_fetched(addon, site, test_site_is_public):
    site.replies["/a.png"] = (301, {"Location": "/b.png"}, b"")
    site.replies["/b.png"] = (200, {}, PNG)
    assert addon._fetch_public_image(site.address + "/a.png") == PNG


def test_only_a_picture_counts_as_one(addon, site, test_site_is_public):
    site.replies["/a.png"] = (200, {}, b"OPENAI_API_KEY=sk-not-an-image\n")
    with pytest.raises(ValueError, match="Not a PNG"):
        addon._fetch_public_image(site.address + "/a.png")


def test_a_redirect_loop_ends(addon, site, test_site_is_public):
    site.replies["/a.png"] = (302, {"Location": "/a.png"}, b"")
    with pytest.raises(requests.TooManyRedirects):
        addon._fetch_public_image(site.address + "/a.png")


def test_the_users_own_hunyuan_server_works_but_gets_no_local_picture(addon, site, monkeypatch):
    server = addon.BlenderMCPServer()
    monkeypatch.setattr(server, "_get_hunyuan3d_api_url", lambda: site.address + "/")
    site.replies["/generate"] = (500, {}, b"out of memory")
    assert "out of memory" in server.create_hunyuan_job_local_site(text_prompt="a chair")["error"]
    assert site.asked == ["POST /generate"]

    site.asked.clear()
    result = server.create_hunyuan_job_local_site(image=site.address + "/internal-only.png")
    assert "local or private" in result["error"]
    assert site.asked == []
