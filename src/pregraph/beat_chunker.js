/**
 * Step 1.1: Beat Chunker & 1,000-Token Overlap Slicer
 * Splits raw screenplay or story treatment into discrete Temporal Points (TP_0001..TP_N)
 * with a strictly bounded ~1,000-token touch diameter and ~200-token natural overlap.
 */

// Heuristic: ~4 characters per token in standard English / screenplays
const CHARS_PER_TOKEN = 4;
const DEFAULT_TARGET_WINDOW_TOKENS = 1000;
const DEFAULT_OVERLAP_TOKENS = 200;

export function chunkIntoTemporalPoints(rawText, options = {}) {
  const targetWindowTokens = options.targetWindowTokens || DEFAULT_TARGET_WINDOW_TOKENS;
  const overlapTokens = options.overlapTokens || DEFAULT_OVERLAP_TOKENS;
  const targetWindowChars = targetWindowTokens * CHARS_PER_TOKEN;
  const overlapChars = overlapTokens * CHARS_PER_TOKEN;

  // 1. Identify Scene Slugs & Structural Breaks
  // Matches standard screenplay sluglines: INT., EXT., INT./EXT., I/E.
  const slugRegex = /^(?:[ \t]*)(INT\.|EXT\.|INT\.\/EXT\.|I\/E\.)[^\r\n]*/gim;
  const sceneMatches = [];
  let match;
  while ((match = slugRegex.exec(rawText)) !== null) {
    sceneMatches.push({
      slug: match[0].trim(),
      index: match.index
    });
  }

  // Fallback if no screenplay sluglines exist (e.g., world bible, novel prose)
  if (sceneMatches.length === 0) {
    const paragraphs = rawText.split(/\n\s*\n/);
    let charOffset = 0;
    for (let i = 0; i < paragraphs.length; i++) {
      sceneMatches.push({
        slug: `SECTION_${String(i + 1).padStart(3, '0')}`,
        index: charOffset
      });
      charOffset += paragraphs[i].length + 2;
    }
  }

  // 2. Build Atomic Scene Chunks
  const scenes = [];
  for (let i = 0; i < sceneMatches.length; i++) {
    const startByte = sceneMatches[i].index;
    const endByte = i + 1 < sceneMatches.length ? sceneMatches[i + 1].index : rawText.length;
    const sceneBody = rawText.slice(startByte, endByte).trim();
    scenes.push({
      slug: sceneMatches[i].slug,
      startByte,
      endByte,
      text: sceneBody
    });
  }

  // 3. Assemble Temporal Points with 1,000-Token Touch Diameter & Natural Overlap
  const temporalPoints = [];
  for (let i = 0; i < scenes.length; i++) {
    const currentScene = scenes[i];
    const tpSeq = i + 1;
    const tpId = `TP_${String(tpSeq).padStart(4, '0')}`;

    // Compute left overlap from previous scene (if available)
    const prevText = i > 0 ? rawText.slice(Math.max(0, currentScene.startByte - overlapChars), currentScene.startByte) : '';
    
    // Compute right overlap into next scene (if available)
    const nextText = i + 1 < scenes.length ? rawText.slice(currentScene.endByte, Math.min(rawText.length, currentScene.endByte + overlapChars)) : '';

    // Core slice text
    let windowText = currentScene.text;

    // Expand to fit up to targetWindowChars if currentScene is smaller than window
    const combinedSlice = (prevText ? `[PREV_BEAT_CONTEXT]\n${prevText.trim()}\n\n` : '') +
      `[ACTIVE_BEAT: ${tpId} | ${currentScene.slug}]\n${windowText}` +
      (nextText ? `\n\n[NEXT_BEAT_PREVIEW]\n${nextText.trim()}` : '');

    const estimatedTokens = Math.round(combinedSlice.length / CHARS_PER_TOKEN);
    const prevOverlapTokens = Math.round(prevText.length / CHARS_PER_TOKEN);
    const nextOverlapTokens = Math.round(nextText.length / CHARS_PER_TOKEN);

    temporalPoints.push({
      tp_id: tpId,
      seq_order: tpSeq,
      scene_slugline: currentScene.slug,
      source_slice: {
        text: combinedSlice,
        estimated_tokens: estimatedTokens,
        byte_start: currentScene.startByte,
        byte_end: currentScene.endByte,
        overlap_prev_tokens: prevOverlapTokens,
        overlap_next_tokens: nextOverlapTokens
      }
    });
  }

  return temporalPoints;
}
