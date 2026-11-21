import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import sharp from 'sharp';
import {
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';

import {
  applyComicCorrectionLayer,
  contrastRatio,
  inspectComicPage,
} from '../src/v2/assembly/comic-correction.mjs';
import {
  buildComicFlipbookManifest,
  probeMediaFile,
  renderComicFlipbookMp4,
} from '../src/v2/assembly/comic-flipbook.mjs';
import {
  buildDeliverablePdf,
  buildDeliverableZip,
  compileAssemblyRecipe,
  renderVideoRecipeMp4,
  resolveClipAudioPolicy,
} from '../src/v2/assembly/recipe-compiler.mjs';
import {
  buildImmediateDelivery,
  buildNineDimReviewReceipt,
  compareDialogueStrict,
  evaluateDialogueAlignmentS14,
  extractTailSegmentWithFfmpeg,
  measureAudioWaveformOverlapWithFfmpeg,
  mergeCorrectionCards,
} from '../src/v2/validators/perceivable.mjs';

const ENTITY_ALICE = 'ent_01JH8Z9X4K2M3N5P6Q7R8S9T0V';
const ENTITY_BOB = 'ent_01JH8Z9X4K2M3N5P6Q7R8S9T0W';

function sha256Hex(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex');
}

/**
 * Generates a real PCM16 mono WAV buffer containing a sine wave at `freqHz`.
 */
function makeSineWavBuffer({ durationSeconds = 1.5, freqHz = 440, sampleRate = 16000, amplitude = 0.45 } = {}) {
  const numSamples = Math.max(1, Math.round(durationSeconds * sampleRate));
  const dataSize = numSamples * 2;
  const buf = Buffer.alloc(44 + dataSize);
  buf.write('RIFF', 0, 'ascii');
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write('WAVE', 8, 'ascii');
  buf.write('fmt ', 12, 'ascii');
  buf.writeUInt32LE(16, 16); // PCM chunk size
  buf.writeUInt16LE(1, 20); // PCM format
  buf.writeUInt16LE(1, 22); // mono
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write('data', 36, 'ascii');
  buf.writeUInt32LE(dataSize, 40);

  for (let i = 0; i < numSamples; i += 1) {
    const sample = Math.sin((2 * Math.PI * freqHz * i) / sampleRate) * amplitude;
    buf.writeInt16LE(Math.round(sample * 32767), 44 + i * 2);
  }
  return buf;
}

/**
 * Generates a real playable MP4 buffer using local `ffmpeg` with solid color video
 * and a sine-wave audio track.
 */
async function makeTestMp4Buffer({
  durationSeconds = 2.0,
  color = '0x224466',
  freqHz = 440,
  width = 320,
  height = 180,
  silent = false,
} = {}) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-test-clip-'));
  try {
    const outPath = path.join(dir, 'clip.mp4');
    const audioInput = silent
      ? `anullsrc=r=48000:cl=stereo:d=${durationSeconds}`
      : `sine=frequency=${freqHz}:sample_rate=48000:duration=${durationSeconds}`;
    const res = spawnSync(
      process.env.FFMPEG_PATH || 'ffmpeg',
      [
        '-hide_banner',
        '-loglevel',
        'error',
        '-f',
        'lavfi',
        '-i',
        `color=c=${color}:s=${width}x${height}:r=24:d=${durationSeconds}`,
        '-f',
        'lavfi',
        '-i',
        audioInput,
        '-c:v',
        'libx264',
        '-preset',
        'ultrafast',
        '-pix_fmt',
        'yuv420p',
        '-c:a',
        'aac',
        '-b:a',
        '96k',
        '-t',
        String(durationSeconds),
        '-y',
        outPath,
      ],
      { encoding: 'utf8' },
    );
    assert.equal(res.status, 0, `ffmpeg fixture failed: ${res.stderr}`);
    return await fs.readFile(outPath);
  } finally {
    await fs.rm(dir, { recursive: true, force: true });
  }
}

/**
 * Creates a real 2:3 comic page PNG via `sharp` with artwork background,
 * a cream speech balloon containing garbled center scribbles, and a dark navy caption box.
 */
