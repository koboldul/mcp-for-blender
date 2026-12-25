"""What to tell the user when a login to Blender's add-on fails, and why."""

from __future__ import annotations

from ..launch import shell_command
from .keys import PASSWORD_VARIABLE, Place, Secret

_PREFERENCES = "Preferences > Add-ons > MCP for Blender"
_USE_A_PASSWORD = (
    f"In Blender, create a password in {_PREFERENCES}, set {PASSWORD_VARIABLE} to it in this "
    "MCP server's settings, and restart the AI app."
)
# Not install-addon: that leaves the add-on of an older Blender version as it is.
_UPDATE_ADDON = f"Update the add-on: run `{shell_command('update')}`, then restart Blender."

OLDER_ADDON_WITH_PASSWORD = (
    f"{PASSWORD_VARIABLE} is set, but the add-on in Blender is too old to check a password, so "
    f"nothing was sent. {_UPDATE_ADDON} Or remove {PASSWORD_VARIABLE} to connect without a login."
)


def refused(place: Place, secret: Secret, reason: object) -> str:
    """The add-on wants a login, and this server's secret isn't there or isn't right."""
    if secret.kind == "password":
        return _password_refused(reason)
    if secret.kind == "session":
        return (
            f"The login at {place} failed: what listens there doesn't have the key that Blender "
            "saved. Most likely another Blender uses the same port. Click Disconnect in both, "
            "then Connect in the one to use (3D Viewport sidebar > MCP for Blender)."
        )
    if secret.problem == "elsewhere":
        return (
            f"Blender at {place} is on another computer or outside this server's container, so "
            f"this server needs a password. {_USE_A_PASSWORD}"
        )
    if secret.problem == "unusable":
        return (
            f"The login file {place.key_file} can't be used: it is damaged, or other accounts on "
            "this computer can open it. Click Disconnect, then Connect in Blender to get a new "
            f"one. If that doesn't help: {_USE_A_PASSWORD}"
        )
    return (
        f"Blender at {place} asks for a login, but there is no login file at {place.key_file}. "
        "That is normal when this server runs in Docker, in WSL, under another account or "
        f"through an SSH tunnel. {_USE_A_PASSWORD}"
    )


def _password_refused(reason: object) -> str:
    if reason == "no_password":
        return (
            f"{PASSWORD_VARIABLE} is set, but Blender has no password. If Blender runs on this "
            f"computer under the same account, remove {PASSWORD_VARIABLE}: the login is automatic "
            f"then. Otherwise: {_USE_A_PASSWORD}"
        )
    return (
        f"The password in {PASSWORD_VARIABLE} isn't the one in Blender. Copy it again from "
        f"{_PREFERENCES} in Blender, change {PASSWORD_VARIABLE} and restart the AI app."
    )


def older_addon_beside_key_file(place: Place) -> str:
    return (
        f"The add-on at {place} can't log in, although a newer one left its login file at "
        f"{place.key_file}. If you started an older add-on on purpose, delete that file. "
        f"Otherwise: {_UPDATE_ADDON}"
    )


def older_addon_after_login(place: Place) -> str:
    return (
        f"The add-on at {place} can't log in, although one there asked for a login before, so "
        "nothing was sent. If you started an older add-on on purpose, restart the AI app. "
        f"Otherwise: {_UPDATE_ADDON}"
    )


def older_addon_not_installed(place: Place) -> str:
    return (
        f"The add-on at {place} is too old to log in, but the one installed on this computer "
        "can, so nothing was sent. If you just updated the add-on, restart Blender. If "
        "Blender loads the add-on from some other folder, replace that copy or delete it."
    )


def not_blender(place: Place) -> str:
    return (
        f"What listens at {place} doesn't answer like the MCP for Blender add-on, or it hung up. "
        "Check that Blender is open and that the port in its sidebar (MCP for Blender) is the "
        "one this server uses (BLENDER_PORT), then try again."
    )
