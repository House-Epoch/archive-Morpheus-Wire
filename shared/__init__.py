"""
CineProAgent Shared Module
Grok 4.1 Fast client and system prompts for all document pipelines.
"""

from .config import (
    GROK_CONFIG,
    IMAGE_PROMPTER_SYSTEM_PROMPT,
    VIDEO_PROMPTER_SYSTEM_PROMPT,
    DIALOGUE_PROMPTER_SYSTEM_PROMPT,
    SOUND_PROMPTER_SYSTEM_PROMPT,
    ensure_output_dir,
    get_output_dir
)

from .clients import (
    GrokClient,
    ModelResponse,
    get_client,
    SYSTEM_PROMPTS
)

from .test_input import get_test_input, get_test_input_json

from .evaluation import (
    evaluate_model_output,
    ModelEvaluation,
    extract_json_from_response
)

__all__ = [
    # Config
    "GROK_CONFIG",
    "IMAGE_PROMPTER_SYSTEM_PROMPT",
    "VIDEO_PROMPTER_SYSTEM_PROMPT",
    "DIALOGUE_PROMPTER_SYSTEM_PROMPT",
    "SOUND_PROMPTER_SYSTEM_PROMPT",
    "ensure_output_dir",
    "get_output_dir",
    # Client
    "GrokClient",
    "ModelResponse",
    "get_client",
    "SYSTEM_PROMPTS",
    # Test input
    "get_test_input",
    "get_test_input_json",
    # Evaluation
    "evaluate_model_output",
    "ModelEvaluation",
    "extract_json_from_response"
]
