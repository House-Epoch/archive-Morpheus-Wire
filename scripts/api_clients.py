#!/usr/bin/env python3
"""Unified API Clients - Standardized wrappers for all external APIs.

This module provides consistent interfaces for:
- Gemini API (text generation, image generation, visual analysis)
- Replicate API (Seedream 4.5 image generation)
- Anthropic API (Claude text generation)
- xAI Grok API (reasoning-first text generation)

All clients follow the same patterns:
- Consistent error handling with APIError
- Logging integration with generation_logger
- Rate limiting support via api_monitor
- Timeout handling

Usage:
    from api_clients import GeminiClient, ReplicateClient, AnthropicClient, GrokClient

    # Text generation with Gemini
    gemini = GeminiClient(api_key)
    response = gemini.generate_text(prompt, temperature=0.7)

    # Text generation with Grok (xAI)
    grok = GrokClient()
    response = grok.generate_text(prompt)

    # Image generation with Seedream
    replicate = ReplicateClient(api_key)
    images = replicate.generate_image(prompt, ref_images, aspect_ratio="16:9")

    # Visual analysis with Gemini 2.5
    analysis = gemini.analyze_image(image_path, analysis_prompt)
"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib import error, request


# ============================================================================
#  THINKING SPINNER
# ============================================================================

class ThinkingSpinner:
    """Animated spinner that shows while waiting for API response.

    Only shows spinner when stdout is a real terminal (TTY).
    When stdout is redirected (e.g., GUI mode), spinner is disabled.
    """

    SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
    THINKING_MESSAGES = [
        "is thinking",
        "is pondering",
        "is contemplating",
        "is processing",
        "is analyzing",
        "is crafting response",
        "is working on it",
        "is deep in thought",
    ]

    def __init__(self, model_name: str = "Claude"):
        self.model_name = model_name
        self.running = False
        self.thread = None
        self.start_time = 0
        self._message_index = 0
        # Only enable spinner if stdout is a real terminal
        self._enabled = hasattr(sys.stdout, 'isatty') and sys.stdout.isatty()

    def _get_elapsed_str(self) -> str:
        """Get formatted elapsed time string."""
        elapsed = time.time() - self.start_time
        if elapsed < 60:
            return f"{elapsed:.0f}s"
        else:
            mins = int(elapsed // 60)
            secs = int(elapsed % 60)
            return f"{mins}m {secs}s"

    def _spin(self):
        """Spinner animation loop."""
        if not self._enabled:
            return

        frame_idx = 0
        last_message_change = time.time()

        while self.running:
            # Change message every 8 seconds
            if time.time() - last_message_change > 8:
                self._message_index = (self._message_index + 1) % len(self.THINKING_MESSAGES)
                last_message_change = time.time()

            spinner = self.SPINNER_FRAMES[frame_idx % len(self.SPINNER_FRAMES)]
            message = self.THINKING_MESSAGES[self._message_index]
            elapsed = self._get_elapsed_str()

            # Clear line and print status
            status = f"\r  {spinner} {self.model_name} {message}... [{elapsed}]"
            sys.stdout.write(status + " " * 10)  # Padding to clear previous text
            sys.stdout.flush()

            frame_idx += 1
            time.sleep(0.1)

        # Clear the spinner line when done
        sys.stdout.write("\r" + " " * 60 + "\r")
        sys.stdout.flush()

    def start(self):
        """Start the spinner."""
        if not self._enabled:
            return
        self.running = True
        self.start_time = time.time()
        self._message_index = 0
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()

    def stop(self):
        """Stop the spinner."""
        self.running = False
        if self.thread:
            self.thread.join(timeout=0.5)
            self.thread = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args):
        self.stop()

# ============================================================================
#  EXCEPTIONS
# ============================================================================

class APIError(Exception):
    """Base exception for API errors."""
    def __init__(self, message: str, status_code: int = None, response: str = None):
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class RateLimitError(APIError):
    """Raised when API rate limit is exceeded."""
    pass


class TimeoutError(APIError):
    """Raised when API request times out."""
    pass


# ============================================================================
#  RESPONSE TYPES
# ============================================================================

@dataclass
class TextResponse:
    """Response from text generation API."""
    text: str
    model: str
    usage: Optional[Dict] = None
    raw_response: Optional[Dict] = None


@dataclass
class ImageResponse:
    """Response from image generation API."""
    images: List[Tuple[bytes, str]]  # List of (image_data, mime_type)
    model: str
    raw_response: Optional[Dict] = None


@dataclass
class AnalysisResponse:
    """Response from visual analysis API."""
    text: str
    model: str
    parsed_json: Optional[Dict] = None
    raw_response: Optional[Dict] = None


# ============================================================================
#  BASE CLIENT
# ============================================================================

class BaseAPIClient:
    """Base class for API clients with common functionality."""

    # Override in subclasses for spinner display
    MODEL_DISPLAY_NAME = "API"

    def __init__(self, api_key: str, timeout: int = None, show_spinner: bool = True):
        if not api_key:
            raise ValueError(f"{self.__class__.__name__} requires an API key")
        self.api_key = api_key
        self.timeout = timeout  # None = no timeout (wait indefinitely)
        self.show_spinner = show_spinner
        self._last_request_time = 0.0

    def _make_request(self, url: str, body: Dict, headers: Dict,
                      method: str = "POST", spinner_name: str = None,
                      max_retries: int = 3) -> Dict:
        """Make HTTP request with error handling, spinner, and rate limit retry."""
        data = json.dumps(body).encode("utf-8")

        display_name = spinner_name or self.MODEL_DISPLAY_NAME

        for attempt in range(max_retries):
            req = request.Request(url, data=data, headers=headers, method=method)

            # Use spinner for long-running requests
            spinner = None
            if self.show_spinner:
                spinner = ThinkingSpinner(display_name)
                spinner.start()

            try:
                with request.urlopen(req, timeout=self.timeout) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                    return result
            except error.HTTPError as e:
                msg = e.read().decode("utf-8", errors="ignore")
                if e.code >= 500:
                    # Server error (5xx) - wait and retry
                    if attempt < max_retries - 1:
                        wait_time = 10 * (attempt + 1)  # 10s, 20s, 30s
                        if spinner:
                            spinner.stop()
                        print(f"\n  ⚠️ Server error ({e.code}). Waiting {wait_time}s before retry ({attempt + 1}/{max_retries})...")
                        time.sleep(wait_time)
                        continue
                    raise APIError(f"Server error after {max_retries} retries: HTTP {e.code}: {msg}", e.code, msg)
                raise APIError(f"HTTP {e.code}: {msg}", e.code, msg)
            except error.URLError as e:
                if "timed out" in str(e.reason).lower():
                    raise TimeoutError(f"Request timed out: {e.reason}")
                raise APIError(f"URL error: {e.reason}")
            finally:
                if spinner:
                    spinner.stop()

    def _encode_image(self, image_path: Path) -> Tuple[str, str]:
        """Encode image file to base64 with mime type."""
        suffix = image_path.suffix.lower()
        mime_types = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".png": "image/png", ".webp": "image/webp"
        }
        mime_type = mime_types.get(suffix, "image/jpeg")
        data_b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
        return data_b64, mime_type

    def _parse_json_from_text(self, text: str) -> Optional[Dict]:
        """Parse JSON from text, handling markdown code blocks."""
        text = text.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        try:
            return json.loads(text.strip())
        except json.JSONDecodeError:
            return None


# ============================================================================
#  GEMINI CLIENT
# ============================================================================

class GeminiClient(BaseAPIClient):
    """Client for Google Gemini API.

    Supports all Gemini models:
    - gemini-2.5-flash (Fast, efficient, 65k output tokens)
    - gemini-3-pro-preview (Advanced reasoning, vision, image generation)

    Capabilities:
    - Text generation
    - Image generation (via Nano Banana Pro)
    - Visual analysis (vision)
    """

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
    MODEL_DISPLAY_NAME = "Gemini"

    # Model constants - default to Flash for speed
    TEXT_MODEL = "gemini-2.5-flash"
    IMAGE_MODEL = "gemini-3-pro-image-preview"
    VISION_MODEL = "gemini-2.5-flash"  # For visual analysis

    # Available Gemini models
    AVAILABLE_MODELS = {
        "gemini-flash": "gemini-2.5-flash",
        "gemini-pro": "gemini-3-pro-preview",
    }

    def __init__(self, api_key: str = None, timeout: int = None, show_spinner: bool = True):
        api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        super().__init__(api_key, timeout, show_spinner)

    def _get_headers(self) -> Dict:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key
        }

    def generate_text(self, prompt: str, temperature: float = 0.7,
                      max_tokens: int = 8192, model: str = None) -> TextResponse:
        """Generate text using Gemini Flash."""
        model = model or self.TEXT_MODEL
        url = f"{self.BASE_URL}/{model}:generateContent"

        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens
            }
        }

        result = self._make_request(url, body, self._get_headers())

        # Extract text from response
        text = ""
        candidates = result.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            if parts:
                text = parts[0].get("text", "")

        return TextResponse(text=text, model=model, raw_response=result)

    def generate_image(self, prompt: str, ref_images: List[Dict] = None,
                       aspect_ratio: str = "16:9") -> ImageResponse:
        """Generate image using Nano Banana Pro (Gemini 3 Pro Image Preview).

        Delegates to the centralized nano_banana module for all Nano Banana API calls.
        """
        from nano_banana import NanoBananaClient

        # Convert ref_images format if needed (this class uses 'data' key, nano_banana handles both)
        client = NanoBananaClient(api_key=self.api_key, timeout=self.timeout or 300)
        response = client.generate(prompt, ref_images, aspect_ratio, add_prefix=True)

        return ImageResponse(images=response.images, model=self.IMAGE_MODEL, raw_response=response.raw_response)


    def analyze_image(self, image_path: Union[Path, str], prompt: str,
                      return_json: bool = False) -> AnalysisResponse:
        """Analyze an image using Gemini 2.5 Flash vision capabilities.

        This is the standard method for visual description operations.

        Args:
            image_path: Path to the image file
            prompt: Analysis prompt/instructions
            return_json: If True, attempt to parse response as JSON

        Returns:
            AnalysisResponse with text and optional parsed JSON
        """
        image_path = Path(image_path)
        if not image_path.exists():
            raise FileNotFoundError(f"Image not found: {image_path}")

        data_b64, mime_type = self._encode_image(image_path)

        url = f"{self.BASE_URL}/{self.VISION_MODEL}:generateContent"

        body = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": data_b64}}
                ]
            }],
            "generationConfig": {
                "temperature": 0.1 if return_json else 0.7,
                "maxOutputTokens": 4096
            }
        }

        result = self._make_request(url, body, self._get_headers())

        # Extract text
        text = ""
        candidates = result.get("candidates", [])
        if candidates:
            for part in candidates[0].get("content", {}).get("parts", []):
                if "text" in part:
                    text += part["text"]

        parsed = self._parse_json_from_text(text) if return_json else None

        return AnalysisResponse(
            text=text, parsed_json=parsed,
            model=self.VISION_MODEL, raw_response=result
        )

    def analyze_images_batch(self, images: List[Union[Path, str]], prompt: str,
                             return_json: bool = False) -> AnalysisResponse:
        """Analyze multiple images together using Gemini 2.5 Flash.

        Useful for comparing images or analyzing a set of reference images.
        """
        parts = [{"text": prompt}]

        for img_path in images:
            img_path = Path(img_path)
            if img_path.exists():
                data_b64, mime_type = self._encode_image(img_path)
                parts.append({"inline_data": {"mime_type": mime_type, "data": data_b64}})

        url = f"{self.BASE_URL}/{self.VISION_MODEL}:generateContent"

        body = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.1 if return_json else 0.7,
                "maxOutputTokens": 4096
            }
        }

        result = self._make_request(url, body, self._get_headers())

        text = ""
        candidates = result.get("candidates", [])
        if candidates:
            for part in candidates[0].get("content", {}).get("parts", []):
                if "text" in part:
                    text += part["text"]

        parsed = self._parse_json_from_text(text) if return_json else None

        return AnalysisResponse(
            text=text, parsed_json=parsed,
            model=self.VISION_MODEL, raw_response=result
        )

    def select_characters(self, shot_prompt: str,
                          available_characters: List[Dict]) -> Dict:
        """Use Gemini Flash to intelligently select characters for a shot.

        Args:
            shot_prompt: The shot description/prompt
            available_characters: List of character dicts with id, name, description

        Returns:
            Dict with 'selected_characters' list and 'reasoning' string
        """
        system_prompt = """You are a character selection assistant for storyboard generation.
