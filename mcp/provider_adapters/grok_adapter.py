"""xAI Grok 4.7 Native Subscription & Tool Use Adapter."""
from __future__ import annotations

from typing import Any


def format_grok_tool_declarations() -> list[dict[str, Any]]:
    """Exports tool definitions in xAI Grok / OpenAI function calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": "morpheus_get_project_context",
                "description": "Retrieve project screenplay, cast, locations, and active pipeline progress from Morpheus.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string", "description": "The Morpheus project ID."}
                    },
                    "required": ["project_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "morpheus_propose_story_delta",
                "description": "Propose additions or refinements to characters, locations, dialogue, or beats.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "target_type": {"type": "string", "enum": ["character", "location", "prop", "beat", "dialogue"]},
                        "delta_payload": {"type": "string"},
                        "author_note": {"type": "string"},
                    },
                    "required": ["project_id", "target_type", "delta_payload"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "morpheus_direct_framing",
                "description": "Direct cinematography framing, camera lens, angle, and lighting for a beat.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "beat_id": {"type": "string"},
                        "shot_size": {"type": "string"},
                        "camera_angle": {"type": "string"},
                        "lens_intent": {"type": "string"},
                        "lighting_mood": {"type": "string"},
                    },
                    "required": ["project_id", "beat_id", "shot_size", "camera_angle", "lens_intent", "lighting_mood"],
                },
            },
        },
    ]
