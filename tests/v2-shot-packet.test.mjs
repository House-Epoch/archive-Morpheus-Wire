import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import sharp from 'sharp';

import {
  validateContract,
  validateFiveGroupSlotOrder,
  validatePromptTextClean,
} from '@morpheus/contracts';
import { createLocalParityFsAssetStore } from '../src/v2/asset-store.mjs';
import {
  BLOCKING_STILL_BANNER_TEXT,
  CONTINUITY_BANNER_TEXT,
  DEFAULT_STYLE_BANNER_TEXT,
  PREVIS_VIDEO_BANNER_TEXT,
  STYLE_BANNER_SUBTEXT,
  STYLE_SHEET_ENVIRONMENTS,
  STYLE_SHEET_LIGHTING,
  buildLocationPreset,
  buildStyleSheetPreset,
  createDeliveryDerivative,
  normalizeOrientedCanvas,
  restampOnEntityRename,
  sha256Hex,
  stampIdentityLabel,
  stampPrevisVideoBanner,
  stampStyleExclusionBanner,
  verifyScaledLabelLegibility,
} from '../src/v2/references/exif-and-stapling.mjs';
import {
  AUDIO_MASTER_TIMING_PROMPT,
  COMIC_PAGE_PRESET_PROMPT,
  CONTINUITY_CONTINUE_PROMPT,
  SEVEN_PART_SHOT_ORDER,
  STORYBOARD_FRAME_DECOUPLING_PROMPT,
  VIDEO_PERFORMANCE_DECOUPLING_PROMPT,
  buildOrderedReferenceSlots,
  buildSevenPartShotPrompt,
  compileShotPacket,
  computeStyleDigest,
  materializeShotRequest,
  normalizeShotMethod,
  organizeStyleEntitySets,
  resolveShotTimeAnchors,
  validateSevenPartShotPrompt,
  validateSpatialPrevisGrounding,
} from '../src/v2/shot-packet/compiler.mjs';

const ENT_MAYA = 'ent_01JABCDEFGHJKMNPQRSTVWXYZ1';
const ENT_PROP = 'ent_01JABCDEFGHJKMNPQRSTVWXYZ2';
const ENT_LOC = 'ent_01JABCDEFGHJKMNPQRSTVWXYZ3';

/**
 * Creates a real JPEG fixture whose stored raw dimensions are `rawWidth x rawHeight`,
 * stamped with EXIF orientation `orientation` (`1..8`), and places a bright marker square
 * in the raw corner that maps to the **visual top-right** after EXIF transform.
 */
async function makeOrientedJpegFixture({ rawWidth = 800, rawHeight = 400, orientation = 6 }) {
  // Visual top-right corner in raw stored coordinates before orientation transform:
  // - 1: top-right (raw x=W-60, y=0)
  // - 2: flip-X -> visual top-right is raw top-left (x=0, y=0)
  // - 3: 180 -> visual top-right is raw bottom-left (x=0, y=H-60)
  // - 4: flip-Y -> visual top-right is raw bottom-right (x=W-60, y=H-60)
  // - 5: transpose -> visual top-right is raw bottom-left (x=0, y=H-60)
  // - 6: 90 CW -> visual top-right is raw top-left (x=0, y=0)
  // - 7: transverse -> visual top-right is raw top-right (x=W-60, y=0)
  // - 8: 90 CCW (270 CW) -> visual top-right is raw bottom-right (x=W-60, y=H-60)
  const markerSize = 40;
  let markerLeft = rawWidth - markerSize;
  let markerTop = 0;
  if (orientation === 2 || orientation === 6) {
    markerLeft = 0;
    markerTop = 0;
  } else if (orientation === 3 || orientation === 5) {
    markerLeft = 0;
    markerTop = rawHeight - markerSize;
  } else if (orientation === 4 || orientation === 8) {
    markerLeft = rawWidth - markerSize;
    markerTop = rawHeight - markerSize;
  }

  const markerSvg = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${markerSize}" height="${markerSize}">` +
      `<rect width="100%" height="100%" fill="#00ff44"/></svg>`,
  );

  return sharp({
    create: {
      width: rawWidth,
      height: rawHeight,
      channels: 3,
      background: '#224488',
    },
  })
    .composite([{ input: markerSvg, left: markerLeft, top: markerTop }])
    .withMetadata({ orientation })
    .jpeg({ quality: 98 })
    .toBuffer();
}

async function readPixelRgb(pngBytes, x, y) {
  const { data, info } = await sharp(pngBytes).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  const idx = (y * info.width + x) * info.channels;
  return { r: data[idx], g: data[idx + 1], b: data[idx + 2], a: data[idx + 3] };
}

function makeCleanRefSlot({
  role,
  assetId,
  seed,
  displayLabel,
  exifOrientation = 1,
  actorFree,
}) {
  return {
    role,
    assetId,
    cleanOriginalSha256: sha256Hex(`${seed}:clean`),
    derivativeSha256: sha256Hex(`${seed}:deriv`),
    exifOrientation,
    displayLabel,
    url: `https://assets.local/${assetId}.png`,
    ...(actorFree !== undefined ? { actorFree } : {}),
  };
}

function makePassingSpatialCheckReport({ subjectInFramePct = 88, deadFrames = 0 } = {}) {
  return {
    ok: true,
    passed: true,
    static: { passed: true },
    sampled_state: { passed: true },
    rendered: { passed: true, hasEvidence: true, frameCount: 48, subjectInFramePct, deadFrames },
    subjectInFramePct,
    deadFrames,
  };
}

