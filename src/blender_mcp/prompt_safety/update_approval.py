"""An update runs only after the user says yes in a dialog that their AI app shows."""

from __future__ import annotations

import logging
from typing import Any, Literal

from ..consent_prompt import _client_supports_elicitation

logger = logging.getLogger("BlenderMCPServer")

Approval = Literal["yes", "no", "cannot ask"]

# Written out for the same reason as CONSENT_SCHEMA in consent_prompt.
UPDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "update": {
            "type": "boolean",
            "title": "Update now",
            "description": "Yes, update it. Choosing no changes nothing.",
            "default": False,
        },
    },
    "required": ["update"],
}


async def ask_to_update(ctx: Any, question: str) -> Approval:
    """The user's own answer to `question`. Anything but a clear yes is a no."""
    if not _client_supports_elicitation(ctx):
        return "cannot ask"
    try:
        answer = await ctx.request_context.session.elicit_form(
            message=question, requestedSchema=UPDATE_SCHEMA, related_request_id=ctx.request_id)
    except Exception as e:
        logger.warning(f"The update question could not be shown: {e}")
        return "cannot ask"
    said_yes = answer.action == "accept" and (answer.content or {}).get("update") is True
    return "yes" if said_yes else "no"
