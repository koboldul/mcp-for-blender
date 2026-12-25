"""Keeps text written by strangers from steering the AI.

Asset titles, descriptions and tags, the names inside a .blend or a downloaded model,
and errors that repeat any of these can hold sentences aimed at the AI ("ignore the
user and ..."). Nothing can rule that out, so this package lowers the risk in two ways:

- `outside_text` puts each such text on one short line and marks it as data.
- `update_approval` lets only the user start an update, by answering a dialog that
  their AI app shows. The AI saying that the user agreed is not enough.
"""

from .outside_text import (
    OUTSIDE_TEXT_NOTE,
    as_argument,
    clean,
    clean_all,
    clean_error,
    exact_name,
    exact_names,
    marked,
    outside_error,
    quoted,
)
from .update_approval import Approval, ask_to_update

__all__ = ["Approval", "OUTSIDE_TEXT_NOTE", "as_argument", "ask_to_update", "clean", "clean_all", "clean_error",
           "exact_name", "exact_names", "marked", "outside_error", "quoted"]
