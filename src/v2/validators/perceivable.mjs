import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  buildPerceivableReceipt,
  canonicalizeJcs,
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';

export const DEFAULT_S14_TAIL_SECONDS = 3.0;
export const MAX_RETRY_EPISODE_RETRIES = 2;

export const REVIEW_DIMENSIONS = Object.freeze([
  'structure',
  'identity_state',
  'blocking',
  'acting',
  'style',
  'speech',
  'composition',
  'continuity',
  'technical_quality',
]);

export const NEGATION_TOKENS = new Set([
  'not',
  'no',
  'never',
  'neither',
  'nor',
  'none',
  'nothing',
  'nowhere',
  'nobody',
  'cannot',
  'cant',
  "can't",
  'dont',
  "don't",
  'doesnt',
  "doesn't",
  'didnt',
  "didn't",
  'wont',
  "won't",
  'wouldnt',
  "wouldn't",
  'couldnt',
  "couldn't",
  'shouldnt',
  "shouldn't",
  'isnt',
  "isn't",
  'arent',
  "aren't",
  'wasnt',
  "wasn't",
  'werent',
  "weren't",
  'havent',
  "haven't",
  'hasnt',
  "hasn't",
  'hadnt',
  "hadn't",
  'mustnt',
  "mustn't",
  'neednt',
  "needn't",
]);

const HOMOPHONE_GROUPS = [
  ['to', 'too', 'two'],
  ['there', 'their', "they're"],
  ['here', 'hear'],
  ['right', 'write'],
  ['know', 'no'],
  ['wait', 'weight'],
  ['see', 'sea'],
  ['by', 'buy', 'bye'],
  ['our', 'hour'],
  ['for', 'four'],
  ['peace', 'piece'],
  ['break', 'brake'],
];

const HOMOPHONE_MAP = new Map();
for (const group of HOMOPHONE_GROUPS) {
  const set = new Set(group);
  for (const w of group) HOMOPHONE_MAP.set(w, set);
}

function makeError(code, message, status = 400, extra = {}) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  Object.assign(err, extra);
  return err;
}

function sha256Hex(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex');
}

const SHA256_RE = /^[a-f0-9]{64}$/;

