/**
 * ElevenLabs Client — Entity Voice Synthesis
 *
 * Implements the generate-once, save-and-reuse pattern (◈SBD-EV):
 *   1. ensureVoice     — return existing voice ID or generate + persist a new one
 *   2. synthesizeDialogue — synthesize a single dialogue line for a character
 *   3. synthesizeBeatDialogue — batch synthesize all GP3/Dialogue lines in a beat
 *
 * Voice IDs live on the entity record — entity state, not ephemeral.
 * DO NOT touch /src/context_engine/ (◈OTC-2).
 */

import { eq, and } from 'drizzle-orm';
import { v4 as uuidv4 } from 'uuid';
import { db } from '../db/index.js';
import { entities, frameComponents, dialogueAudio } from '../db/schema.js';
import { supabase } from './supabase.js';

const ELEVENLABS_BASE = 'https://api.elevenlabs.io';
const AUDIO_BUCKET = 'dialogue-audio';

// ═══════════════════════════════════════════════════════════════════════
// HELPERS
// ═══════════════════════════════════════════════════════════════════════

function apiKey(): string {
  const key = process.env.ELEVENLABS_API_KEY;
  if (!key) throw new Error('ELEVENLABS_API_KEY is not set');
  return key;
}

async function uploadAudioBuffer(
  entityId: string,
  frameComponentId: string,
  buffer: Buffer,
): Promise<string> {
  const path = `${entityId}/${frameComponentId}-${uuidv4()}.mp3`;
  const { error } = await supabase.storage
    .from(AUDIO_BUCKET)
    .upload(path, buffer, { contentType: 'audio/mpeg', upsert: false });
  if (error) throw new Error(`Dialogue audio upload failed: ${error.message}`);

  const { data } = supabase.storage.from(AUDIO_BUCKET).getPublicUrl(path);
  return data.publicUrl;
}

// ═══════════════════════════════════════════════════════════════════════
// 1. ensureVoice — generate-once, save-and-reuse
// ═══════════════════════════════════════════════════════════════════════

/**
 * Returns the ElevenLabs voice ID for an entity.
 * Reuses the saved voice ID if present; otherwise calls the v3 voice design
 * API using entity.voiceDescription, persists the result, and returns it.
 */
export async function ensureVoice(entityId: string): Promise<string> {
  const [entity] = await db
    .select({
      id: entities.id,
      name: entities.name,
      voiceDescription: entities.voiceDescription,
      elevenLabsVoiceId: entities.elevenLabsVoiceId,
    })
    .from(entities)
    .where(eq(entities.id, entityId))
    .limit(1);

  if (!entity) throw new Error(`Entity not found: ${entityId}`);

  // REUSE path — voice already generated
  if (entity.elevenLabsVoiceId) return entity.elevenLabsVoiceId;

  if (!entity.voiceDescription) {
    throw new Error(
      `Entity "${entity.name}" (${entityId}) has no voiceDescription — cannot generate voice`,
    );
  }

  // GENERATE path — call ElevenLabs v3 voice design API
  const res = await fetch(`${ELEVENLABS_BASE}/v3/voice-design/create-voice`, {
    method: 'POST',
    headers: {
      'xi-api-key': apiKey(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      name: entity.name,
      voice_description: entity.voiceDescription,
    }),
  });

  if (!res.ok) {
    const body = await res.text();
    throw new Error(`ElevenLabs voice creation failed (${res.status}): ${body}`);
  }

  const json = (await res.json()) as { voice_id: string };
  const voiceId = json.voice_id;
  if (!voiceId) throw new Error('ElevenLabs response did not include a voice_id');

  // PERSIST — save voice ID back to entity record
  await db
    .update(entities)
    .set({ elevenLabsVoiceId: voiceId })
    .where(eq(entities.id, entityId));

  return voiceId;
}

// ═══════════════════════════════════════════════════════════════════════
// 2. synthesizeDialogue — single line synthesis
// ═══════════════════════════════════════════════════════════════════════

/**
 * Synthesizes a single dialogue line for a character.
 *   a. Resolves or generates the entity's voice ID via ensureVoice
 *   b. Calls ElevenLabs TTS with the voice ID + text
 *   c. Uploads audio to Supabase storage
 *   d. Inserts/updates dialogueAudio record (status: complete)
 *   e. Returns the public audio URL
 */
