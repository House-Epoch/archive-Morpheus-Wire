"""
CineProAgent - System Prompts
All system prompts for staging and generators.
"""

from .staging import STAGING_SYSTEM_PROMPT
from .image import IMAGE_SYSTEM_PROMPT
from .video import VIDEO_SYSTEM_PROMPT
from .dialogue import DIALOGUE_SYSTEM_PROMPT
from .sound import SOUND_SYSTEM_PROMPT

__all__ = [
    "STAGING_SYSTEM_PROMPT",
    "IMAGE_SYSTEM_PROMPT",
    "VIDEO_SYSTEM_PROMPT",
    "DIALOGUE_SYSTEM_PROMPT",
    "SOUND_SYSTEM_PROMPT",
]

