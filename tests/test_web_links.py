"""Links from online services are only opened if they are web pages.

Blender opens a link the way the system opens a file, so another kind could start a program.
"""
import types

import pytest

from test_meshy import _load_addon as _load_premium
from test_renderboy import _FakeLoginClient, _load_addon, _login, _panel, _run_until

NO_PAGES = ("file:///C:/Windows/notepad.exe", "\\\\server\\share\\a.exe", "//server/share/a.exe", "C:\\a.exe",
            "search-ms:query=a", "https:", "https://a.example/a b", "https://a.example/\n", " https://a.example", "", None)


@pytest.fixture
def premium(monkeypatch):
    """The add-on, what its Premium server answers, and what it opened in the browser."""
    addon, bpy, _prefs = _load_premium(monkeypatch)
    answer, opened = {}, []
    bpy.ops = types.SimpleNamespace(wm=types.SimpleNamespace(url_open=lambda url: opened.append(url)))
    monkeypatch.setattr(addon, "premium_request", lambda *_arguments: answer)
    monkeypatch.setattr(addon, "premium_instance_id", lambda: "id")
    return addon, answer, opened


def test_only_web_pages_are_links(premium):
    addon, _answer, _opened = premium
    for page in ("https://renderboy.dev/device?code=A-B#c", "http://localhost:8787/device", "HTTPS://A.EXAMPLE"):
        assert addon.web_link(page) == page
    assert [addon.web_link(link) for link in NO_PAGES] == [""] * len(NO_PAGES)


def test_the_checkout_opens_only_a_web_page(premium):
    addon, answer, opened = premium
    buy, told = addon.BLENDERMCP_OT_PremiumBuyCredits(), []
    buy.amount, buy.report = "1000", lambda kind, text: told.append((kind, text))
    for link in NO_PAGES:
        answer["checkout_url"] = link
        assert buy.execute(None) == {"CANCELLED"}
    assert opened == [] and set(kind for (kind,), _text in told) == {"ERROR"}
    answer["checkout_url"] = "https://checkout.example/1"
    assert buy.execute(None) == {"FINISHED"} and opened == ["https://checkout.example/1"]


def test_the_account_button_falls_back_to_the_usual_page(premium):
    addon, answer, opened = premium
    for link in (NO_PAGES[0], "https://portal.example/1"):
        answer["manage_url"] = link
        addon.BLENDERMCP_OT_PremiumOpenAccount().execute(None)
    assert opened == [addon.PREMIUM_MANAGE_URL_DEFAULT, "https://portal.example/1"]


def test_the_renderboy_sign_in_opens_only_a_web_page(monkeypatch, tmp_path):
    addon, *_ = _load_addon(monkeypatch, tmp_path)
    for complete, plain, expected in (
        (NO_PAGES[0], NO_PAGES[1], ""), (NO_PAGES[0], "https://renderboy.dev/device", "https://renderboy.dev/device")):
        client, clock = _FakeLoginClient([("pending", None)]), [0.0]
        client.authorize = {**client.authorize, "verification_uri_complete": complete, "verification_uri": plain}
        login = _login(addon, client, clock)
        _run_until(login, clock, lambda: login.state == "waiting")
        assert login.link == expected


def test_the_renderboy_panel_links_only_to_web_pages(monkeypatch, tmp_path):
    addon, _bpy, scene, prefs = _load_addon(monkeypatch, tmp_path)
    monkeypatch.setattr(addon, "renderboy_refresh_if_stale", lambda: None)

    def links(page):
        addon._renderboy_account["add_credit_url"] = page
        addon._renderboy_jobs["job_1"] = {"job_id": "job_1", "state": "done", "blend_name": "a.blend", "page_url": page}
        return [item.url.split("?")[0] for item in _panel(addon, scene, prefs) if item.op == "wm.url_open"]

    usual = addon.renderboy_site_link(addon.RENDERBOY_CREDIT_URL).split("?")[0]
    assert links(NO_PAGES[0]) == [usual]
    assert links("https://renderboy.dev/a") == ["https://renderboy.dev/a"] * 2