export function tokenizeSpeech(text) {
  return String(text || '')
    .toLowerCase()
    .replace(/[‘’]/g, "'")
    .replace(/[^a-z0-9'\s]+/g, ' ')
    .replace(/(^|\s)'+|'+(?=\s|$)/g, ' ')
    .split(/\s+/)
    .filter(Boolean);
}

function normalizeNegationComparison(tokens) {
  // Expand common contracted negations so "don't" <-> "do not" align consistently,
  // while preserving negation awareness.
  const out = [];
  for (const t of tokens) {
    if (t === "don't") out.push('do', 'not');
    else if (t === "doesn't") out.push('does', 'not');
    else if (t === "didn't") out.push('did', 'not');
    else if (t === "won't") out.push('will', 'not');
    else if (t === "can't" || t === 'cannot') out.push('can', 'not');
    else if (t === "isn't") out.push('is', 'not');
    else if (t === "aren't") out.push('are', 'not');
    else if (t === "wasn't") out.push('was', 'not');
    else if (t === "weren't") out.push('were', 'not');
    else if (t === "haven't") out.push('have', 'not');
    else if (t === "hasn't") out.push('has', 'not');
    else if (t === "hadn't") out.push('had', 'not');
    else if (t === "wouldn't") out.push('would', 'not');
    else if (t === "couldn't") out.push('could', 'not');
    else if (t === "shouldn't") out.push('should', 'not');
    else out.push(t);
  }
  return out;
}

/**
 * Strict language-aware in-order Whisper comparator:
 * - Catches inserted negations (`"do not go"` vs `"do go"` fails cleanly!)
 * - Detects homophone ambiguity as `inconclusive` (never falsely `passed`)
 * - Distinguishes trailing `tail` omissions (eligible for S-14 3.0s extension)
 *   from `middle` omissions (must emit `dialogue_gap`, not append out of order).
 */
export function compareDialogueStrict(transcript, timePoints = []) {
  const heard = normalizeNegationComparison(tokenizeSpeech(transcript));
  let at = 0;
  const struck = [];
  const homophoneHits = [];

  for (let i = 0; i < timePoints.length; i += 1) {
    const tp = timePoints[i];
    const tpId = tp.time_point || tp.tpId || `tp_${String(i + 1).padStart(4, '0')}`;
    const want = normalizeNegationComparison(tokenizeSpeech((tp.lines || []).join(' ')));
    if (want.length === 0) {
      struck.push(tpId);
      continue;
    }

    let pos = at;
    let ok = true;
    let failureReason = 'missing_words';
    let insertedNegation = null;

    for (let wIdx = 0; wIdx < want.length; wIdx += 1) {
      const w = want[wIdx];
      let found = heard.indexOf(w, pos);

      if (found < 0) {
        // Check if a homophone exists near expected position
        const group = HOMOPHONE_MAP.get(w);
        if (group) {
          const homoIdx = heard.findIndex((h, idx) => idx >= pos && idx <= pos + 4 && group.has(h) && h !== w);
          if (homoIdx >= 0) {
            homophoneHits.push({ time_point: tpId, expected: w, heard: heard[homoIdx] });
            found = homoIdx;
          }
        }
      }

      if (found < 0) {
        ok = false;
        failureReason = NEGATION_TOKENS.has(w) ? 'missing_negation' : 'missing_words';
        break;
      }

      // Inspect skipped tokens between `pos` and `found` for inserted negations!
      // Inside a TP (`wIdx > 0`), any skipped negation is strictly an inserted negation.
      // At `wIdx === 0`, check only a local clause window (`found - pos <= 3`) before the matched word
      // so we catch `"do not go"` vs `"go"` without blaming an earlier TP's legitimate words.
      const scanStart = wIdx === 0 ? Math.max(pos, found - 3) : pos;
      for (let s = scanStart; s < found; s += 1) {
        if (NEGATION_TOKENS.has(heard[s])) {
          ok = false;
          failureReason = 'inserted_negation_detected';
          insertedNegation = heard[s];
          break;
        }
      }
      if (!ok) break;

      pos = found + 1;
    }

    if (!ok) {
      // Also check whether any later TP's words exist after `at` in `heard` to distinguish
      // middle omission from true tail truncation.
      let laterWordsPresent = false;
      if (failureReason !== 'inserted_negation_detected') {
        for (let j = i + 1; j < timePoints.length; j += 1) {
          const laterWant = normalizeNegationComparison(tokenizeSpeech((timePoints[j].lines || []).join(' ')));
          if (laterWant.length > 0 && laterWant.every((lw) => heard.indexOf(lw, at) >= 0)) {
            laterWordsPresent = true;
            break;
          }
        }
        // Or inside the same TP, if some later word of the same TP appeared while an earlier word was skipped
        if (!laterWordsPresent && want.some((w) => heard.indexOf(w, at) >= 0) && want.some((w) => heard.indexOf(w, at) < 0)) {
          // If the missing word comes *before* a word that IS present in `heard`, it is a middle omission
          let seenPresentAfterMissing = false;
          let seenMissing = false;
          let scan = at;
          for (const w of want) {
            const idx = heard.indexOf(w, scan);
            if (idx < 0) seenMissing = true;
            else {
              if (seenMissing) seenPresentAfterMissing = true;
              scan = idx + 1;
            }
          }
          if (seenPresentAfterMissing) laterWordsPresent = true;
        }
      }

      const missingPosition = failureReason === 'inserted_negation_detected'
        ? 'negation_flip'
        : laterWordsPresent
          ? 'middle'
          : 'tail';

      const remaining = timePoints.slice(i).filter((m) => (m.lines || []).length > 0);
      return {
        complete: false,
        status: 'failed',
        reason: failureReason,
        insertedNegation,
        missingPosition,
        struck,
        first_missing: tpId,
        missing: timePoints.slice(i).map((m) => m.time_point || m.tpId),
        remaining,
        homophoneHits,
      };
    }

    struck.push(tpId);
    at = pos;
  }

  // Trailing negation check: if heard contains an extra negation token immediately after the last matched word
  for (let s = at; s < heard.length; s += 1) {
    if (NEGATION_TOKENS.has(heard[s])) {
      return {
        complete: false,
        status: 'failed',
        reason: 'inserted_negation_detected',
        insertedNegation: heard[s],
        missingPosition: 'negation_flip',
        struck: [],
        first_missing: timePoints[timePoints.length - 1]?.time_point ?? null,
        missing: [],
        remaining: [],
        homophoneHits,
      };
    }
  }

  if (homophoneHits.length > 0) {
    return {
      complete: false,
      status: 'inconclusive',
      reason: 'homophone_ambiguous',
      insertedNegation: null,
      missingPosition: null,
      struck,
      first_missing: null,
      missing: [],
      remaining: [],
      homophoneHits,
    };
  }

  return {
    complete: true,
    status: 'passed',
    reason: null,
    insertedNegation: null,
    missingPosition: null,
    struck,
    first_missing: null,
    missing: [],
    remaining: [],
    homophoneHits: [],
  };
}

function runProcess(bin, args, { collectStdoutBuffer = false, timeoutMs = 60_000 } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(bin, args, {
      stdio: ['ignore', 'pipe', 'pipe'],
      timeout: timeoutMs,
      killSignal: 'SIGKILL',
    });
    const outChunks = [];
    let stderr = '';
    child.stdout?.on('data', (chunk) => {
      if (collectStdoutBuffer) outChunks.push(chunk);
      else if (outChunks.length < 32) outChunks.push(chunk);
    });
    child.stderr?.setEncoding('utf8');
    child.stderr?.on('data', (d) => {
      if (stderr.length < 128 * 1024) stderr += d;
    });
    child.on('error', (err) => reject(makeError('ffmpeg_unavailable', err.message, 503)));
    child.on('close', (code) => {
      const stdout = Buffer.concat(outChunks);
      if (code === 0) resolve({ stdout, stderr });
      else reject(makeError('ffmpeg_failed', stderr || `${bin} exited with code ${code}`, 502));
    });
  });
}

