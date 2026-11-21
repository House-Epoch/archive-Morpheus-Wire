#!/usr/bin/env python3
"""Image Analysis - Standalone image analysis module using Gemini.

This module provides comprehensive image analysis capabilities for:
- Scene understanding and description
- Character/person detection and description
- Object and prop identification
- Environment/location analysis
- Mood, atmosphere, and implied narrative
- Color palette and visual style analysis
- Composition and framing analysis

Can be used standalone via CLI or imported by other modules like prometheus_assistant.

Usage:
    python image_analysis.py <image_path> [--output json|text] [--analysis-type full|character|scene|style]
    python image_analysis.py path/to/image.jpg --output json
    python image_analysis.py path/to/image.png --analysis-type character
"""

from __future__ import annotations

import base64
import json
import os
import sys
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from urllib import request

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Load .env file from workspace root
try:
    from dotenv import load_dotenv
    current = Path(__file__).resolve().parent
    for _ in range(3):
        env_path = current / ".env"
        if env_path.exists():
            load_dotenv(env_path)
            break
        current = current.parent
except ImportError:
    pass

# ============================================================================
#  CONFIGURATION
# ============================================================================

# Gemini model for image analysis - using 2.5 Flash for vision capabilities
GEMINI_MODEL = "gemini-2.5-flash-preview-05-20"
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Supported image formats
SUPPORTED_FORMATS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'}


# ============================================================================
#  DATA CLASSES
# ============================================================================

@dataclass
class PersonDescription:
    """Description of a person/character in the image."""
    position: str  # e.g., "center", "left foreground"
    physical_description: str
    clothing_description: str
    pose_action: str
    expression_mood: str
    estimated_age_range: str
    distinguishing_features: List[str]


@dataclass
class SceneAnalysis:
    """Analysis of the scene/environment."""
    location_type: str  # e.g., "indoor", "outdoor", "studio"
    setting_description: str
    time_of_day: str
    weather_conditions: str
    key_objects: List[str]
    background_elements: List[str]


@dataclass
class VisualStyle:
    """Visual style and technical analysis."""
    image_style: str  # e.g., "photorealistic", "illustration", "3D render"
    color_palette: List[str]
    dominant_colors: List[str]
    lighting_type: str
    lighting_direction: str
    mood_atmosphere: str
    composition_type: str  # e.g., "rule of thirds", "centered", "diagonal"
    camera_angle: str
    depth_of_field: str


@dataclass
class NarrativeContext:
    """Implied narrative and storytelling elements."""
    implied_story: str
    emotional_tone: str
    tension_level: str  # e.g., "calm", "tense", "dramatic"
    suggested_genre: str
    key_themes: List[str]
    potential_before: str  # What might have happened before
    potential_after: str  # What might happen after


