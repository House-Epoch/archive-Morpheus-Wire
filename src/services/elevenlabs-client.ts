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

import { eq, and, asc, inArray, sql } from 'drizzle-orm';
import { v4 as uuidv4 } from 'uuid';
import { db } from '../db/index.js';
import { entities, entityFields, frameComponents, dialogueAudio, points } from '../db/schema.js';
import { supabase } from './supabase.js';

const ELEVENLABS_BASE = 'https://api.elevenlabs.io';
const AUDIO_BUCKET = 'dialogue-audio';

// ElevenLabs TTS model selection
// Available models (2026-03):
//   eleven_v3              — latest, most expressive; 70+ languages; 5k char limit
//   eleven_multilingual_v2 — stable, consistent; 29 languages; 10k char limit
//   eleven_flash_v2_5      — ultra-low latency (~75ms); 32 languages; 40k char limit; 50% cheaper
//   eleven_flash_v2        — low latency; English only; 30k char limit
const TTS_MODEL_ID = 'eleven_v3';
// eleven_v3 has a 5000 char limit per request (vs 10000 for v2, 40000 for flash_v2_5)
const TTS_CHAR_LIMIT = 5000;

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
      sourceId: entities.sourceId,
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

  // Fetch the enriched 'language' field to enrich the voice description
  const [langField] = await db
    .select({ fieldValue: entityFields.fieldValue })
    .from(entityFields)
    .where(and(eq(entityFields.entityId, entityId), eq(entityFields.fieldName, 'language')))
    .limit(1);

  // Combine voice description + language patterns for richer voice design
  const combinedDescription = langField?.fieldValue
    ? `${entity.voiceDescription}. Speech style: ${langField.fieldValue}`
    : entity.voiceDescription;

  // Fetch sample dialogue lines for the preview (needs 100+ chars)
  // Try by entityId first, fall back to matching by speaker name
  let dialogueLines = await db
    .select({ content: frameComponents.content })
    .from(frameComponents)
    .where(
      and(
        eq(frameComponents.speakerEntityId, entityId),
        eq(frameComponents.componentType, 'dialogue'),
      ),
    )
    .limit(5);

  if (dialogueLines.length === 0 && entity.sourceId) {
    // Fallback: match by speaker name, scoped to the entity's source to avoid cross-project leakage
    dialogueLines = await db
      .select({ content: frameComponents.content })
      .from(frameComponents)
      .innerJoin(points, eq(frameComponents.framePointId, points.id))
      .where(
        and(
          sql`UPPER(${frameComponents.speaker}) = UPPER(${entity.name})`,
          eq(frameComponents.componentType, 'dialogue'),
          eq(points.sourceId, entity.sourceId),
        ),
      )
      .limit(5);
  }

  // Combine enough dialogue to hit 100 char minimum
  let sampleText = dialogueLines.map(d => d.content).filter(Boolean).join(' ');
  if (sampleText.length < 100) {
    sampleText += ` I need to tell you something important, and I want you to listen carefully because this matters more than you might think right now.`;
  }
  sampleText = sampleText.slice(0, 500); // Cap to reasonable length

  // GENERATE path — ElevenLabs text-to-voice (2-step: preview → create)
  // Step 1: Generate voice previews
  const previewRes = await fetch(`${ELEVENLABS_BASE}/v1/text-to-voice/create-previews`, {
    method: 'POST',
    headers: {
      'xi-api-key': apiKey(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      voice_description: combinedDescription,
      text: sampleText,
    }),
  });

  if (!previewRes.ok) {
    const body = await previewRes.text();
    throw new Error(`ElevenLabs voice preview failed (${previewRes.status}): ${body}`);
  }

  const previewJson = (await previewRes.json()) as {
    previews: Array<{ generated_voice_id: string; audio_base_64: string }>;
  };

  if (!previewJson.previews?.length) {
    throw new Error('ElevenLabs returned no voice previews');
  }

  const generatedVoiceId = previewJson.previews[0].generated_voice_id;

  // Step 2: Create permanent voice from the preview
  const createRes = await fetch(`${ELEVENLABS_BASE}/v1/text-to-voice/create-voice-from-preview`, {
    method: 'POST',
    headers: {
      'xi-api-key': apiKey(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      voice_name: entity.name,
      voice_description: combinedDescription,
      generated_voice_id: generatedVoiceId,
    }),
  });

  if (!createRes.ok) {
    const body = await createRes.text();
    throw new Error(`ElevenLabs voice creation failed (${createRes.status}): ${body}`);
  }

  const createJson = (await createRes.json()) as { voice_id: string };
  const voiceId = createJson.voice_id;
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
          model_id: TTS_MODEL_ID,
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