async function probeDurationSeconds(filePath, ffprobeBin = process.env.FFPROBE_PATH || 'ffprobe') {
  const { stdout } = await runProcess(ffprobeBin, [
    '-v',
    'error',
    '-show_entries',
    'format=duration',
    '-of',
    'json',
    filePath,
  ]);
  const parsed = JSON.parse(stdout.toString('utf8'));
  return Number(parsed?.format?.duration || 0);
}

/**
 * Extracts the last `tailSeconds` (`3.0s` per S-14) from a video clip via local `ffmpeg`.
 */
export async function extractTailSegmentWithFfmpeg(
  videoBytes,
  {
    tailSeconds = DEFAULT_S14_TAIL_SECONDS,
    ffmpegBin = process.env.FFMPEG_PATH || 'ffmpeg',
    ffprobeBin = process.env.FFPROBE_PATH || 'ffprobe',
  } = {},
) {
  if (!Buffer.isBuffer(videoBytes) || videoBytes.length === 0) {
    throw makeError('video_bytes_required', 'Non-empty videoBytes Buffer is required');
  }
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-s14-tail-'));
  try {
    const inPath = path.join(dir, 'in.mp4');
    const outPath = path.join(dir, 'tail.mp4');
    await fs.writeFile(inPath, videoBytes);

    const sourceDuration = await probeDurationSeconds(inPath, ffprobeBin);
    const startAt = Math.max(0, sourceDuration - Number(tailSeconds));

    await runProcess(ffmpegBin, [
      '-hide_banner',
      '-loglevel',
      'error',
      '-ss',
      startAt.toFixed(3),
      '-i',
      inPath,
      '-c:v',
      'libx264',
      '-preset',
      'veryfast',
      '-pix_fmt',
      'yuv420p',
      '-c:a',
      'aac',
      '-b:a',
      '128k',
      '-movflags',
      '+faststart',
      '-y',
      outPath,
    ]);

    const tailBytes = await fs.readFile(outPath);
    const tailDurationSeconds = await probeDurationSeconds(outPath, ffprobeBin);
    return {
      tailBytes,
      tailDurationSeconds,
      sourceDurationSeconds: sourceDuration,
    };
  } finally {
    await fs.rm(dir, { recursive: true, force: true });
  }
}

