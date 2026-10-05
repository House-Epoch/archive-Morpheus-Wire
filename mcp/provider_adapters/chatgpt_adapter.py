"""OpenAI ChatGPT GPT Actions & Custom GPT OpenAPI 3.1.0 Adapter."""
from __future__ import annotations

from typing import Any


def generate_chatgpt_actions_openapi(server_url: str = "https://morpheuse-wire-production.up.railway.app") -> dict[str, Any]:
    """Generates an OpenAPI 3.1.0 specification importable directly into OpenAI GPT Actions."""
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Morpheus Creative Director API",
            "version": "1.0.0",
            "description": "Bidirectional creative direction and cloud pipeline control for Morpheus Wire.",
        },
        "servers": [{"url": server_url}],
        "paths": {
            "/api/mcp/project-context": {
                "get": {
                    "operationId": "getProjectContext",
                    "summary": "Get live screenplay, cast, locations, beats, and pipeline progress.",
                    "parameters": [
                        {"name": "project_id", "in": "query", "required": True, "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "Project context data"}},
                }
            },
            "/api/mcp/story-delta": {
                "post": {
                    "operationId": "proposeStoryDelta",
                    "summary": "Propose changes to characters, locations, dialogue, or beats.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "project_id": {"type": "string"},
                                        "target_type": {"type": "string", "enum": ["character", "location", "prop", "beat", "dialogue"]},
                                        "delta_payload": {"type": "string"},
                                        "author_note": {"type": "string"},
                                    },
                                    "required": ["project_id", "target_type", "delta_payload"],
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Delta staged successfully"}},
                }
            },
            "/api/mcp/direct-framing": {
                "post": {
                    "operationId": "directFraming",
                    "summary": "Direct shot size, angle, lens intent, and lighting for storyboard beats.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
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
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Framing direction applied"}},
                }
            },
            "/api/mcp/dispatch-stage": {
                "post": {
                    "operationId": "dispatchStage",
                    "summary": "Trigger pipeline execution (prepare, frames, video) on Railway/Supabase.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "project_id": {"type": "string"},
                                        "stage": {"type": "string", "enum": ["production_prepare", "frame_generation", "video_generation"]},
                                    },
                                    "required": ["project_id", "stage"],
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Stage dispatched"}},
                }
            },
        },
    }
