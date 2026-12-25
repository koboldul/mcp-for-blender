"""Opens a connection to the add-on and logs in.

Nobody has proved anything while a login runs, so text from the other side never
reaches the user or the AI: every message here is this server's own.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import socket
import time

from ..addon_manager import installed_addons_can_log_in
from . import advice
from .keys import Place, Secret, find_secret

# What an add-on answers when it is too old to know about logins. It must be
# exactly this, and only counts when nothing says that a login is expected.
_TOO_OLD = {"status": "error", "message": "Unknown command type: login"}
_REPLY_LIMIT = 65536

# Where something has answered a login before, even if only to refuse it. An add-on
# doesn't get older, so one that suddenly can't log in there is somebody else.
_knew_logins: set[tuple[str, int]] = set()


class LoginError(Exception):
    """Something answers, but this server won't use it. The text says what to do."""


class NoAnswer(Exception):
    """Something listens but doesn't answer in time: Blender is busy."""


def open_connection(host: str, port: int, connect_timeout: float, login_timeout: float) -> tuple[socket.socket, bool]:
    """A connection that takes commands, and whether it is logged in: an add-on
    that is too old for that may still be used if nothing speaks against it.

    Raises LoginError, NoAnswer, or OSError when nothing can be reached.
    """
    try:
        return _open(host, port, connect_timeout, login_timeout)
    except _KeyChanged:
        return _open(host, port, connect_timeout, login_timeout, last_try=True)


class _KeyChanged(Exception):
    """The add-on was started again, with a new key, while this login ran."""


def _open(host: str, port: int, connect_timeout: float, login_timeout: float,
          last_try: bool = False) -> tuple[socket.socket, bool]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # Bounded, so a Blender too busy to accept (its listen backlog full of
        # abandoned connections) fails the call instead of hanging it.
        sock.settimeout(connect_timeout)
        sock.connect((host, port))
        # Only now: the add-on saves its key after it has opened the port.
        place = Place.of(sock)
        secret = find_secret(place)
        try:
            return sock, _log_in(sock, place, secret, time.monotonic() + login_timeout)
        except LoginError:
            if not last_try and find_secret(place) != secret:
                raise _KeyChanged from None
            raise
    except BaseException:
        sock.close()
        raise


def _log_in(sock: socket.socket, place: Place, secret: Secret, deadline: float) -> bool:
    """True once both sides have proved that they know the secret, False for an
    add-on that can't log in but may be used."""
    own_nonce = secrets.token_hex(32)
    reply = _ask(sock, place, "login", {"key": secret.kind, "nonce": own_nonce}, deadline)
    if reply == _TOO_OLD:
        _check_older_addon(place, secret)
        return False
    _knew_logins.add((place.address, place.port))
    # Without a secret there is nothing to prove, so no answer counts as one.
    if reply.get("status") != "success" or secret.kind == "none":
        raise LoginError(advice.refused(place, secret, reply.get("reason")))

    result = reply.get("result")
    result = result if isinstance(result, dict) else {}
    addon_nonce = str(result.get("nonce"))
    bound_to = str(place) if secret.kind == "session" else ""

    def proof(role: str) -> str:
        return login_proof(secret.value, role, own_nonce, addon_nonce, bound_to)

    received = str(result.get("proof")).encode("ascii", "replace")
    if not re.fullmatch("[0-9a-f]{64}", addon_nonce) or not hmac.compare_digest(received, proof("addon").encode()):
        raise LoginError(advice.refused(place, secret, "wrong_secret"))
    reply = _ask(sock, place, "login_proof", {"proof": proof("server")}, deadline)
    if reply.get("status") != "success":
        raise LoginError(advice.refused(place, secret, reply.get("reason")))
    return True


def login_proof(secret: str, role: str, server_nonce: str, addon_nonce: str, place: str) -> str:
    """What `role` ("addon" or "server") sends to show that it knows secret.
    Must match the function of the same name in addon.py."""
    text = "\n".join(("mcp-for-blender login 1", role, server_nonce, addon_nonce, place))
    return hmac.new(secret.encode("utf-8"), text.encode("utf-8"), hashlib.sha256).hexdigest()


def _check_older_addon(place: Place, secret: Secret) -> None:
    """Raise LoginError if an add-on that can't log in is not to be trusted here."""
    if secret.kind == "password":
        raise LoginError(advice.OLDER_ADDON_WITH_PASSWORD)
    if secret.login_expected:
        raise LoginError(advice.older_addon_beside_key_file(place))
    if (place.address, place.port) in _knew_logins:
        raise LoginError(advice.older_addon_after_login(place))
    if place.on_this_computer and installed_addons_can_log_in():
        raise LoginError(advice.older_addon_not_installed(place))


def _ask(sock: socket.socket, place: Place, message_type: str, params: dict, deadline: float) -> dict:
    """Send one login message and return the answer."""
    data = b""
    try:
        sock.settimeout(_time_left(deadline))
        sock.sendall(json.dumps({"type": message_type, "params": params}).encode("utf-8"))
        while len(data) <= _REPLY_LIMIT:
            sock.settimeout(_time_left(deadline))
            chunk = sock.recv(8192)
            data += chunk
            answer = _parse(data)
            if answer is not None:
                return answer
            if not chunk or not data.startswith(b"{"):
                break
    except socket.timeout:
        raise NoAnswer from None
    except ConnectionError:
        pass  # Hung up, which is what the advice below is about.
    raise LoginError(advice.not_blender(place))


def _time_left(deadline: float) -> float:
    return max(0.01, deadline - time.monotonic())


def _parse(data: bytes) -> dict | None:
    """The JSON object in data, or None if it isn't complete or isn't one."""
    try:
        answer = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    return answer if isinstance(answer, dict) else None