async function decodePcm16Mono(filePath, { startSeconds = 0, durationSeconds, sampleRate = 16000, ffmpegBin }) {
  const args = [
    '-hide_banner',
    '-loglevel',
    'error',
    '-ss',
    Math.max(0, startSeconds).toFixed(3),
    '-t',
    Math.max(0.05, durationSeconds).toFixed(3),
    '-i',
    filePath,
    '-vn',
    '-ac',
    '1',
    '-ar',
    String(sampleRate),
    '-f',
    's16le',
    'pipe:1',
  ];
  const { stdout } = await runProcess(ffmpegBin, args, { collectStdoutBuffer: true });
  const sampleCount = Math.floor(stdout.length / 2);
  const samples = new Float64Array(sampleCount);
  for (let i = 0; i < sampleCount; i += 1) {
    samples[i] = stdout.readInt16LE(i * 2) / 32768;
  }
  return samples;
}

function computeRmsDb(samples) {
  if (!samples.length) return -120;
  let sumSq = 0;
  for (let i = 0; i < samples.length; i += 1) sumSq += samples[i] * samples[i];
  const rms = Math.sqrt(sumSq / samples.length);
  if (rms <= 1e-9) return -120;
  return Number((20 * Math.log10(rms)).toFixed(2));
}

function maxNormalizedCrossCorrelation(a, b, maxLagSamples) {
  const len = Math.min(a.length, b.length);
  if (len < 16) return { correlation: 0, lagSamples: 0 };

  let bestCorr = -1;
  let bestLag = 0;

  for (let lag = -maxLagSamples; lag <= maxLagSamples; lag += 4) {
    let dot = 0;
    let normA = 0;
    let normB = 0;
    let count = 0;
    for (let i = 0; i < len; i += 1) {
      const j = i + lag;
      if (j < 0 || j >= len) continue;
      dot += a[i] * b[j];
      normA += a[i] * a[i];
      normB += b[j] * b[j];
      count += 1;
    }
    if (count > 8 && normA > 1e-12 && normB > 1e-12) {
      const corr = dot / Math.sqrt(normA * normB);
      if (corr > bestCorr) {
        bestCorr = corr;
        bestLag = lag;
      }
    }
  }

  return {
    correlation: Number(Math.max(-1, Math.min(1, bestCorr)).toFixed(4)),
    lagSamples: bestLag,
  };
}

/**
 * Real FFmpeg waveform-overlap verification (`S-14`): decodes PCM waveforms from
 * the tail of `baseClipBytes` and head of `extensionClipBytes` via local `ffmpeg`,
 * measuring RMS energy and normalized waveform cross-correlation.
 */