Analyze the shot description and select which characters should appear.
Return ONLY valid JSON: {"selected_characters": ["CHAR_ID_1", "CHAR_ID_2"], "reasoning": "..."}

Rules:
- Only select characters explicitly mentioned or clearly implied in the shot
- Use the exact character IDs provided
- If no characters are needed, return empty list
- Be conservative - only include characters that MUST appear"""

        char_list = "\n".join([
            f"- {c.get('id', c.get('name'))}: {c.get('description', 'No description')}"
            for c in available_characters
        ])

        full_prompt = f"{system_prompt}\n\nAvailable Characters:\n{char_list}\n\nShot Description:\n{shot_prompt}"

        response = self.generate_text(full_prompt, temperature=0.1, max_tokens=500)
        parsed = self._parse_json_from_text(response.text)

        if parsed and "selected_characters" in parsed:
            return parsed

        # Fallback: return empty selection
        return {"selected_characters": [], "reasoning": "Failed to parse selection"}



# ============================================================================
#  REPLICATE CLIENT (Seedream 4.5)
# ============================================================================

class ReplicateClient(BaseAPIClient):
    """Client for Replicate API (Seedream 4.5 image generation).

    Seedream 4.5 is the primary image generator for character consistency.
    Uses aspect ratio templates to enforce desired dimensions.
    """

    BASE_URL = "https://api.replicate.com/v1"
    MODEL_ID = "bytedance/seedream-4.5"
    MODEL_DISPLAY_NAME = "Seedream"

    def __init__(self, api_key: str = None, timeout: int = None, show_spinner: bool = True):
        api_key = api_key or os.getenv("REPLICATE_API_TOKEN")
        super().__init__(api_key, timeout, show_spinner)

    def _get_headers(self, wait: bool = True) -> Dict:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        if wait:
            headers["Prefer"] = "wait"
        return headers

    def generate_image(self, prompt: str, ref_images: List[Dict] = None,
                       aspect_ratio: str = "16:9") -> ImageResponse:
        """Generate image using Seedream 4.5.

        Args:
            prompt: Text prompt for generation
            ref_images: List of reference images as dicts with 'data' (base64) and 'mime_type'
            aspect_ratio: Target aspect ratio (uses template image)

        Returns:
            ImageResponse with generated images
        """
        # Build image input list
        image_input = []

        # Add aspect ratio template as first image
        template_path = self._get_aspect_template(aspect_ratio)
        if template_path and template_path.exists():
            data_b64, _ = self._encode_image(template_path)
            image_input.append(f"data:image/png;base64,{data_b64}")

        # Add reference images
        if ref_images:
            for img in ref_images:
                mime = img.get("mime_type", "image/jpeg")
                data = img.get("data", "")
                image_input.append(f"data:{mime};base64,{data}")

        input_params = {
            "prompt": prompt,
            "size": "2K",
            "aspect_ratio": "match_input_image" if image_input else "1:1"
        }

        if image_input:
            input_params["image_input"] = image_input

        url = f"{self.BASE_URL}/models/{self.MODEL_ID}/predictions"
        body = {"input": input_params}

        result = self._make_request(url, body, self._get_headers(wait=True))

        # Handle async polling if needed
        if result.get("status") in ("starting", "processing"):
            result = self._poll_for_completion(result)

        # Extract images from output URLs
        images = []
        for img_url in result.get("output", []):
            try:
                img_data = self._download_image(img_url)
                images.append((img_data, "image/png"))
            except Exception:
                pass

        return ImageResponse(images=images, model=self.MODEL_ID, raw_response=result)

    def _poll_for_completion(self, initial_result: Dict,
                             max_wait: int = 300) -> Dict:
        """Poll for async prediction completion."""
        poll_url = initial_result.get("urls", {}).get("get")
        if not poll_url:
            poll_url = f"{self.BASE_URL}/predictions/{initial_result['id']}"

        headers = {"Authorization": f"Bearer {self.api_key}"}
        start_time = time.time()

        while time.time() - start_time < max_wait:
            req = request.Request(poll_url, headers=headers)
            with request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read().decode("utf-8"))

            status = result.get("status", "")
            if status == "succeeded":
                return result
            elif status in ("failed", "canceled"):
                raise APIError(f"Prediction {status}: {result.get('error', 'Unknown')}")

            time.sleep(2)

        raise TimeoutError(f"Prediction timed out after {max_wait}s")

    def _download_image(self, url: str) -> bytes:
        """Download image from URL."""
        req = request.Request(url)
        with request.urlopen(req, timeout=60) as resp:
            return resp.read()

    def _get_aspect_template(self, aspect_ratio: str) -> Optional[Path]:
        """Get path to aspect ratio template image."""
        # Look for templates in assets/aspect_templates/
        script_dir = Path(__file__).parent
        templates_dir = script_dir.parent / "assets" / "aspect_templates"

        ratio_map = {
            "16:9": "16_9.png",
            "9:16": "9_16.png",
            "1:1": "1_1.png",
            "4:3": "4_3.png",
            "3:4": "3_4.png"
        }

        filename = ratio_map.get(aspect_ratio)
        if filename:
            template_path = templates_dir / filename
            if template_path.exists():
                return template_path

        return None



# ============================================================================
#  ANTHROPIC CLIENT (Claude)
# ============================================================================

class AnthropicClient(BaseAPIClient):
    """Client for Anthropic Claude API.

    Supports all Claude 4.5 models:
    - claude-opus-4-5-20251101 (Premium, most capable)
    - claude-sonnet-4-5-20250929 (Balanced, recommended)
    - claude-haiku-4-5-20251001 (Fast, efficient)

    Used for:
    - Prometheus Writer (3-authority story development)
    - Master Script Agent (script expansion)
    - Complex reasoning tasks
    """

    BASE_URL = "https://api.anthropic.com/v1"
    DEFAULT_MODEL = "claude-sonnet-4-5-20250929"  # Updated to Sonnet 4.5
    MODEL_DISPLAY_NAME = "Claude"

    # Available Claude models
    AVAILABLE_MODELS = {
        "claude-opus": "claude-opus-4-5-20251101",
        "claude-sonnet": "claude-sonnet-4-5-20250929",
        "claude-haiku": "claude-haiku-4-5-20251001",
    }

    def __init__(self, api_key: str = None, timeout: int = None, show_spinner: bool = True):
        api_key = api_key or os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY")
        super().__init__(api_key, timeout, show_spinner)

    def _get_headers(self) -> Dict:
        return {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01"
        }

    def generate_text(self, prompt: str, system: str = None,
                      max_tokens: int = 8192, model: str = None) -> TextResponse:
        """Generate text using Claude.

        Args:
            prompt: User message content
            system: Optional system prompt
            max_tokens: Maximum tokens to generate
            model: Model to use (default: claude-sonnet-4)

        Returns:
            TextResponse with generated text
        """
        model = model or self.DEFAULT_MODEL
        url = f"{self.BASE_URL}/messages"

        body = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]
        }

        if system:
            body["system"] = system

        result = self._make_request(url, body, self._get_headers())

        # Extract text from response
        text = ""
        content = result.get("content", [])
        if content:
            text = content[0].get("text", "")

        usage = result.get("usage", {})

        return TextResponse(text=text, model=model, usage=usage, raw_response=result)

    def generate_with_conversation(self, messages: List[Dict],
                                   system: str = None,
                                   max_tokens: int = 8192,
                                   model: str = None) -> TextResponse:
        """Generate text with full conversation history.

        Args:
            messages: List of message dicts with 'role' and 'content'
            system: Optional system prompt
            max_tokens: Maximum tokens to generate
            model: Model to use

        Returns:
            TextResponse with generated text
        """
        model = model or self.DEFAULT_MODEL
        url = f"{self.BASE_URL}/messages"

        body = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": messages
        }

        if system:
            body["system"] = system

        result = self._make_request(url, body, self._get_headers())

        text = ""
        content = result.get("content", [])
        if content:
            text = content[0].get("text", "")

        return TextResponse(text=text, model=model,
                           usage=result.get("usage"), raw_response=result)



# ============================================================================
#  XAI GROK CLIENT (Reasoning LLM)
# ============================================================================

class GrokClient(BaseAPIClient):
	"""Client for xAI Grok API (reasoning-focused text generation).

	Supports all Grok models:
	- grok-4 (Latest reasoning, most capable)
	- grok-3-fast (Cost-efficient, strong performance)

	This uses the OpenAI-compatible chat completions endpoint.

	API docs: https://docs.x.ai/

	Environment variables:
	    XAI_API_KEY   - primary API key (recommended)
	    GROK_API_KEY  - optional alias
	    GROK_MODEL    - optional model override (e.g. "grok-4" or "grok-3-fast")
	"""

	BASE_URL = "https://api.x.ai/v1"
	DEFAULT_MODEL = os.getenv("GROK_MODEL", "grok-4")  # Updated to grok-4
	MODEL_DISPLAY_NAME = "Grok"

	# Available Grok models
	AVAILABLE_MODELS = {
		"grok-4": "grok-4",
		"grok-3-fast": "grok-3-fast",
	}

	def __init__(self, api_key: str = None, timeout: int = None, show_spinner: bool = True):
	    api_key = api_key or os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY")
	    super().__init__(api_key, timeout, show_spinner)

	def _get_headers(self) -> Dict:
	    return {
	        "Content-Type": "application/json",
	        "Authorization": f"Bearer {self.api_key}",
	        "User-Agent": "PrometheusDirector/1.0",
	        "Accept": "application/json",
	    }

	def generate_text(
	    self,
	    prompt: str,
	    system: Optional[str] = None,
	    max_tokens: int = 8192,
	    temperature: float = 0.7,
	    model: str = None,
	) -> TextResponse:
	    """Generate text using Grok via chat completions.

	    Args:
	        prompt: User message content.
	        system: Optional system prompt to steer behavior.
	        max_tokens: Maximum tokens to generate.
	        temperature: Sampling temperature.
	        model: Optional explicit model name.
	    """

	    model = model or self.DEFAULT_MODEL
	    url = f"{self.BASE_URL}/chat/completions"

	    messages: List[Dict[str, Any]] = []
	    if system:
	        messages.append({"role": "system", "content": system})
	    messages.append({"role": "user", "content": prompt})

	    body: Dict[str, Any] = {
	        "model": model,
	        "messages": messages,
	        "max_tokens": max_tokens,
	        "temperature": temperature,
	    }

	    result = self._make_request(url, body, self._get_headers(), spinner_name=self.MODEL_DISPLAY_NAME)

	    # Extract text from OpenAI-style response
	    text = ""
	    choices = result.get("choices", [])
	    if choices:
	        message = choices[0].get("message", {})
	        content = message.get("content", "")
	        if isinstance(content, str):
	            text = content
	        elif isinstance(content, list):
	            # Some implementations return a list of content parts
	            text = "".join(part.get("text", "") for part in content)

	    usage = result.get("usage", {})

	    return TextResponse(text=text, model=model, usage=usage, raw_response=result)


# ============================================================================
#  UNIFIED IMAGE GENERATOR
# ============================================================================

class UnifiedImageGenerator:
    """Unified interface for image generation across multiple backends.

    Supports:
    - Seedream 4.5 (Replicate) - Primary, best for character consistency
    - Nano Banana Pro (Gemini) - Alternative, native aspect ratios

    Usage:
        gen = UnifiedImageGenerator(generator_type="seedream")
        images = gen.generate(prompt, ref_images, aspect_ratio="16:9")
    """

    GENERATORS = {
        "seedream": "seedream",
        "seedream45": "seedream",
        "replicate": "seedream",
        "nano_banana": "gemini",
        "gemini": "gemini",
        "nano-banana": "gemini"
    }

    def __init__(self, generator_type: str = "seedream",
                 gemini_api_key: str = None,
                 replicate_api_key: str = None):
        """Initialize the generator.

        Args:
            generator_type: "seedream"/"seedream45" or "nano_banana"/"gemini"
            gemini_api_key: API key for Gemini (required for nano_banana)
            replicate_api_key: API key for Replicate (required for seedream)
        """
        self.generator_type = self.GENERATORS.get(generator_type.lower(), "seedream")

        if self.generator_type == "gemini":
            self.client = GeminiClient(gemini_api_key)
        else:
            self.client = ReplicateClient(replicate_api_key)

    def generate(self, prompt: str, ref_images: List[Dict] = None,
                 aspect_ratio: str = "16:9") -> List[Tuple[bytes, str]]:
        """Generate images using the configured backend.

        Args:
            prompt: Text prompt for generation
            ref_images: List of reference images as dicts with 'data' and 'mime_type'
            aspect_ratio: Target aspect ratio

        Returns:
            List of (image_bytes, mime_type) tuples
        """
        response = self.client.generate_image(prompt, ref_images, aspect_ratio)
        return response.images

    @property
    def name(self) -> str:
        """Get human-readable name of the generator."""
        if self.generator_type == "gemini":
            return "Nano Banana Pro (Gemini)"
        return "Seedream 4.5 (Replicate)"


# ============================================================================
#  CONVENIENCE FUNCTIONS
# ============================================================================

def get_gemini_client(api_key: str = None) -> GeminiClient:
    """Get a configured Gemini client."""
    return GeminiClient(api_key)


def get_replicate_client(api_key: str = None) -> ReplicateClient:
    """Get a configured Replicate client."""
    return ReplicateClient(api_key)


def get_anthropic_client(api_key: str = None) -> AnthropicClient:
    """Get a configured Anthropic client."""
    return AnthropicClient(api_key)


def get_grok_client(api_key: str = None) -> GrokClient:
	"""Get a configured Grok (xAI) client."""
	return GrokClient(api_key)


def get_image_generator(generator_type: str = "seedream",
                        gemini_api_key: str = None,
                        replicate_api_key: str = None) -> UnifiedImageGenerator:
    """Get a configured image generator."""
    return UnifiedImageGenerator(generator_type, gemini_api_key, replicate_api_key)