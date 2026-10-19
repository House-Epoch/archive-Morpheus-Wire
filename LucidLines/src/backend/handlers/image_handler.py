"""
Lucid Lines AI - Image Handler
Handles image generation via Replicate API.
"""

import asyncio
import logging
import base64
from pathlib import Path
from typing import Optional, Dict, Any, List
from io import BytesIO

from ..config import config

logger = logging.getLogger(__name__)


class ImageHandler:
    """
    Handles image generation using Replicate models.
    Supports reference images and style consistency.
    """
    
    def __init__(self):
        self._client = None
        self._initialize_client()
    
    def _initialize_client(self) -> None:
        """Initialize Replicate client."""
        api_key = config.get_api_key("replicate")
        if api_key:
            try:
                import replicate
                self._client = replicate.Client(api_token=api_key)
                logger.info("Replicate client initialized")
            except ImportError:
                logger.warning("replicate package not installed")
    
    @property
    def is_available(self) -> bool:
        """Check if image generation is available."""
        return self._client is not None
    
    async def generate(
        self,
        prompt: str,
        model_key: str = "nano_banana_pro",
        reference_image: Optional[str] = None,
        negative_prompt: Optional[str] = None,
        width: int = 1024,
        height: int = 576,
        **kwargs
    ) -> Optional[str]:
        """
        Generate an image from a prompt.
        
        Args:
            prompt: Text description of the image
            model_key: Key from models.yaml (nano_banana_pro, seedream)
            reference_image: Path or URL to reference image
            negative_prompt: What to avoid in the image
            width: Image width
            height: Image height
        
        Returns:
            URL or base64 of generated image, or None on failure
        """
        if not self._client:
            logger.error("Replicate client not initialized")
            return None
        
        model_config = config.get_image_config(model_key)
        if not model_config:
            logger.error(f"Unknown image model: {model_key}")
            return None
        
        model_id = model_config.get("model_id")
        
        try:
            # Build input parameters based on model
            input_params = self._build_input_params(
                model_key=model_key,
                model_config=model_config,
                prompt=prompt,
                reference_image=reference_image,
                negative_prompt=negative_prompt,
                width=width,
                height=height,
                **kwargs
            )
            
            # Run generation in executor
            loop = asyncio.get_event_loop()
            output = await loop.run_in_executor(
                None,
                lambda: self._client.run(model_id, input=input_params)
            )
            
            # Handle different output formats
            if isinstance(output, list) and len(output) > 0:
                return output[0]
            elif isinstance(output, str):
                return output
            
            return None
            
        except Exception as e:
            logger.error(f"Image generation failed: {e}")
            return None
    
    def _build_input_params(
        self,
        model_key: str,
        model_config: Dict,
        prompt: str,
        reference_image: Optional[str],
        negative_prompt: Optional[str],
        width: int,
        height: int,
        **kwargs
    ) -> Dict[str, Any]:
        """Build model-specific input parameters."""
        params = {"prompt": prompt}
        
        if model_key == "nano_banana_pro":
            # PuLID model parameters
            params["width"] = width
            params["height"] = height
            if reference_image:
                params["main_face_image"] = reference_image
            if negative_prompt:
                params["negative_prompt"] = negative_prompt
                
        elif model_key == "seedream":
            # Seedream model parameters
            params["width"] = width
            params["height"] = height
            if negative_prompt:
                params["negative_prompt"] = negative_prompt
            # Seedream may require specific parameters
            params["num_inference_steps"] = kwargs.get("steps", 30)
        
        # Add any additional kwargs
        params.update(kwargs)
        
        return params
    
    async def generate_batch(
        self,
        prompts: List[str],
        model_key: str = "nano_banana_pro",
        **kwargs
    ) -> List[Optional[str]]:
        """Generate multiple images concurrently."""
        tasks = [
            self.generate(prompt, model_key=model_key, **kwargs)
            for prompt in prompts
        ]
        return await asyncio.gather(*tasks)

    async def generate_image(
        self,
        prompt: str,
        style: str = "cinematic",
        aspect_ratio: str = "16:9",
        character_refs: Optional[Dict[str, str]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Generate an image with style and character consistency.

        Args:
            prompt: Image description
            style: Visual style (cinematic, anime, realistic, etc.)
            aspect_ratio: Image aspect ratio
            character_refs: Dict of character name -> reference image URL

        Returns:
            Dict with url and metadata
        """
        # Calculate dimensions from aspect ratio
        width, height = self._parse_aspect_ratio(aspect_ratio)

        # Enhance prompt with style
        styled_prompt = self._apply_style(prompt, style)

        # Get reference image if character refs provided
        reference_image = None
        if character_refs:
            # Use first character reference for now
            reference_image = next(iter(character_refs.values()), None)

        # Generate image
        url = await self.generate(
            prompt=styled_prompt,
            reference_image=reference_image,
            width=width,
            height=height
        )

        if url:
            return {
                "url": url,
                "prompt": styled_prompt,
                "style": style,
                "aspect_ratio": aspect_ratio,
                "width": width,
                "height": height,
            }

        return None

    def _parse_aspect_ratio(self, aspect_ratio: str) -> tuple:
        """Parse aspect ratio string to width/height."""
        ratios = {
            "16:9": (1024, 576),
            "9:16": (576, 1024),
            "1:1": (768, 768),
            "4:3": (1024, 768),
            "3:4": (768, 1024),
            "21:9": (1344, 576),
        }
        return ratios.get(aspect_ratio, (1024, 576))

    def _apply_style(self, prompt: str, style: str) -> str:
        """Apply style modifiers to prompt."""
        style_modifiers = {
            "cinematic": "cinematic lighting, film grain, dramatic shadows, movie still, 35mm film",
            "anime": "anime style, cel shaded, vibrant colors, detailed linework",
            "realistic": "photorealistic, highly detailed, natural lighting, 8k resolution",
            "noir": "film noir, high contrast, black and white, dramatic shadows, 1940s style",
            "fantasy": "fantasy art, magical atmosphere, ethereal lighting, detailed illustration",
            "scifi": "science fiction, futuristic, neon lights, cyberpunk aesthetic",
        }

        modifier = style_modifiers.get(style, style_modifiers["cinematic"])
        return f"{prompt}, {modifier}"

    @staticmethod
    def image_to_base64(image_path: str) -> str:
        """Convert a local image to base64 data URI."""
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image not found: {image_path}")

        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode("utf-8")

        suffix = path.suffix.lower()
        mime_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }.get(suffix, "image/png")

        return f"data:{mime_type};base64,{data}"