export async function measureAudioWaveformOverlapWithFfmpeg(
  baseClipBytes,
  extensionClipBytes,
  {
    windowSeconds = 1.0,
    sampleRate = 16000,
    minCorrelation = 0.45,
    minRmsDb = -55,
    maxLagMs = 120,
    ffmpegBin = process.env.FFMPEG_PATH || 'ffmpeg',
    ffprobeBin = process.env.FFPROBE_PATH || 'ffprobe',
  } = {},
) {
  if (!Buffer.isBuffer(baseClipBytes) || !Buffer.isBuffer(extensionClipBytes)) {
    throw makeError('clip_buffers_required', 'baseClipBytes and extensionClipBytes Buffers are required');
  }
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-s14-wave-'));
  try {
    const basePath = path.join(dir, 'base.mp4');
    const extPath = path.join(dir, 'ext.mp4');
    await fs.writeFile(basePath, baseClipBytes);
    await fs.writeFile(extPath, extensionClipBytes);

    const baseDur = await probeDurationSeconds(basePath, ffprobeBin);
    const extDur = await probeDurationSeconds(extPath, ffprobeBin);
    const win = Math.min(windowSeconds, Math.max(0.1, baseDur), Math.max(0.1, extDur));
    const baseStart = Math.max(0, baseDur - win);

    const basePcm = await decodePcm16Mono(basePath, { startSeconds: baseStart, durationSeconds: win, sampleRate, ffmpegBin });
    const extPcm = await decodePcm16Mono(extPath, { startSeconds: 0, durationSeconds: win, sampleRate, ffmpegBin });

    const baseRmsDb = computeRmsDb(basePcm);
    const extensionRmsDb = computeRmsDb(extPcm);
    const isSilentBase = baseRmsDb < minRmsDb;
    const isSilentExtension = extensionRmsDb < minRmsDb;

    const maxLagSamples = Math.round((maxLagMs / 1000) * sampleRate);
    const { correlation, lagSamples } = maxNormalizedCrossCorrelation(basePcm, extPcm, maxLagSamples);
    const overlapVerified = !isSilentBase && !isSilentExtension && correlation >= minCorrelation;

    return {
      overlapVerified,
      correlation,
      bestLagMs: Number(((lagSamples / sampleRate) * 1000).toFixed(2)),
      baseRmsDb,
      extensionRmsDb,
      isSilentBase,
      isSilentExtension,
      windowSeconds: Number(win.toFixed(3)),
    };
  } finally {
    await fs.rm(dir, { recursive: true, force: true });
  }
}

/**
 * Evaluates `S-14` dialogue alignment and tail extension policy:
 * - Never treats `'estimated'` timing as `'measured_asr'`
 * - Triggers `3.0s` tail-only extension ONLY on tail omissions within the shared 2-retry cap
 * - Surfaces `dialogue_gap` (`delivered_with_gaps`) on middle omissions, inserted negations,
 *   or exhausted retry budget.
 */