@dataclass
class ImageAnalysisReport:
    """Complete image analysis report."""
    image_path: str
    analysis_timestamp: str

    # Core analysis
    summary: str
    detailed_description: str

    # Component analyses
    persons: List[PersonDescription]
    scene: SceneAnalysis
    visual_style: VisualStyle
    narrative: NarrativeContext

    # Additional metadata
    detected_text: List[str]
    brand_elements: List[str]
    technical_quality: str
    suggested_tags: List[str]

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)

    def to_json(self, indent: int = 2) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    def to_text(self) -> str:
        """Convert to human-readable text format."""
        lines = [
            "=" * 60,
            "IMAGE ANALYSIS REPORT",
            "=" * 60,
            f"Image: {self.image_path}",
            f"Analyzed: {self.analysis_timestamp}",
            "",
            "SUMMARY",
            "-" * 40,
            self.summary,
            "",
            "DETAILED DESCRIPTION",
            "-" * 40,
            self.detailed_description,
            "",
        ]
        # Persons section
        if self.persons:
            lines.append("PERSONS/CHARACTERS")
            lines.append("-" * 40)
            for i, person in enumerate(self.persons, 1):
                lines.append(f"\nPerson {i} ({person.position}):")
                lines.append(f"  Physical: {person.physical_description}")
                lines.append(f"  Clothing: {person.clothing_description}")
                lines.append(f"  Pose/Action: {person.pose_action}")
                lines.append(f"  Expression: {person.expression_mood}")
                lines.append(f"  Age Range: {person.estimated_age_range}")
                if person.distinguishing_features:
                    lines.append(f"  Features: {', '.join(person.distinguishing_features)}")
            lines.append("")

        # Scene section
        lines.append("SCENE/ENVIRONMENT")
        lines.append("-" * 40)
        lines.append(f"  Location: {self.scene.location_type}")
        lines.append(f"  Setting: {self.scene.setting_description}")
        lines.append(f"  Time: {self.scene.time_of_day}")
        lines.append(f"  Weather: {self.scene.weather_conditions}")
        if self.scene.key_objects:
            lines.append(f"  Key Objects: {', '.join(self.scene.key_objects)}")
        lines.append("")

        # Visual style section
        lines.append("VISUAL STYLE")
        lines.append("-" * 40)
        lines.append(f"  Style: {self.visual_style.image_style}")
        lines.append(f"  Mood: {self.visual_style.mood_atmosphere}")
        lines.append(f"  Lighting: {self.visual_style.lighting_type} ({self.visual_style.lighting_direction})")
        lines.append(f"  Composition: {self.visual_style.composition_type}")
        lines.append(f"  Camera: {self.visual_style.camera_angle}")
        if self.visual_style.color_palette:
            lines.append(f"  Colors: {', '.join(self.visual_style.color_palette[:5])}")
        lines.append("")

        # Narrative section
        lines.append("NARRATIVE CONTEXT")
        lines.append("-" * 40)
        lines.append(f"  Implied Story: {self.narrative.implied_story}")
        lines.append(f"  Emotional Tone: {self.narrative.emotional_tone}")
        lines.append(f"  Genre: {self.narrative.suggested_genre}")
        if self.narrative.key_themes:
            lines.append(f"  Themes: {', '.join(self.narrative.key_themes)}")
        lines.append("")

        # Tags
        if self.suggested_tags:
            lines.append("SUGGESTED TAGS")
            lines.append("-" * 40)
            lines.append(f"  {', '.join(self.suggested_tags)}")

        lines.append("=" * 60)
        return "\n".join(lines)


# ============================================================================
#  GEMINI API FUNCTIONS
# ============================================================================

def _get_api_key() -> str:
    """Get Gemini API key from environment."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY or GOOGLE_API_KEY environment variable not set")
    return api_key


def _encode_image(image_path: Path) -> tuple[str, str]:
    """Encode image to base64 and determine MIME type."""
    suffix = image_path.suffix.lower()
    if suffix not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported image format: {suffix}. Supported: {SUPPORTED_FORMATS}")

    mime_map = {
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.webp': 'image/webp',
        '.gif': 'image/gif',
        '.bmp': 'image/bmp'
    }
    mime_type = mime_map.get(suffix, 'image/jpeg')

    image_data = base64.b64encode(image_path.read_bytes()).decode('ascii')
    return image_data, mime_type


def _build_analysis_prompt(analysis_type: str = "full") -> str:
    """Build the analysis prompt based on analysis type."""

    base_prompt = """Analyze this image in detail and provide a comprehensive report.