// ═══════════════════════════════════════════════════════════════════════
// 4. generateSceneBatch — combined audio for all dialogue in a scene
// ═══════════════════════════════════════════════════════════════════════

interface SegmentResult {
  frameComponentId: string;
  entityId: string;
  speaker: string | null;
  content: string;
  audioUrl: string;
  offsetMs: number;
  durationMs: number;
}

/**
 * Generates audio for all dialogue lines in a scene (GP1 point).
 * Each line is synthesized with its character's voice, then all audio buffers
 * are concatenated into a single combined file (the "group parent").
 * Segment offsets are stored so the UI can play back individual lines
 * or the entire scene as a continuous read-through.
 */
export async function generateSceneBatch(
  scenePointId: string,
): Promise<{
  groupId: string;
  groupAudioUrl: string;
  segments: SegmentResult[];
  errors: Array<{ frameComponentId: string; error: string }>;
}> {
  const groupId = uuidv4().slice(0, 8);

  // Find GP3 frame points under this scene
  // Hierarchy: GP1 (scene) → GP2 (beat) → GP3 (frame), or GP1 → GP3 directly
  const directFrames = await db
    .select({ id: points.id })
    .from(points)
    .where(and(eq(points.parentId, scenePointId), eq(points.grainLevel, 3)));

  // Also find GP3 frames under GP2 beats that belong to this scene
  const beats = await db
    .select({ id: points.id })
    .from(points)
    .where(and(eq(points.parentId, scenePointId), eq(points.grainLevel, 2)));

  let nestedFrames: { id: string }[] = [];
  if (beats.length > 0) {
    nestedFrames = await db
      .select({ id: points.id })
      .from(points)
      .where(
        and(
          inArray(points.parentId, beats.map((b) => b.id)),
          eq(points.grainLevel, 3),
        ),
      );
  }

  const framePointIds = [
    ...directFrames.map((fp) => fp.id),
    ...nestedFrames.map((fp) => fp.id),
  ];
  // Debug counts only — no content logged
  if (framePointIds.length === 0) {
    throw new Error('No frame points found under this scene');
  }

  // Fetch all dialogue frame components across this scene's frame points,
  // ordered by beat ordinal (for nested GP3), then frame ordinal, then component ordinal.
  // For direct GP3 frames (no beat parent), parent_ordinal defaults to 0.
  const dialogueLines = await db
    .select({
      id: frameComponents.id,
      content: frameComponents.content,
      speaker: frameComponents.speaker,
      speakerEntityId: frameComponents.speakerEntityId,
      ordinal: frameComponents.ordinal,
      framePointId: frameComponents.framePointId,
      framePointOrdinal: points.ordinal,
      parentOrdinal: sql<number>`COALESCE((SELECT p2.ordinal FROM points p2 WHERE p2.id = ${points.parentId}), 0)`.as('parent_ordinal'),
    })
    .from(frameComponents)
    .innerJoin(points, eq(frameComponents.framePointId, points.id))
    .where(
      and(
        inArray(frameComponents.framePointId, framePointIds),
        eq(frameComponents.componentType, 'dialogue'),
      ),
    )
    .orderBy(sql`parent_ordinal`, asc(points.ordinal), asc(frameComponents.ordinal));

  if (dialogueLines.length === 0) {
    throw new Error('No dialogue lines found in this scene');
  }

  const segments: SegmentResult[] = [];
  const audioBuffers: Buffer[] = [];
  const errors: Array<{ frameComponentId: string; error: string }> = [];
  let currentOffset = 0;

  // Build a name→entityId lookup for fallback matching when speakerEntityId is null
  // Fetch all character entities for this source
  const scenePoint = await db.select({ sourceId: points.sourceId }).from(points).where(eq(points.id, scenePointId)).limit(1);
  const sourceId = scenePoint[0]?.sourceId;
  const entityNameMap = new Map<string, string>();
  if (sourceId) {
    const allEntities = await db
      .select({ id: entities.id, name: entities.name })
      .from(entities)
      .where(and(eq(entities.sourceId, sourceId), eq(entities.entityType, 'character')));
    for (const e of allEntities) {
      entityNameMap.set(e.name.toUpperCase(), e.id);
    }
  }

  // Generate each line individually with its character voice, track offsets
  for (const line of dialogueLines) {
    // Resolve entity: use speakerEntityId if set, else match by speaker name
    let entityId = line.speakerEntityId;
    if (!entityId && line.speaker) {
      entityId = entityNameMap.get(line.speaker.toUpperCase()) ?? null;
      if (entityId) {
        // Matched by speaker name fallback
      }
    }

    if (!entityId || !line.content) {
      errors.push({
        frameComponentId: line.id,
        error: !entityId ? `No speaker entity (speaker="${line.speaker}")` : 'Empty content',
      });
      continue;
    }

    try {
      const voiceId = await ensureVoice(entityId);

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
            text: line.content,
            model_id: TTS_MODEL_ID,
            voice_settings: { stability: 0.5, similarity_boost: 0.75 },
          }),
        },
      );

      if (!ttsRes.ok) {
        const errBody = await ttsRes.text();
        throw new Error(`TTS failed (${ttsRes.status}): ${errBody}`);
      }

      const buffer = Buffer.from(await ttsRes.arrayBuffer());

      // Estimate duration from MP3 bitrate (~128kbps = ~16KB/s)
      const estimatedDurationMs = Math.round((buffer.length / 16000) * 1000);

      audioBuffers.push(buffer);

      // Upload individual segment
      const segmentUrl = await uploadAudioBuffer(
        entityId,
        line.id,
        buffer,
      );

      segments.push({
        frameComponentId: line.id,
        entityId,
        speaker: line.speaker,
        content: line.content,
        audioUrl: segmentUrl,
        offsetMs: currentOffset,
        durationMs: estimatedDurationMs,
      });

      currentOffset += estimatedDurationMs;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      // Line generation failed — error tracked in errors array
      errors.push({ frameComponentId: line.id, error: message });
    }
  }

  if (audioBuffers.length === 0) {
    throw new Error(`No audio generated — all ${errors.length} lines failed. First: ${errors[0]?.error ?? 'unknown'}`);
  }

  // Concatenate all buffers into one combined file
  const combinedBuffer = Buffer.concat(audioBuffers);
  const combinedPath = `scene-batch/${groupId}-combined.mp3`;
  const { error: uploadError } = await supabase.storage
    .from(AUDIO_BUCKET)
    .upload(combinedPath, combinedBuffer, { contentType: 'audio/mpeg', upsert: false });
  if (uploadError) throw new Error(`Combined upload failed: ${uploadError.message}`);

  const { data: urlData } = supabase.storage.from(AUDIO_BUCKET).getPublicUrl(combinedPath);
  const groupAudioUrl = urlData.publicUrl;

  // Persist dialogue_audio records with group + offset data
  for (const seg of segments) {
    // Upsert record
    const [existing] = await db
      .select({ id: dialogueAudio.id })
      .from(dialogueAudio)
      .where(
        and(
          eq(dialogueAudio.frameComponentId, seg.frameComponentId),
          eq(dialogueAudio.entityId, seg.entityId),
        ),
      )
      .limit(1);

    const record = {
      status: 'complete' as const,
      audioUrl: seg.audioUrl,
      groupAudioUrl,
      groupId,
      offsetMs: seg.offsetMs,
      durationMs: seg.durationMs,
    };

    if (existing) {
      await db.update(dialogueAudio).set(record).where(eq(dialogueAudio.id, existing.id));
    } else {
      await db.insert(dialogueAudio).values({
        frameComponentId: seg.frameComponentId,
        entityId: seg.entityId,
        ...record,
      });
    }
  }

  return { groupId, groupAudioUrl, segments, errors };
}
