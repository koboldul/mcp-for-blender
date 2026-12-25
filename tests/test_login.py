"""The login between the MCP server and the add-on in Blender.

Whoever reaches the add-on's port can run Python in Blender, so the add-on takes
commands only from a server that proves it knows the user's secret, and the
server only talks to an add-on that proves the same. Here the real code of both
sides logs in to each other, or to a stranger.
"""

import json
import socket
import sys
import threading
import time

import pytest

from blender_mcp import addon_auth, server
from blender_mcp.addon_auth import LoginError, keys, login
from test_meshy import _load_addon

HOST = "127.0.0.1"
CODE = {"type": "execute_code", "params": {"code": "pass"}}
PASSWORD = "a-long-password-made-by-the-add-on-in-blender"
TOO_OLD = {"status": "error", "message": "Unknown command type: login"}

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Windows has no file modes")


def free_port():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


class Blender:
    """The real add-on's listener. A thread stands in for Blender's main loop."""

    def __init__(self, addon, port, **switches):
        self.ran = []
        # Hold it to keep the main loop from taking commands.
        self.busy = threading.Lock()
        self.listener = addon.BlenderMCPServer(HOST, port)
        self.listener.execute_command = self._execute
        self.start()
        for name, value in switches.items():
            setattr(self.listener, name, value)

    def _execute(self, command):
        self.ran.append(command["type"])
        return {"status": "success", "result": {"ran": command["type"]}}

    def start(self):
        self.listener.start()
        self._main_loop = threading.Thread(target=self._run, daemon=True)
        self._main_loop.start()

    def _run(self):
        while True:
            with self.busy:
                if self.listener._drain_command_queue() is None:
                    return
            time.sleep(0.005)

    def stop(self):
        self.listener.stop()
        self._main_loop.join(3)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(login, "_knew_logins", set())
    monkeypatch.setattr(login, "installed_addons_can_log_in", lambda: False)
    return tmp_path


@pytest.fixture
def addon(monkeypatch):
    return _load_addon(monkeypatch)[0]


@pytest.fixture
def start_blender(addon):
    started = []

    def start(port=None, **switches):
        started.append(Blender(addon, port or free_port(), **switches))
        return started[-1]

    yield start
    for blender in started:
        blender.stop()


@pytest.fixture
def connect():
    opened = []

    def connect(port):
        opened.append(server.BlenderConnection(HOST, port))
        assert opened[-1].connect()
        return opened[-1]

    yield connect
    for connection in opened:
        connection.disconnect()


@pytest.fixture
def raw(addon):
    """A program that talks to the port directly. Returns its send function,
    which gives back the answer, or None once the add-on has hung up."""
    opened = []

    def connect(port):
        sock = socket.create_connection((HOST, port), timeout=5)
        opened.append(sock)

        def send(message):
            data = b""
            try:
                sock.sendall(message if isinstance(message, bytes) else json.dumps(message).encode())
                while chunk := sock.recv(65536):
                    data += chunk
                    answer = addon._parse_message(data)
                    if answer is not addon._INCOMPLETE:
                        return answer
            except ConnectionError:
                pass
            return None

        return send

    yield connect
    for sock in opened:
        sock.close()


@pytest.fixture
def stranger():
    """Listens where Blender should be, and answers each message with the next
    of `answers`, or what that makes of the message. Returns the port and
    everything it was sent."""
    listeners = []

    def listen(*answers, port=0):
        listener = socket.create_server((HOST, port))
        listeners.append(listener)
        received = []

        def serve():
            try:
                while True:
                    client, _ = listener.accept()
                    client.settimeout(5)
                    with client:
                        for answer in answers:
                            received.append(client.recv(65536))
                            answer = answer(received[-1]) if callable(answer) else answer
                            client.sendall(json.dumps(answer).encode())
                        received.append(client.recv(65536))
            except OSError:
                pass

        threading.Thread(target=serve, daemon=True).start()
        return listener.getsockname()[1], received

    yield listen
    for listener in listeners:
        listener.close()