Return your analysis as a JSON object with the following structure:
{
    "summary": "One paragraph summary of the image",
    "detailed_description": "Detailed description of everything visible",

    "persons": [
        {
            "position": "where in frame (e.g., center, left foreground)",
            "physical_description": "physical appearance, build, hair, skin tone",
            "clothing_description": "what they're wearing in detail",
            "pose_action": "what they're doing, body language",
            "expression_mood": "facial expression and apparent mood",
            "estimated_age_range": "approximate age range",
            "distinguishing_features": ["list", "of", "notable", "features"]
        }
    ],

    "scene": {
        "location_type": "indoor/outdoor/studio/abstract",
        "setting_description": "detailed description of the environment",
        "time_of_day": "morning/afternoon/evening/night/unclear",
        "weather_conditions": "if applicable",
        "key_objects": ["important", "objects", "in", "scene"],
        "background_elements": ["background", "details"]
    },

    "visual_style": {
        "image_style": "photorealistic/illustration/3D render/anime/etc",
        "color_palette": ["list", "of", "colors"],
        "dominant_colors": ["primary", "colors"],
        "lighting_type": "natural/artificial/mixed/dramatic/soft",
        "lighting_direction": "front/side/back/overhead/etc",
        "mood_atmosphere": "the overall feeling",
        "composition_type": "rule of thirds/centered/diagonal/etc",
        "camera_angle": "eye level/low angle/high angle/etc",
        "depth_of_field": "shallow/deep/moderate"
    },

    "narrative": {
        "implied_story": "what story does this image suggest",
        "emotional_tone": "the emotional quality",
        "tension_level": "calm/moderate/tense/dramatic",
        "suggested_genre": "drama/action/romance/horror/etc",
        "key_themes": ["themes", "present"],
        "potential_before": "what might have happened before this moment",
        "potential_after": "what might happen next"
    },

    "detected_text": ["any", "text", "visible"],
    "brand_elements": ["logos", "brands", "visible"],
    "technical_quality": "assessment of image quality",
    "suggested_tags": ["relevant", "tags", "for", "cataloging"]
}

