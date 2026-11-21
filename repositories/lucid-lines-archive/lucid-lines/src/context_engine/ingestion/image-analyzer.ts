/**
 * Image Analyzer — Replicate Isaac .01 Vision Pipeline
 *
 * Sends images to the Isaac .01 multimodal model on Replicate
 * and returns structured ImageAnalysis describing characters,
 * locations, text, props, mood, and action.
 */

import Replicate from 'replicate';

// ─── Types ───────────────────────────────────────────────────────────────────

export interface CharacterDetail {
  description: string;
  appearance: {
    hair?: string;
    clothing?: string;
    build?: string;
    expression?: string;
    pose?: string;
  };
  position: string; // 'foreground' | 'background' | 'center' | 'left' | 'right'
}

export interface ImageAnalysis {
  characters: CharacterDetail[];
  location: {
    setting: string;
    architecture?: string;
    environment?: string;
    lighting?: string;
    timeOfDay?: string;
  };
  text: string[];
  props: string[];
  mood: {
    tone: string;
    colorPalette?: string;
    atmosphere?: string;
  };
  action: string;
  rawDescription: string;
}

// ─── Constants ───────────────────────────────────────────────────────────────

const MODEL_ID = 'isaaclab/isaac-0.1' as const;
const MAX_IMAGE_DIMENSION = 2048;

const STRUCTURED_PROMPT = `Analyze this image in detail. Return your response EXACTLY in the following JSON format (no markdown fences, just raw JSON):

{
  "characters": [
    {
      "description": "brief character description",
      "appearance": {
        "hair": "hair color and style",
        "clothing": "what they are wearing",
        "build": "body type",
        "expression": "facial expression",
        "pose": "body position/pose"
      },
      "position": "foreground/background/center/left/right"
    }
  ],
  "location": {
    "setting": "description of the setting/place",
    "architecture": "architectural style if visible",
    "environment": "natural or urban environment details",
    "lighting": "lighting conditions",
    "timeOfDay": "morning/afternoon/evening/night/unknown"
  },
  "text": ["any text visible in the image"],
  "props": ["notable objects, weapons, tools, vehicles"],
  "mood": {
    "tone": "overall emotional tone",
    "colorPalette": "dominant colors",
    "atmosphere": "atmospheric description"
  },
  "action": "what is happening in the scene"
}

Be thorough. If a field is not applicable, use null or an empty array. For characters, describe every visible person/character.`;

// ─── Helpers ─────────────────────────────────────────────────────────────────

/**
 * Resize an image buffer if it exceeds MAX_IMAGE_DIMENSION.
 * Uses sharp if available, otherwise returns the buffer as-is.
 */
async function maybeResize(buffer: Buffer): Promise<Buffer> {
  try {
    const sharp = (await import('sharp')).default;
    const metadata = await sharp(buffer).metadata();
    const { width, height } = metadata;

    if (width && height && (width > MAX_IMAGE_DIMENSION || height > MAX_IMAGE_DIMENSION)) {
      return await sharp(buffer)
        .resize(MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION, { fit: 'inside', withoutEnlargement: true })
        .toBuffer();
    }
    return buffer;
  } catch {
    // sharp not installed — skip resize
    return buffer;
  }
}

function bufferToDataUri(buffer: Buffer, mimeType = 'image/png'): string {
  const base64 = buffer.toString('base64');
  return `data:${mimeType};base64,${base64}`;
}

function detectMimeType(buffer: Buffer): string {
  // Check magic bytes
  if (buffer[0] === 0xff && buffer[1] === 0xd8) return 'image/jpeg';
  if (buffer[0] === 0x89 && buffer[1] === 0x50) return 'image/png';
  if (buffer[0] === 0x52 && buffer[1] === 0x49) return 'image/webp';
  if (buffer[0] === 0x47 && buffer[1] === 0x49) return 'image/gif';
  return 'image/png'; // fallback
}

/**
 * Parse the model's text output into a structured ImageAnalysis.
 * Tries JSON parse first, falls back to a default structure with rawDescription.
 */
function parseModelOutput(raw: string): ImageAnalysis {
  // Try to extract JSON from the response (model may wrap it in markdown fences)
  const jsonMatch = raw.match(/\{[\s\S]*\}/);
  if (jsonMatch) {
    try {
      const parsed = JSON.parse(jsonMatch[0]);
      return {
        characters: Array.isArray(parsed.characters)
          ? parsed.characters.map((c: Record<string, unknown>) => ({
              description: String(c.description || ''),
              appearance: {
                hair: (c.appearance as Record<string, unknown>)?.hair as string | undefined,
                clothing: (c.appearance as Record<string, unknown>)?.clothing as string | undefined,
                build: (c.appearance as Record<string, unknown>)?.build as string | undefined,
                expression: (c.appearance as Record<string, unknown>)?.expression as string | undefined,
                pose: (c.appearance as Record<string, unknown>)?.pose as string | undefined,
              },
              position: String(c.position || 'center'),
            }))
          : [],
        location: {
          setting: String(parsed.location?.setting || 'Unknown'),
          architecture: parsed.location?.architecture || undefined,
          environment: parsed.location?.environment || undefined,
          lighting: parsed.location?.lighting || undefined,
          timeOfDay: parsed.location?.timeOfDay || undefined,
        },
        text: Array.isArray(parsed.text) ? parsed.text.map(String) : [],
        props: Array.isArray(parsed.props) ? parsed.props.map(String) : [],
        mood: {
          tone: String(parsed.mood?.tone || 'neutral'),
          colorPalette: parsed.mood?.colorPalette || undefined,
          atmosphere: parsed.mood?.atmosphere || undefined,
        },
        action: String(parsed.action || ''),
        rawDescription: raw,
      };
    } catch {
      // JSON parse failed — fall through to default
    }
  }

  // Fallback: return raw description with empty structured fields
  return {
    characters: [],
    location: { setting: 'Unknown' },
    text: [],
    props: [],
    mood: { tone: 'neutral' },
    action: '',
    rawDescription: raw,
  };
}

// ─── Main Export ─────────────────────────────────────────────────────────────

let replicateClient: Replicate | null = null;

function getClient(): Replicate {
  if (!replicateClient) {
    const token = process.env.REPLICATE_API_TOKEN;
    if (!token) throw new Error('REPLICATE_API_TOKEN not set in environment');
    replicateClient = new Replicate({ auth: token });
  }
  return replicateClient;
}

/**
 * Analyze an image using Replicate's Isaac .01 vision model.
 *
 * @param imageBuffer - Raw image file bytes
 * @param prompt      - Optional override for the analysis prompt
 * @returns Structured ImageAnalysis result
 */
export async function analyzeImage(
  imageBuffer: Buffer,
  prompt?: string,
): Promise<ImageAnalysis> {
  const resized = await maybeResize(imageBuffer);
  const mime = detectMimeType(resized);
  const dataUri = bufferToDataUri(resized, mime);

  const client = getClient();

  const output = await client.run(MODEL_ID, {
    input: {
      image: dataUri,
      prompt: prompt || STRUCTURED_PROMPT,
    },
  });

  // Replicate output can be a string, string[], or ReadableStream
  let rawText: string;
  if (typeof output === 'string') {
    rawText = output;
  } else if (Array.isArray(output)) {
    rawText = output.join('');
  } else if (output && typeof (output as { text?: string }).text === 'string') {
    rawText = (output as { text: string }).text;
  } else {
    rawText = String(output);
  }

  return parseModelOutput(rawText);
}
