"""
Constants for Project Greenlight.

Centralized location for magic numbers, timeouts, and configuration values
to make them easier to maintain and modify.
"""

# =============================================================================
# LLM PROVIDER CONSTANTS
# =============================================================================

# xAI (Grok)
XAI_MODEL = "grok-4-1-fast"
XAI_API_URL = "https://api.x.ai/v1/chat/completions"
XAI_IMAGE_MODEL = "grok-imagine-image"
XAI_IMAGE_API_URL = "https://api.x.ai/v1/images/generations"

# Anthropic (Claude)
ANTHROPIC_MODEL = "claude-sonnet-4-6"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

# Google (Gemini)
GEMINI_MODEL = "gemini-2.0-flash"
GEMINI_IMAGE_MODEL_FLASH = "gemini-2.5-flash-image"
GEMINI_IMAGE_MODEL_PRO = "gemini-3-pro-image-preview"
GEMINI_API_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models"
    f"/{GEMINI_MODEL}:generateContent"
)

# Default LLM parameters
DEFAULT_MAX_TOKENS = 4096
DEFAULT_TEMPERATURE = 0.7
LLM_TIMEOUT_SECONDS = 120.0
LLM_MAX_RETRIES = 2

# Provider fallback order
PROVIDER_FALLBACK_ORDER = ["xai", "anthropic", "gemini"]


# =============================================================================
# IMAGE GENERATION CONSTANTS
# =============================================================================

# Replicate model identifiers
REPLICATE_MODELS = {
    "seedream": "bytedance/seedream-4.5",
    "flux_2_pro": "black-forest-labs/flux-2-pro",
    "flux_1_1_pro": "black-forest-labs/flux-1.1-pro",
    "p_image_edit": "prunaai/p-image-edit",
    "z_image_turbo": "prunaai/z-image-turbo",
    "p_image": "prunaai/p-image",
    "nano_banana": "google/nano-banana-2",
    "nano_banana_pro": "google/nano-banana-pro",
    "sdxl": "stability-ai/sdxl:latest",
}

# Aspect ratio mappings
ASPECT_RATIOS = {
    "1:1": {"width": 1024, "height": 1024},
    "16:9": {"width": 1344, "height": 768},
    "9:16": {"width": 768, "height": 1344},
    "4:3": {"width": 1152, "height": 896},
    "3:4": {"width": 896, "height": 1152},
    "3:5": {"width": 464, "height": 768},  # Custom for P-Image
}

# Z-Image-Turbo uses fixed heights based on aspect ratio (model constraint)
Z_IMAGE_TURBO_HEIGHTS = {
    "1:1": 704,   # 704x704 ≈ 0.50 MP
    "16:9": 528,  # 944x528 ≈ 0.50 MP
    "9:16": 944,  # 528x944 ≈ 0.50 MP
    "4:3": 608,   # 816x608 ≈ 0.50 MP
    "3:4": 816,   # 608x816 ≈ 0.50 MP
}

# Native aspect ratios supported by P-Image
P_IMAGE_NATIVE_RATIOS = {"1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"}

# P-Image custom dimensions
P_IMAGE_CUSTOM_HEIGHT = 768
P_IMAGE_DIMENSION_ROUNDING = 16

# Maximum reference images per model
MAX_REFERENCE_IMAGES = {
    "seedream": 14,
    "flux_2_pro": 8,
    "p_image_edit": 8,
    "nano_banana": 14,
    "nano_banana_pro": 14,
}

# Reference image parameter names per model
REF_IMAGE_PARAMS = {
    "seedream": "image_input",
    "nano_banana": "image_input",
    "nano_banana_pro": "image_input",
    "flux_2_pro": "input_images",
    "p_image_edit": "reference_images",
}

# Safety settings
SAFETY_TOLERANCE_MAX = 5  # 1-5 scale for Flux models
DEFAULT_SEED_MIN = 0
DEFAULT_SEED_MAX = 2147483647
Z_IMAGE_FIXED_SEED = 333666999

# Image generation timeouts
IMAGE_GENERATION_TIMEOUT = 120.0
IMAGE_DOWNLOAD_TIMEOUT = 60.0

# Default resolution for Nano Banana Pro
NANO_BANANA_DEFAULT_RESOLUTION = "2K"
NANO_BANANA_RESOLUTIONS = ["1K", "2K", "4K"]


# =============================================================================
# PIPELINE CONSTANTS
# =============================================================================

# Default field counts for world builder progress calculation
WORLD_BUILDER_BASE_FIELDS = 11
WORLD_BUILDER_FIELDS_PER_CHARACTER = 6
WORLD_BUILDER_FIELDS_PER_LOCATION = 6
WORLD_BUILDER_FIELDS_PER_PROP = 2

# Progress calculation weights
PROGRESS_INITIAL_OFFSET = 0.05
PROGRESS_MAX_BEFORE_COMPLETE = 0.95

# Reference image generation concurrency
REFERENCE_GENERATION_CONCURRENCY = 20


# =============================================================================
# API LIMITS
# =============================================================================

# Request body size limits
MAX_REQUEST_BODY_SIZE = 100 * 1024 * 1024      # 100 MB
MAX_FILE_SIZE = 50 * 1024 * 1024               # 50 MB
MAX_TEXT_CONTENT_SIZE = 10 * 1024 * 1024       # 10 MB
MAX_JSON_PAYLOAD_SIZE = 5 * 1024 * 1024        # 5 MB

# Rate limiting
DEFAULT_RATE_LIMIT_PER_MINUTE = 10


# =============================================================================
# TIMEOUTS
# =============================================================================

# HTTP client timeouts
HTTP_CONNECT_TIMEOUT = 30.0
HTTP_READ_TIMEOUT = 120.0

# Database timeouts
DB_CONNECTION_TIMEOUT = 10.0
DB_RETRY_ATTEMPTS = 3
DB_RETRY_DELAY_BASE = 1.0  # Exponential backoff base


# =============================================================================
# FILE PATHS
# =============================================================================

# Standard directory structure
PROJECT_SUBDIRECTORIES = [
    "world_bible",
    "scripts",
    "storyboard",
    "references",
    "storyboard_output/generated",
    "outlines",
    "ingestion",
    "checkpoints",
]

# Supported file extensions
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
DOCUMENT_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}
ARCHIVE_EXTENSIONS = {".zip"}