If any field is not applicable, use empty string "" or empty array [].
Return ONLY the JSON object, no additional text."""

    if analysis_type == "character":
        return base_prompt + "\n\nFocus especially on the persons/characters in the image - their appearance, clothing, and expressions."
    elif analysis_type == "scene":
        return base_prompt + "\n\nFocus especially on the scene, environment, and setting details."
    elif analysis_type == "style":
        return base_prompt + "\n\nFocus especially on the visual style, composition, lighting, and artistic elements."
    else:
        return base_prompt


def analyze_image_with_gemini(
    image_path: Union[str, Path],
    analysis_type: str = "full",
    api_key: str = None
) -> Dict[str, Any]:
    """Analyze an image using Gemini and return raw JSON response.

    This is the low-level function that returns the raw API response.
    Use analyze_image() for a structured ImageAnalysisReport.

    Args:
        image_path: Path to the image file
        analysis_type: Type of analysis - "full", "character", "scene", or "style"
        api_key: Optional API key (uses env var if not provided)

    Returns:
        Dict containing the analysis results
    """
    image_path = Path(image_path)
    if not image_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    api_key = api_key or _get_api_key()
    image_data, mime_type = _encode_image(image_path)
    prompt = _build_analysis_prompt(analysis_type)

    # Build API request
    url = f"{GEMINI_API_URL}/{GEMINI_MODEL}:generateContent?key={api_key}"

    body = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {
                    "inlineData": {
                        "mimeType": mime_type,
                        "data": image_data
                    }
                }
            ]
        }],
        "generationConfig": {
            "temperature": 0.3,  # Lower temp for more consistent analysis
            "maxOutputTokens": 8192
        }
    }

    req = request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with request.urlopen(req, timeout=120) as resp:
            response = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise RuntimeError(f"Gemini API error: {e}")

    # Extract text from response
    candidates = response.get("candidates", [])
    if not candidates:
        raise RuntimeError("No response from Gemini API")

    text = ""
    for part in candidates[0].get("content", {}).get("parts", []):
        if "text" in part:
            text += part["text"]

    # Parse JSON from response using standardized JSONConfigurator pipeline
    try:
        from json_configurator import parse_llm_json

        parsed = parse_llm_json(text, expected_keys=None, verbose=False)
        if parsed is None:
            return {"raw_response": text, "parse_error": "Unable to parse JSON via JSONConfigurator"}
        return parsed
    except Exception as e:
        # Return raw text if JSON parsing fails or pipeline errors
        return {"raw_response": text, "parse_error": str(e)}


def analyze_image(
    image_path: Union[str, Path],
    analysis_type: str = "full",
    api_key: str = None
) -> ImageAnalysisReport:
    """Analyze an image and return a structured ImageAnalysisReport.

    This is the main entry point for image analysis.

    Args:
        image_path: Path to the image file
        analysis_type: Type of analysis - "full", "character", "scene", or "style"
        api_key: Optional API key (uses env var if not provided)

    Returns:
        ImageAnalysisReport with structured analysis data
    """
    image_path = Path(image_path)
    raw_result = analyze_image_with_gemini(image_path, analysis_type, api_key)

    # Handle parse errors
    if "parse_error" in raw_result:
        return ImageAnalysisReport(
            image_path=str(image_path),
            analysis_timestamp=datetime.now().isoformat(),
            summary=raw_result.get("raw_response", "Analysis failed"),
            detailed_description="",
            persons=[],
            scene=SceneAnalysis("", "", "", "", [], []),
            visual_style=VisualStyle("", [], [], "", "", "", "", "", ""),
            narrative=NarrativeContext("", "", "", "", [], "", ""),
            detected_text=[],
            brand_elements=[],
            technical_quality="",
            suggested_tags=[]
        )

    # Build structured report from raw result
    persons = []
    for p in raw_result.get("persons", []):
        persons.append(PersonDescription(
            position=p.get("position", ""),
            physical_description=p.get("physical_description", ""),
            clothing_description=p.get("clothing_description", ""),
            pose_action=p.get("pose_action", ""),
            expression_mood=p.get("expression_mood", ""),
            estimated_age_range=p.get("estimated_age_range", ""),
            distinguishing_features=p.get("distinguishing_features", [])
        ))

    scene_data = raw_result.get("scene", {})
    scene = SceneAnalysis(
        location_type=scene_data.get("location_type", ""),
        setting_description=scene_data.get("setting_description", ""),
        time_of_day=scene_data.get("time_of_day", ""),
        weather_conditions=scene_data.get("weather_conditions", ""),
        key_objects=scene_data.get("key_objects", []),
        background_elements=scene_data.get("background_elements", [])
    )


    style_data = raw_result.get("visual_style", {})
    visual_style = VisualStyle(
        image_style=style_data.get("image_style", ""),
        color_palette=style_data.get("color_palette", []),
        dominant_colors=style_data.get("dominant_colors", []),
        lighting_type=style_data.get("lighting_type", ""),
        lighting_direction=style_data.get("lighting_direction", ""),
        mood_atmosphere=style_data.get("mood_atmosphere", ""),
        composition_type=style_data.get("composition_type", ""),
        camera_angle=style_data.get("camera_angle", ""),
        depth_of_field=style_data.get("depth_of_field", "")
    )

    narrative_data = raw_result.get("narrative", {})
    narrative = NarrativeContext(
        implied_story=narrative_data.get("implied_story", ""),
        emotional_tone=narrative_data.get("emotional_tone", ""),
        tension_level=narrative_data.get("tension_level", ""),
        suggested_genre=narrative_data.get("suggested_genre", ""),
        key_themes=narrative_data.get("key_themes", []),
        potential_before=narrative_data.get("potential_before", ""),
        potential_after=narrative_data.get("potential_after", "")
    )

    return ImageAnalysisReport(
        image_path=str(image_path),
        analysis_timestamp=datetime.now().isoformat(),
        summary=raw_result.get("summary", ""),
        detailed_description=raw_result.get("detailed_description", ""),
        persons=persons,
        scene=scene,
        visual_style=visual_style,
        narrative=narrative,
        detected_text=raw_result.get("detected_text", []),
        brand_elements=raw_result.get("brand_elements", []),
        technical_quality=raw_result.get("technical_quality", ""),
        suggested_tags=raw_result.get("suggested_tags", [])
    )


# ============================================================================
#  CONVENIENCE FUNCTIONS FOR SPECIFIC USE CASES
# ============================================================================

def analyze_character_reference(image_path: Union[str, Path], api_key: str = None) -> Dict[str, Any]:
    """Analyze a character reference image - optimized for character extraction.

    Returns a simplified dict focused on character visual description.
    """
    report = analyze_image(image_path, analysis_type="character", api_key=api_key)

    # Build character-focused output
    result = {
        "image_path": report.image_path,
        "summary": report.summary,
        "image_style": report.visual_style.image_style,
        "color_palette": report.visual_style.color_palette,
        "characters": []
    }

    for person in report.persons:
        result["characters"].append({
            "physical_description": person.physical_description,
            "clothing_description": person.clothing_description,
            "pose_action": person.pose_action,
            "expression_mood": person.expression_mood,
            "age_range": person.estimated_age_range,
            "distinguishing_features": person.distinguishing_features,
            "full_description": f"{person.physical_description}. {person.clothing_description}. {person.pose_action}."
        })

    return result


def analyze_scene_reference(image_path: Union[str, Path], api_key: str = None) -> Dict[str, Any]:
    """Analyze a scene/environment reference image.

    Returns a simplified dict focused on environment description.
    """
    report = analyze_image(image_path, analysis_type="scene", api_key=api_key)

    return {
        "image_path": report.image_path,
        "summary": report.summary,
        "location_type": report.scene.location_type,
        "setting_description": report.scene.setting_description,
        "time_of_day": report.scene.time_of_day,
        "weather": report.scene.weather_conditions,
        "key_objects": report.scene.key_objects,
        "mood_atmosphere": report.visual_style.mood_atmosphere,
        "lighting": report.visual_style.lighting_type,
        "color_palette": report.visual_style.color_palette,
        "suggested_tags": report.suggested_tags
    }


def get_image_description_for_prompt(image_path: Union[str, Path], api_key: str = None) -> str:
    """Get a concise description suitable for use in image generation prompts.

    Returns a single string that can be used as part of an image generation prompt.
    """
    report = analyze_image(image_path, analysis_type="full", api_key=api_key)

    parts = [report.summary]

    # Add character descriptions
    for person in report.persons:
        parts.append(f"{person.physical_description}, {person.clothing_description}")

    # Add scene info
    if report.scene.setting_description:
        parts.append(f"Setting: {report.scene.setting_description}")

    # Add style info
    if report.visual_style.image_style:
        parts.append(f"Style: {report.visual_style.image_style}")
    if report.visual_style.lighting_type:
        parts.append(f"Lighting: {report.visual_style.lighting_type}")

    return " ".join(parts)



# ============================================================================
#  CLI INTERFACE
# ============================================================================

def main():
    """Command-line interface for image analysis."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Analyze images using Gemini AI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python image_analysis.py image.jpg
    python image_analysis.py image.png --output json
    python image_analysis.py character.jpg --analysis-type character
    python image_analysis.py scene.png --analysis-type scene --output json
        """
    )

    parser.add_argument("image_path", help="Path to the image file to analyze")
    parser.add_argument(
        "--output", "-o",
        choices=["text", "json"],
        default="text",
        help="Output format (default: text)"
    )
    parser.add_argument(
        "--analysis-type", "-t",
        choices=["full", "character", "scene", "style"],
        default="full",
        help="Type of analysis to perform (default: full)"
    )
    parser.add_argument(
        "--save", "-s",
        help="Save output to file (optional)"
    )

    args = parser.parse_args()

    image_path = Path(args.image_path)
    if not image_path.exists():
        print(f"Error: Image not found: {image_path}")
        sys.exit(1)

    print(f"Analyzing image: {image_path}")
    print(f"Analysis type: {args.analysis_type}")
    print("Please wait...")
    print()

    try:
        report = analyze_image(image_path, analysis_type=args.analysis_type)

        if args.output == "json":
            output = report.to_json()
        else:
            output = report.to_text()

        print(output)

        if args.save:
            save_path = Path(args.save)
            save_path.write_text(output, encoding='utf-8')
            print(f"\nSaved to: {save_path}")

    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()