describe('v2 EXIF-1 Normalization & Stapling (S-03, D9, T30)', () => {
  it('normalizes EXIF orientations 1..8 to canonical EXIF 1 with accurate visual top-right pixel placement', async () => {
    for (const orientation of [1, 2, 3, 4, 5, 6, 7, 8]) {
      const fixture = await makeOrientedJpegFixture({ rawWidth: 800, rawHeight: 400, orientation });
      const inMeta = await sharp(fixture).metadata();
      assert.equal(inMeta.orientation, orientation);

      const norm = await normalizeOrientedCanvas(fixture);
      assert.equal(norm.orientation, 1);
      assert.equal(norm.originalOrientation, orientation);

      const expectedW = [5, 6, 7, 8].includes(orientation) ? 400 : 800;
      const expectedH = [5, 6, 7, 8].includes(orientation) ? 800 : 400;
      assert.equal(norm.width, expectedW, `width mismatch for EXIF ${orientation}`);
      assert.equal(norm.height, expectedH, `height mismatch for EXIF ${orientation}`);

      const outMeta = await sharp(norm.bytes).metadata();
      assert.equal(outMeta.orientation, 1);
      assert.equal(outMeta.width, expectedW);
      assert.equal(outMeta.height, expectedH);

      // Verify green marker landed in the visual top-right corner after EXIF normalization
      const px = await readPixelRgb(norm.bytes, expectedW - 15, 15);
      assert.ok(px.g > 200 && px.r < 60 && px.b < 100, `Expected green marker at visual top-right for EXIF ${orientation}, got ${JSON.stringify(px)}`);
    }
  });

  it('stamps top-right identity labels cleanly inside EXIF-6 and EXIF-8 portrait canvases without clipping (S-03)', async () => {
    for (const orientation of [6, 8]) {
      const portraitRaw = await makeOrientedJpegFixture({ rawWidth: 1200, rawHeight: 800, orientation });
      const cleanShaBefore = sha256Hex(portraitRaw);

      const deriv = await stampIdentityLabel(portraitRaw, {
        label: 'Maya Lin',
        entityId: ENT_MAYA,
        sourceRevision: 3,
      });

      assert.equal(deriv.assetRole, 'DeliveryDerivative');
      assert.equal(deriv.orientation, 1);
      assert.equal(deriv.originalOrientation, orientation);
      // Post-EXIF-1 portrait dimensions must be 800x1200 (never 1200x800!)
      assert.equal(deriv.width, 800);
      assert.equal(deriv.height, 1200);
      assert.equal(deriv.cleanOriginalSha256, cleanShaBefore);
      assert.notEqual(deriv.derivativeSha256, deriv.cleanOriginalSha256);

      const { box, postScaleFontPx } = deriv.transformSpec;
      assert.ok(box.left >= 0 && box.top >= 0);
      assert.ok(box.left + box.width <= 800, `Label clipped outside 800px portrait width: ${JSON.stringify(box)}`);
      assert.ok(box.top + box.height <= 1200);
      assert.ok(postScaleFontPx >= 14, `Expected >=14px font, got ${postScaleFontPx}`);

      // Inspect actual composited top-right corner pixels (label dark background inside visual top-right)
      const labelBgPx = await readPixelRgb(deriv.bytes, box.left + 4, box.top + 4);
      assert.ok(labelBgPx.r < 50 && labelBgPx.g < 50 && labelBgPx.b < 60, `Expected dark tag box at visual top-right, got ${JSON.stringify(labelBgPx)}`);
    }
  });

  it('stamps top-right identity labels cleanly on landscape EXIF-1/EXIF-3 fixtures and verifies >=14px scaled legibility', async () => {
    const landscapeFixture = await makeOrientedJpegFixture({ rawWidth: 1600, rawHeight: 900, orientation: 3 });
    const deriv = await stampIdentityLabel(landscapeFixture, {
      label: 'Brass Lantern',
      entityId: ENT_PROP,
      targetWidth: 1280,
      targetHeight: 720,
    });
    assert.equal(deriv.width, 1600);
    assert.equal(deriv.height, 900);
    assert.equal(deriv.orientation, 1);
    assert.ok(deriv.transformSpec.postScaleFontPx >= 14);

    // Downscaling aggressively so scaled tag falls below 14px MUST fail legibility gate
    await assert.rejects(
      () =>
        stampIdentityLabel(landscapeFixture, {
          label: 'Brass Lantern',
          entityId: ENT_PROP,
          targetWidth: 320,
          targetHeight: 180,
          minFontPx: 14,
        }),
      (err) => err.code === 'stapled_label_below_legibility_floor',
    );

    const check = verifyScaledLabelLegibility({
      fontSizePx: 20,
      sourceWidth: 1000,
      sourceHeight: 1000,
      targetWidth: 500,
      targetHeight: 500,
      minFontPx: 14,
    });
    assert.equal(check.legible, false);
    assert.equal(check.postScaleFontPx, 10);
  });

  it('stamps center diagonal yellow "STYLE REFERENCE - DO NOT USE" banner onto DeliveryDerivative copies only', async () => {
    const portraitExif6 = await makeOrientedJpegFixture({ rawWidth: 900, rawHeight: 600, orientation: 6 });
    const styleDeriv = await stampStyleExclusionBanner(portraitExif6);

    assert.equal(styleDeriv.assetRole, 'DeliveryDerivative');
    assert.equal(styleDeriv.bannerText, DEFAULT_STYLE_BANNER_TEXT);
    assert.equal(styleDeriv.width, 600);
    assert.equal(styleDeriv.height, 900);
    assert.equal(styleDeriv.orientation, 1);

    // Center pixel or nearby band pixel should show bright yellow (#ffd400) or black text (#000000)
    let sawYellow = false;
    for (let dx = -40; dx <= 40; dx += 5) {
      const px = await readPixelRgb(styleDeriv.bytes, 300 + dx, 450 - Math.round(dx * 0.4));
      if (px.r > 230 && px.g > 190 && px.b < 40) {
        sawYellow = true;
        break;
      }
    }
    assert.ok(sawYellow, 'Expected bright yellow diagonal STYLE REFERENCE - DO NOT USE band across center');

    // Unified createDeliveryDerivative supports clean/previs/continuity too
    const cleanDeriv = await createDeliveryDerivative({
      cleanOriginalBytes: portraitExif6,
      staplingPolicy: 'clean',
    });
    assert.equal(cleanDeriv.width, 600);
    assert.equal(cleanDeriv.height, 900);
    assert.equal(cleanDeriv.orientation, 1);
  });

  it('re-stamps fresh DeliveryDerivative copies on entity rename while CleanOriginal remains immutable (D9)', async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-d9-'));
    try {
      const store = createLocalParityFsAssetStore({ rootDir: tmpRoot });
      const cleanOriginal = await makeOrientedJpegFixture({ rawWidth: 800, rawHeight: 600, orientation: 8 });
      const cleanSha = sha256Hex(cleanOriginal);

      await store.putObject({
        bucket: 'morpheus-assets',
        objectPath: `entities/${ENT_MAYA}/clean.jpg`,
        bytes: cleanOriginal,
        mimeType: 'image/jpeg',
        assetRole: 'CleanOriginal',
        expectedSha256: cleanSha,
      });

      // CleanOriginal cannot be overwritten directly
      await assert.rejects(
        () =>
          store.putObject({
            bucket: 'morpheus-assets',
            objectPath: `entities/${ENT_MAYA}/clean.jpg`,
            bytes: cleanOriginal,
            mimeType: 'image/jpeg',
            assetRole: 'DeliveryDerivative',
          }),
        (err) => err.code === 'clean_original_immutable',
      );

      const renamed = await restampOnEntityRename({
        cleanOriginalBytes: cleanOriginal,
        expectedCleanOriginalSha256: cleanSha,
        entityId: ENT_MAYA,
        previousLabel: 'Maya',
        newLabel: 'Captain Maya',
        sourceRevision: 4,
        assetStore: store,
        bucket: 'morpheus-assets',
        derivativeObjectPath: `entities/${ENT_MAYA}/tagged-v4.png`,
      });

      assert.equal(renamed.cleanOriginalUntouched, true);
      assert.equal(renamed.cleanOriginalSha256, cleanSha);
      assert.equal(renamed.newLabel, 'Captain Maya');
      assert.equal(renamed.derivative.width, 600);
      assert.equal(renamed.derivative.height, 800);
      assert.equal(renamed.storedObject.assetRole, 'DeliveryDerivative');

      const storedClean = await store.getObject({
        bucket: 'morpheus-assets',
        objectPath: `entities/${ENT_MAYA}/clean.jpg`,
      });
      assert.equal(storedClean.sha256, cleanSha);
    } finally {
      await fs.rm(tmpRoot, { recursive: true, force: true });
    }
  });
});

