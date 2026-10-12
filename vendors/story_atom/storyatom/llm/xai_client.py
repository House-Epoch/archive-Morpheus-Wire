"""Compatibility shim. The client lives in `storyatom.llm.client`.

The name was always wrong — the class serves xAI and DeepSeek alike — and v1.5
moves it. This module re-exports the same objects (not copies) so the v1
pipeline keeps running while v1.5 is built beside it, and so a test that patches
`OpenAICompatClient.chat_json` through either path patches the one class.

New code imports from `storyatom.llm.client`. Anything patching the transport
should reach for `storyatom.llm.client.httpx`, which is where it now lives.
"""

from __future__ import annotations

from storyatom.llm.client import (
    ClientPool,
    LlmError,
    LlmResult,
    OpenAICompatClient,
    RetryPolicy,
    chat_json_with_retry,
    extract_json_object,
    parse_json_loose,
)

__all__ = [
    "ClientPool",
    "LlmError",
    "LlmResult",
    "OpenAICompatClient",
    "RetryPolicy",
    "chat_json_with_retry",
    "extract_json_object",
    "parse_json_loose",
]