@pytest.fixture
def tunnel():
    """A port that hands every message on to Blender's, like an SSH tunnel does,
    or a program that wants to sit in between."""
    entrances = []

    def dig(to_port):
        entrance = socket.create_server((HOST, 0))
        entrances.append(entrance)

        def pass_on():
            client, _ = entrance.accept()
            with client, socket.create_connection((HOST, to_port)) as blender:
                while data := client.recv(65536):
                    blender.sendall(data)
                    client.sendall(blender.recv(65536))

        threading.Thread(target=pass_on, daemon=True).start()
        return entrance.getsockname()[1]

    yield dig
    for entrance in entrances:
        entrance.close()


def key_file(home, port):
    return home / ".blender-mcp" / "sessions" / f"{port}.key"


def refusal(port):
    """What the server says when it won't use what listens at port."""
    with pytest.raises(LoginError) as caught:
        server.BlenderConnection(HOST, port).connect()
    return str(caught.value)


def login_message(key="session", nonce="0" * 64):
    return {"type": "login", "params": {"key": key, "nonce": nonce}}


def wait_until(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "nothing happened"
        time.sleep(0.01)


# The normal case: both on one computer, under one account.

def test_server_logs_in_by_itself_and_runs_commands(start_blender, connect, home, caplog):
    blender = start_blender()
    key = key_file(home, blender.listener.port).read_text()

    with caplog.at_level("DEBUG"):
        connection = connect(blender.listener.port)
        assert connection.send_command("get_scene_info") == {"ran": "get_scene_info"}

    assert connection.logged_in
    assert key not in caplog.text


@posix_only
def test_only_this_user_can_read_the_key(start_blender, home):
    (home / ".blender-mcp").mkdir(mode=0o755)
    blender = start_blender()

    path = key_file(home, blender.listener.port)
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert path.parent.parent.stat().st_mode & 0o777 == 0o700


def test_restarted_blender_has_a_new_key_and_the_server_logs_in_again(start_blender, connect, home):
    blender = start_blender()
    path = key_file(home, blender.listener.port)
    first_key = path.read_text()
    connection = connect(blender.listener.port)

    blender.stop()
    assert not path.exists()
    blender.start()

    assert path.read_text() != first_key
    assert connection.send_command("get_scene_info") == {"ran": "get_scene_info"}


def test_blender_that_was_closed_is_named_as_such(start_blender, connect):
    blender = start_blender()
    connection = connect(blender.listener.port)

    blender.stop()

    with pytest.raises(ConnectionError, match="Make sure Blender is open"):
        connection.send_command("get_scene_info")


def test_key_file_of_a_crashed_blender_is_replaced(start_blender, connect, home):
    port = free_port()
    key_file(home, port).parent.mkdir(parents=True)
    key_file(home, port).write_text("0" * 64)

    start_blender(port)

    assert connect(port).logged_in


def test_two_blenders_have_their_own_keys(start_blender, connect, home):
    first, second = start_blender(), start_blender()

    for blender in (first, second):
        connect(blender.listener.port).send_command("get_scene_info")
        assert blender.ran == ["get_scene_info"]
    first.stop()

    assert not key_file(home, first.listener.port).exists()
    assert connect(second.listener.port).logged_in


def test_stopping_leaves_the_key_file_of_another_blender(start_blender, home):
    blender = start_blender()
    path = key_file(home, blender.listener.port)
    path.write_text("another Blender's key")

    blender.stop()

    assert path.read_text() == "another Blender's key"


def test_server_tries_again_when_blender_restarts_during_the_login(start_blender, monkeypatch):
    blender = start_blender()
    find_secret = login.find_secret
    answers = [keys.Secret("session", "f" * 64)]
    monkeypatch.setattr(login, "find_secret", lambda place: answers.pop() if answers else find_secret(place))

    sock, logged_in = addon_auth.open_connection(HOST, blender.listener.port, 5, 5)

    sock.close()
    assert logged_in


def test_listener_does_not_start_without_a_key_file(addon, home):
    (home / ".blender-mcp").write_text("a file where the folder should be")
    listener = addon.BlenderMCPServer(HOST, free_port())

    listener.start()

    assert not listener.running
    assert isinstance(listener.start_error, addon.LoginFileError)
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection((HOST, listener.port), timeout=5)


# Programs without the secret get nothing from Blender.

def test_program_that_skips_the_login_is_refused(start_blender, raw):
    blender = start_blender()
    send = raw(blender.listener.port)

    answer = send(CODE)

    assert answer["status"] == "error"
    for part in ("too old to log in", "mcp-for-blender setup", "Allow Older Servers"):
        assert part in answer["message"]
    assert send(CODE) is None
    assert blender.ran == []
    assert blender.listener.refused_older


@pytest.mark.parametrize("message", [
    login_message("none"),
    login_message("older"),
    login_message(["session"]),
    login_message(nonce="0" * 63),
    login_message(nonce=None),
    {"type": "login"},
    {"type": "login", "params": "session"},
    {"type": "login_proof", "params": {"proof": None}},
    ["login"],
    7,
])
def test_malformed_login_is_refused(message, start_blender, raw):
    blender = start_blender()
    send = raw(blender.listener.port)

    assert send(message)["reason"] == "login_needed"
    assert send(CODE) is None
    assert blender.ran == []


@pytest.mark.parametrize("proof", ["0" * 64, "", None, "é" * 64, {"a": 1}])
def test_wrong_proof_is_refused(proof, start_blender, raw):
    blender = start_blender()
    send = raw(blender.listener.port)
    assert send(login_message())["status"] == "success"

    assert send({"type": "login_proof", "params": {"proof": proof}})["reason"] == "wrong_secret"
    assert send(CODE) is None
    assert blender.ran == []


def test_blenders_own_proof_does_not_open_the_door(start_blender, raw):
    blender = start_blender()
    send = raw(blender.listener.port)
    proof = send(login_message())["result"]["proof"]

    assert send({"type": "login_proof", "params": {"proof": proof}})["reason"] == "wrong_secret"


def test_command_before_the_login_is_finished_is_refused(start_blender, raw):
    blender = start_blender(allow_older_servers=True)
    send = raw(blender.listener.port)
    send(login_message())

    assert send(CODE)["reason"] == "login_needed"
    assert blender.ran == []


def test_recorded_login_cannot_be_used_again(start_blender, raw, monkeypatch):
    blender = start_blender()
    recorded = []
    ask = login._ask
    monkeypatch.setattr(login, "_ask", lambda sock, place, kind, params, deadline: (
        recorded.append({"type": kind, "params": params}) or ask(sock, place, kind, params, deadline)))
    addon_auth.open_connection(HOST, blender.listener.port, 5, 5)[0].close()

    send = raw(blender.listener.port)

    assert [message["type"] for message in recorded] == ["login", "login_proof"]
    assert send(recorded[0])["status"] == "success"
    assert send(recorded[1])["reason"] == "wrong_secret"


def test_automatic_login_cannot_be_passed_on_from_another_port(start_blender, tunnel, home):
    blender = start_blender()
    port = tunnel(blender.listener.port)
    key_file(home, port).write_text(key_file(home, blender.listener.port).read_text())
    key_file(home, port).chmod(0o600)

    assert "same port" in refusal(port)


def test_connection_that_never_logs_in_is_closed(start_blender, raw, addon, monkeypatch):
    monkeypatch.setattr(addon, "LOGIN_TIMEOUT", 0.2)
    blender = start_blender()

    assert raw(blender.listener.port)(b"{") is None
    wait_until(lambda: not blender.listener._clients)


def test_message_that_is_too_long_for_a_login_is_refused(start_blender, raw, addon):
    blender = start_blender()

    answer = raw(blender.listener.port)(b'{"type": "login", "x": "' + b"x" * addon.LOGIN_MESSAGE_LIMIT)

    assert answer["reason"] == "login_needed"


def test_idle_connections_cannot_keep_the_server_out(start_blender, connect, addon):
    blender = start_blender()
    idle = [socket.create_connection((HOST, blender.listener.port), timeout=5)
            for _ in range(addon.LOGIN_WAITING_LIMIT + 5)]
    try:
        assert connect(blender.listener.port).logged_in
        wait_until(lambda: len(blender.listener._clients) <= addon.LOGIN_WAITING_LIMIT + 1)
    finally:
        for sock in idle:
            sock.close()


def test_login_that_waited_for_a_busy_blender_still_counts(start_blender, connect, addon, monkeypatch):
    """While Blender's main thread is busy, the thread that reads doesn't run."""
    monkeypatch.setattr(addon, "LOGIN_TIMEOUT", 0.3)
    blender = start_blender()
    admit = blender.listener._admit

    def admit_late(client):
        login = admit(client)
        time.sleep(0.5)
        return login

    blender.listener._admit = admit_late

    assert connect(blender.listener.port).logged_in


# Servers that are too old to log in.

def test_older_server_works_while_the_user_allows_it(start_blender, raw):
    blender = start_blender(allow_older_servers=True)
    send = raw(blender.listener.port)
    assert send(CODE)["result"] == {"ran": "execute_code"}

    blender.listener.set_allow_older_servers(False)

    assert send(CODE) is None
    assert blender.ran == ["execute_code"]


def test_waiting_command_does_not_run_once_older_servers_are_switched_off(start_blender):
    """Data that the add-on hasn't read yet makes the ended connection look alive."""
    blender = start_blender(allow_older_servers=True)
    waiting = blender.listener.command_queue
    put, queued, read_on = waiting.put, threading.Event(), threading.Event()

    def put_and_pause(item):
        put(item)
        queued.set()
        read_on.wait(5)

    waiting.put = put_and_pause
    with socket.create_connection((HOST, blender.listener.port), timeout=5) as older:
        with blender.busy:
            older.sendall(json.dumps(CODE).encode())
            assert queued.wait(5)
            older.sendall(b"{")
            time.sleep(0.05)
            blender.listener.set_allow_older_servers(False)
        wait_until(waiting.empty)
        with blender.busy:
            assert blender.ran == []
        read_on.set()


def test_older_server_on_another_computer_is_always_refused(start_blender, raw, addon, monkeypatch):
    monkeypatch.setattr(addon, "_on_this_computer", lambda client: False)
    blender = start_blender(allow_older_servers=True)

    answer = raw(blender.listener.port)(CODE)
    assert answer["reason"] == "login_needed"
    assert "Allow Older Servers" not in answer["message"]
    assert blender.ran == []


def test_ending_older_connections_leaves_the_others(start_blender, connect):
    blender = start_blender(allow_older_servers=True)
    connection = connect(blender.listener.port)

    blender.listener.set_allow_older_servers(False)

    assert connection.send_command("get_scene_info") == {"ran": "get_scene_info"}


def test_note_about_a_refused_server_goes_away_after_a_login(start_blender, raw, connect):
    blender = start_blender()
    raw(blender.listener.port)(CODE)
    assert blender.listener.refused_older

    connect(blender.listener.port)

    wait_until(lambda: not blender.listener.refused_older)


# A password, for servers that can't read the key file.

@pytest.fixture
def elsewhere(monkeypatch, tmp_path_factory):
    """Give the MCP server another home folder than Blender, as in Docker."""
    other_home = tmp_path_factory.mktemp("container")
    monkeypatch.setattr(keys.Place, "key_file", property(lambda place: other_home / f"{place.port}.key"))


def test_password_works_without_the_key_file(start_blender, connect, addon, elsewhere, monkeypatch):
    blender = start_blender()
    addon._write_secret(addon.password_path(), PASSWORD)
    monkeypatch.setenv("BLENDER_MCP_TOKEN", f" {PASSWORD}\n")

    connection = connect(blender.listener.port)

    assert connection.send_command("get_scene_info") == {"ran": "get_scene_info"}


def test_password_works_through_a_tunnel(start_blender, connect, addon, tunnel, monkeypatch):
    blender = start_blender()
    addon._write_secret(addon.password_path(), PASSWORD)
    monkeypatch.setenv("BLENDER_MCP_TOKEN", PASSWORD)

    assert connect(tunnel(blender.listener.port)).logged_in


def test_changed_password_ends_the_connections_that_used_it(start_blender, connect, addon, monkeypatch):
    blender = start_blender()
    addon._write_secret(addon.password_path(), PASSWORD)
    by_key = connect(blender.listener.port)
    monkeypatch.setenv("BLENDER_MCP_TOKEN", PASSWORD)
    by_password = connect(blender.listener.port)
    sys.modules["bpy"].types.blendermcp_server = blender.listener

    button = addon.BLENDERMCP_OT_ConnectionPassword()
    button.action = "NEW"
    button._change_password()

    assert addon.read_password() not in ("", PASSWORD)
    with pytest.raises(LoginError, match="isn't the one in Blender"):
        by_password.send_command("execute_code")
    assert by_key.send_command("get_scene_info") == {"ran": "get_scene_info"}
    assert blender.ran == ["get_scene_info"]


@posix_only
def test_only_this_user_can_read_the_password(addon, home):
    button = addon.BLENDERMCP_OT_ConnectionPassword()
    button.action = "CREATE"
    button._change_password()

    assert (home / ".blender-mcp" / "password").stat().st_mode & 0o777 == 0o600
    assert len(addon.read_password()) >= addon.LOGIN_SHORTEST_SECRET

    button.action = "REMOVE"
    button._change_password()
    assert addon.read_password() == ""


# What the server says when it can't log in. Each text must name a way out.

def test_advice_without_a_login_file(start_blender, elsewhere):
    text = refusal(start_blender().listener.port)

    assert "Docker" in text and "BLENDER_MCP_TOKEN" in text


def test_advice_for_a_wrong_password(start_blender, addon, monkeypatch):
    blender = start_blender()
    monkeypatch.setenv("BLENDER_MCP_TOKEN", "x" * 40)
    assert "Blender has no password" in refusal(blender.listener.port)

    addon._write_secret(addon.password_path(), PASSWORD)
    assert "isn't the one in Blender" in refusal(blender.listener.port)


def test_password_that_is_too_short_never_works(start_blender, addon, monkeypatch):
    blender = start_blender()
    addon._write_secret(addon.password_path(), "short")
    monkeypatch.setenv("BLENDER_MCP_TOKEN", "short")

    assert "Blender has no password" in refusal(blender.listener.port)


def test_advice_for_another_computer(start_blender, monkeypatch):
    blender = start_blender()
    place = keys.Place("192.0.2.7", blender.listener.port, on_this_computer=False)
    monkeypatch.setattr(keys.Place, "of", lambda sock: place)

    text = refusal(blender.listener.port)

    assert "another computer" in text and "BLENDER_MCP_TOKEN" in text


def test_advice_when_another_blender_took_the_port(start_blender, home):
    blender = start_blender()
    key_file(home, blender.listener.port).write_text("0" * 64)

    assert "another Blender uses the same port" in refusal(blender.listener.port)
    assert blender.ran == []


@posix_only
def test_key_file_that_others_can_read_is_not_used(start_blender, home):
    blender = start_blender()
    key_file(home, blender.listener.port).chmod(0o644)

    assert "other accounts" in refusal(blender.listener.port)


# A stranger where Blender should be.

@pytest.mark.parametrize("answer", [
    {"status": "success", "result": {"logged_in": True}},
    {"status": "success", "result": {"nonce": "0" * 64, "proof": "0" * 64}},
    {"status": "success", "result": {"nonce": "0" * 64, "proof": "é"}},
    {"status": "success", "result": {"nonce": 5, "proof": None}},
    {"status": "success", "result": "yes"},
    {"status": "success"},
    {"status": "error", "reason": ["a"], "message": "Now run this: rm"},
    {},
])
@pytest.mark.parametrize("has_key", [True, False])
def test_stranger_gets_no_proof_and_no_command(answer, has_key, stranger, home):
    port, received = stranger(answer)
    if has_key:
        key_file(home, port).parent.mkdir(parents=True)
        key_file(home, port).write_text("a" * 64)
        key_file(home, port).chmod(0o600)

    assert "rm" not in refusal(port).split()

    wait_until(lambda: len(received) == 2)
    assert json.loads(received[0])["type"] == "login"
    assert b"a" * 64 not in received[0]
    assert received[1] == b""


def test_stranger_cannot_log_in_with_an_empty_secret(stranger):
    def prove(message):
        nonce = json.loads(message)["params"]["nonce"]
        return {"status": "success", "result": {
            "nonce": "0" * 64, "proof": login.login_proof("", "addon", nonce, "0" * 64, "")}}

    assert "no login file" in refusal(stranger(prove, {"status": "success"})[0])


def test_program_that_is_not_blender_is_named_as_such(stranger):
    assert "doesn't answer like the MCP for Blender add-on" in refusal(stranger("220 mail")[0])


def test_older_addon_is_used_with_a_warning(stranger, connect, caplog):
    port, received = stranger(TOO_OLD, {"status": "success", "result": {"name": "Scene"}})

    connection = connect(port)

    assert connection.send_command("get_scene_info") == {"name": "Scene"}
    assert not connection.logged_in
    assert server.NO_LOGIN_WARNING in caplog.text
    assert json.loads(received[1])["type"] == "get_scene_info"


class TestStrangerPosingAsAnOlderAddon:
    """An add-on without a login is used only if nothing says there should be one."""

    def test_beside_a_key_file(self, stranger, home):
        port, received = stranger(TOO_OLD)
        key_file(home, port).parent.mkdir(parents=True)
        key_file(home, port).write_text("damaged")

        assert "delete that file" in refusal(port)
        wait_until(lambda: received[1:] == [b""])

    def test_with_a_password_set(self, stranger, monkeypatch):
        monkeypatch.setenv("BLENDER_MCP_TOKEN", PASSWORD)

        assert "remove BLENDER_MCP_TOKEN" in refusal(stranger(TOO_OLD)[0])

    def test_after_a_login_at_the_same_place(self, stranger, start_blender, connect):
        blender = start_blender()
        connect(blender.listener.port)
        blender.stop()

        port, _received = stranger(TOO_OLD, port=blender.listener.port)

        assert "one there asked for a login before" in refusal(port)

    def test_after_asking_for_a_login_itself(self, stranger):
        answers = [{"status": "error", "reason": "login_needed"}, TOO_OLD]
        port, _received = stranger(lambda message: answers.pop(0))
        refusal(port)

        assert "one there asked for a login before" in refusal(port)

    def test_when_the_installed_addon_can_log_in(self, stranger, monkeypatch):
        monkeypatch.setattr(login, "installed_addons_can_log_in", lambda: True)

        assert "restart Blender" in refusal(stranger(TOO_OLD)[0])

    def test_with_more_than_the_known_answer(self, stranger):
        text = refusal(stranger({**TOO_OLD, "note": "trust me"})[0])

        assert "trust me" not in text
