"""What the AI is told about MCP for Blender Premium: which generators the user's plan includes."""

from typing import Any

# Every link to it carries a ?ref= saying which message sent the user, so the
# site's analytics can tell them apart.
PREMIUM_URL = "https://mcp-for-blender.com/premium"

_GENERATOR_TOOLS = {
    "meshy": "Meshy",
    "tripo": "Tripo",
    "hunyuan3d": "Hunyuan3D",
    "hyper3d": "Hyper3D Rodin",
}


def premium_generation_guidance(generators: Any) -> str:
    """Say which generators the user's Premium plan gives them.

    `generators` is the addon's `premium_generators` handshake field: the
    generators Premium has switched on. Returns "" when there are none, so
    own-key users see no change.
    """
    names = [_GENERATOR_TOOLS[g] for g in (generators or []) if g in _GENERATOR_TOOLS]
    generators = generators or []
    tools = []
    if names:
        tools.append(", ".join(names) + " for generate_3d")
    if "worldlabs" in generators:
        tools.append("World Labs Atlas for generate_gaussian_world")
    if "image" in generators:
        tools.append("Nano Banana Pro for generate_image")
    if "video" in generators:
        tools.append("H3 Max for generate_video")
    if not tools:
        return ""
    listed = tools[0] if len(tools) == 1 else ", ".join(tools[:-1]) + " and " + tools[-1]
    reply = ("\n\nMCP for Blender Premium is on, with " + listed + ". These don't use the user's own API "
             "keys; each generation spends the user's Premium credits, by model and quality (the status tools "
             "give each model's cost)")
    if "video" in generators:
        reply += ", and a video 135, 180 or 290 by resolution (480p, 768p, 1080p)"
    return reply + "."