export function evaluateDialogueAlignmentS14({
  shotId,
  transcript,
  timePoints = [],
  retriesUsed = 0,
  alignmentOrigin = 'unmeasured',
  waveformOverlap = null,
} = {}) {
  if (alignmentOrigin !== 'measured_asr') {
    return {
      shotId: shotId ?? null,
      alignmentOrigin,
      status: 'inconclusive',
      action: 'require_measured_asr',
      deliveryStatus: 'delivered_with_gaps',
      issueType: 'alignment_unmeasured',
      tailSeconds: null,
      comparison: null,
    };
  }

  if (!timePoints.some((tp) => tokenizeSpeech((tp.lines ?? []).join(' ')).length > 0)) {
    return {
      shotId: shotId ?? null,
      alignmentOrigin,
      status: 'inconclusive',
      action: 'require_expected_dialogue',
      deliveryStatus: 'delivered_with_gaps',
      issueType: 'expected_dialogue_missing',
      tailSeconds: null,
      comparison: null,
    };
  }
  if (!tokenizeSpeech(transcript).length) {
    return {
      shotId: shotId ?? null,
      alignmentOrigin,
      status: 'failed',
      action: 'emit_dialogue_gap',
      deliveryStatus: 'delivered_with_gaps',
      issueType: 'dialogue_transcript_empty',
      tailSeconds: null,
      comparison: null,
    };
  }

  const comparison = compareDialogueStrict(transcript, timePoints);

  if (comparison.status === 'passed') {
    if (waveformOverlap && waveformOverlap.overlapVerified === false) {
      return {
        shotId: shotId ?? null,
        alignmentOrigin,
        status: 'failed',
        action: 'emit_dialogue_gap',
        deliveryStatus: 'delivered_with_gaps',
        issueType: 'waveform_overlap_mismatch',
        tailSeconds: null,
        comparison,
        waveformOverlap,
      };
    }
    return {
      shotId: shotId ?? null,
      alignmentOrigin,
      status: 'passed',
      action: 'accept',
      deliveryStatus: 'complete',
      issueType: null,
      tailSeconds: null,
      comparison,
      waveformOverlap,
    };
  }

  if (comparison.status === 'inconclusive') {
    return {
      shotId: shotId ?? null,
      alignmentOrigin,
      status: 'inconclusive',
      action: 'flag_for_human_review',
      deliveryStatus: 'delivered_with_gaps',
      issueType: 'homophone_ambiguous',
      tailSeconds: null,
      comparison,
    };
  }

  const canTriggerS14 =
    comparison.missingPosition === 'tail' &&
    Number(retriesUsed) < MAX_RETRY_EPISODE_RETRIES;

  if (canTriggerS14) {
    return {
      shotId: shotId ?? null,
      alignmentOrigin,
      status: 'failed',
      action: 'trigger_s14_tail_extension',
      deliveryStatus: 'pending_tail_extension',
      issueType: 'missing_dialogue_tail',
      tailSeconds: DEFAULT_S14_TAIL_SECONDS,
      retriesRemaining: MAX_RETRY_EPISODE_RETRIES - Number(retriesUsed),
      remainingDialogue: comparison.remaining,
      comparison,
    };
  }

  const issueType = comparison.reason === 'inserted_negation_detected'
    ? 'inserted_negation'
    : 'dialogue_gap';

  return {
    shotId: shotId ?? null,
    alignmentOrigin,
    status: 'failed',
    action: 'emit_dialogue_gap',
    deliveryStatus: 'delivered_with_gaps',
    issueType,
    tailSeconds: null,
    comparison,
  };
}

/**
 * Generates deterministic deduplication key for `Correction` cards strictly on
 * `(target, time_range, issue_type, subject)`.
 */
export function buildCorrectionCardKey({ target, time_range, issue_type, subject }) {
  if (!target || !issue_type || !subject) {
    throw makeError('correction_key_fields_required', 'target, issue_type, and subject are required for Correction card key');
  }
  const normalizedRange = Array.isArray(time_range)
    ? `${Number(time_range[0] ?? 0).toFixed(3)}-${Number(time_range[1] ?? 0).toFixed(3)}`
    : String(time_range ?? '0.000-0.000');

  const canonical = canonicalizeJcs({
    target: String(target),
    time_range: normalizedRange,
    issue_type: String(issue_type),
    subject: String(subject),
  });
  const digest = crypto.createHash('sha256').update(canonical).digest('hex').slice(0, 16);
  return {
    key: `corr_${digest}`,
    canonical,
    normalizedRange,
  };
}

/**
 * Merges incoming findings into deduplicated `Correction` cards keyed by
 * `(target, time_range, issue_type, subject)`. Re-reviewing updates the existing
 * card cleanly instead of creating duplicates, with zero credit-ledger fields.
 */