async function makeSyntheticComicPagePng({ width = 400, height = 600, bgColor = '#335577' } = {}) {
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">
      <rect x="0" y="0" width="${width}" height="${height}" fill="${bgColor}" />
      <circle cx="200" cy="360" r="90" fill="#dd8844" />
      <!-- Speech balloon 1: cream background with garbled pixels in center -->
      <rect x="30" y="30" width="240" height="100" rx="18" ry="18" fill="#fff8e7" stroke="#111111" stroke-width="2" />
      <text x="150" y="88" font-family="Arial" font-size="16" text-anchor="middle" fill="#cc2222">G#RBL3D</text>
      <!-- Caption box 2: dark navy background -->
      <rect x="40" y="470" width="320" height="80" rx="4" ry="4" fill="#1a233a" />
      <text x="200" y="516" font-family="Arial" font-size="14" text-anchor="middle" fill="#25304d">faint text</text>
    </svg>
  `;
  return sharp(Buffer.from(svg, 'utf8')).png().toBuffer();
}

describe('morpheus-media v2 comic assembly, multi-medium recipes & perceivable checks', () => {
  it('1. Graphical Comic Normalization & Correction Layer composites crisp SVG lettering via sharp without regenerating art', async () => {
    const cleanArtBytes = await makeSyntheticComicPagePng();
    const cleanSnapshot = Buffer.from(cleanArtBytes);

    const inspection = inspectComicPage({
      expectedDialogues: [
        {
          balloon_id: 'b1',
          balloon_bbox: { x: 34, y: 34, width: 232, height: 92, unit: 'px' },
          text: 'Stop right there! Check the vault.',
          balloon_type: 'speech',
          reading_order: 0,
          speaker_entity_id: ENTITY_ALICE,
          font_spec: { family: 'Arial', size_px: 34, color: '#111111' }, // intentionally oversized to trigger multi-turn shrink
        },
        {
          balloon_id: 'b2',
          balloon_bbox: { x: 44, y: 474, width: 312, height: 72, unit: 'px' },
          text: 'MEANWHILE, AT MIDNIGHT...',
          balloon_type: 'caption',
          reading_order: 1,
          infill_mode: 'sampled_background',
          font_spec: { family: 'Arial', size_px: 16, color: '#222b44' }, // intentionally low contrast on #1a233a!
        },
      ],
      ocrObservations: [
        { balloon_id: 'b1', text: 'G#RBL3D' },
        { balloon_id: 'b2', text: 'MEANWHILE, AT MIDNIGHT...', contrast_ratio: 1.4 },
      ],
    });

    assert.equal(inspection.needsCorrection, true);
    assert.equal(inspection.defectCount, 2);
    assert.equal(inspection.findings[0].defect_type, 'garbled_text');
    assert.equal(inspection.findings[1].defect_type, 'low_contrast');

    let externalCalls = 0;
    const result = await applyComicCorrectionLayer({
      imageBytes: cleanArtBytes,
      projectId: 'proj_comic_1',
      outputWorkspaceId: 'ws_comic_1',
      pageShotId: 'page_01',
      findings: inspection.findings,
      maxIterations: 3,
      inspectAfterRender: async ({ iteration, patches }) => {
        externalCalls += 1;
        // Simulate vision/OCR check flagging oversize font on turn 1, passing on turn 2
        if (iteration === 1 && patches[0].font_spec.size_px > 18) {
          return {
            passed: false,
            adjustments: [{ patch_id: patches[0].patch_id, reason: 'text_overflow', suggested_size_px: 16 }],
          };
        }
        return { passed: true, adjustments: [] };
      },
    });

    // Clean original Buffer never mutated
    assert.equal(Buffer.compare(cleanArtBytes, cleanSnapshot), 0);
    assert.notEqual(result.compositedSha256, result.cleanArtSha256);
    assert.equal(result.iterations, 2);
    assert.equal(externalCalls, 2);
    assert.equal(result.width, 400);
    assert.equal(result.height, 600);

    // Every patch passes closed media.comic_balloon_patch/1 schema
    assert.equal(result.patches.length, 2);
    for (const p of result.patches) {
      const check = validateContract('media.comic_balloon_patch/1', p);
      assert.equal(check.valid, true, JSON.stringify(check.errors));
      assert.equal(p.contrast_ok, true);
    }

    // Low-contrast navy caption automatically upgraded text color to crisp white
    assert.equal(result.patches[1].font_spec.color, '#ffffff');
    assert.ok(contrastRatio('#ffffff', '#1a233a') >= 10);

    // Artwork outside balloon bounding boxes remained 100% untouched
    const lastHist = result.inspectionHistory.at(-1);
    assert.equal(lastHist.pixelInspection.outsideChangedPixels, 0);
    assert.equal(lastHist.pixelInspection.passed, true);
    assert.ok(lastHist.pixelInspection.boxReports.every((b) => b.inkPixels > 20));
    assert.equal(result.perceivableReceipt.status, 'passed');

    // Also verify edited_dialogue with normalized balloon_bbox coordinates
    const editedRes = await applyComicCorrectionLayer({
      imageBytes: cleanArtBytes,
      projectId: 'proj_comic_1',
      outputWorkspaceId: 'ws_comic_1',
      pageShotId: 'page_01',
      findings: [
        {
          patch_id: 'patch_edit_norm',
          defect_type: 'edited_dialogue',
          balloon_bbox: { x: 0.085, y: 0.056, width: 0.58, height: 0.153, unit: 'normalized' },
          target_text: 'Hold it right there!',
          balloon_type: 'speech',
        },
      ],
    });
    assert.equal(editedRes.patches[0].patch_mode, 'text_edit');
    assert.equal(editedRes.perceivableReceipt.status, 'passed');
  });

  it('2. Animated Voiced Comic Flipbook Engine exports a real playable 2:3 MP4 via local ffmpeg & verifies streams via ffprobe', async () => {
    const page1Bytes = await makeSyntheticComicPagePng({ width: 480, height: 720, bgColor: '#224466' });
    const page2Bytes = await makeSyntheticComicPagePng({ width: 480, height: 720, bgColor: '#663344' });
    const wav1 = makeSineWavBuffer({ durationSeconds: 1.2, freqHz: 440 });
    const wav2 = makeSineWavBuffer({ durationSeconds: 1.4, freqHz: 587 });

    const rendered = await renderComicFlipbookMp4({
      flipbookId: 'flip_01',
      projectId: 'proj_comic_1',
      outputWorkspaceId: 'ws_comic_1',
      presentationPlanRevision: 2,
      timeAnchorMode: 'audio_first_tts',
      width: 480,
      height: 720,
      fps: 24,
      panMode: 'subtle_pan',
      pages: [
        {
          page_shot_id: 'page_01',
          page_number: 1,
          tp_span: ['tp_0001', 'tp_0002'],
          duration_seconds: 2.0,
          clean_art_asset_id: 'ast_p1_clean',
          composited_asset_id: 'ast_p1_comp',
          balloon_patch_ids: ['patch_1'],
          audio_anchor_asset_id: 'ast_tts_1',
          imageBytes: page1Bytes,
          audio_segments: [
            {
              segment_id: 'seg_1',
              start_seconds: 0.2,
              end_seconds: 1.4,
              speaker_entity_id: ENTITY_ALICE,
              audio_asset_id: 'ast_tts_1',
              text: 'Stop right there!',
              audioBytes: wav1,
            },
          ],
        },
        {
          page_shot_id: 'page_02',
          page_number: 2,
          tp_span: ['tp_0003', 'tp_0003'],
          duration_seconds: 2.0,
          clean_art_asset_id: 'ast_p2_clean',
          composited_asset_id: 'ast_p2_comp',
          balloon_patch_ids: [],
          audio_anchor_asset_id: 'ast_tts_2',
          imageBytes: page2Bytes,
          audio_segments: [
            {
              segment_id: 'seg_2',
              start_seconds: 0.3,
              end_seconds: 1.7,
              speaker_entity_id: ENTITY_BOB,
              audio_asset_id: 'ast_tts_2',
              text: 'Too late.',
              audioBytes: wav2,
            },
          ],
        },
      ],
    });

    const contractCheck = validateContract('media.comic_flipbook/1', rendered.manifest);
    assert.equal(contractCheck.valid, true, JSON.stringify(contractCheck.errors));
    assert.equal(rendered.manifest.total_duration_seconds, 4.0);
    assert.equal(rendered.studioCues[1].page_start_seconds, 2.0);
    assert.equal(rendered.studioCues[1].segments[0].global_start_seconds, 2.3);

    // Verify real MP4 bytes & decoded streams via ffprobe
    assert.ok(rendered.mp4Bytes.length > 5000);
    assert.equal(rendered.mp4Bytes.subarray(4, 8).toString('ascii'), 'ftyp');

    const tmpMp4 = path.join(os.tmpdir(), `verify-flip-${Date.now()}.mp4`);
    await fs.writeFile(tmpMp4, rendered.mp4Bytes);
    try {
      const probed = await probeMediaFile(tmpMp4);
      const video = probed.streams.find((s) => s.codec_type === 'video');
      const audio = probed.streams.find((s) => s.codec_type === 'audio');
      assert.equal(video.codec_name, 'h264');
      assert.equal(video.width, 480);
      assert.equal(video.height, 720);
      assert.equal(video.pix_fmt, 'yuv420p');
      assert.equal(audio.codec_name, 'aac');
      assert.ok(Math.abs(Number(probed.format.duration) - 4.0) <= 0.2);
    } finally {
      await fs.rm(tmpMp4, { force: true });
    }

    assert.equal(rendered.perceivableReceipt.status, 'passed');

    // Misaligned cue overflowing page duration fails cleanly
    assert.throws(
      () =>
        buildComicFlipbookManifest({
          flipbookId: 'flip_bad',
          projectId: 'proj_comic_1',
          outputWorkspaceId: 'ws_comic_1',
          pages: [
            {
              page_shot_id: 'page_01',
              duration_seconds: 1.5,
              clean_art_asset_id: 'ast_1',
              composited_asset_id: 'ast_1',
              audio_segments: [
                { segment_id: 's1', start_seconds: 0.5, end_seconds: 2.5, audio_asset_id: 'ast_a' },
              ],
            },
          ],
        }),
      (err) => err.code === 'flipbook_audio_cue_mismatch',
    );
  });

  it('3. Multi-medium recipe-compiler covers comic_book, storyboard, film_cut, trailer (30s/90-120s/VO/spoiler), and muted music_video', async () => {
    // 3a. Comic book PDF & ZIP exports
    const comicCompiled = compileAssemblyRecipe({
      projectId: 'proj_1',
      outputWorkspaceId: 'ws_comic',
      medium: 'comic_book',
      comicPages: [
        { page_shot_id: 'pg_1', durationSeconds: 3, compositedAssetId: 'ast_pg1' },
        { page_shot_id: 'pg_2', durationSeconds: 3, compositedAssetId: 'ast_pg2' },
      ],
    });
    assert.equal(comicCompiled.dimensions.aspectRatio, '2:3');
    const pageImg = await makeSyntheticComicPagePng({ width: 300, height: 450 });
    const pdfBuf = await buildDeliverablePdf([{ itemId: 'pg_1', bytes: pageImg }]);
    assert.equal(pdfBuf.subarray(0, 8).toString('latin1'), '%PDF-1.4');
    const zipBuf = await buildDeliverableZip([{ itemId: 'pg_1', bytes: pageImg }]);
    assert.equal(zipBuf.readUInt32LE(0), 0x04034b50);

    // 3b. Standalone storyboard rejects comic balloons
    const sbCompiled = compileAssemblyRecipe({
      projectId: 'proj_1',
      outputWorkspaceId: 'ws_sb',
      medium: 'storyboard',
      storyboardStills: [
        { itemId: 'sb_1', startSeconds: 0, endSeconds: 3, assetId: 'ast_sb1' },
      ],
    });
    assert.equal(sbCompiled.mediumMetadata.zeroComicBalloons, true);
    assert.throws(
      () =>
        compileAssemblyRecipe({
          projectId: 'proj_1',
          outputWorkspaceId: 'ws_sb',
          medium: 'storyboard',
          storyboardStills: [{ itemId: 'sb_1', startSeconds: 0, endSeconds: 3, assetId: 'ast_sb1' }],
          comicOverlays: [{ patch_id: 'p1', assetId: 'ast_p1' }],
        }),
      (err) => err.code === 'storyboard_comic_overlay_forbidden',
    );

    // 3c. film_cut keeps native speech even with sound_effect; rejects gaps; renders real MP4
    const sfxPolicy = resolveClipAudioPolicy({
      medium: 'film_cut',
      hasMasterVoiceTrack: false,
      soundEffects: [{ itemId: 'sfx_1', startSeconds: 0.2, endSeconds: 1.0, assetId: 'ast_sfx' }],
    });
    assert.equal(sfxPolicy.muteClipAudio, false);
    assert.equal(sfxPolicy.keepNativeClipSpeech, true);
    assert.equal(sfxPolicy.preserveSpeechWithSfx, true);

    const filmClip = await makeTestMp4Buffer({ durationSeconds: 1.2, color: '0x224466', freqHz: 392 });
    const filmSfx = makeSineWavBuffer({ durationSeconds: 0.5, freqHz: 784, amplitude: 0.2 });
    const filmCompiled = compileAssemblyRecipe({
      projectId: 'proj_1',
      outputWorkspaceId: 'ws_film',
      medium: 'film_cut',
      shots: [{ itemId: 's1', startSeconds: 0, endSeconds: 1.2, assetId: 'a1' }],
      soundEffects: [{ itemId: 'sfx_1', startSeconds: 0.2, endSeconds: 0.7, assetId: 'ast_sfx' }],
    });
    const filmRendered = await renderVideoRecipeMp4({
      compiled: filmCompiled,
      clipAssetsByItemId: new Map([['s1', { bytes: filmClip }]]),
      sfxAssetsByItemId: new Map([['sfx_1', { bytes: filmSfx }]]),
    });
    assert.equal(filmRendered.plan.keepNativeClipSpeech, true);
    assert.equal(filmRendered.perceivableReceipt.status, 'passed');

    assert.throws(
      () =>
        compileAssemblyRecipe({
          projectId: 'proj_1',
          outputWorkspaceId: 'ws_film',
          medium: 'film_cut',
          shots: [
            { itemId: 's1', startSeconds: 0, endSeconds: 2, assetId: 'a1' },
            { itemId: 's2', startSeconds: 2.5, endSeconds: 4, assetId: 'a2' }, // 0.5s gap!
          ],
        }),
      (err) => err.code === 'non_contiguous_timeline',
    );

    // 3d. Independent trailer: 30s teaser + 90-120s default + spoiler gate + closed-mouth VO spans
    const trailer30 = compileAssemblyRecipe({
      projectId: 'proj_1',
      outputWorkspaceId: 'ws_tr30',
      medium: 'trailer',
      trailerPreset: '30s_teaser',
      spoilerCutoffTp: 'tp_0010',
      shots: [
        { itemId: 'tr_1', medium: 'trailer', tpId: 'tp_0002', startSeconds: 0, endSeconds: 15, assetId: 'ast_t1' },
        { itemId: 'tr_2', medium: 'trailer', tpId: 'tp_0008', startSeconds: 15, endSeconds: 30, assetId: 'ast_t2' },
      ],
      voiceLines: [
        { itemId: 'vo_1', startSeconds: 16, endSeconds: 22, assetId: 'ast_vo1' },
      ],
    });
    assert.equal(trailer30.mediumMetadata.closedMouthVoShotIds.includes('tr_2'), true);
    assert.equal(trailer30.mediumMetadata.closedMouthVoShotIds.includes('tr_1'), false);

    const trailerDefault = compileAssemblyRecipe({
      projectId: 'proj_1',
      outputWorkspaceId: 'ws_tr100',
      medium: 'trailer',
      trailerPreset: '90_120s',
      shots: [
        { itemId: 'tr_1', medium: 'trailer', startSeconds: 0, endSeconds: 50, assetId: 'ast_t1' },
        { itemId: 'tr_2', medium: 'trailer', startSeconds: 50, endSeconds: 100, assetId: 'ast_t2' },
      ],
    });
    assert.equal(trailerDefault.mediumMetadata.trailerPreset, '90_120s');

    assert.throws(
      () =>
        compileAssemblyRecipe({
          projectId: 'proj_1',
          outputWorkspaceId: 'ws_tr_spoil',
          medium: 'trailer',
          trailerPreset: '30s_teaser',
          spoilerCutoffTp: 'tp_0010',
          shots: [
            { itemId: 'tr_1', medium: 'trailer', tpId: 'tp_0025', startSeconds: 0, endSeconds: 30, assetId: 'ast_t1' },
          ],
        }),
      (err) => err.code === 'trailer_spoiler_gate_blocked',
    );

    // 3e. Muted music_video (9:16) with vocals mode/facing + sound_effect + real FFmpeg render
    const clipMp4 = await makeTestMp4Buffer({ durationSeconds: 1.5, color: '0x336699', freqHz: 330 });
    const masterWav = makeSineWavBuffer({ durationSeconds: 1.5, freqHz: 523 });
    const sfxWav = makeSineWavBuffer({ durationSeconds: 0.6, freqHz: 880, amplitude: 0.25 });

    const mvCompiled = compileAssemblyRecipe({
      projectId: 'proj_1',
      outputWorkspaceId: 'ws_mv',
      medium: 'music_video',
      aspectRatio: '9:16',
      audioMaster: { itemId: 'master_1', assetId: 'ast_master', startSeconds: 0, endSeconds: 1.5 },
      shots: [
        {
          itemId: 'mv_shot_1',
          startSeconds: 0,
          endSeconds: 1.5,
          assetId: 'ast_mv1',
          muted: true,
          vocals: [
            { performer: 'Alice', lines: 'Run through the night', mode: 'lip_sync', facing: 'to_camera' },
          ],
        },
      ],
      soundEffects: [
        { itemId: 'sfx_thunder', startSeconds: 0.4, endSeconds: 1.0, assetId: 'ast_sfx1' },
      ],
    });
    assert.equal(mvCompiled.dimensions.aspectRatio, '9:16');
    assert.equal(mvCompiled.audioPolicy.muteClipAudio, true);

    const mvRendered = await renderVideoRecipeMp4({
      compiled: mvCompiled,
      clipAssetsByItemId: new Map([['mv_shot_1', { bytes: clipMp4 }]]),
      audioMasterBytes: masterWav,
      sfxAssetsByItemId: new Map([['sfx_thunder', { bytes: sfxWav }]]),
    });
    assert.ok(mvRendered.mp4Bytes.length > 2000);
    assert.equal(mvRendered.perceivableReceipt.status, 'passed');

    const tmpMv = path.join(os.tmpdir(), `verify-mv-${Date.now()}.mp4`);
    await fs.writeFile(tmpMv, mvRendered.mp4Bytes);
    try {
      const probed = await probeMediaFile(tmpMv);
      const video = probed.streams.find((s) => s.codec_type === 'video');
      assert.equal(video.width, 720);
      assert.equal(video.height, 1280);
    } finally {
      await fs.rm(tmpMv, { force: true });
    }
  });

  it('4. S-14 strict Whisper comparator catches inserted negations, homophones, middle vs tail gaps, and verifies real FFmpeg waveform overlap', async () => {
    // Inserted negation MUST fail cleanly!
    const negRes = compareDialogueStrict('do not go through that door', [
      { time_point: 'tp_0001', lines: ['do go through that door'] },
    ]);
    assert.equal(negRes.complete, false);
    assert.equal(negRes.status, 'failed');
    assert.equal(negRes.reason, 'inserted_negation_detected');
    assert.equal(negRes.insertedNegation, 'not');
    assert.equal(negRes.missingPosition, 'negation_flip');

    // Contraction negation flip ("don't go" vs "do go") also caught
    const contrRes = compareDialogueStrict("don't go now", [
      { time_point: 'tp_0001', lines: ['do go now'] },
    ]);
    assert.equal(contrRes.complete, false);
    assert.equal(contrRes.reason, 'inserted_negation_detected');

    // Homophone marks inconclusive, never passed
    const homoRes = compareDialogueStrict('she went their yesterday', [
      { time_point: 'tp_0001', lines: ['she went there yesterday'] },
    ]);
    assert.equal(homoRes.status, 'inconclusive');
    assert.equal(homoRes.reason, 'homophone_ambiguous');

    // Middle omission emits dialogue_gap immediately (NO tail extension)
    const midEval = evaluateDialogueAlignmentS14({
      shotId: 'shot_mid',
      transcript: 'we must leave at dawn',
      timePoints: [
        { time_point: 'tp_0001', lines: ['open the iron gate'] },
        { time_point: 'tp_0002', lines: ['we must leave at dawn'] },
      ],
      retriesUsed: 0,
      alignmentOrigin: 'measured_asr',
    });
    assert.equal(midEval.action, 'emit_dialogue_gap');
    assert.equal(midEval.deliveryStatus, 'delivered_with_gaps');
    assert.equal(midEval.issueType, 'dialogue_gap');

    // Tail omission triggers S-14 3.0s extension within shared 2-retry cap
    const tailEval = evaluateDialogueAlignmentS14({
      shotId: 'shot_tail',
      transcript: 'open the iron gate we must',
      timePoints: [
        { time_point: 'tp_0001', lines: ['open the iron gate'] },
        { time_point: 'tp_0002', lines: ['we must leave at dawn'] },
      ],
      retriesUsed: 1,
      alignmentOrigin: 'measured_asr',
    });
    assert.equal(tailEval.action, 'trigger_s14_tail_extension');
    assert.equal(tailEval.tailSeconds, 3.0);
    assert.equal(tailEval.retriesRemaining, 1);

    // Exhausted retry cap (retriesUsed === 2) stops extending and emits dialogue_gap
    const capEval = evaluateDialogueAlignmentS14({
      shotId: 'shot_tail',
      transcript: 'open the iron gate we must',
      timePoints: [
        { time_point: 'tp_0001', lines: ['open the iron gate'] },
        { time_point: 'tp_0002', lines: ['we must leave at dawn'] },
      ],
      retriesUsed: 2,
      alignmentOrigin: 'measured_asr',
    });
    assert.equal(capEval.action, 'emit_dialogue_gap');
    assert.equal(capEval.deliveryStatus, 'delivered_with_gaps');

    // Estimated timing never equates to measured ASR
    const estEval = evaluateDialogueAlignmentS14({
      shotId: 'shot_est',
      transcript: 'open the iron gate',
      timePoints: [{ time_point: 'tp_0001', lines: ['open the iron gate'] }],
      alignmentOrigin: 'estimated',
    });
    assert.equal(estEval.status, 'inconclusive');
    assert.equal(estEval.action, 'require_measured_asr');

    // Real FFmpeg 3.0s tail extraction & waveform overlap verification
    const baseClip = await makeTestMp4Buffer({ durationSeconds: 4.2, freqHz: 440 });
    const extracted = await extractTailSegmentWithFfmpeg(baseClip, { tailSeconds: 3.0 });
    assert.ok(extracted.tailDurationSeconds >= 2.7 && extracted.tailDurationSeconds <= 3.3);

    const overlapGood = await measureAudioWaveformOverlapWithFfmpeg(baseClip, extracted.tailBytes, {
      windowSeconds: 1.0,
    });
    assert.equal(overlapGood.overlapVerified, true);
    assert.ok(overlapGood.correlation >= 0.65, `Expected high waveform correlation, got ${overlapGood.correlation}`);

    const silentExt = await makeTestMp4Buffer({ durationSeconds: 2.0, silent: true });
    const overlapSilent = await measureAudioWaveformOverlapWithFfmpeg(baseClip, silentExt, {
      windowSeconds: 1.0,
    });
    assert.equal(overlapSilent.overlapVerified, false);
    assert.equal(overlapSilent.isSilentExtension, true);
  });

  it('5. 9-dim ReviewReceipt pins (input_fingerprint, output_sha256), never passes not_run/missing hash, and deduplicates Correction cards cleanly', () => {
    const inputFp = sha256Hex(Buffer.from('shot_packet_input_v1'));
    const outputSha = sha256Hex(Buffer.from('rendered_video_output_v1'));

    // Missing output_sha256 throws cleanly
    assert.throws(
      () =>
        buildNineDimReviewReceipt({
          reviewId: 'rev_bad',
          targetId: 'shot_01',
          inputFingerprintSha256: inputFp,
          outputSha256: null,
        }),
      (err) => err.code === 'missing_output_sha256',
    );

    // Partial dimensions (not_run) cannot pass
    const partialReview = buildNineDimReviewReceipt({
      reviewId: 'rev_partial',
      targetId: 'shot_01',
      inputFingerprintSha256: inputFp,
      outputSha256: outputSha,
      dimensions: {
        structure: { result: 'passed' },
        identity_state: { result: 'passed' },
      },
    });
    assert.equal(partialReview.outcome, 'flag');
    assert.equal(partialReview.perceivableReceipt.status, 'not_run');

    // Flagged speech dimension produces Correction card; re-review updates in place without duplicate
    const allNineWithFlag = {
      structure: { result: 'passed' },
      identity_state: { result: 'passed' },
      blocking: { result: 'passed' },
      acting: { result: 'passed' },
      style: { result: 'passed' },
      speech: {
        result: 'failed',
        time_range: '1.200-3.400',
        issue_type: 'dialogue_gap',
        subject: 'tp_0002',
        notes: 'Final word clipped',
        suggested_correction: { operation: 'extend_tail', seconds: 3.0 },
      },
      composition: { result: 'passed' },
      continuity: { result: 'passed' },
      technical_quality: { result: 'passed' },
    };

    const review1 = buildNineDimReviewReceipt({
      reviewId: 'rev_1',
      targetId: 'shot_01',
      inputFingerprintSha256: inputFp,
      outputSha256: outputSha,
      dimensions: allNineWithFlag,
    });
    assert.equal(review1.outcome, 'flag');
    assert.equal(review1.corrections.length, 1);
    assert.equal(review1.corrections[0].revisionCount, 1);

    const review2 = buildNineDimReviewReceipt({
      reviewId: 'rev_2',
      targetId: 'shot_01',
      inputFingerprintSha256: inputFp,
      outputSha256: sha256Hex(Buffer.from('rendered_video_output_v2')),
      dimensions: allNineWithFlag,
      existingCorrections: review1.corrections,
    });
    // Same (target, time_range, issue_type, subject) deduplicated to 1 card with revisionCount=2
    assert.equal(review2.corrections.length, 1);
    assert.equal(review2.corrections[0].correctionKey, review1.corrections[0].correctionKey);
    assert.equal(review2.corrections[0].revisionCount, 2);

    // Immediate delivery surfaces delivered_with_gaps and zero billing/wallet fields
    const { delivery, correctionCards } = buildImmediateDelivery({
      deliveryId: 'del_01',
      projectId: 'proj_1',
      outputWorkspaceId: 'ws_1',
      assetIds: ['ast_shot_01'],
      reviewReceipts: [review2],
      dialogueResults: [
        {
          shotId: 'shot_01',
          time_range: '1.200-3.400',
          issueType: 'dialogue_gap',
          deliveryStatus: 'delivered_with_gaps',
          action: 'emit_dialogue_gap',
          comparison: { first_missing: 'tp_0002', missing: ['tp_0002'] },
        },
      ],
    });

    assert.equal(delivery.status, 'delivered_with_gaps');
    assert.equal(delivery.dialogueGapCount, 1);
    assert.equal(correctionCards.length, 1);
    assert.equal(scanForForbiddenByoOrWalletFields(delivery).valid, true);
    assert.equal(scanForForbiddenByoOrWalletFields(correctionCards).valid, true);
    assert.equal(scanForForbiddenByoOrWalletFields(review2).valid, true);

    // Passing all 9 dimensions yields pass
    const cleanReview = buildNineDimReviewReceipt({
      reviewId: 'rev_clean',
      targetId: 'shot_02',
      inputFingerprintSha256: inputFp,
      outputSha256: outputSha,
      dimensions: {
        ...allNineWithFlag,
        speech: { result: 'passed' },
      },
    });
    assert.equal(cleanReview.outcome, 'pass');
    assert.equal(cleanReview.perceivableReceipt.status, 'passed');

    // Merge sanity check
    const merged = mergeCorrectionCards(correctionCards, []);
    assert.equal(merged.length, 1);
  });
});
