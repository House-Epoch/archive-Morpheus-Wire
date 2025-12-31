"""
Color utilities for Morpheus Script v2 Narrative Line System.

Provides functions for calculating narrative colors based on emotional valence,
arousal, and stakes levels.
"""
import colorsys
from typing import Tuple


def valence_to_hue(valence: float) -> int:
    """
    Map valence from -1 to 1 to hue values.

    Negative = blue/purple, Neutral = cyan/green, Positive = yellow/red
    """
    if valence <= -0.5:
        return 240 + int((valence + 1.0) / 0.5 * 40)  # Blue to Purple
    elif valence <= 0.0:
        return 280 - int((valence + 0.5) / 0.5 * 100)  # Purple to Cyan
    elif valence <= 0.5:
        return 180 - int(valence / 0.5 * 120)  # Cyan to Yellow
    else:
        return 60 - int((valence - 0.5) / 0.5 * 60)  # Yellow to Red


def calculate_narrative_color(
    valence: float,
    arousal: float,
    stakes: float = 0.5
) -> str:
    """
    Calculate HSL color for narrative point.

    Args:
        valence: Emotional valence from -1 (negative) to 1 (positive)
        arousal: Emotional arousal from 0 (calm) to 1 (intense)
        stakes: Story stakes from 0 (low) to 1 (high)

    Returns:
        HSL color string like "hsl(180, 60%, 50%)"
    """
    hue = valence_to_hue(valence)
    saturation = int(20 + arousal * 80)
    lightness = int(30 + stakes * 40)
    return f"hsl({hue}, {saturation}%, {lightness}%)"


def hsl_to_rgb(h: int, s: int, l: int) -> Tuple[int, int, int]:
    """Convert HSL to RGB values."""
    h_norm = h / 360
    s_norm = s / 100
    l_norm = l / 100
    r, g, b = colorsys.hls_to_rgb(h_norm, l_norm, s_norm)
    return int(r * 255), int(g * 255), int(b * 255)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert RGB to hex color string."""
    return f"#{r:02x}{g:02x}{b:02x}"


def valence_arousal_to_hex(valence: float, arousal: float, stakes: float = 0.5) -> str:
    """
    Calculate hex color for narrative point.

    Args:
        valence: Emotional valence from -1 (negative) to 1 (positive)
        arousal: Emotional arousal from 0 (calm) to 1 (intense)
        stakes: Story stakes from 0 (low) to 1 (high)

    Returns:
        Hex color string like "#FF5733"
    """
    hue = valence_to_hue(valence)
    saturation = int(20 + arousal * 80)
    lightness = int(30 + stakes * 40)
    r, g, b = hsl_to_rgb(hue, saturation, lightness)
    return rgb_to_hex(r, g, b)


def get_quadrant_color(quadrant: str) -> str:
    """Get color for emotional quadrant."""
    colors = {
        "Q1_POSITIVE_HIGH": "#FFD700",  # Gold - Excited, Triumphant
        "Q2_NEGATIVE_HIGH": "#DC143C",  # Crimson - Angry, Afraid
        "Q3_NEGATIVE_LOW": "#4169E1",   # Royal Blue - Sad, Depressed
        "Q4_POSITIVE_LOW": "#32CD32",   # Lime Green - Calm, Content
    }
    return colors.get(quadrant, "#757575")


def get_stakes_color(stakes: float) -> str:
    """Get color based on stakes level."""
    if stakes < 0.3:
        return "hsl(0, 0%, 40%)"
    elif stakes < 0.6:
        return "hsl(45, 60%, 50%)"
    elif stakes < 0.8:
        return "hsl(30, 80%, 55%)"
    else:
        return "hsl(0, 90%, 50%)"


def generate_color_gradient(
    start_valence: float,
    end_valence: float,
    start_arousal: float,
    end_arousal: float,
    steps: int = 5
) -> list[str]:
    """Generate a gradient of narrative colors."""
    colors = []
    for i in range(steps):
        factor = i / (steps - 1) if steps > 1 else 0
        valence = start_valence + (end_valence - start_valence) * factor
        arousal = start_arousal + (end_arousal - start_arousal) * factor
        colors.append(valence_arousal_to_hex(valence, arousal))
    return colors