export function mergeCorrectionCards(existingCards = [], incomingFindings = []) {
  const byKey = new Map();

  for (const card of existingCards) {
    if (!card?.correctionKey) continue;
    const safety = scanForForbiddenByoOrWalletFields(card);
    if (!safety.valid) {
      throw makeError('forbidden_wallet_field_in_correction', 'Correction card cannot contain credit/wallet fields', 400);
    }
    byKey.set(card.correctionKey, { ...card });
  }

  for (const item of incomingFindings) {
    const safety = scanForForbiddenByoOrWalletFields(item);
    if (!safety.valid) {
      throw makeError('forbidden_wallet_field_in_correction', 'Correction finding cannot contain credit/wallet fields', 400);
    }
    const { key, normalizedRange } = buildCorrectionCardKey({
      target: item.target,
      time_range: item.time_range,
      issue_type: item.issue_type,
      subject: item.subject,
    });

    const prev = byKey.get(key);
    if (prev) {
      byKey.set(key, {
        ...prev,
        severity: item.severity ?? prev.severity ?? 'warning',
        blast_radius: item.blast_radius ?? prev.blast_radius ?? 'shot_only',
        suggested_correction: item.suggested_correction ?? prev.suggested_correction,
        output_sha256: item.output_sha256 ?? prev.output_sha256 ?? null,
        status: item.status ?? 'open',
        revisionCount: (prev.revisionCount || 1) + 1,
      });
    } else {
      byKey.set(key, {
        correctionKey: key,
        target: String(item.target),
        time_range: normalizedRange,
        issue_type: String(item.issue_type),
        subject: String(item.subject),
        severity: item.severity ?? 'warning',
        blast_radius: item.blast_radius ?? 'shot_only',
        suggested_correction: item.suggested_correction ?? {
          operation: 'inspect',
          notes: item.notes ?? 'Manual review requested',
        },
        output_sha256: item.output_sha256 ?? null,
        status: item.status ?? 'open',
        revisionCount: 1,
      });
    }
  }

  return Array.from(byKey.values());
}

/**
 * Builds a 9-dimension `ReviewReceipt` pinned strictly to `(input_fingerprint, output_sha256)`.
 * Never passes on schema validity alone or missing/null output hashes; never carries billing fields.
 */
export function buildNineDimReviewReceipt({
  reviewId,
  targetId,
  inputFingerprintSha256,
  outputSha256,
  evidenceScope = 'local_render',
  dimensions = {},
  existingCorrections = [],
} = {}) {
  if (!reviewId || !targetId) {
    throw makeError('review_identity_required', 'reviewId and targetId are required');
  }
  if (!SHA256_RE.test(String(inputFingerprintSha256 || ''))) {
    throw makeError('invalid_input_fingerprint', 'inputFingerprintSha256 must be a 64-hex SHA-256 digest');
  }
  if (!SHA256_RE.test(String(outputSha256 || ''))) {
    throw makeError('missing_output_sha256', 'ReviewReceipt requires a verified non-null 64-hex outputSha256');
  }

  const safety = scanForForbiddenByoOrWalletFields(dimensions);
  if (!safety.valid) {
    throw makeError('forbidden_wallet_field_in_review', 'Review dimensions must not contain wallet or credit fields', 400);
  }

  const normalizedDimensions = {};
  const incomingCorrections = [];
  let anyFlagged = false;
  let anyNotRun = false;

  for (const dim of REVIEW_DIMENSIONS) {
    const raw = dimensions[dim] ?? (dim === 'identity_state' ? dimensions['identity/state'] : undefined);
    if (!raw || typeof raw !== 'object' || !['passed', 'failed', 'flag', 'inconclusive'].includes(raw.result)) {
      normalizedDimensions[dim] = {
        result: 'not_run',
        notes: raw?.notes ?? 'Dimension not inspected',
      };
      anyNotRun = true;
      continue;
    }

    const res = raw.result; // 'passed' | 'failed' | 'inconclusive'
    normalizedDimensions[dim] = {
      result: res,
      ...(raw.score !== undefined ? { score: Number(raw.score) } : {}),
      ...(raw.notes ? { notes: String(raw.notes) } : {}),
    };

    if (res === 'failed' || res === 'flag' || res === 'inconclusive') {
      anyFlagged = true;
      incomingCorrections.push({
        target: raw.target ?? targetId,
        time_range: raw.time_range ?? '0.000-0.000',
        issue_type: raw.issue_type ?? `${dim}_defect`,
        subject: raw.subject ?? dim,
        severity: res === 'failed' ? 'error' : 'warning',
        blast_radius: raw.blast_radius ?? 'shot_only',
        suggested_correction: raw.suggested_correction ?? {
          operation: 'review_dimension',
          dimension: dim,
          notes: raw.notes ?? `Fix ${dim} issue`,
        },
        output_sha256: outputSha256,
      });
    }
  }

  const outcome = anyFlagged || anyNotRun ? 'flag' : 'pass';
  const perceivableReceipt = buildPerceivableReceipt({
    validationId: `val_review_${reviewId}`,
    evidenceScope,
    inputFingerprintSha256,
    outputSha256,
    dimensions: [
      {
        check: 'nine_dim_media_review',
        result: anyFlagged ? 'failed' : anyNotRun ? 'not_run' : 'passed',
        measuredValue: `${REVIEW_DIMENSIONS.filter((d) => normalizedDimensions[d].result === 'passed').length}/9`,
        notes: outcome === 'pass'
          ? 'All 9 dimensions verified against actual output SHA-256'
          : anyFlagged
            ? 'One or more review dimensions flagged'
            : 'Incomplete 9-dimension coverage (not_run cannot pass)',
      },
    ],
  });

  const corrections = mergeCorrectionCards(existingCorrections, incomingCorrections);

  return {
    contract: 'media.review_receipt/1',
    reviewId,
    targetId,
    input_fingerprint: inputFingerprintSha256,
    output_sha256: outputSha256,
    evidenceScope,
    outcome,
    dimensions: normalizedDimensions,
    perceivableReceipt,
    corrections,
  };
}

