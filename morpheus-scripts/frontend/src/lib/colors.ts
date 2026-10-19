/**
 * Color utilities for Morpheus Script v2 Narrative Line System
 */

export function calculateNarrativeColor(
  valence: number,
  arousal: number,
  stakes: number = 0.5
): string {
  // Hue from valence (-1 to 1)
  const hue = valenceToHue(valence);
  
  // Saturation from arousal (0 to 1)
  const saturation = Math.round(20 + arousal * 80);
  
  // Lightness from stakes (0 to 1)
  const lightness = Math.round(30 + stakes * 40);
  
  return `hsl(${hue}, ${saturation}%, ${lightness}%)`;
}

export function valenceToHue(valence: number): number {
  // Map valence from -1 to 1 to hue values
  // Negative = blue/purple, Neutral = cyan/green, Positive = yellow/red
  if (valence <= -0.5) {
    return 240 + Math.round((valence + 1.0) / 0.5 * 40); // Blue to Purple
  } else if (valence <= 0.0) {
    return 280 - Math.round((valence + 0.5) / 0.5 * 100); // Purple to Cyan
  } else if (valence <= 0.5) {
    return 180 - Math.round(valence / 0.5 * 120); // Cyan to Yellow
  } else {
    return 60 - Math.round((valence - 0.5) / 0.5 * 60); // Yellow to Red
  }
}

export function getQuadrantColor(quadrant: string): string {
  const colors: Record<string, string> = {
    Q1_POSITIVE_HIGH: "#FFD700", // Gold - Excited, Triumphant
    Q2_NEGATIVE_HIGH: "#DC143C", // Crimson - Angry, Afraid
    Q3_NEGATIVE_LOW: "#4169E1",  // Royal Blue - Sad, Depressed
    Q4_POSITIVE_LOW: "#32CD32",  // Lime Green - Calm, Content
  };
  return colors[quadrant] || "#757575";
}

export function getStakesColor(stakes: number): string {
  // Low stakes = muted, High stakes = vivid
  if (stakes < 0.3) {
    return "hsl(0, 0%, 40%)";
  } else if (stakes < 0.6) {
    return "hsl(45, 60%, 50%)";
  } else if (stakes < 0.8) {
    return "hsl(30, 80%, 55%)";
  } else {
    return "hsl(0, 90%, 50%)";
  }
}

export function interpolateColors(
  color1: string,
  color2: string,
  factor: number
): string {
  // Simple HSL interpolation
  const hsl1 = parseHSL(color1);
  const hsl2 = parseHSL(color2);
  
  if (!hsl1 || !hsl2) return color1;
  
  const h = Math.round(hsl1.h + (hsl2.h - hsl1.h) * factor);
  const s = Math.round(hsl1.s + (hsl2.s - hsl1.s) * factor);
  const l = Math.round(hsl1.l + (hsl2.l - hsl1.l) * factor);
  
  return `hsl(${h}, ${s}%, ${l}%)`;
}

function parseHSL(color: string): { h: number; s: number; l: number } | null {
  const match = color.match(/hsl\((\d+),\s*(\d+)%,\s*(\d+)%\)/);
  if (!match) return null;
  return {
    h: parseInt(match[1]),
    s: parseInt(match[2]),
    l: parseInt(match[3]),
  };
}

export function generateColorGradient(
  startValence: number,
  endValence: number,
  startArousal: number,
  endArousal: number,
  steps: number = 5
): string[] {
  const colors: string[] = [];
  for (let i = 0; i < steps; i++) {
    const factor = i / (steps - 1);
    const valence = startValence + (endValence - startValence) * factor;
    const arousal = startArousal + (endArousal - startArousal) * factor;
    colors.push(calculateNarrativeColor(valence, arousal));
  }
  return colors;
}