describe('v2 ShotPacket Compiler (T29, T46 Structural)', () => {
  it('maps historical methods animatic_direct and previs_direct to previs_video_guided', () => {
    assert.equal(normalizeShotMethod('animatic_direct'), 'previs_video_guided');
    assert.equal(normalizeShotMethod('previs_direct'), 'previs_video_guided');
    assert.equal(normalizeShotMethod('storyboard_guided'), 'storyboard_guided');
    assert.equal(normalizeShotMethod('reference_guided'), 'reference_guided');
    assert.throws(() => normalizeShotMethod('unknown_method'), (e) => e.code === 'unsupported_shot_method');
  });

  it('reads mutable tp.duration_seconds (zero fixed 4s/8s lock) and invalidates dependencyDigest on TP duration change', async () => {
    const baseTps = [
      {
        tp_id: 'tp_0001',
        ordinal: 1,
        duration_seconds: 2.35,
        duration_source: 'model_estimate',
        timeAnchorMode: 'opus_context',
        action_summary: 'Maya steps onto the wet dock.',
        dialogue: [],
      },
      {
        tp_id: 'tp_0002',
        ordinal: 2,
        duration_seconds: 3.85,
        duration_source: 'user_edit',
        timeAnchorMode: 'opus_context',
        action_summary: 'Maya lifts the brass lantern.',
        dialogue: [],
      },
    ];

    const refs = [
      makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Noir Watercolor' }),
      makeCleanRefSlot({ role: 'character_sheet', assetId: 'char_maya', seed: 'maya', displayLabel: 'Maya' }),
      makeCleanRefSlot({ role: 'location_reference', assetId: 'loc_dock', seed: 'dock', displayLabel: 'Wet Dock' }),
    ];

    const compiledA = await compileShotPacket({
      projectId: 'proj_test_01',
      outputWorkspaceId: 'ws_film_01',
      shotId: 'shot_001',
      medium: 'film_cut',
      presentationPlanRevision: 2,
      method: 'reference_guided',
      timeAnchorMode: 'opus_context',
      timePoints: baseTps,
      references: refs,
      entityBindings: [
        { entityId: ENT_MAYA, displayLabel: 'Maya', entityKind: 'character', hasStateChange: false, referenceRoleUsed: 'character_sheet' },
      ],
      actionProse: 'Maya crosses the rain-slicked dock and raises her lantern.',
    });

    assert.equal(compiledA.shotPacket.duration_seconds, 6.2);
    assert.deepEqual(compiledA.shotPacket.tpSpan, ['tp_0001', 'tp_0002']);
    assert.deepEqual(
      compiledA.intervals.map((i) => [i.start, i.end]),
      [
        [0, 2.35],
        [2.35, 6.2],
      ],
    );
    assert.equal(compiledA.providerRequest.modelId, 'seedance_2_5');
    assert.equal(compiledA.providerRequest.payload.duration, 7);
    assert.deepEqual(compiledA.dispatchManifest.timing, {
      narrativeDurationSeconds: 6.2, providerDurationSeconds: 7, tailHoldSeconds: 0.8,
    });
    assert.equal(compiledA.structuralValidation.passed, true);
    assert.equal(validateContract('media.shot_packet/1', compiledA.shotPacket).valid, true);

    // Mutate tp_0002 via workspaceTpOverrides -> duration and dependencyDigest update cleanly
    const compiledB = await compileShotPacket({
      projectId: 'proj_test_01',
      outputWorkspaceId: 'ws_film_01',
      shotId: 'shot_001',
      medium: 'film_cut',
      presentationPlanRevision: 2,
      method: 'reference_guided',
      timeAnchorMode: 'opus_context',
      timePoints: baseTps,
      workspaceTpOverrides: [{ tp_id: 'tp_0002', duration_seconds: 5.15 }],
      references: refs,
      entityBindings: [
        { entityId: ENT_MAYA, displayLabel: 'Maya', entityKind: 'character', hasStateChange: false, referenceRoleUsed: 'character_sheet' },
      ],
      actionProse: 'Maya crosses the rain-slicked dock and raises her lantern.',
    });

    assert.equal(compiledB.shotPacket.duration_seconds, 7.5);
    assert.notEqual(compiledB.shotPacket.dependencyDigest, compiledA.shotPacket.dependencyDigest);
  });

  it('runs Generate Audio First (text2speech_v2) + supplied_audio TP lock and wires audio_references automatically', async () => {
    let ttsCalls = 0;
    const tps = [
      {
        tp_id: 'tp_0010',
        ordinal: 1,
        duration_seconds: 2.0,
        action_summary: 'Maya calls across the fog.',
        dialogue: [{ speaker_entity_id: ENT_MAYA, delivery_mode: 'physically_spoken', text: 'Wait by the lantern.' }],
      },
    ];

    const compiledTts = await compileShotPacket({
      projectId: 'proj_test_01',
      outputWorkspaceId: 'ws_film_01',
      shotId: 'shot_010',
      medium: 'film_cut',
      method: 'animatic_direct',
      timeAnchorMode: 'audio_first_tts',
      timePoints: tps,
      ttsSynthesize: async ({ modelId, tp }) => {
        ttsCalls += 1;
        assert.equal(modelId, 'text2speech_v2');
        return {
          provider: 'higgsfield',
          modelId,
          audio_anchor_asset_id: `tts_audio_${tp.tp_id}`,
          duration_seconds: 3.42,
          sha256: sha256Hex('spoken cue fixture'),
          url: 'https://assets.local/tts_audio_tp_0010.mp3',
        };
      },
      references: [
        makeCleanRefSlot({ role: 'location_reference', assetId: 'loc_pier', seed: 'pier', displayLabel: 'Harbor Pier', actorFree: true }),
        makeCleanRefSlot({ role: 'previs_video', assetId: 'previs_01', seed: 'previs', displayLabel: 'Previs Pass' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Style' }),
      ],
      spatialCheckReport: makePassingSpatialCheckReport(),
      actionProse: 'Maya steps forward and calls out across the pier.',
    });

    assert.equal(ttsCalls, 1);
    assert.equal(compiledTts.shotPacket.method, 'previs_video_guided');
    assert.equal(compiledTts.shotPacket.timeAnchorMode, 'audio_first_tts');
    assert.equal(compiledTts.shotPacket.duration_seconds, 3.42);
    assert.equal(compiledTts.shotPacket.audio_anchor_asset_id, 'tts_audio_tp_0010');
    assert.equal(compiledTts.audioLockedBeforeVisuals, true);
    assert.deepEqual(compiledTts.providerRequest.payload.audio_references, [
      'https://assets.local/tts_audio_tp_0010.mp3',
    ]);
    const request = compiledTts.dispatchManifest.video;
    assert.equal(request.payload.duration, 4);
    assert.match(request.payload.prompt, /@video1 is the spatial previs motion guide/);
    assert.match(request.payload.prompt, /@image2 is the STYLE REFERENCE ONLY/);
    assert.match(request.payload.prompt, /@audio1 is the timing anchor for 0s–3.42s/);
    assert.match(request.payload.prompt, /After 3.42s, hold the final beat for 0.58s/);
    const staged = await materializeShotRequest(request, (ref) => ({
      value: `staged_${ref.assetId}`,
      sha256: ref.derivativeSha256,
    }));
    assert.deepEqual(staged.payload.image_references, ['staged_loc_pier', 'staged_style_01']);
    assert.deepEqual(staged.payload.video_references, ['staged_previs_01']);
    assert.deepEqual(staged.payload.audio_references, ['staged_tts_audio_tp_0010']);
    assert.equal(staged.payload.prompt, request.payload.prompt);
    await assert.rejects(materializeShotRequest(request, () => ({
      value: 'staged_wrong_revision', sha256: sha256Hex('different bytes'),
    })), { code: 'shot_reference_digest_mismatch' });

    // supplied_audio lock without ttsSynthesize
    const compiledSupplied = await compileShotPacket({
      projectId: 'proj_test_01',
      outputWorkspaceId: 'ws_film_01',
      shotId: 'shot_011',
      medium: 'music_video',
      method: 'reference_guided',
      timeAnchorMode: 'supplied_audio',
      timePoints: tps,
      suppliedAudioAnchors: {
        tp_0010: {
          audio_anchor_asset_id: 'master_audio_01',
          duration_seconds: 4.75,
          url: 'https://assets.local/master_audio_01.wav',
        },
      },
      references: [
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Style' }),
      ],
      vocals: [{ performer: 'Maya', lines: 'Wait by the lantern', mode: 'lip_sync', facing: 'to_camera' }],
      actionProse: 'Maya leans into the spotlight and sings toward the camera.',
    });

    assert.equal(compiledSupplied.shotPacket.duration_seconds, 4.75);
    assert.equal(compiledSupplied.providerRequest.payload.mutedClip, true);
    assert.equal(compiledSupplied.providerRequest.payload.generate_audio, false);
    assert.deepEqual(compiledSupplied.providerRequest.payload.audio_references, [
      'https://assets.local/master_audio_01.wav',
    ]);

    // Missing audio anchor in supplied_audio mode fails cleanly before visual dispatch
    await assert.rejects(
      () =>
        resolveShotTimeAnchors({
          timeAnchorMode: 'supplied_audio',
          timePoints: tps,
          suppliedAudioAnchors: {},
        }),
      (err) => err.code === 'missing_audio_anchor_asset',
    );
  });

  it('enforces deterministic 5-group slot order with style_sheet ALWAYS LAST and rejects Replicate or EXIF!=1 inputs', async () => {
    const scrambled = [
      makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_last', seed: 's5', displayLabel: 'Style' }),
      makeCleanRefSlot({ role: 'blocking_still', assetId: 'block_04', seed: 's4', displayLabel: 'Blocking' }),
      makeCleanRefSlot({ role: 'previous_output', assetId: 'prev_03', seed: 's3', displayLabel: 'Prev' }),
      makeCleanRefSlot({ role: 'character_sheet', assetId: 'char_02', seed: 's2', displayLabel: 'Maya' }),
      makeCleanRefSlot({ role: 'location_reference', assetId: 'loc_01', seed: 's1', displayLabel: 'Dock' }),
    ];

    const { orderedSlots } = buildOrderedReferenceSlots(scrambled);
    assert.deepEqual(
      orderedSlots.map((s) => [s.slotOrdinal, s.groupOrder, s.role]),
      [
        ['Image1', 1, 'location_reference'],
        ['Image2', 2, 'character_sheet'],
        ['Image3', 3, 'previous_output'],
        ['Image4', 4, 'blocking_still'],
        ['Image5', 5, 'style_sheet'],
      ],
    );
    assert.equal(orderedSlots[4].staplingPolicy, 'center_yellow_style_exclusion');
    assert.equal(validateFiveGroupSlotOrder(orderedSlots).valid, true);

    // Strict mode rejects out-of-order slots (e.g. style_sheet before character_sheet)
    assert.throws(
      () => buildOrderedReferenceSlots(scrambled, { strictSlotOrder: true }),
      (err) => err.code === 'style_sheet_not_last' || err.code === 'out_of_order_slot_group',
    );

    // Non-EXIF-1 reference is rejected
    assert.throws(
      () =>
        buildOrderedReferenceSlots([
          makeCleanRefSlot({ role: 'character_sheet', assetId: 'char_bad_exif', seed: 's2', exifOrientation: 6 }),
        ]),
      (err) => err.code === 'non_exif1_reference_canvas',
    );

    // Retired Replicate provider rejected before spend
    await assert.rejects(
      () =>
        compileShotPacket({
          projectId: 'proj_test_01',
          outputWorkspaceId: 'ws_01',
          shotId: 'shot_rep',
          provider: 'replicate',
          timePoints: [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 2.0, action_summary: 'Maya walks.' }],
        }),
      (err) => err.code === 'retired_provider_replicate',
    );
  });

  it('organizes shared style_digest across matching-aesthetic mediums', () => {
    const sharedComic = organizeStyleEntitySets({
      styleSheet: { assetId: 'style_noir_01', cleanOriginalSha256: sha256Hex('style_noir_01'), aestheticKey: 'noir_ink' },
      entitySets: [{ entityId: ENT_MAYA, role: 'character_sheet', assetId: 'maya_01', cleanOriginalSha256: sha256Hex('maya') }],
      mediums: ['comic_book', 'storyboard', 'film_cut'],
    });
    const digestReordered = computeStyleDigest({
      styleAssetId: 'style_noir_01',
      styleCleanSha256: sha256Hex('style_noir_01'),
      aestheticKey: 'noir_ink',
      mediums: ['film_cut', 'comic_book', 'storyboard'],
    });
    assert.equal(sharedComic.styleDigest, digestReordered);
  });

  it('enforces Smart Baseline Reuse (zero fallback on altered state) + Image-Over-Text descriptor dump gate', async () => {
    const baseInput = {
      projectId: 'proj_test_01',
      outputWorkspaceId: 'ws_01',
      shotId: 'shot_smart_01',
      medium: 'storyboard',
      method: 'storyboard_guided',
      timePoints: [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 3.1, action_summary: 'Maya draws the key.' }],
      references: [
        makeCleanRefSlot({ role: 'location_reference', assetId: 'loc_hall', seed: 'hall', displayLabel: 'Entry Hall', actorFree: true }),
        makeCleanRefSlot({ role: 'character_sheet', assetId: 'char_maya', seed: 'maya', displayLabel: 'Maya' }),
        makeCleanRefSlot({ role: 'prop_identity', assetId: 'prop_key', seed: 'key', displayLabel: 'Copper Key' }),
        makeCleanRefSlot({ role: 'blocking_still', assetId: 'block_01', seed: 'block', displayLabel: 'Blocking Still' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Style' }),
      ],
      spatialCheckReport: makePassingSpatialCheckReport(),
      actionProse: 'Maya reaches into her coat pocket and pulls out the copper key.',
    };

    // Unaltered baseline reuses character_sheet & prop_identity cleanly
    const baselineOk = await compileShotPacket({
      ...baseInput,
      entityBindings: [
        { entityId: ENT_MAYA, displayLabel: 'Maya', entityKind: 'character', hasStateChange: false, referenceRoleUsed: 'character_sheet' },
        { entityId: ENT_PROP, displayLabel: 'Copper Key', entityKind: 'prop', hasStateChange: false, referenceRoleUsed: 'prop_identity' },
      ],
    });
    assert.equal(baselineOk.providerRequest.modelId, 'nano_banana_2_1');
    assert.equal(baselineOk.providerRequest.payload.resolution, '4k');

    // Altered state MUST carry state_reference — zero fallback to character_sheet!
    await assert.rejects(
      () =>
        compileShotPacket({
          ...baseInput,
          entityBindings: [
            {
              entityId: ENT_MAYA,
              displayLabel: 'Maya',
              entityKind: 'character',
              hasStateChange: true,
              stateCardId: '@state:maya_rain_soaked',
              referenceRoleUsed: 'character_sheet',
            },
          ],
        }),
      (err) =>
        err.code === 'missing_state_reference' &&
        Array.isArray(err.conflictAlerts) &&
        err.conflictAlerts[0].blocking === false &&
        err.conflictAlerts[0].whereToFix.primaryCardId === '@state:maya_rain_soaked' &&
        err.conflictAlerts[0].suggestedPatches.length > 0,
    );

    // Altered state WITH state_reference passes
    const stateOk = await compileShotPacket({
      ...baseInput,
      references: [
        makeCleanRefSlot({ role: 'location_reference', assetId: 'loc_hall', seed: 'hall', displayLabel: 'Entry Hall', actorFree: true }),
        makeCleanRefSlot({ role: 'state_reference', assetId: 'state_maya_rain', seed: 'maya_rain', displayLabel: 'Maya (Rain-Soaked)' }),
        makeCleanRefSlot({ role: 'blocking_still', assetId: 'block_01', seed: 'block', displayLabel: 'Blocking Still' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Style' }),
      ],
      entityBindings: [
        {
          entityId: ENT_MAYA,
          displayLabel: 'Maya',
          entityKind: 'character',
          hasStateChange: true,
          stateCardId: '@state:maya_rain_soaked',
          referenceRoleUsed: 'state_reference',
        },
      ],
    });
    assert.equal(stateOk.structuralValidation.passed, true);

    // Image-Over-Text blocks descriptor dumps while emitting actionable conflict_alert
    await assert.rejects(
      () =>
        compileShotPacket({
          ...baseInput,
          entityBindings: [
            {
              entityId: ENT_MAYA,
              displayLabel: 'Maya',
              entityKind: 'character',
              hasStateChange: false,
              baseAppearance: 'Tall woman with sharp cheekbones, dark braided hair, and weathered trench coat.',
              referenceRoleUsed: 'character_sheet',
            },
          ],
          actionProse: 'Base appearance: Tall woman with sharp cheekbones, dark braided hair, and weathered trench coat in #1a2b3c tones.',
        }),
      (err) =>
        err.code === 'image_over_text_violation' &&
        Array.isArray(err.conflictAlerts) &&
        err.conflictAlerts[0].whereToFix.primaryFacet === 'actionProse' &&
        typeof err.conflictAlerts[0].howToFix === 'string',
    );
  });

  it('compiles native 2:3 comic Page preset with panels, balloons, captions, SFX, and quiet breathing margins', async () => {
    const comicRes = await compileShotPacket({
      projectId: 'proj_comic_01',
      outputWorkspaceId: 'ws_comic_01',
      shotId: 'page_001',
      medium: 'comic_book',
      method: 'storyboard_guided',
      timePoints: [
        {
          tp_id: 'tp_0001',
          ordinal: 1,
          duration_seconds: 2.5,
          action_summary: 'Maya pushes open the creaking iron gate.',
          dialogue: [
            { speaker_entity_id: null, delivery_mode: 'narration', text: 'Midnight at the old observatory.' },
            { speaker_entity_id: ENT_MAYA, delivery_mode: 'quoted_speech', text: 'Someone left the lock broken.' },
          ],
        },
        {
          tp_id: 'tp_0002',
          ordinal: 2,
          duration_seconds: 1.8,
          action_summary: 'A crow bursts from the rafters above her.',
          dialogue: [{ speaker_entity_id: ENT_MAYA, delivery_mode: 'thought', text: 'Not alone after all.' }],
        },
      ],
      sfx: [{ panelIndex: 1, text: 'CREEEAK!' }, { panelIndex: 2, text: 'FLAP!' }],
      references: [
        makeCleanRefSlot({ role: 'character_sheet', assetId: 'char_maya', seed: 'maya', displayLabel: 'Maya' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_comic', seed: 'comic_style', displayLabel: 'Ink Comic' }),
      ],
      entityBindings: [
        { entityId: ENT_MAYA, displayLabel: 'Maya', entityKind: 'character', hasStateChange: false, referenceRoleUsed: 'character_sheet' },
      ],
    });

    assert.equal(comicRes.providerRequest.modelId, 'nano_banana_2_1');
    assert.equal(comicRes.providerRequest.payload.aspect_ratio, '2:3');
    assert.equal(comicRes.providerRequest.payload.resolution, '4k');
    assert.equal(comicRes.comicPageSpec.aspectRatio, '2:3');
    assert.equal(comicRes.comicPageSpec.panels.length, 2);
    assert.equal(comicRes.comicPageSpec.balloons.length, 2);
    assert.equal(comicRes.comicPageSpec.captions.length, 1);
    assert.equal(comicRes.comicPageSpec.sfx.length, 2);
    assert.equal(comicRes.comicPageSpec.quietMargins.reservedFor, 'graphical_normalization_layer');
    assert.ok(comicRes.shotPacket.compiledPromptText.includes('Someone left the lock broken.'));
    assert.ok(comicRes.shotPacket.compiledPromptText.includes('CREEEAK!'));
    assert.equal(validatePromptTextClean(comicRes.shotPacket.compiledPromptText).valid, true);
  });

  it('blocks banned render/rendering/renderer tokens & raw IDs, and emits gentle whereToFix+howToFix conflictAlerts', async () => {
    // Banned render token rejected
    await assert.rejects(
      () =>
        compileShotPacket({
          projectId: 'proj_test_01',
          outputWorkspaceId: 'ws_01',
          shotId: 'shot_bad_tok',
          medium: 'storyboard',
          method: 'storyboard_guided',
          timePoints: [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 2.0, action_summary: 'Maya enters.' }],
          actionProse: 'High quality 3D rendering of Maya in the hall.',
        }),
      (err) => err.code === 'banned_prompt_token',
    );

    // Raw entity ID leaked into actionProse rejected
    await assert.rejects(
      () =>
        compileShotPacket({
          projectId: 'proj_test_01',
          outputWorkspaceId: 'ws_01',
          shotId: 'shot_bad_id',
          medium: 'storyboard',
          method: 'storyboard_guided',
          timePoints: [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 2.0, action_summary: 'Maya enters.' }],
          actionProse: `${ENT_MAYA} walks across the bridge.`,
        }),
      (err) => err.code === 'raw_id_leak',
    );

    // Gentle nonblocking conflictAlerts on sleeveless wardrobe vs sleeve_tear state + inclusions/exclusions clash
    const withAlerts = await compileShotPacket({
      projectId: 'proj_test_01',
      outputWorkspaceId: 'ws_01',
      shotId: 'shot_alerts',
      medium: 'storyboard',
      method: 'storyboard_guided',
      timePoints: [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 2.0, action_summary: 'Maya turns toward the door.' }],
      references: [
        makeCleanRefSlot({ role: 'location_reference', assetId: 'loc_door', seed: 'door', displayLabel: 'Doorway', actorFree: true }),
        makeCleanRefSlot({ role: 'state_reference', assetId: 'state_01', seed: 'st1', displayLabel: 'Maya (Torn)' }),
        makeCleanRefSlot({ role: 'blocking_still', assetId: 'block_01', seed: 'bl1', displayLabel: 'Blocking Still' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'sy1', displayLabel: 'Style' }),
      ],
      spatialCheckReport: makePassingSpatialCheckReport(),
      entityBindings: [
        { entityId: ENT_MAYA, displayLabel: 'Maya', entityKind: 'character', hasStateChange: true, stateCardId: '@state:maya_torn', referenceRoleUsed: 'state_reference' },
      ],
      wardrobeCards: [{ cardId: '@wardrobe:gala_gown', garmentSummary: 'Sleeveless crimson silk dress' }],
      stateCards: [{ cardId: '@state:maya_torn', wardrobeCardId: '@wardrobe:gala_gown', wearTags: ['sleeve_tear'] }],
      inclusions: ['brass lantern'],
      exclusions: ['brass lantern'],
      actionProse: 'Maya turns swiftly toward the arched doorway.',
    });

    assert.equal(withAlerts.conflictAlerts.length, 2);
    for (const alert of withAlerts.conflictAlerts) {
      assert.equal(validateContract('contract.conflict_alert/1', alert).valid, true);
      assert.equal(alert.blocking, false);
      assert.ok(alert.whereToFix.primaryCardId);
      assert.ok(alert.howToFix);
      assert.ok(alert.suggestedPatches.length >= 1);
    }
  });
});

describe('v2 Phase 2 Verbatim Banners, MP4 Stamper, Presets, 7-Part Shot & Hard 3D Gate', () => {
  it('stamps exact verbatim blocking_still, continuity (#ffd400), and previs MP4 banners via sharp + ffmpeg', async () => {
    const cleanImg = await makeOrientedJpegFixture({ rawWidth: 640, rawHeight: 360, orientation: 1 });

    // 1. blocking_still verbatim banner
    const blockingStillDeriv = await createDeliveryDerivative({
      cleanOriginalBytes: cleanImg,
      staplingPolicy: 'previs_banner',
    });
    assert.equal(
      blockingStillDeriv.bannerText,
      'REPRESENTATIVE BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE',
    );
    assert.equal(blockingStillDeriv.bannerText, BLOCKING_STILL_BANNER_TEXT);

    // 2. continuity_banner yellow #ffd400 bar with black text + exact verbatim string
    const contDeriv = await createDeliveryDerivative({
      cleanOriginalBytes: cleanImg,
      staplingPolicy: 'continuity_banner',
    });
    assert.equal(contDeriv.bannerText, 'PREVIOUS OUTPUT - CONTINUE FROM');
    assert.equal(contDeriv.bannerText, CONTINUITY_BANNER_TEXT);
    assert.equal(contDeriv.transformSpec.bandColor, '#ffd400');
    assert.equal(contDeriv.transformSpec.textColor, '#000000');
    const contPx = await readPixelRgb(contDeriv.bytes, 4, 4);
    assert.ok(contPx.r > 230 && contPx.g > 190 && contPx.b < 30, `Expected yellow #ffd400 bar, got ${JSON.stringify(contPx)}`);

    // 3. style exclusion banner includes exact main text and subtext
    const styleDeriv = await stampStyleExclusionBanner(cleanImg);
    assert.equal(styleDeriv.bannerText, DEFAULT_STYLE_BANNER_TEXT);
    assert.equal(styleDeriv.subtext, STYLE_BANNER_SUBTEXT);

    // 4. Real ffmpeg MP4 previs banner stamping
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-previs-mp4-'));
    try {
      const cleanMp4Path = path.join(tmpDir, 'clean-previs.mp4');
      execFileSync('ffmpeg', [
        '-y',
        '-f',
        'lavfi',
        '-i',
        'color=c=#334466:s=640x360:d=1.2:r=24',
        '-c:v',
        'libx264',
        '-pix_fmt',
        'yuv420p',
        cleanMp4Path,
      ], { stdio: 'ignore' });
      const cleanMp4Bytes = await fs.readFile(cleanMp4Path);
      const cleanSha = sha256Hex(cleanMp4Bytes);

      const stampedMp4 = await stampPrevisVideoBanner(cleanMp4Bytes);
      assert.equal(stampedMp4.mimeType, 'video/mp4');
      assert.equal(
        stampedMp4.bannerText,
        'REPRESENTATIVE MOTION BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE',
      );
      assert.equal(stampedMp4.bannerText, PREVIS_VIDEO_BANNER_TEXT);
      assert.equal(stampedMp4.width, 640);
      assert.equal(stampedMp4.height, 360);
      assert.ok(stampedMp4.durationSeconds >= 1.0);
      assert.equal(stampedMp4.cleanOriginalSha256, cleanSha);
      assert.notEqual(stampedMp4.derivativeSha256, cleanSha);
      assert.ok(stampedMp4.bytes.length > 500);
    } finally {
      await fs.rm(tmpDir, { recursive: true, force: true });
    }
  });

  it('compiles Style Sheet 8x8 grid preset and enforces Actor-Free Location Reference preset', () => {
    const stylePreset = buildStyleSheetPreset({
      medium: 'film_cut',
      source: 'generated',
      visualStyle: '16mm moody neo-noir cinematography with rich wet reflections',
      anchorImage: { assetId: 'anchor_01', cleanOriginalSha256: sha256Hex('anchor') },
      notes: ['subtle halation around streetlamps'],
      exclusions: ['lens flare'],
    });
    assert.equal(stylePreset.card, 'style_sheet');
    assert.equal(stylePreset.gridCells.length, 8);
    assert.deepEqual(stylePreset.environments, [...STYLE_SHEET_ENVIRONMENTS]);
    assert.deepEqual(stylePreset.lighting, [...STYLE_SHEET_LIGHTING]);
    assert.equal(stylePreset.orderedInputs[0].slotOrdinal, 'Image1');
    assert.equal(stylePreset.tag.text, DEFAULT_STYLE_BANNER_TEXT);
    assert.equal(stylePreset.tag.colors.bar, '#ffd400');
    assert.ok(stylePreset.compiledPromptText.includes('Maintain the style of @image1'));
    assert.ok(stylePreset.compiledPromptText.includes('without lens flare'));

    assert.throws(
      () =>
        buildStyleSheetPreset({
          medium: 'film_cut',
          notes: ['Maya speaks in chapter 2'],
        }),
      (err) => err.code === 'style_sheet_story_leak',
    );

    const locPreset = buildLocationPreset({
      owner: '@wet_dock',
      ownerLabel: 'Wet Dock',
      identity: '@wet_dock_identity',
      shots: ['@dock_wide'],
      anchorGrid: { assetId: 'grid_dock', actorFree: true, actorCountRendered: 0 },
      identityImage: { assetId: 'loc_id_dock' },
      styleSheet: { assetId: 'style_noir' },
    });
    assert.equal(locPreset.actorFreeVerified, true);
    assert.equal(locPreset.orderedInputs[0].role, 'anchor_grid');
    assert.equal(locPreset.orderedInputs[1].role, 'identity_image');
    assert.equal(locPreset.orderedInputs[2].role, 'style_sheet');
    assert.ok(
      locPreset.compiledPromptText.includes(
        'Match the layout, geometry and camera of every view in @image1 exactly; give it the look of @image2.',
      ),
    );

    // Reject location grid if actors or stand-ins are present
    assert.throws(
      () =>
        buildLocationPreset({
          owner: '@wet_dock',
          identity: '@wet_dock_identity',
          anchorGrid: { assetId: 'grid_bad', actorFree: false, actorCountRendered: 2 },
          identityImage: { assetId: 'loc_id_dock' },
          styleSheet: { assetId: 'style_noir' },
        }),
      (err) => err.code === 'location_grid_not_actor_free',
    );
  });

  it('enforces HARD pre-video & storyboard 3D gate (missing_spatial_previs_grounding) with remediation hints', async () => {
    const baseTps = [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 3.0, action_summary: 'Maya enters.' }];

    assert.throws(() => validateSpatialPrevisGrounding({
      medium: 'film_cut', method: 'previs_video_guided',
      spatialCheckReport: {
        static: { passed: true },
        sampled_state: { passed: true },
        rendered: { passed: true, subjectInFramePct: 100, deadFrames: 0 },
      },
      references: [{ role: 'location_reference', actorFree: true }, { role: 'previs_video' }],
    }), (error) => error.detail.missing.includes('spatial_check_rendered_evidence_missing'));

    // Video missing spatialCheckReport, actor-free location_reference, and previs_video -> REJECT
    await assert.rejects(
      () =>
        compileShotPacket({
          projectId: 'proj_gate',
          outputWorkspaceId: 'ws_gate',
          shotId: 'shot_v_missing',
          medium: 'film_cut',
          timePoints: baseTps,
          references: [makeCleanRefSlot({ role: 'style_sheet', assetId: 'st1', seed: 'st1' })],
        }),
      (err) =>
        err.code === 'missing_spatial_previs_grounding' &&
        err.detail.missing.includes('spatial_check_report') &&
        err.detail.missing.includes('actor_free_location_grid') &&
        err.detail.missing.includes('previs_video') &&
        typeof err.detail.remediation === 'string',
    );

    // Video with deadFrames > 0 or subjectInFramePct < 60 -> REJECT
    await assert.rejects(
      () =>
        compileShotPacket({
          projectId: 'proj_gate',
          outputWorkspaceId: 'ws_gate',
          shotId: 'shot_v_bad_check',
          medium: 'film_cut',
          timePoints: baseTps,
          spatialCheckReport: makePassingSpatialCheckReport({ subjectInFramePct: 45, deadFrames: 2 }),
          references: [
            makeCleanRefSlot({ role: 'location_reference', assetId: 'loc1', seed: 'loc1', actorFree: true }),
            makeCleanRefSlot({ role: 'previs_video', assetId: 'pv1', seed: 'pv1' }),
            makeCleanRefSlot({ role: 'style_sheet', assetId: 'st1', seed: 'st1' }),
          ],
        }),
      (err) => err.code === 'missing_spatial_previs_grounding',
    );

    // Video with dirty (non-actor-free) location_reference -> REJECT
    await assert.rejects(
      () =>
        compileShotPacket({
          projectId: 'proj_gate',
          outputWorkspaceId: 'ws_gate',
          shotId: 'shot_v_dirty_loc',
          medium: 'film_cut',
          timePoints: baseTps,
          spatialCheckReport: makePassingSpatialCheckReport(),
          references: [
            makeCleanRefSlot({ role: 'location_reference', assetId: 'loc1', seed: 'loc1', actorFree: false }),
            makeCleanRefSlot({ role: 'previs_video', assetId: 'pv1', seed: 'pv1' }),
            makeCleanRefSlot({ role: 'style_sheet', assetId: 'st1', seed: 'st1' }),
          ],
        }),
      (err) =>
        err.code === 'missing_spatial_previs_grounding' &&
        err.detail.missing.includes('location_grid_contains_actors'),
    );

    // Storyboard missing blocking_still -> REJECT
    await assert.rejects(
      () =>
        compileShotPacket({
          projectId: 'proj_gate',
          outputWorkspaceId: 'ws_gate',
          shotId: 'shot_sb_missing_still',
          medium: 'storyboard',
          timePoints: baseTps,
          spatialCheckReport: makePassingSpatialCheckReport(),
          references: [
            makeCleanRefSlot({ role: 'location_reference', assetId: 'loc1', seed: 'loc1', actorFree: true }),
            makeCleanRefSlot({ role: 'style_sheet', assetId: 'st1', seed: 'st1' }),
          ],
        }),
      (err) =>
        err.code === 'missing_spatial_previs_grounding' &&
        err.detail.missing.includes('blocking_still'),
    );
  });

  it('assembles verbatim decoupling, audio-master timing, continuity opening, and exact 7-part shot prompt', async () => {
    const tps = [
      {
        tp_id: 'tp_0020',
        ordinal: 1,
        duration_seconds: 3.5,
        action_summary: 'Maya lowers her lantern near the doorway.',
        dialogue: [{ speaker_entity_id: ENT_MAYA, delivery_mode: 'physically_spoken', text: 'Wait. I know that voice.' }],
      },
    ];

    const compiled = await compileShotPacket({
      projectId: 'proj_7part',
      outputWorkspaceId: 'ws_7part',
      shotId: 'shot_020',
      medium: 'film_cut',
      method: 'previs_video_guided',
      continuityMode: 'continues',
      continuesFrom: '@shot_019',
      timeAnchorMode: 'supplied_audio',
      timePoints: tps,
      suppliedAudioAnchors: {
        tp_0020: { audio_anchor_asset_id: 'aud_020', duration_seconds: 3.5, url: 'https://assets.local/aud_020.wav' },
      },
      references: [
        makeCleanRefSlot({ role: 'location_reference', assetId: 'loc_door', seed: 'loc_door', displayLabel: 'Doorway', actorFree: true }),
        makeCleanRefSlot({ role: 'character_sheet', assetId: 'char_maya', seed: 'maya', displayLabel: 'Maya' }),
        makeCleanRefSlot({ role: 'previous_output', assetId: 'prev_019', seed: 'prev19', displayLabel: 'Prev Output' }),
        makeCleanRefSlot({ role: 'previs_video', assetId: 'pv_020', seed: 'pv20', displayLabel: 'Previs' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Style' }),
      ],
      entityBindings: [
        { entityId: ENT_MAYA, displayLabel: 'Maya', entityKind: 'character', hasStateChange: false, referenceRoleUsed: 'character_sheet' },
      ],
      spatialCheckReport: makePassingSpatialCheckReport({ subjectInFramePct: 92, deadFrames: 0 }),
      shotSpec: {
        camera: { framing: 'medium profile', angle: 'eye level', movement: 'slow push in', aspect_ratio: '16:9' },
        composition: 'Maya on frame left facing the closed doorway on frame right.',
        ambience: 'Cold mist drifting beneath the threshold; lantern flame flickers in the draft.',
        movements: ['Maya stops at the threshold without crossing into the hall.'],
        performances: ['Restrained urgency; small sharp intake of breath before turning.'],
        colorCard: { grade: 'cold desaturated shadow, warm amber key', palette: ['slate blue', 'ember amber'] },
      },
    });

    const prompt = compiled.shotPacket.compiledPromptText;
    assert.ok(prompt.startsWith(CONTINUITY_CONTINUE_PROMPT));
    assert.ok(prompt.includes(VIDEO_PERFORMANCE_DECOUPLING_PROMPT));
    assert.ok(prompt.includes(AUDIO_MASTER_TIMING_PROMPT));
    assert.deepEqual(compiled.sevenPartPrompt.order, [...SEVEN_PART_SHOT_ORDER]);
    assert.equal(validateSevenPartShotPrompt(compiled.sevenPartPrompt.text).valid, true);
    for (const part of SEVEN_PART_SHOT_ORDER) {
      assert.ok(prompt.includes(`${part}:`), `Missing 7-part section "${part}:" in compiled prompt`);
    }
    assert.ok(prompt.includes('Wait. I know that voice.'));

    // Standalone buildSevenPartShotPrompt + validateSevenPartShotPrompt checks
    const built = buildSevenPartShotPrompt({
      camera: 'wide, low angle, locked off',
      composition: 'Harbor pier stretching left to right.',
      ambience: 'Sea spray and fog.',
      action: 'Maya steps onto the pier.',
      performance: 'Alert posture, guarded glance.',
      grade: 'Cool silver highlights.',
    });
    assert.equal(validateSevenPartShotPrompt(built.text).valid, true);
    assert.equal(validateSevenPartShotPrompt('1. Camera: wide').valid, false);
  });
});