/**
 * Builds an immediate `media.delivery/1` payload alongside deduplicated `Correction` cards.
 * Never blocks delivery of ready assets; explicitly surfaces `delivered_with_gaps` when gaps exist.
 */
export function buildImmediateDelivery({
  deliveryId,
  projectId,
  outputWorkspaceId,
  assetIds = [],
  reviewReceipts = [],
  dialogueResults = [],
  existingCorrections = [],
} = {}) {
  const incoming = [];
  let dialogueGapCount = 0;

  for (const r of reviewReceipts) {
    for (const c of r.corrections || []) {
      incoming.push(c);
    }
  }

  for (const d of dialogueResults) {
    if (d.deliveryStatus === 'delivered_with_gaps' || d.action === 'emit_dialogue_gap') {
      dialogueGapCount += 1;
      incoming.push({
        target: d.shotId || 'unknown_shot',
        time_range: d.time_range ?? '0.000-0.000',
        issue_type: d.issueType || 'dialogue_gap',
        subject: d.comparison?.first_missing || 'speech',
        severity: 'error',
        blast_radius: 'shot_only',
        suggested_correction: {
          operation: d.issueType === 'inserted_negation' ? 'regenerate_or_patch_dialogue' : 'extend_or_realign_dialogue',
          missing: d.comparison?.missing ?? [],
        },
      });
    }
  }

  const correctionCards = mergeCorrectionCards(existingCorrections, incoming);
  const hasGaps = dialogueGapCount > 0 || reviewReceipts.some((r) => r.outcome === 'flag');

  const delivery = {
    contract: 'media.delivery/1',
    deliveryId,
    projectId,
    outputWorkspaceId,
    status: hasGaps ? 'delivered_with_gaps' : 'complete',
    assetIds,
    correctionCardKeys: correctionCards.map((c) => c.correctionKey),
    dialogueGapCount,
  };

  const validation = validateContract('media.delivery/1', delivery);
  if (!validation.valid) {
    throw makeError('invalid_delivery_contract', 'Delivery payload failed contract validation', 422, {
      errors: validation.errors,
    });
  }

  return {
    delivery,
    correctionCards,
  };
}