export async function synthesizeDialogue(
  frameComponentId: string,
  entityId: string,
  text: string,
): Promise<string> {
  // Upsert dialogueAudio row to 'generating' before the API call
  const [existing] = await db
    .select({ id: dialogueAudio.id })
    .from(dialogueAudio)
    .where(
      and(
        eq(dialogueAudio.frameComponentId, frameComponentId),
        eq(dialogueAudio.entityId, entityId),
      ),
    )
    .limit(1);

  let recordId: string;

  if (existing) {
    recordId = existing.id;
    await db
      .update(dialogueAudio)
      .set({ status: 'generating', audioUrl: null })
      .where(eq(dialogueAudio.id, recordId));
  } else {
    const inserted = await db
      .insert(dialogueAudio)
      .values({
        frameComponentId,
        entityId,
        status: 'generating',
      })
      .returning({ id: dialogueAudio.id });
    recordId = inserted[0].id;
  }

  try {
    const voiceId = await ensureVoice(entityId);

    // Call ElevenLabs TTS
    const ttsRes = await fetch(
      `${ELEVENLABS_BASE}/v1/text-to-speech/${encodeURIComponent(voiceId)}`,
      {
        method: 'POST',
        headers: {
          'xi-api-key': apiKey(),
          'Content-Type': 'application/json',
          Accept: 'audio/mpeg',
        },
        body: JSON.stringify({
          text,
          model_id: 'eleven_multilingual_v2',
          voice_settings: {
            stability: 0.5,
            similarity_boost: 0.75,
          },
        }),
      },
    );

    if (!ttsRes.ok) {
      const errBody = await ttsRes.text();
      throw new Error(`ElevenLabs TTS failed (${ttsRes.status}): ${errBody}`);
    }

    const audioBuffer = Buffer.from(await ttsRes.arrayBuffer());
    const audioUrl = await uploadAudioBuffer(entityId, frameComponentId, audioBuffer);

    await db
      .update(dialogueAudio)
      .set({ status: 'complete', audioUrl })
      .where(eq(dialogueAudio.id, recordId));

    return audioUrl;
  } catch (err) {
    await db
      .update(dialogueAudio)
      .set({ status: 'error' })
      .where(eq(dialogueAudio.id, recordId));
    throw err;
  }
}

// ═══════════════════════════════════════════════════════════════════════
// 3. synthesizeBeatDialogue — batch mode for a beat (pointId)
// ═══════════════════════════════════════════════════════════════════════

/**
 * Batch synthesizes all GP3/Dialogue frameComponents for a beat.
 * Fetches every dialogue frameComponent under the given pointId,
 * then calls synthesizeDialogue for each one sequentially.
 *
 * Returns a map of frameComponentId → audioUrl for all successfully
 * synthesized lines.
 */
export async function synthesizeBeatDialogue(
  pointId: string,
): Promise<Record<string, string>> {
  const dialogueComponents = await db
    .select({
      id: frameComponents.id,
      content: frameComponents.content,
      speakerEntityId: frameComponents.speakerEntityId,
    })
    .from(frameComponents)
    .where(
      and(
        eq(frameComponents.framePointId, pointId),
        eq(frameComponents.componentType, 'dialogue'),
      ),
    );

  const results: Record<string, string> = {};
  const errors: Array<{ frameComponentId: string; error: string }> = [];

  for (const fc of dialogueComponents) {
    if (!fc.speakerEntityId) {
      errors.push({
        frameComponentId: fc.id,
        error: 'No speakerEntityId — skipping (◈ENT-2 violation)',
      });
      continue;
    }

    if (!fc.content) {
      errors.push({ frameComponentId: fc.id, error: 'Empty content — skipping' });
      continue;
    }

    try {
      const audioUrl = await synthesizeDialogue(fc.id, fc.speakerEntityId, fc.content);
      results[fc.id] = audioUrl;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      errors.push({ frameComponentId: fc.id, error: message });
    }
  }

  if (errors.length > 0) {
    const summary = errors.map((e) => `  ${e.frameComponentId}: ${e.error}`).join('\n');
    console.error(`[elevenlabs-client] synthesizeBeatDialogue partial errors:\n${summary}`);
  }

  return results;
}
