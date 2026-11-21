/**
 * Appearance Extractor
 *
 * Downloads an entity image from Supabase, sends it to the xAI/Grok vision API,
 * and upserts the extracted appearance fields into entity_fields.
 */

import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { entityFields } from '../db/schema.js';

const APPEARANCE_FIELDS = [
  'body',
  'head_face',
  'clothing',
  'posture',
  'appearance',
  'hair_length',
  'hair_color',
  'hair_style',
  'skin_tone',
  'eye_color',
] as const;

const SYSTEM_PROMPT = `You are a visual character analyst. Analyze this image and extract detailed physical appearance attributes. Return ONLY a JSON object with these fields: body (build description), head_face (facial features, expressions), clothing (what they're wearing), posture (body language, stance), appearance (overall look summary), hair_length, hair_color, hair_style, skin_tone, eye_color. Be concise but specific. 150 tokens max per field. If a field is not determinable from the image, omit it.`;

export async function extractAppearanceFromImage(
  entityId: string,
  imageUrl: string,
): Promise<Record<string, string>> {
  const apiKey = process.env.XAI_API_KEY;
  if (!apiKey) throw new Error('XAI_API_KEY not configured');

  // Download image and convert to base64
  const imgRes = await fetch(imageUrl);
  if (!imgRes.ok) throw new Error(`Failed to fetch image: ${imgRes.status}`);
  const contentType = imgRes.headers.get('content-type') || 'image/png';
  const buffer = Buffer.from(await imgRes.arrayBuffer());
  const base64 = buffer.toString('base64');
  const dataUri = `data:${contentType};base64,${base64}`;

  // Call xAI/Grok vision API (OpenAI-compatible)
  const response = await fetch('https://api.x.ai/v1/chat/completions', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      model: 'grok-2-vision-latest',
      messages: [
        { role: 'system', content: SYSTEM_PROMPT },
        {
          role: 'user',
          content: [
            {
              type: 'image_url',
              image_url: { url: dataUri },
            },
            {
              type: 'text',
              text: 'Analyze this character image and extract appearance attributes as JSON.',
            },
          ],
        },
      ],
      temperature: 0.3,
      max_tokens: 2048,
    }),
  });

  if (!response.ok) {
    const errText = await response.text();
    throw new Error(`xAI API error ${response.status}: ${errText}`);
  }

  const result = (await response.json()) as {
    choices: Array<{ message: { content: string } }>;
  };

  const raw = result.choices?.[0]?.message?.content || '';

  // Extract JSON from response (may be wrapped in ```json ... ```)
  const jsonMatch = raw.match(/\{[\s\S]*\}/);
  if (!jsonMatch) throw new Error('No JSON found in xAI response');

  const parsed: Record<string, unknown> = JSON.parse(jsonMatch[0]);

  // Filter to only known appearance fields and coerce to string
  const extracted: Record<string, string> = {};
  for (const field of APPEARANCE_FIELDS) {
    if (parsed[field] != null && String(parsed[field]).trim()) {
      extracted[field] = String(parsed[field]).trim();
    }
  }

  // Upsert each field into entity_fields (delete + insert for simplicity)
  for (const [fieldName, fieldValue] of Object.entries(extracted)) {
    // Delete existing field if present
    await db
      .delete(entityFields)
      .where(and(eq(entityFields.entityId, entityId), eq(entityFields.fieldName, fieldName)));

    await db.insert(entityFields).values({
      entityId,
      fieldName,
      fieldValue,
    });
  }

  return extracted;
}
