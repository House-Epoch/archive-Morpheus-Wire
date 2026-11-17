import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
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
  DEFAULT_STYLE_BANNER_TEXT,
  createDeliveryDerivative,
  normalizeOrientedCanvas,
  restampOnEntityRename,
  sha256Hex,
  stampIdentityLabel,
  stampStyleExclusionBanner,
  verifyScaledLabelLegibility,
} from '../src/v2/references/exif-and-stapling.mjs';
import {
  buildOrderedReferenceSlots,
  compileShotPacket,
  computeStyleDigest,
  normalizeShotMethod,
  organizeStyleEntitySets,
  resolveShotTimeAnchors,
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
}) {
  return {
    role,
    assetId,
    cleanOriginalSha256: sha256Hex(`${seed}:clean`),
    derivativeSha256: sha256Hex(`${seed}:deriv`),
    exifOrientation,
    displayLabel,
    url: `https://assets.local/${assetId}.png`,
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
    assert.equal(compiledA.providerRequest.payload.duration, 6.2);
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
          url: 'https://assets.local/tts_audio_tp_0010.mp3',
        };
      },
      references: [
        makeCleanRefSlot({ role: 'previs_video', assetId: 'previs_01', seed: 'previs', displayLabel: 'Previs Pass' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Style' }),
      ],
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
        makeCleanRefSlot({ role: 'character_sheet', assetId: 'char_maya', seed: 'maya', displayLabel: 'Maya' }),
        makeCleanRefSlot({ role: 'prop_identity', assetId: 'prop_key', seed: 'key', displayLabel: 'Copper Key' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'style', displayLabel: 'Style' }),
      ],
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
    assert.equal(baselineOk.providerRequest.payload.resolution, '4K');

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
        makeCleanRefSlot({ role: 'state_reference', assetId: 'state_maya_rain', seed: 'maya_rain', displayLabel: 'Maya (Rain-Soaked)' }),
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
    assert.equal(comicRes.providerRequest.payload.resolution, '4K');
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
        makeCleanRefSlot({ role: 'state_reference', assetId: 'state_01', seed: 'st1', displayLabel: 'Maya (Torn)' }),
        makeCleanRefSlot({ role: 'style_sheet', assetId: 'style_01', seed: 'sy1', displayLabel: 'Style' }),
      ],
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
