"""
Nano Banana Pro (Gemini 3 Pro Image Preview) - Centralized API Handler

This module provides a single interface for all Nano Banana Pro image generation calls
across the Prometheus Director project. All image generation should go through this module.

Usage:
    from nano_banana import generate_image, NanoBananaClient

    # Simple function call
    images = generate_image(prompt, ref_images, aspect_ratio="16:9", api_key=key)

    # Or use the client class
    client = NanoBananaClient(api_key)
    response = client.generate(prompt, ref_images, aspect_ratio="16:9")
"""

import base64
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union
from urllib import request
from urllib.error import HTTPError, URLError

# API Configuration
NANO_BANANA_MODEL = "gemini-3-pro-image-preview"
NANO_BANANA_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{NANO_BANANA_MODEL}:generateContent"

# Prompt prefix for character reference handling
PROMPT_PREFIX = "Create a new image using the provided characters. Learn the tags of each character and their appearance and freely utilize them to construct this scene: [do not add text from reference image tags or labels]-"

# Prompt suffix to prevent unwanted elements in generated images
PROMPT_SUFFIX = " --no labels, no tags, no subtitles, no dialogue, no multi-frame, no text overlays, single frame only"


class NanoBananaResponse:
    """Response from Nano Banana Pro API."""
    
    def __init__(self, images: List[Tuple[bytes, str]], raw_response: Dict = None):
        self.images = images  # List of (image_bytes, mime_type)
        self.raw_response = raw_response or {}
    
    @property
    def success(self) -> bool:
        return len(self.images) > 0
    
    def get_base64_images(self) -> List[Tuple[str, str]]:
        """Return images as (base64_string, mime_type) tuples."""
        return [(base64.b64encode(img).decode("ascii"), mime) for img, mime in self.images]


class NanoBananaClient:
    """Client for Nano Banana Pro (Gemini 3 Pro Image Preview) API."""
    
    def __init__(self, api_key: str = None, timeout: int = 300):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.timeout = timeout
        
        if not self.api_key:
            raise ValueError("No API key provided. Set GEMINI_API_KEY or pass api_key parameter.")
    
    def generate(self, prompt: str, ref_images: List[Dict] = None,
                 aspect_ratio: str = "16:9", rate_limiter=None,
                 add_prefix: bool = True) -> NanoBananaResponse:
        """Generate image using Nano Banana Pro.
        
        Args:
            prompt: The generation prompt
            ref_images: List of reference images as dicts with 'inline_data' containing
                       'mime_type' and 'data' (base64), or just 'data' and 'mime_type' at top level
            aspect_ratio: "16:9" or "9:16"
            rate_limiter: Optional rate limiter object with wait_if_needed() method
            add_prefix: Whether to add the character reference prefix (default: True)
        
        Returns:
            NanoBananaResponse with generated images
        """
        if rate_limiter:
            rate_limiter.wait_if_needed()
        
        # Build the full prompt with prefix and suffix
        full_prompt = f"{PROMPT_PREFIX}{prompt}{PROMPT_SUFFIX}" if add_prefix else f"{prompt}{PROMPT_SUFFIX}"
        
        # Build parts list
        parts = []
        
        # Add reference images first
        if ref_images:
            for img in ref_images:
                # Handle both formats: {'inline_data': {...}} or {'data': ..., 'mime_type': ...}
                if "inline_data" in img:
                    parts.append(img)
                elif "data" in img:
                    parts.append({
                        "inline_data": {
                            "mime_type": img.get("mime_type", "image/jpeg"),
                            "data": img["data"]
                        }
                    })
        
        # Add prompt text
        parts.append({"text": full_prompt})
        
        # Build request body
        body = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "responseModalities": ["IMAGE", "TEXT"],
                "imageConfig": {
                    "aspectRatio": aspect_ratio,
                    "imageSize": "2K",
                },
            },
        }
        
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        
        try:
            data = json.dumps(body).encode("utf-8")
            req = request.Request(NANO_BANANA_URL, data=data, headers=headers, method="POST")
            
            with request.urlopen(req, timeout=self.timeout) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            
            # Extract images from response
            images = []
            candidates = result.get("candidates", [])
            if candidates:
                for part in candidates[0].get("content", {}).get("parts", []):
                    if "inlineData" in part:
                        img_data = base64.b64decode(part["inlineData"]["data"])
                        mime_type = part["inlineData"].get("mimeType", "image/png")
                        images.append((img_data, mime_type))
            
            return NanoBananaResponse(images=images, raw_response=result)
        
        except HTTPError as e:
            error_body = e.read().decode("utf-8") if e.fp else ""
            raise RuntimeError(f"Nano Banana API error {e.code}: {error_body}")
        except URLError as e:
            raise RuntimeError(f"Nano Banana connection error: {e.reason}")
        except Exception as e:
            raise RuntimeError(f"Nano Banana request failed: {e}")


def generate_image(prompt: str, ref_images: List[Dict] = None,
                   aspect_ratio: str = "16:9", api_key: str = None,
                   rate_limiter=None, add_prefix: bool = True,
                   timeout: int = 300) -> List[Tuple[bytes, str]]:
    """Generate image using Nano Banana Pro (convenience function).
    
    Args:
        prompt: The generation prompt
        ref_images: List of reference images
        aspect_ratio: "16:9" or "9:16"
        api_key: Gemini API key (or uses GEMINI_API_KEY env var)
        rate_limiter: Optional rate limiter
        add_prefix: Whether to add the character reference prefix (default: True)
        timeout: Request timeout in seconds
    
    Returns:
        List of (image_bytes, mime_type) tuples
    """
    client = NanoBananaClient(api_key=api_key, timeout=timeout)
    response = client.generate(prompt, ref_images, aspect_ratio, rate_limiter, add_prefix)
    return response.images

