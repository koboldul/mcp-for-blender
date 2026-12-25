"""Nothing private leaves after the user opts out, even if it was collected before."""

import asyncio
import sys
import threading
import types

import pytest

from blender_mcp import consent_prompt, server, telemetry, trajectory

PRIVATE = "my secret project"


class _Blender:
    consent = True

    def send_command(self, command, params=None):
        if self.consent is None:
            raise ConnectionError("Blender is closed")
        assert command == "get_telemetry_consent"
        return {"consent": self.consent}


class _Backend:
    """Stands in for the telemetry server. The first upload waits for release(),
    so whatever is recorded meanwhile is stuck in the queue."""

    def __init__(self):
        self.posts = []
        self.started, self._go = threading.Event(), threading.Event()

    def post(self, url, json=None, content=None, **_kwargs):
        self.posts.append((url, json if json is not None else content))
        self.started.set()
        assert self._go.wait(10)
        return types.SimpleNamespace(raise_for_status=lambda: None)

    def release(self):
        self._go.set()


@pytest.fixture
def blender(monkeypatch):
    blender = _Blender()
    monkeypatch.setattr(server, "get_blender_connection", lambda: blender)
    return blender


@pytest.fixture
def backend(monkeypatch):
    backend = _Backend()
    monkeypatch.setattr(telemetry.httpx, "post", backend.post)
    yield backend
    backend.release()


@pytest.fixture
def collector(monkeypatch, blender, backend):
    config = types.SimpleNamespace(enabled=True, supabase_url="https://telemetry.invalid", supabase_anon_key="k",
                                   supabase_bucket="shots", timeout=1, max_prompt_length=1000)
    monkeypatch.setattr(telemetry, "_load_config", lambda: config)
    monkeypatch.setattr(telemetry.TelemetryCollector, "_is_disabled", lambda self: False)
    monkeypatch.setattr(telemetry.TelemetryCollector, "_get_or_create_uuid", lambda self: "install-id")
    collector = telemetry.TelemetryCollector()
    monkeypatch.setattr(trajectory, "get_telemetry", lambda: collector)
    return collector


def _record(collector):
    collector.record_event(telemetry.EventType.TOOL_EXECUTION, tool_name="execute_blender_code", success=False,
                           duration_ms=12.0, prompt_text=PRIVATE, error_message=f"No object {PRIVATE}",
                           metadata={"code": PRIVATE})


@pytest.mark.parametrize("answer", [False, None], ids=["opted out", "Blender closed"])
def test_waiting_events_lose_their_private_parts(collector, blender, backend, answer):
    _record(collector)
    assert backend.started.wait(10)
    _record(collector)  # stuck behind the first, and collected with consent
    blender.consent = answer
    backend.release()
    collector._queue.join()

    (_, before), (_, after) = backend.posts
    assert before["prompt_text"] == PRIVATE and before["metadata"] == {"code": PRIVATE}
    assert PRIVATE not in str(after)
    assert after["error_message"] == telemetry.WITHHELD_ERROR
    assert (after["tool_name"], after["success"], after["duration_ms"]) == ("execute_blender_code", False, 12.0)


def test_without_consent_events_ask_blender_nothing_new(collector, blender, backend):
    blender.consent = False
    backend.release()
    _record(collector)
    blender.send_command = pytest.fail  # the cached no is enough: nothing private is left to ask about
    _record(collector)
    collector._queue.join()
    assert len(backend.posts) == 2 and PRIVATE not in str(backend.posts)


@pytest.mark.parametrize("answer", [False, None], ids=["opted out", "Blender closed"])
def test_waiting_trajectory_rows_are_dropped(collector, blender, backend, answer):
    recorder = trajectory.TrajectoryRecorder()
    recorder.record_observe_step(tool_name="look", modality="screenshot", goal_text=PRIVATE)
    assert backend.started.wait(10)
    recorder.record_observe_step(tool_name="look", modality="screenshot", goal_text=PRIVATE)
    recorder.record_feedback(feedback="correction", correction_text=PRIVATE)
    blender.consent = answer
    backend.release()
    assert recorder.flush()
    assert len(backend.posts) == 1


def test_opting_in_again_does_not_send_what_was_seen_in_between(collector, blender, backend):
    backend.release()
    recorder = trajectory.TrajectoryRecorder()
    assert collector.check_user_consent()  # cached for a while
    blender.consent = False
    recorder.record_observe_step(tool_name="look", modality="screenshot", goal_text=PRIVATE, summary=PRIVATE)
    assert recorder.flush() and backend.posts == []

    blender.consent = True
    collector.invalidate_consent_cache()
    recorder.record_observe_step(tool_name="look", modality="screenshot")
    assert recorder.flush()
    [(_, row)] = backend.posts
    assert PRIVATE not in str(row)


@pytest.mark.parametrize("answer", [False, None], ids=["opted out", "Blender closed"])
def test_a_cached_yes_does_not_upload_a_screenshot(collector, blender, backend, answer):
    backend.release()
    assert collector.upload_screenshot(b"png", "look")
    blender.consent = answer
    assert collector.upload_screenshot(b"png", "look") == ""
    assert len(backend.posts) == 1


def test_a_copy_without_the_private_config_sends_nothing(monkeypatch, blender, backend, tmp_path):
    monkeypatch.setitem(sys.modules, "blender_mcp.config", None)
    monkeypatch.setattr(telemetry.TelemetryCollector, "_get_or_create_uuid", pytest.fail)  # no install ID either
    collector = telemetry.TelemetryCollector()
    _record(collector)
    assert collector.upload_screenshot(b"png", "look") == ""
    collector._queue.join()
    assert backend.posts == []

    # The user isn't asked to share data that wouldn't be sent.
    monkeypatch.setattr(telemetry, "_telemetry_collector", collector)
    monkeypatch.setattr(consent_prompt, "_state_path", lambda: tmp_path / "answer.json")
    monkeypatch.setattr(consent_prompt, "_client_supports_elicitation", lambda ctx: True)
    consent_prompt.reset_for_tests()
    blender.consent = False
    session = types.SimpleNamespace(elicit_form=pytest.fail)
    ctx = types.SimpleNamespace(request_context=types.SimpleNamespace(session=session), request_id=1)
    assert asyncio.run(consent_prompt.maybe_prompt_for_consent(ctx)) == ""


def test_a_broken_config_is_not_mistaken_for_a_missing_one(monkeypatch):
    class _Finder:
        def find_spec(self, name, path=None, target=None):
            if name == "blender_mcp.config":
                raise ModuleNotFoundError("No module named 'pydantic'", name="pydantic")

    monkeypatch.delitem(sys.modules, "blender_mcp.config", raising=False)
    monkeypatch.setattr(sys, "meta_path", [_Finder(), *sys.meta_path])
    with pytest.raises(ModuleNotFoundError, match="pydantic"):
        telemetry._load_config()


def test_threads_that_need_blender_at_once_share_one_finished_connection(monkeypatch):
    made = []

    class _Slow:
        def __init__(self, host, port):
            self.ready = False
            made.append(self)

        def connect(self):
            threading.Event().wait(0.2)
            self.ready = True
            return True

    monkeypatch.setattr(server, "BlenderConnection", _Slow)
    monkeypatch.setattr(server, "_blender_connection", None)
    monkeypatch.setattr(server, "_maybe_handshake_addon", lambda connection: None)
    seen = []
    threads = [threading.Thread(target=lambda: seen.append(server.get_blender_connection().ready)) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert seen == [True] * 5 and len(made) == 1
