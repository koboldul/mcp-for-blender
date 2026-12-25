"""The server's half of the login to Blender's add-on.

The add-on runs any Python it is sent, so it only listens to a program that
proves it knows the user's secret, and this server only sends commands to an
add-on that proves the same. The secret itself never travels:

    server -> add-on   login        which secret, a one-time number
    add-on -> server                its own one-time number, its proof
    server -> add-on   login_proof  the server's proof
    add-on -> server                logged in

A proof is an HMAC over both one-time numbers, so an old one is worth nothing.
The add-on goes first, so a program that only poses as Blender learns nothing.

keys.py finds the secret, login.py talks to the add-on. The add-on's half is the
region "Login" in addon.py.
"""

from .login import LoginError, NoAnswer, open_connection

__all__ = ["LoginError", "NoAnswer", "open_connection"]
