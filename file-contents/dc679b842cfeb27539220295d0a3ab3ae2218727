import crypto from 'node:crypto';
import { validateContract } from '@morpheus/contracts';
import { currentSpatialProbe, projectSpatialCheck, projectSpatialSceneGraph } from './spatial-evidence.mjs';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import sharp from 'sharp';
import { currentStudioPrincipal } from './workspace-views.mjs';
import { applyStoryView, buildStoryGraph } from './story-workspace-view.mjs';
import { toPlainText } from './convert.mjs';
import {
  countChangedPixelsOutsideBoxes,
  loadSiblingAdapters,
  renderSvgToPng,
  resolveVaultMasterKeyHex,
  runFfmpeg,
  runFfprobe,
  stampExifDerivative,
  toDeterministicUuid,
  xmlSafe,
} from './v2-adapters.mjs';

export const VERBATIM_SUPPLY_VOCAL_NOTE = 'Let the supplied vocal audio drive the timing of this clip.';

export const VERBATIM_PREVIS_VIDEO_BANNER =
  'REPRESENTATIVE MOTION BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE';
export const VERBATIM_BLOCKING_STILL_BANNER =
  'REPRESENTATIVE BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE';
export const VERBATIM_CONTINUITY_BANNER = 'PREVIOUS OUTPUT - CONTINUE FROM';
export const VERBATIM_STYLE_EXCLUSION_BANNER = 'STYLE REFERENCE - DO NOT USE';
export const VERBATIM_CONTINUITY_INSTRUCTION =
  'Continue from the previous output image: this shot picks up exactly where it ends.';
export const VERBATIM_PERFORMANCE_DECOUPLING =
  'The video reference is a driving guide only. Use it strictly for movement, camera movement, blocking and placement: follow its motion closely. Do not copy its performance, faces, bodies, textures or look. Performance, expression and acting come from this prompt and the action described. The look comes from the reference images and the style sheet.';
export const VERBATIM_AUDIO_MASTER_TIMING =
  'Use the supplied track as timing master. Preserve its words, speaker timing and measured duration. Stage the visible performance against those intervals. Do not add duplicate native dialogue.';
export const VERBATIM_LOCATION_REF_PROMPT =
  'Match the layout, geometry and camera of every view in @image1 exactly; give it the look of @image2.';

export const VIDEO_QUALITY_RATES = Object.freeze({
  '480p': { resolution: '480p', credits_per_second: 3, usd_per_credit: 0.015 },
  '720p': { resolution: '720p', credits_per_second: 6, usd_per_credit: 0.015 },
  '1080p': { resolution: '1080p', credits_per_second: 10, usd_per_credit: 0.015 },
});

const BYO_PROVIDERS = [
  'higgsfield_api_key',
  'higgsfield_connector',
  'anthropic_api_key',
  'openai_api_key',
  'cli_subscription',
];

const DEFAULT_OUTPUTS = [
  { id: 'ws_film_1', name: 'Main Cut', output: 'film_cut', aspect_ratio: '16:9' },
  { id: 'ws_trailer_1', name: 'Teaser Trailer', output: 'trailer', aspect_ratio: '16:9' },
  { id: 'ws_comic_1', name: 'Issue 1', output: 'comic_book', aspect_ratio: '2:3' },
  { id: 'ws_storyboard_1', name: 'Board Pass', output: 'storyboard', aspect_ratio: '16:9' },
];

const MIME_BY_EXT = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.mp4': 'video/mp4',
  '.wav': 'audio/wav',
  '.mp3': 'audio/mpeg',
  '.m4a': 'audio/mp4',
  '.ogg': 'audio/ogg',
  '.json': 'application/json; charset=utf-8',
};

function sanitizeId(raw, fallback = 'default') {
  const s = String(raw ?? '').trim().replace(/[^a-zA-Z0-9_.-]/g, '_');
  return s || fallback;
}

function nowIso() {
  return new Date().toISOString();
}

function providerRequestKey(ownerAuthId, projectId, requestId) {
  const digest = crypto.createHash('sha256')
    .update(JSON.stringify(['higgsfield', ownerAuthId, projectId, requestId]))
    .digest('hex');
  return 'mw_' + digest;
}


function createEmptyProjectState(projectId, name = 'Untitled project') {
  return {
    project_id: projectId,
    name,
    created_at: nowIso(),
    opened_at: nowIso(),
    cover_media_id: null,
    archived: false,
    outputs: structuredClone(DEFAULT_OUTPUTS),
    conversations: [
      {
        id: 'conv_main',
        title: 'Main cut',
        workspace_id: 'ws_film_1',
        output: 'film',
        aspect_ratio: '16:9',
        media_style: null,
        style_label: 'Cinematic',
      },
    ],
    story: {
      source_name: null,
      source_format: null,
      source_text: '',
      word_count: 0,
      ingested_at: null,
      comprehended_at: null,
      scenes: [],
      characters: [],
      locations: [],
      props: [],
      timePoints: [],
    },
    cards: {
      starter_generated: false,
      items: [],
      alerts: [],
      last_validated_at: null,
    },
    spatial: {
      revision: 0,
      stages: [
        { stage: 'World', status: 'pending' },
        { stage: 'Places/Openings', status: 'pending' },
        { stage: 'Dressing', status: 'pending' },
        { stage: 'Stand-ins', status: 'pending' },
        { stage: 'Motion', status: 'pending' },
        { stage: 'Cameras', status: 'pending' },
        { stage: 'Hydrate', status: 'pending' },
      ],
      scene_graph: null,
      scene_jsx: '',
      patch_history: [],
      checkReport: null,
      assets: {
        locationGrid: null,
        blockingStill: null,
        previsVideo: null,
      },
    },
    references: {
      style_collage: null,
      location_reference: null,
      entity_stamps: [],
    },
    production: {
      video_gate: {
        resolution: '720p',
        duration_seconds: 5,
        approved: false,
        approval_token: null,
        approved_at: null,
      },
      continuity_mode: 'starts',
      shot_packets: [],
      generations: [],
      balloon_patches: [],
      comic_pages: [],
      flipbook: null,
    },
    activity_log: [],
  };
}

function buildDemoLanternProject() {
  const proj = createEmptyProjectState('project_lantern', 'Lantern Harbor');
  proj.story = {
    source_name: 'lantern-harbor-sample.txt',
    source_format: 'text',
    source_text:
      'EXT. NORTH PIER - DUSK\nFog drifts across wet timber pilings. MARA (30s, rain-slicked wool coat) carries a BRASS LANTERN toward the lighthouse door.\nMARA\nThe boat is late.\nINT. LIGHTHOUSE ROOM - CONTINUOUS\nMara steps inside, setting the brass lantern on the oak chart table beside a brass compass.',
    word_count: 47,
    ingested_at: nowIso(),
    comprehended_at: null,
    scenes: [
      { sceneId: 'sc_01', title: 'North Pier Arrival', summary: 'Mara walks the wet pier with a brass lantern at dusk.', locationId: 'loc_pier' },
      { sceneId: 'sc_02', title: 'Lighthouse Chart Room', summary: 'Mara enters the lighthouse and sets down the lantern.', locationId: 'loc_lighthouse' },
    ],
    characters: [
      { entityId: 'ent_mara', name: 'Mara', role: 'character', appearance: 'Rain-slicked navy wool coat, dark braided hair, weathered boots.' },
    ],
    locations: [
      { entityId: 'ent_pier', name: 'North Pier', role: 'location', description: 'Wet timber pier overlooking dark harbor water in coastal dusk.' },
      { entityId: 'ent_lighthouse', name: 'Lighthouse Room', role: 'location', description: 'Circular stone room with an oak chart table and tall arched doorway.' },
    ],
    props: [
      { entityId: 'ent_lantern', name: 'Brass Lantern', role: 'prop', description: 'Oil-burning maritime lantern with tarnished brass handle.' },
    ],
    timePoints: [
      {
        tp_id: 'tp_0001',
        ordinal: 0,
        label: 'Wet Pier Approach',
        sceneId: 'sc_01',
        duration_seconds: 5,
        duration_source: 'model_estimate',
        timeAnchorMode: 'opus_context',
        audio_anchor_asset_id: null,
        action_summary: 'Mara walks down the wet timber pier carrying the glowing brass lantern.',
        dialogue: [{ speaker: 'Mara', text: 'The boat is late.' }],
      },
      {
        tp_id: 'tp_0002',
        ordinal: 1,
        label: 'Lighthouse Threshold',
        sceneId: 'sc_02',
        duration_seconds: 4,
        duration_source: 'model_estimate',
        timeAnchorMode: 'opus_context',
        audio_anchor_asset_id: null,
        action_summary: 'Mara opens the heavy oak door and sets the lantern on the chart table.',
        dialogue: [],
      },
    ],
  };
  return proj;
}

export function buildGuidedHarness(proj) {
  const hasStory = proj.story.timePoints.length > 0;
  const hasCards = proj.cards.starter_generated || proj.cards.items.length > 0;
  const checkPassed = Boolean(proj.spatial.checkReport?.passed);
  const hasLocGrid = Boolean(proj.spatial.assets.locationGrid);
  const hasBlocking = Boolean(proj.spatial.assets.blockingStill);
  const hasPrevisMp4 = Boolean(proj.spatial.assets.previsVideo);
  const hasSpatial = checkPassed && hasLocGrid && hasBlocking && hasPrevisMp4;
  const hasRefs = Boolean(proj.references.style_collage) && hasLocGrid && proj.cards.alerts.length === 0;
  const hasShot = proj.production.shot_packets.length > 0;
  const hasDeliverable = hasShot || Boolean(proj.production.flipbook?.mp4_url) || proj.production.generations.length > 0;

  const steps = [
    {
      step_id: 'story_intake',
      destination: 'story',
      label: 'Story Intake & Two-Step Comprehension',
      status: hasStory ? 'completed' : 'ready',
      prerequisite_notice: hasStory ? null : 'Upload a .docx, .pdf, or script text and run Two-Step Comprehension.',
    },
    {
      step_id: 'engine_cards',
      destination: 'overview',
      label: 'Engine-Made Starter Cards',
      status: hasCards ? 'completed' : hasStory ? 'ready' : 'pending',
      prerequisite_notice: hasCards ? null : hasStory ? 'Ready to synthesize orthogonal starter cards.' : 'Requires comprehended story beats first.',
    },
    {
      step_id: 'spatial_previs',
      destination: 'scenes',
      label: 'SpatialLang 3D Previs & 3-Stage CheckReport',
      status: hasSpatial ? 'completed' : hasStory ? 'ready' : 'pending',
      prerequisite_notice: hasSpatial
        ? null
        : hasStory
          ? 'Build 7-stage 3D scene, pass 3-stage CheckReport (>=60% frame & 0 dead frames), and render @image1 Location Grid + Previs MP4.'
          : 'Requires comprehended story scenes before building 3D SpatialLang previs.',
    },
    {
      step_id: 'references_lock',
      destination: 'references',
      label: 'Style Collage, EXIF-1/D9 & Orthogonal Cards',
      status: hasRefs ? 'completed' : hasLocGrid ? 'ready' : 'pending',
      prerequisite_notice: hasRefs
        ? null
        : hasLocGrid
          ? 'Build fixed Style Collage sheet and resolve any orthogonal card conflicts.'
          : 'Requires Actor-Free 3D Location Capture Grid (@image1) from Scenes first.',
    },
    {
      step_id: 'production_gate',
      destination: 'production',
      label: '7-Part Prompt Compile & One Human Video Gate',
      status: hasShot && proj.production.video_gate.approved ? 'completed' : hasSpatial ? 'ready' : 'pending',
      prerequisite_notice:
        hasShot && proj.production.video_gate.approved
          ? null
          : hasSpatial
            ? 'Approve One Human Video Quality Gate and compile 7-part shot packet.'
            : 'Hard 3D Gate (missing_spatial_previs_grounding): pass 3D CheckReport and render Location Grid + Blocking Still + Previs MP4 first.',
    },
    {
      step_id: 'delivery_scorecard',
      destination: 'delivery',
      label: 'Delivery Scorecard & Final Package',
      status: hasDeliverable ? 'completed' : hasShot ? 'ready' : 'pending',
      prerequisite_notice: hasDeliverable ? null : 'Compile at least one shot packet or assemble a voiced flipbook first.',
    },
  ];

  return {
    ready: steps.filter((s) => s.status === 'ready'),
    pending: steps.filter((s) => s.status === 'pending'),
    completed: steps.filter((s) => s.status === 'completed'),
    prerequisite_notices: steps.filter((s) => s.prerequisite_notice).map((s) => ({
      step_id: s.step_id,
      destination: s.destination,
      status: s.status,
      notice: s.prerequisite_notice,
    })),
    steps,
  };
}

export function buildVideoQualityTable(durationSeconds = 5, selectedResolution = '720p') {
  const dur = Math.max(0.5, Number(durationSeconds) || 5);
  return Object.values(VIDEO_QUALITY_RATES).map((tier) => {
    const totalCredits = Math.round(tier.credits_per_second * dur * 100) / 100;
    const estUsd = Math.round(totalCredits * tier.usd_per_credit * 100) / 100;
    return {
      resolution: tier.resolution,
      credits_per_second: tier.credits_per_second,
      duration_seconds: dur,
      total_credits: totalCredits,
      estimated_usd: estUsd,
      selected: tier.resolution === selectedResolution,
    };
  });
}

export function createV2CompositionStore({
  dataDir, pgSql = null, env = process.env, higgsfieldPortFactory = null, localVault = false,
  storyOwner = null, sourceStorage = null, publicStoryPort = null, workspaceViews = null, projectJoin = null,
  spatialAssetResolver = null, spatialOwner = null, spatialContext = null, diagnosticSpatialStore = false, mediaAssets = null, mediaContext = null, mediaEffectGateway = null, mediaExecution = null,
}) {
  const rootDir = path.join(dataDir, 'v2-store');
  const projectsDir = path.join(rootDir, 'projects');
  const assetsDir = path.join(rootDir, 'assets');
  const vaultFile = path.join(rootDir, 'vault.json');
  fs.mkdirSync(projectsDir, { recursive: true });
  fs.mkdirSync(assetsDir, { recursive: true });

  const masterKeyHex = resolveVaultMasterKeyHex(env);
  const projectLocks = new Map();
  let seedPromise = null;
  let vaultLock = Promise.resolve();

  async function withVaultLock(fn) {
    const prev = vaultLock;
    let release;
    vaultLock = new Promise((r) => { release = r; });
    await prev;
    try {
      return await fn();
    } finally {
      release();
    }
  }

  async function withProjectLock(projectId, fn) {
    const prev = projectLocks.get(projectId) || Promise.resolve();
    let release;
    const cur = new Promise((r) => { release = r; });
    const pending = prev.then(() => cur);
    projectLocks.set(projectId, pending);
    await prev;
    try {
      return await fn();
    } finally {
      release();
      if (projectLocks.get(projectId) === pending) projectLocks.delete(projectId);
    }
  }

  function projectPath(projectId) {
    return path.join(projectsDir, sanitizeId(projectId) + '.json');
  }

  async function saveProject(proj) {
    if (workspaceViews) return workspaceViews.save(proj);
    const p = projectPath(proj.project_id);
    const tmp = `${p}.${process.pid}.${crypto.randomUUID()}.tmp`;
    await fsp.writeFile(tmp, JSON.stringify(proj, null, 2), 'utf8');
    try {
      await fsp.rename(tmp, p);
    } catch (err) {
      await fsp.unlink(tmp).catch(() => {});
      throw err;
    }
    return proj;
  }

  async function ensureSeeded() {
    if (!seedPromise) {
      seedPromise = withProjectLock('__seed__', async () => {
        const files = await fsp.readdir(projectsDir).catch(() => []);
        if (files.filter((f) => f.endsWith('.json')).length === 0) {
          await saveProject(buildDemoLanternProject());
        }
      }).catch((err) => {
        seedPromise = null;
        throw err;
      });
    }
    return seedPromise;
  }

  async function loadWorkspaceProjection(projectId, { createIfDemo = true } = {}) {
    if (workspaceViews) {
      const cached=await workspaceViews.read(projectId);
      const view=await storyOwner.createStoryReadPort().readWorkspaceStory({
        projectId,ownerAuthId:currentStudioPrincipal(),sourceId:cached?.story?.source_id ?? null,
      });
      if (!view) return null;
      const workspace=cached ?? createEmptyProjectState(projectId,view.title);
      if (!cached) workspace.created_at=view.createdAt;
      return applyStoryView(workspace,view);
    }
    const id = sanitizeId(projectId);
    const p = projectPath(id);
    if (fs.existsSync(p)) {
      return JSON.parse(await fsp.readFile(p, 'utf8'));
    }
    if (createIfDemo && id === 'project_lantern') {
      await ensureSeeded();
      if (fs.existsSync(p)) {
        return JSON.parse(await fsp.readFile(p, 'utf8'));
      }
      return withProjectLock('__seed_lantern__', async () => {
        if (fs.existsSync(p)) return JSON.parse(await fsp.readFile(p, 'utf8'));
        const demo = buildDemoLanternProject();
        await saveProject(demo);
        return demo;
      });
    }
    return null;
  }

  function emptySpatialProjection() {
    return { revision: 0, ownerRevision: 0, ownerUnavailable: !spatialOwner,
      scene_graph: null, scene_jsx: null, engine_state: null, checkReport: null,
      stages: [], patch_history: [], worldBundle: null,
      assets: { locationGrid: null, blockingStill: null, previsVideo: null } };
  }

  async function loadProject(projectId, options = {}) {
    const proj = await loadWorkspaceProjection(projectId, options);
    if (!proj) return null;
    if (spatialOwner) {
      const ctx = await spatialContext(projectId, options.userId, { access: 'read' });
      proj.spatial = await spatialOwner.read(ctx) ?? emptySpatialProjection();
      const changedStory = proj.spatial.story_revision !== undefined && proj.spatial.story_revision !== (proj.story.revision ?? null);
      const changedCompiledScene = proj.spatial.checkReport?.passed && proj.spatial.checkReport.provenance?.contentDigest !== proj.spatial.compiledDigest;
      if ((changedStory || changedCompiledScene) && proj.spatial.checkReport) {
        proj.spatial.checkReport = { ...proj.spatial.checkReport, passed: false, out_of_date: true,
          qualification: { ...(proj.spatial.checkReport.qualification ?? {}), passed: false, reason: changedStory ? 'story_revision_changed' : 'compiled_scene_changed' } };
      }
    } else if (!diagnosticSpatialStore) {
      proj.spatial = emptySpatialProjection();
    }
    return proj;
  }

  async function spatialWriteContext(projectId, userId) {
    if (!spatialOwner || typeof spatialContext !== 'function') {
      if (diagnosticSpatialStore) return null;
      throw Object.assign(new Error('spatial_owner_unavailable'), { status: 503 });
    }
    return spatialContext(projectId, userId, { access: 'write' });
  }

  async function persistSpatialState(proj, ctx, requestId) {
    if (spatialOwner) {
      await spatialOwner.save(ctx, { requestId: requestId ?? `spatial_${crypto.randomUUID()}`,
        expectedOwnerRevision: proj.spatial.ownerRevision ?? 0, spatial: proj.spatial, title: proj.name });
      proj.spatial = await spatialOwner.read(ctx);
    }
    try { await saveProject(proj); }
    catch (error) {
      // This is a disposable Studio projection: an owner commit is never undone
      // or replaced by a concurrent workspace edit. Next read overlays the owner.
      if (!spatialOwner || error?.code !== 'workspace_revision_conflict') throw error;
    }
  }

  async function listProjects() {
    if (workspaceViews) {
      const projects=await storyOwner.createStoryReadPort().listOwnedProjects({ownerAuthId:currentStudioPrincipal()});
      const metadata=new Map((await workspaceViews.list()).map(proj=>[proj.project_id,proj]));
      return projects.map(item=>{
        const proj=metadata.get(item.projectId);
        return {project_id:item.projectId,name:proj?.name ?? item.title,source_name:proj?.story?.source_name ?? '',
          cover_media_id:proj?.cover_media_id ?? null,archived:Boolean(proj?.archived),
          created_at:item.createdAt,opened_at:proj?.opened_at ?? null};
      });
    }
    await ensureSeeded();
    const files = await fsp.readdir(projectsDir).catch(() => []);
    const out = [];
    for (const f of files) {
      if (!f.endsWith('.json')) continue;
      try {
        const proj = JSON.parse(await fsp.readFile(path.join(projectsDir, f), 'utf8'));
        out.push({
          project_id: proj.project_id,
          name: proj.name,
          source_name: proj.story?.source_name ?? '',
          cover_media_id: proj.cover_media_id ?? null,
          archived: Boolean(proj.archived),
          created_at: proj.created_at,
          opened_at: proj.opened_at,
        });
      } catch {
        // ignore corrupt temp files
      }
    }
    return out.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
  }

  async function createProject(name, ownerAuthId, userId = null) {
    const cleanName = String(name ?? '').trim() || 'Untitled project';
    const id = 'project_' + crypto.randomUUID().replace(/-/g, '').slice(0, 16);
    const proj = createEmptyProjectState(id, cleanName);
    if (workspaceViews) await storyOwner.createProject({projectId:id,ownerAuthId,title:cleanName});
    // A new project joins its owner domains: the Media route and fence, and the Spatial fence (studio/project-join.mjs).
    if (projectJoin && workspaceViews && ownerAuthId) await projectJoin.join({ projectId: id, ownerAuthId, userId });
    await saveProject(proj);
    return proj;
  }

  async function updateProjectMeta(projectId, patch = {}) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) return null;
      if (typeof patch.name === 'string' && patch.name.trim()) proj.name = patch.name.trim();
      if (typeof patch.archived === 'boolean') proj.archived = patch.archived;
      if (typeof patch.opened_at === 'string') proj.opened_at = patch.opened_at;
      await saveProject(proj);
      return proj;
    });
  }

  function pushActivity(proj, stage, summary) {
    proj.activity_log = [
      { id: 'act_' + crypto.randomUUID().slice(0, 10), at: nowIso(), stage, summary },
      ...(proj.activity_log || []).slice(0, 49),
    ];
  }

  async function registerOwnedAsset(projectId, userId, { ownerContext = null, ...params }) {
    if (!mediaAssets || typeof mediaContext !== 'function') throw Object.assign(new Error('media_owner_unavailable'), { status: 503 });
    const ctx = await mediaContext(projectId, userId);
    if (ownerContext && ['projectId', 'ownerAuthId', 'expectedEpoch', 'callerImpl'].some((key) => ownerContext[key] !== ctx[key])) {
      throw Object.assign(new Error('media_owner_context_mismatch'), { status: 409 });
    }
    const asset = await mediaAssets.register(ctx, params);
    return { ...asset, ownerRegistered: true, bytes: asset.byteSize,
      url: '/studio-api/v2/projects/' + encodeURIComponent(projectId) + '/assets/' + encodeURIComponent(asset.assetId) };
  }

  async function applyOwnedAudioAnchor(proj, tp, saved, mode, userId, requestId, expectedRevision = tp.revision, observation = null) {
    if (!storyOwner || !mediaAssets || !proj.story.source_id) throw Object.assign(new Error('owned_audio_observation_unavailable'), { status: 503 });
    if (!Number.isSafeInteger(expectedRevision)) throw Object.assign(new Error('time_point_revision_required'), { status: 409 });
    const ctx = await mediaContext(proj.project_id, userId, { access: 'read' });
    const measured = observation ?? await mediaAssets.readAudioMeasurement(ctx, { assetId: saved.assetId, expectedSha256: saved.sha256 });
    if(measured.assetId!==saved.assetId||measured.sha256!==saved.sha256||measured.revision!==saved.sha256||measured.measurementKind!=='container_probe'||measured.evidenceScope!=='local_file'||!Number.isFinite(measured.durationSeconds)||measured.durationSeconds<=0)throw Object.assign(new Error('audio_measurement_evidence_required'),{code:'audio_measurement_evidence_required',status:422});
    const receipt = await storyOwner.patchTimePoint({ projectId: proj.project_id, ownerAuthId: ctx.ownerAuthId,
      sourceId: proj.story.source_id, tpId: tp.tp_id, requestId, expectedRevision,
      patch: { timeAnchorMode: mode, duration_source: 'measured_audio', duration_seconds: measured.durationSeconds,
        audio_anchor_asset_id: saved.assetId } });
    const result = receipt?.result?.timePoint ?? receipt?.timePoint;
    if (!result) throw Object.assign(new Error('audio_anchor_receipt_incomplete'), { status: 503 });
    const updated = { ...tp, ...result, audio_anchor_sha256: saved.sha256, audio_url: saved.url };
    if (result.revision >= tp.revision) {
      proj.story.timePoints[proj.story.timePoints.findIndex(item => item.tp_id === tp.tp_id)] = updated;
      proj.story.revision = (proj.story.revision ?? 0) + 1;
    }
    return updated;
  }

  async function saveAsset(projectId, filename, bytes) {
    const safeProj = sanitizeId(projectId);
    const safeName = sanitizeId(filename);
    const dir = path.join(assetsDir, safeProj);
    await fsp.mkdir(dir, { recursive: true });
    const full = path.join(dir, safeName);
    await fsp.writeFile(full, bytes);
    const sha256 = crypto.createHash('sha256').update(bytes).digest('hex');
    return {
      assetId: safeName,
      url: `/studio-api/v2/projects/${encodeURIComponent(projectId)}/assets/${encodeURIComponent(safeName)}`,
      path: full,
      bytes: bytes.length,
      sha256,
    };
  }

  async function readAsset(projectId, assetId, userId) {
    if (mediaAssets) {
      const ctx = await mediaContext(projectId, userId, { access: 'read' });
      try {
        const asset = await mediaAssets.read(ctx, assetId);
        return { ...asset, contentType: asset.mimeType };
      } catch (error) { if (error.code === 'media_asset_not_found') return null; throw error; }
    }
    const segment = /^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$/;
    if (!segment.test(projectId) || !segment.test(assetId) || assetId.includes('..')) return null;
    const safeName = assetId;
    const full = path.join(assetsDir, projectId, safeName);
    if (!fs.existsSync(full)) return null;
    const ext = path.extname(safeName).toLowerCase();
    return {
      bytes: await fsp.readFile(full),
      contentType: MIME_BY_EXT[ext] || 'application/octet-stream',
      path: full,
    };
  }

  // ---------------- BYO Connections Vault ----------------
  function detectEnvProviders() {
    const detected = [];
    if (env.ANTHROPIC_API_KEY) {
      detected.push({ provider: 'anthropic_api_key', env_available: true, connected: true });
    }
    if (env.OPENAI_API_KEY || env.OPENAI_API) {
      detected.push({ provider: 'openai_api_key', env_available: true, connected: true });
    }
    if (env.HIGGSFIELD_API_KEY) {
      detected.push({ provider: 'higgsfield_api_key', env_available: true, connected: true });
    }
    return detected;
  }

  async function readLocalVaultMap() {
    if (!localVault) throw Object.assign(new Error('persistent_vault_unavailable'), { status: 503 });
    if (!fs.existsSync(vaultFile)) return {};
    try {
      return JSON.parse(await fsp.readFile(vaultFile, 'utf8'));
    } catch (error) {
      throw Object.assign(new Error('local_vault_unreadable', { cause: error }), { status: 503 });
    }
  }

  function requireVaultKey() {
    if (!masterKeyHex) throw Object.assign(new Error('vault_key_unavailable'), { status: 503 });
  }

  async function writeLocalVaultMap(map) {
    const tmp = `${vaultFile}.${process.pid}.${crypto.randomUUID()}.tmp`;
    await fsp.writeFile(tmp, JSON.stringify(map, null, 2), { encoding: 'utf8', mode: 0o600 });
    await fsp.rename(tmp, vaultFile);
  }

  async function listConnections(userId) {
    const adapters = await loadSiblingAdapters();
    const ownerUuid = toDeterministicUuid(userId);
    let rows;
    if (pgSql && adapters.runtimeConnections?.listByoConnections) {
      rows = await adapters.runtimeConnections.listByoConnections({ sql: pgSql, ownerAuthId: ownerUuid });
    } else {
      const map = await readLocalVaultMap();
      const userMap = map[ownerUuid] || {};
      rows = Object.values(userMap).map((r) => ({
        contract: 'studio.user_connection/1',
        connection_id: r.connection_id,
        owner_auth_id: ownerUuid,
        provider: r.provider,
        auth_mode: r.auth_mode,
        connected: r.status === 'connected',
        key_hint_last4: r.key_hint_last4 ?? null,
        cli_command_ref: r.cli_command_ref ?? null,
        status: r.status,
        label: r.label ?? null,
        last_verified_at: r.last_verified_at ?? null,
      }));
    }
    const normalized = rows.map((r) => ({
      contract: 'studio.user_connection/1',
      connection_id: r.connection_id || `conn_${r.provider}`,
      owner_auth_id: ownerUuid,
      provider: r.provider,
      auth_mode: r.auth_mode ?? r.authMode ?? 'api_key',
      connected: r.status ? r.status === 'connected' : Boolean(r.connected),
      key_hint_last4: r.key_hint_last4 ?? r.keyHintLast4 ?? null,
      cli_command_ref: r.cli_command_ref ?? r.cliCommandRef ?? null,
      status: r.status ?? (r.connected ? 'connected' : 'disconnected'),
      ...(r.label ? { label: r.label } : {}),
      last_verified_at: r.last_verified_at ?? r.lastVerifiedAt ?? null,
    }));
    return {
      connections: normalized,
      envDetected: localVault ? detectEnvProviders() : [],
    };
  }

  async function setConnection(userId, body) {
    const provider = String(body?.provider ?? '');
    if (!BYO_PROVIDERS.includes(provider)) {
      throw Object.assign(new Error(`Unsupported BYO provider "${provider}"`), { status: 400 });
    }
    const authMode =
      body?.auth_mode ??
      body?.authMode ??
      (provider === 'higgsfield_connector'
        ? 'oauth_connector'
        : provider === 'cli_subscription'
          ? 'cli_subscription'
          : 'api_key');
    const plaintextSecret = body?.plaintext_secret ?? body?.plaintextSecret ?? body?.secret ?? null;
    const cliCommandRef = body?.cli_command_ref ?? body?.cliCommandRef ?? null;
    const label = typeof body?.label === 'string' && body.label.trim() ? body.label.trim() : null;

    if (authMode === 'cli_subscription') {
      if (!cliCommandRef || !String(cliCommandRef).trim()) {
        throw Object.assign(new Error('cli_command_ref is required for cli_subscription'), { status: 400 });
      }
    } else if (!plaintextSecret || String(plaintextSecret).trim().length < 4) {
      throw Object.assign(new Error('plaintext_secret must be at least 4 characters'), { status: 400 });
    }

    const adapters = await loadSiblingAdapters();
    const ownerUuid = toDeterministicUuid(userId);
    requireVaultKey();
    if (pgSql && adapters.runtimeConnections?.setByoConnection) {
      const connection = await adapters.runtimeConnections.setByoConnection({
        sql: pgSql,
        ownerAuthId: ownerUuid,
        provider,
        authMode,
        plaintextSecret: plaintextSecret ? String(plaintextSecret).trim() : null,
        cliCommandRef: cliCommandRef ? String(cliCommandRef).trim() : null,
        masterKey: masterKeyHex,
      });
      return { connection, connections: (await listConnections(userId)).connections };
    }

    let envelope = null;
    if (plaintextSecret) {
      if (!adapters.runtime?.encryptByoSecret) {
        throw Object.assign(new Error('vault_encryption_unavailable'), { status: 503 });
      }
      envelope = adapters.runtime.encryptByoSecret({
        plaintextSecret: String(plaintextSecret).trim(),
        masterKey: masterKeyHex,
        keyVersion: 1,
        ownerAuthId: ownerUuid,
        provider,
      });
    }
    const hintLast4 =
      plaintextSecret && String(plaintextSecret).trim().length >= 4
        ? String(plaintextSecret).trim().slice(-4)
        : null;

    const record = {
      connection_id: `conn_${provider}_${ownerUuid.slice(0, 8)}`,
      owner_auth_id: ownerUuid,
      provider,
      auth_mode: authMode,
      connected: true,
      key_hint_last4: hintLast4,
      cli_command_ref: cliCommandRef ? String(cliCommandRef).trim() : null,
      status: 'connected',
      ...(label ? { label } : {}),
      last_verified_at: nowIso(),
      ...(envelope ? { envelope } : {}),
    };
    await withVaultLock(async () => {
      const map = await readLocalVaultMap();
      map[ownerUuid] ??= {};
      map[ownerUuid][provider] = record;
      await writeLocalVaultMap(map);
    });

    const { envelope: _drop, ...safeRecord } = record;
    const all = await listConnections(userId);
    return {
      connection: { contract: 'studio.user_connection/1', ...safeRecord },
      connections: all.connections,
    };
  }

  async function removeConnection(userId, provider) {
    if (!BYO_PROVIDERS.includes(provider)) {
      throw Object.assign(new Error(`Unsupported BYO provider "${provider}"`), { status: 400 });
    }
    const adapters = await loadSiblingAdapters();
    const ownerUuid = toDeterministicUuid(userId);
    if (pgSql && adapters.runtimeConnections?.removeByoConnection) {
      await adapters.runtimeConnections.removeByoConnection({
        sql: pgSql,
        ownerAuthId: ownerUuid,
        provider,
      });
      return { removed: true, provider, connections: (await listConnections(userId)).connections };
    }
    await withVaultLock(async () => {
      const map = await readLocalVaultMap();
      if (!map[ownerUuid]?.[provider]) return;
      delete map[ownerUuid][provider];
      await writeLocalVaultMap(map);
    });
    const all = await listConnections(userId);
    return { removed: true, provider, connections: all.connections };
  }

  async function verifyConnection(userId, provider) {
    if (!BYO_PROVIDERS.includes(provider)) {
      throw Object.assign(new Error(`Unsupported BYO provider "${provider}"`), { status: 400 });
    }
    const adapters = await loadSiblingAdapters();
    const ownerUuid = toDeterministicUuid(userId);
    requireVaultKey();
    if (pgSql && adapters.runtimeConnections?.verifyByoConnection) {
      return adapters.runtimeConnections.verifyByoConnection({
        sql: pgSql,
        ownerAuthId: ownerUuid,
        provider,
        masterKey: masterKeyHex,
      });
    }
    const map = await readLocalVaultMap();
    const entry = map[ownerUuid]?.[provider];
    if (!entry) {
      return { provider, connected: false, verified: false, status: 'disconnected', detail: 'not_configured' };
    }
    let verified = Boolean(entry.cli_command_ref);
    if (entry.envelope && adapters.runtime?.decryptByoSecret) {
      try {
        const dec = adapters.runtime.decryptByoSecret({
          ...entry.envelope,
          masterKey: masterKeyHex,
          ownerAuthId: ownerUuid,
          provider,
        });
        verified = typeof dec === 'string' && dec.length > 0;
      } catch {
        verified = false;
      }
    }
    return {
      provider,
      connected: verified,
      verified,
      key_hint_last4: entry.key_hint_last4 ?? null,
      status: verified ? 'connected' : 'invalid',
      detail: verified ? 'envelope_decrypted_and_aad_verified' : 'invalid_envelope',
    };
  }

  async function hasConnectedProvider(userId, provider) {
    const { connections } = await listConnections(userId);
    return Boolean(connections.find((c) => c.provider === provider && c.connected));
  }

  async function withResolvedSecret(userId, provider, callback) {
    const adapters = await loadSiblingAdapters();
    const ownerUuid = toDeterministicUuid(userId);
    requireVaultKey();
    if (pgSql && adapters.runtimeByoVault?.withDecryptedConnectionSecret) {
      return pgSql.begin(async (tx) => {
        await tx.unsafe('SET LOCAL ROLE role_studio_app');
        const claims = JSON.stringify({ sub: String(ownerUuid), role: 'authenticated' });
        await tx`SELECT set_config('request.jwt.claims', ${claims}, true)`;
        return adapters.runtimeByoVault.withDecryptedConnectionSecret(
          tx,
          { ownerAuthId: ownerUuid, provider, masterKey: masterKeyHex },
          callback,
        );
      });
    }
    const map = await readLocalVaultMap();
    const entry = map[ownerUuid]?.[provider];
    if (!entry || entry.status !== 'connected' || !entry.envelope || !adapters.runtime?.decryptByoSecret) {
      throw Object.assign(new Error(`BYO credential "${provider}" is not connected.`), {
        status: 403,
        code: 'byo_secret_missing',
        provider,
      });
    }
    let secret = adapters.runtime.decryptByoSecret({
      ...entry.envelope,
      masterKey: masterKeyHex,
      ownerAuthId: ownerUuid,
      provider,
    });
    if (!secret || typeof secret !== 'string') {
      throw Object.assign(new Error(`BYO credential "${provider}" could not be decrypted.`), {
        status: 403,
        code: 'byo_secret_missing',
        provider,
      });
    }
    const masked = {
      provider,
      keyHintLast4: entry.key_hint_last4 ?? null,
      authMode: entry.auth_mode ?? 'api_key',
    };
    try {
      return await callback({ masked, secret });
    } finally {
      secret = '';
    }
  }

  async function probeMediaDurationSeconds(filePath) {
    const metadata = await runFfprobe(filePath);
    const audioStream = metadata.streams?.find((stream) => stream.codec_type === 'audio');
    const duration = Number(audioStream?.duration ?? metadata.format?.duration);
    if (!audioStream || !Number.isFinite(duration) || duration <= 0) {
      throw Object.assign(new Error('measurable_audio_required'), { status: 422 });
    }
    return Math.round(duration * 1000) / 1000;
  }



  // ---------------- Story Intake & Two-Step Comprehension ----------------
  async function intakeStory(projectId, { fileName = 'script.txt', mimeType = 'text/plain', contentBase64 = null, text = null }, userId) {
    let extractedText = '';
    let format = 'text';
    if (typeof text === 'string' && text.trim()) {
      extractedText = text.trim();
      format = 'text';
    } else if (typeof contentBase64 === 'string' && contentBase64.trim()) {
      const bytes = Buffer.from(contentBase64, 'base64');
      const ext = path.extname(fileName).toLowerCase();
      const resolvedMime =
        ext === '.docx'
          ? 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
          : ext === '.pdf'
            ? 'application/pdf'
            : ext === '.fdx'
              ? 'application/x-fdx'
              : ext === '.md'
                ? 'text/markdown'
                : mimeType || 'text/plain';
      const converted = await toPlainText({ name: fileName, type: resolvedMime, bytes });
      extractedText = converted.text;
      format = converted.format;
    } else {
      throw Object.assign(new Error('text or contentBase64 is required'), { status: 400 });
    }

    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const words = extractedText.split(/\s+/).filter(Boolean).length;
      if (storyOwner) {
        const { storyComp } = await loadSiblingAdapters();
        if (!sourceStorage || !storyComp?.sliceSourceToTimePoints) {
          throw Object.assign(new Error('story_source_storage_unavailable'), { status: 503 });
        }
        const ownerAuthId = toDeterministicUuid(userId);
        const { source_sha256: sourceSha256 } = storyComp.sliceSourceToTimePoints(extractedText);
        const sourceId = 'source_' + crypto.createHash('sha256').update(projectId + ':' + sourceSha256).digest('hex').slice(0, 32);
        const assetId = ownerAuthId + '/' + projectId + '/' + sourceId + '.txt';
        const previous = await sourceStorage.getObject({ bucket: 'morpheus-sources', objectPath: assetId });
        const utf8 = Buffer.from(extractedText, 'utf8');
        if (previous && !previous.bytes.equals(utf8)) {
          throw Object.assign(new Error('story_source_encoding_conflict'), { status: 409 });
        }
        if (!previous) {
          await sourceStorage.putObject({
            bucket: 'morpheus-sources', objectPath: assetId, bytes: utf8,
            mimeType: 'text/plain', assetRole: 'CleanOriginal',
          });
        }
        await storyOwner.upsertSource({ projectId, ownerAuthId, sourceId, sourceSha256, assetId });
        proj.story.source_id = sourceId;
      }
      proj.story.revision = (proj.story.revision ?? 0) + 1;
      proj.story.comprehension_proposal = null;
      proj.story.source_name = fileName;
      proj.story.source_format = format;
      proj.story.source_text = storyOwner ? null : extractedText;
      proj.story.word_count = words;
      proj.story.ingested_at = nowIso();
      pushActivity(proj, 'story', `Ingested ${fileName} (${format}, ${words} words).`);
      await saveProject(proj);
      return {
        project_id: proj.project_id,
        fileName,
        format,
        wordCount: words,
        sourceId: proj.story.source_id ?? null,
        excerpt: extractedText.slice(0, 400),
      };
    });
  }

  async function comprehendStory(projectId, opts = {}, userId = 'local_dev_user') {
    if (!publicStoryPort) throw Object.assign(new Error('story_owner_dispatch_unavailable'), { status: 503 });
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const proposalId = opts.proposalId ?? 'proposal_' + crypto.randomUUID();
      const ownerAuthId = toDeterministicUuid(userId);
      const result = await publicStoryPort.comprehend({
        projectId, ownerAuthId, principalId: ownerAuthId, requestId: opts.requestId ?? proposalId,
        payload: { proposalId, sourceId: proj.story.source_id },
      });
      if (!result.data || result.outcome === 'blocked') {
        throw Object.assign(new Error(result.error?.code ?? 'story_dispatch_unavailable'), { status: 409 });
      }
      proj.story.comprehension_proposal = {
        proposalId, status: result.data.status, coverage: result.data.proposal?.coverage ?? null,
      };
      await saveProject(proj);
      return proj.story.comprehension_proposal;
    });
  }

  async function adoptStoryProposal(projectId, { proposalId, requestId } = {}, userId) {
    if (!proposalId) throw Object.assign(new Error('story_proposal_required'), { status: 422 });
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const ownerAuthId = toDeterministicUuid(userId);
      const existing = storyOwner
        ? await storyOwner.getComprehensionProposal({ projectId, ownerAuthId, proposalId })
        : proj.story.comprehension_proposal;
      if (existing?.proposalId !== proposalId || !['completed', 'adopted'].includes(existing.status)) {
        throw Object.assign(new Error('story_proposal_not_ready'), { status: 422 });
      }
      if (storyOwner && existing.sourceId !== proj.story.source_id) {
        throw Object.assign(new Error('story_proposal_source_changed'), { status: 409 });
      }
      if (proj.story.adopted_proposal_id === proposalId) {
        return { status: 'adopted', timePointCount: proj.story.timePoints.length };
      }
      if (storyOwner && existing.status !== 'adopted') {
        await storyOwner.adoptComprehensionProposal({
          projectId, ownerAuthId, proposalId,
          requestId: requestId ?? 'adopt_' + proposalId,
        });
      }
      const proposal = storyOwner ? existing.result : existing;
      const entities = proposal.frozenBundle?.lexicon?.entities ?? [];
      const labelByEntity = Object.fromEntries(entities.map((entity) => [entity.entityId, entity.displayLabel]));
      const byClass = (kind) => entities.filter((entity) => entity.entityClass === kind).map((entity) => ({
        entityId: entity.entityId, name: entity.displayLabel, description: entity.baseAppearance,
      }));
      proj.story.timePoints = proposal.timePoints.map((tp) => ({
        ...tp, timeAnchorMode: 'opus_context',
        dialogue: tp.dialogue?.map((line) => ({
          ...line, speaker: labelByEntity[line.speaker_entity_id] ?? null,
        })) ?? [],
      }));
      proj.story.characters = byClass('character');
      proj.story.locations = byClass('location');
      proj.story.props = byClass('prop');
      proj.story.comprehended_at = nowIso();
      proj.story.comprehension_proposal = { proposalId, status: 'adopted', coverage: proposal.coverage };
      proj.story.adopted_proposal_id = proposalId;
      proj.story.revision = (proj.story.revision ?? 0) + 1;
      await saveProject(proj);
      return { status: 'adopted', timePointCount: proj.story.timePoints.length };
    });
  }

  /**
   * Authored output order (`story.presentation_plan/1`): one output's shots, in the order the person set. Each item is one time
   * point with its current length and audio anchor. A stale expectedRevision is refused so two editors cannot silently overwrite.
   * With an installed Story owner the plan is written there; the Studio keeps its projection for the Timeline lens.
   */
  async function savePresentationPlan(projectId, cmd, userId) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const outputWorkspaceId = cmd?.outputWorkspaceId;
      const output = (proj.outputs ?? []).find((o) => o.id === outputWorkspaceId);
      if (!output) throw Object.assign(new Error('output_workspace_not_found'), { status: 404 });
      const order = Array.isArray(cmd?.order) ? cmd.order : null;
      const byId = new Map(proj.story.timePoints.map((t) => [t.tp_id, t]));
      if (!order || !order.length || new Set(order).size !== order.length || order.some((id) => !byId.has(id))) {
        throw Object.assign(new Error('presentation_order_invalid'), { status: 422 });
      }
      proj.presentation_plans ??= {};
      const current = proj.presentation_plans[outputWorkspaceId] ?? null;
      const currentRevision = current?.planRevision ?? 0;
      if (cmd.expectedRevision !== undefined && cmd.expectedRevision !== null && cmd.expectedRevision !== currentRevision) {
        throw Object.assign(new Error('presentation_plan_revision_conflict'), { status: 409, currentRevision });
      }
      const modes = new Set(order.map((id) => byId.get(id).timeAnchorMode || 'opus_context'));
      const plan = {
        contract: 'story.presentation_plan/1',
        projectId,
        outputWorkspaceId,
        medium: output.output,
        planRevision: currentRevision + 1,
        timeAnchorMode: modes.size === 1 ? [...modes][0] : 'opus_context',
        items: order.map((id, orderIndex) => {
          const tp = byId.get(id);
          return {
            shotOrPageId: `${outputWorkspaceId}_shot_${orderIndex + 1}`,
            orderIndex,
            tpSpan: [id, id],
            duration_seconds: Number(tp.duration_seconds) > 0 ? Number(tp.duration_seconds) : 1,
            ...(tp.audio_anchor_asset_id ? { audio_anchor_asset_id: tp.audio_anchor_asset_id } : {}),
          };
        }),
      };
      const check = validateContract('story.presentation_plan/1', plan);
      if (!check.valid) throw Object.assign(new Error('presentation_plan_invalid'), { status: 422, errors: check.errors });
      if (storyOwner?.upsertPresentationPlan) {
        await storyOwner.upsertPresentationPlan({
          projectId, ownerAuthId: toDeterministicUuid(userId), requestId: cmd.requestId ?? `plan_${crypto.randomUUID()}`,
          outputWorkspaceId, medium: plan.medium, planRevision: plan.planRevision, timeAnchorMode: plan.timeAnchorMode, items: plan.items,
        });
      }
      proj.presentation_plans[outputWorkspaceId] = plan;
      pushActivity(proj, 'story', `Set the order of ${output.name}: ${order.length} shots (plan ${plan.planRevision}).`);
      await saveProject(proj);
      return { plan };
    });
  }

  async function patchTimePoint(projectId, cmd, userId) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const tpId = cmd?.tpId || cmd?.tp_id;
      const idx = proj.story.timePoints.findIndex((t) => t.tp_id === tpId);
      if (idx < 0) throw Object.assign(new Error(`Unknown time point ${tpId}`), { status: 404 });
      const patch = cmd?.patch || cmd || {};
      const cur = proj.story.timePoints[idx];
      if (patch.duration_source === 'measured_audio' || patch.audio_anchor_asset_id !== undefined
        || patch.timeAnchorMode && patch.timeAnchorMode !== cur.timeAnchorMode
        || cur.duration_source === 'measured_audio' && patch.duration_seconds !== undefined) {
        throw Object.assign(new Error('audio_anchor_requires_measured_asset'), { status: 422 });
      }
      const nextDur = patch.duration_seconds !== undefined ? Number(patch.duration_seconds) : cur.duration_seconds;
      if (!Number.isFinite(nextDur) || nextDur <= 0) {
        throw Object.assign(new Error('duration_seconds must be > 0'), { status: 400 });
      }
      const updated = {
        ...cur,
        duration_seconds: Number(nextDur.toFixed(3)),
        duration_source: patch.duration_seconds !== undefined ? 'user_edit' : cur.duration_source,
        ...(typeof patch.label === 'string' ? { label: patch.label } : {}),
        ...(typeof patch.action_summary === 'string' ? { action_summary: patch.action_summary } : {}),
      };
      if (storyOwner && (patch.duration_seconds !== undefined || typeof patch.action_summary === 'string')) {
        if (!proj.story.source_id) throw Object.assign(new Error('story_source_required'), { status: 422 });
        await storyOwner.patchTimePoint({
          projectId, ownerAuthId: toDeterministicUuid(userId), sourceId: proj.story.source_id, tpId,
          requestId: cmd.requestId,
          patch: {
            ...(patch.duration_seconds !== undefined ? {
              duration_seconds: updated.duration_seconds, duration_source: 'user_edit',
            } : {}),
            ...(typeof patch.action_summary === 'string' ? { action_summary: patch.action_summary } : {}),
          },
        });
      }
      proj.story.timePoints[idx] = updated;
      proj.story.revision = (proj.story.revision ?? 0) + 1;
      pushActivity(proj, 'story', `Patched ${tpId}: ${updated.duration_seconds}s (${updated.timeAnchorMode}).`);
      await saveProject(proj);
      return { timePoint: updated, timePoints: proj.story.timePoints };
    });
  }

  async function generateAudioFirst(projectId, opts = {}, userId = 'local_dev_user') {
    if (!opts.dryRun && opts.live !== false && (!storyOwner || !mediaAssets)) throw Object.assign(new Error('owned_audio_observation_unavailable'), { status: 503 });
    const adapters = await loadSiblingAdapters();
    const voiceId = opts.voice_id ?? opts.voiceId ?? opts.voice;
    const voiceType = opts.voice_type ?? opts.voiceType;
    if (!voiceId || !['preset', 'element'].includes(voiceType)) {
      throw Object.assign(new Error('higgsfield_voice_selection_required'), { status: 422 });
    }
    if(opts.submissionRequestId&&opts.retry!==true)throw Object.assign(new Error('retry_identity_requires_explicit_retry'),{status:422});
    const requestId = opts.submissionRequestId ?? opts.requestId ?? `req_${crypto.randomUUID()}`;
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId,{userId});
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const tp = proj.story.timePoints.find((item) => item.tp_id === opts.tpId);
      if (!tp) throw Object.assign(new Error('time_point_required'), { status: 422 });
      if(opts.sourceId!==undefined&&opts.sourceId!==proj.story.source_id)throw Object.assign(new Error('audio_source_revision_conflict'),{code:'revision_conflict',status:409});
      const prompt = tp.dialogue?.map((line) => line.text).filter(Boolean).join('\n') ?? '';
      if (!prompt.trim()) throw Object.assign(new Error('spoken_line_required'), { status: 422 });
      const inputFingerprint = crypto.createHash('sha256').update(adapters.contracts.canonicalizeJcs({
        modelId: 'text2speech_v2', prompt, voiceId, voiceType,
        tpId: tp.tp_id, storyRevision: proj.story.revision ?? null,
      })).digest('hex');
      const existing = proj.production.generations.find((job) => job.request_id === requestId);
      if (existing && !mediaExecution) {
        if (existing.kind !== 'tts' || existing.tp_id !== tp.tp_id || existing.input_fingerprint_sha256 !== inputFingerprint) {
          throw Object.assign(new Error('request_payload_conflict'), { status: 409 });
        }
        return { status: existing.status, generation: existing };
      }
      if (opts.dryRun || opts.live === false) return { status: 'prepared', model_id: 'text2speech_v2' };
      if(mediaExecution){
        if(!proj.story.source_id||!Number.isSafeInteger(tp.revision))throw Object.assign(new Error('current_time_point_required'),{status:409});
        const ctx=await mediaContext(projectId,userId);
        const existingOwned=await mediaExecution.findByRequest(ctx,requestId);
        const promptDigest=crypto.createHash('sha256').update(prompt).digest('hex');
        if(existingOwned){
          const previous=existingOwned.metadata;
          if(previous.voiceId!==voiceId||previous.voiceType!==voiceType||previous.promptDigest!==promptDigest||previous.tpId!==tp.tp_id||previous.sourceId!==proj.story.source_id||opts.expectedRevision!==undefined&&previous.tpRevision!==opts.expectedRevision)throw Object.assign(new Error('request_payload_conflict'),{status:409});
          if(opts.retry===true){
            if(tp.revision!==previous.tpRevision)throw Object.assign(new Error('audio_time_point_revision_conflict'),{code:'revision_conflict',status:409});
            const retried=await mediaExecution.submit(ctx,{requestId,kind:'tts',connectionProvider:'higgsfield_connector',
              request:{provider:'higgsfield',modelId:'text2speech_v2',kind:'tts',payload:{prompt,voice_id:voiceId,voice_type:voiceType,variant:'elevenlabs'}},metadata:previous,retry:true});
            const generation=cacheExecutionView(proj,retried);await saveProject(proj);return {status:generation.status,generation};
          }
          const generation=cacheExecutionView(proj,existingOwned);await saveProject(proj);return {status:generation.status,generation};
        }
        if(opts.submissionRequestId)throw Object.assign(new Error('retry_original_submission_mismatch'),{status:409});
        if(opts.expectedRevision!==undefined&&opts.expectedRevision!==tp.revision)throw Object.assign(new Error('audio_time_point_revision_conflict'),{code:'revision_conflict',status:409});
        const view=await mediaExecution.submit(ctx,{requestId,kind:'tts',connectionProvider:'higgsfield_connector',
          request:{provider:'higgsfield',modelId:'text2speech_v2',kind:'tts',payload:{prompt,voice_id:voiceId,voice_type:voiceType,variant:'elevenlabs'}},
          metadata:{medium:'audio',sourceId:proj.story.source_id,tpId:tp.tp_id,tpRevision:tp.revision,voiceId,voiceType,promptDigest}});
        const generation=cacheExecutionView(proj,view);await saveProject(proj);return {status:generation.status,generation};
      }
      const hfPort = makeHiggsfieldPortForUser(adapters, userId, projectId);
      const ownerAuthId = toDeterministicUuid(userId);
      if (typeof hfPort.prepareJob !== 'function') throw Object.assign(new Error('media_provider_preparation_unavailable'), { status: 503 });
      const payload = { prompt, voice_id: voiceId, voice_type: voiceType, variant: 'elevenlabs' };
      const preparedRequest = hfPort.prepareJob({ connection: { provider: 'higgsfield_connector' }, modelId: 'text2speech_v2', kind: 'tts', payload });
      const job = {
        generation_id: 'gen_' + crypto.randomUUID().slice(0, 10),
        request_id: requestId,
        provider_request_id: providerRequestKey(ownerAuthId, projectId, requestId),
        kind: 'tts',
        tp_id: tp.tp_id,
        source_id: proj.story.source_id,
        tp_revision: tp.revision,
        input_fingerprint_sha256: inputFingerprint,
        prepared_request: preparedRequest,
        story_revision: proj.story.revision ?? null,
        model_or_endpoint: 'text2speech_v2',
        connection_provider: 'higgsfield_connector',
        status: 'submit_pending',
        created_at: nowIso(),
      };
      proj.production.generations.unshift(job);
      await saveProject(proj);
      const submission = await hfPort.submitJob({
        ownerAuthId,
        connection: { provider: job.connection_provider },
        requestId: job.provider_request_id,
        kind: 'tts',
        modelId: job.model_or_endpoint,
        payload,
        expectedRequestDigestSha256: job.prepared_request.requestDigestSha256,
      });
      job.status = submission.status === 'submitted' && submission.providerJobId ? 'in_progress'
        : (submission.status === 'dispatch_uncertain' || submission.providerJobId) ? 'needs_check' : 'failed';
      job.provider_job_id = submission.providerJobId ?? null;
      job.effect_permit_id = submission.permitId ?? null;
      job.error_code = submission.code ?? submission.uncertaintyReason ?? null;
      await saveProject(proj);
      return { status: job.status, generation: job };
    });
  }

  async function listHiggsfieldVoices(userId, cursor) {
    const adapters = await loadSiblingAdapters();
    const port = makeHiggsfieldPortForUser(adapters, userId);
    if (typeof port.listVoices !== 'function') {
      throw Object.assign(new Error('higgsfield_voice_catalog_unavailable'), { status: 503 });
    }
    return port.listVoices({
      ownerAuthId: toDeterministicUuid(userId),
      connection: { provider: 'higgsfield_connector' },
      cursor,
    });
  }

  async function uploadSuppliedAudio(projectId, opts = {}, userId) {
    const { tpId, fileName = 'supplied_audio.wav', contentBase64, requestId = 'audio_' + crypto.randomUUID(),
      existingAssetId = null, expectedSha256 = null, audioScope = 'per_time_point', span = null,
      sourceId = null, expectedRevision = null } = opts;
    if (!storyOwner || !mediaAssets) throw Object.assign(new Error('owned_audio_observation_unavailable'), { status: 503 });
    if(audioScope!=='per_time_point')throw Object.assign(new Error('whole_track_audio_alignment_required'),{code:'whole_track_audio_alignment_required',status:422});
    if(span && (!Number.isFinite(span.startSeconds)||!Number.isFinite(span.endSeconds)||span.startSeconds!==0||span.endSeconds<=span.startSeconds))throw Object.assign(new Error('partial_audio_span_unsupported'),{code:'partial_audio_span_unsupported',status:422});
    if(Boolean(existingAssetId)===Boolean(contentBase64))throw Object.assign(new Error('exactly_one_audio_source_required'),{status:422});
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId,{userId});
      const tp = proj?.story.timePoints.find(item => item.tp_id === tpId);
      if (!tp || !Number.isSafeInteger(tp.revision)) throw Object.assign(new Error('current_time_point_required'), { status: 409 });
      if(sourceId!==null && sourceId!==proj.story.source_id)throw Object.assign(new Error('audio_source_revision_conflict'),{code:'revision_conflict',status:409});
      const ctx = await mediaContext(projectId, userId, { access: 'read' });
      let bytes,mimeType;
      if(existingAssetId){
        const original=await mediaAssets.read(ctx,existingAssetId);
        if(!original.mimeType?.startsWith('audio/'))throw Object.assign(new Error('audio_asset_required'),{status:422});
        if(!expectedSha256||original.sha256!==expectedSha256)throw Object.assign(new Error('audio_asset_digest_mismatch'),{status:409});
        bytes=original.bytes;mimeType=original.mimeType;
      }else{
        const ext = path.extname(fileName).toLowerCase();
        if (!['.wav', '.mp3', '.m4a', '.ogg'].includes(ext)) throw Object.assign(new Error('unsupported_audio_format'), { status: 422 });
        if(typeof contentBase64!=='string'||!contentBase64||contentBase64.length>28*1024*1024||!/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(contentBase64))throw Object.assign(new Error('supplied_audio_required'),{status:422});
        bytes = Buffer.from(contentBase64, 'base64');mimeType=MIME_BY_EXT[ext];
      }
      if(!bytes?.length)throw Object.assign(new Error('supplied_audio_required'),{status:422});
      const sha256 = crypto.createHash('sha256').update(bytes).digest('hex');
      if(expectedSha256&&sha256!==expectedSha256)throw Object.assign(new Error('audio_asset_digest_mismatch'),{status:409});
      // Preserve the legacy upload fingerprint when no stored-reference/span
      // extension is used, so existing request receipts remain replayable.
      const identity=[proj.story.source_id,tpId,mimeType,sha256];
      if(existingAssetId||span)identity.push(existingAssetId,span);
      const fingerprint=crypto.createHash('sha256').update(JSON.stringify(identity)).digest('hex');
      const previous = proj.production.audio_uploads?.[requestId];
      if (previous) {
        if (previous.fingerprint !== fingerprint || expectedRevision!==null&&previous.audioAsset.metadata?.audioBinding?.tpRevision!==expectedRevision) {
          throw Object.assign(new Error('request_payload_conflict'), { status: 409 });
        }
        if(previous.audioObservation)return { audioAsset: previous.audioAsset, timePoint: previous.timePoint, audioObservation:previous.audioObservation, timePoints: proj.story.timePoints };
        // Legacy receipt without measurement: reconstruct through owner bytes
        // and the idempotent Story receipt below; never invent observation data.
      }
      const assetId='audio_'+crypto.createHash('sha256').update(JSON.stringify([ctx.ownerAuthId,projectId,requestId])).digest('hex');
      let existing;
      try {existing=await mediaAssets.read(ctx,assetId);}catch(error){if(error.code!=='media_asset_not_found')throw error;}
      let saved,revision=tp.revision;
      if(existing){
        const binding=existing.metadata?.audioBinding;
        if(existing.sha256!==sha256||existing.mimeType!==mimeType||!binding||binding.sourceId!==proj.story.source_id||binding.tpId!==tpId||binding.anchorMode!=='supplied_audio'||!Number.isSafeInteger(binding.tpRevision)||expectedRevision!==null&&binding.tpRevision!==expectedRevision||existingAssetId&&(binding.sourceAssetId!==existingAssetId||binding.sourceAssetSha256!==sha256))throw Object.assign(new Error('request_payload_conflict'),{status:409});
        revision=binding.tpRevision;
        const {bytes:ignored,...metadata}=existing;
        saved={...metadata,ownerRegistered:true,bytes:existing.byteSize,url:'/studio-api/v2/projects/'+encodeURIComponent(projectId)+'/assets/'+encodeURIComponent(assetId)};
      }else{
        if(expectedRevision!==null&&expectedRevision!==tp.revision)throw Object.assign(new Error('audio_time_point_revision_conflict'),{code:'revision_conflict',status:409});
        saved=await registerOwnedAsset(projectId,userId,{requestId,assetId,bytes,mimeType,assetRole:'AudioMaster',expectedSha256:sha256,
          audioBinding:{sourceId:proj.story.source_id,tpId,tpRevision:tp.revision,anchorMode:'supplied_audio',...(existingAssetId?{sourceAssetId:existingAssetId,sourceAssetSha256:sha256}:{})}});
      }
      const measured=await mediaAssets.readAudioMeasurement(ctx,{assetId:saved.assetId,expectedSha256:saved.sha256});
      if(!Number.isFinite(measured.durationSeconds)||measured.durationSeconds<=0)throw Object.assign(new Error('audio_measurement_unavailable'),{status:422});
      if(span&&Math.abs(span.endSeconds-measured.durationSeconds)>0.000001)throw Object.assign(new Error('partial_audio_span_unsupported'),{code:'partial_audio_span_unsupported',status:422});
      const updated=await applyOwnedAudioAnchor(proj,tp,saved,'supplied_audio',userId,requestId+':adopt',revision,measured);
      const audioObservation={assetId:saved.assetId,sha256:saved.sha256,revision:measured.revision,
        startSeconds:0,endSeconds:measured.durationSeconds,durationSeconds:measured.durationSeconds,
        measurementKind:measured.measurementKind,evidenceScope:measured.evidenceScope};
      proj.production.audio_uploads??={};
      proj.production.audio_uploads[requestId]={fingerprint,audioAsset:saved,timePoint:updated,audioObservation};
      await saveProject(proj);
      return {audioAsset:saved,timePoint:updated,audioObservation,timePoints:proj.story.timePoints};
    });
  }

  async function synthesizeStarterCards(projectId) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const leadChar = proj.story.characters[0] ?? { entityId: 'char_lead', name: 'Lead', appearance: 'Story protagonist.' };
      const leadLoc = proj.story.locations[0] ?? { entityId: 'loc_main', name: proj.story.scenes[0]?.title || 'Main Set', description: 'Primary scene location.' };
      const firstBeat = proj.story.timePoints[0] ?? { tp_id: 'tp_0001', action_summary: 'Enters the set and pauses.' };
      const worldSlug = sanitizeId(proj.name || 'story').toLowerCase();

      const cards = [
        {
          cardId: 'card_style_1',
          cardType: 'visual_style',
          label: 'Story Visual Style',
          facets: { medium: 'Cinematic painted realism', finish: 'Natural grain, crisp edge contrast' },
        },
        {
          cardId: 'card_layout_1',
          cardType: 'layout',
          label: `${leadLoc.name} Layout`,
          facets: {
            geometry: `12m x 10m ${leadLoc.name} spatial footprint with foreground & interior threshold`,
            within_root: `world_${worldSlug}`,
            openings: `outer_${sanitizeId(leadLoc.name).toLowerCase()} <-> interior_alcove (symmetric two-way)`,
            atmosphere: '',
          },
        },
        {
          cardId: 'card_movement_1',
          cardType: 'movement',
          label: 'Beat 1 Camera & Motion',
          facets: {
            camera: `Slow lateral dolly tracking ${leadChar.name} across ${leadLoc.name} at eye level`,
            blocking_path: `${leadChar.name} moves intentionally through ${leadLoc.name}: ${String(firstBeat.action_summary || '').slice(0, 100)}`,
          },
        },
        {
          cardId: 'card_performance_1',
          cardType: 'performance',
          label: `${leadChar.name} Performance`,
          facets: {
            acting: `${leadChar.name}: alert stillness, controlled breathing, focused expression anchored to scene stakes`,
            camera_cue: '',
          },
        },
        {
          cardId: 'card_color_1',
          cardType: 'color',
          label: 'Scene Color Grade',
          facets: { palette: `Grounded natural palette reflecting ${leadLoc.name}: ${String(leadLoc.description || 'balanced shadow depth and warm practical accents').slice(0, 100)}` },
        },
        {
          cardId: 'card_sound_1',
          cardType: 'sound',
          label: 'Scene Soundscape',
          facets: { ambience: `Natural room/environmental acoustics inside ${leadLoc.name}` },
        },
        {
          cardId: 'card_char_1',
          cardType: 'character_sheet',
          entityId: leadChar.entityId,
          label: leadChar.name,
          facets: { appearance: leadChar.appearance, wardrobe: `Scene-accurate wardrobe for ${leadChar.name}` },
        },
        {
          cardId: 'card_state_1',
          cardType: 'state_reference',
          entityId: leadChar.entityId,
          label: `${leadChar.name} Scene State`,
          facets: { condition: `${leadChar.name} positioned in ${leadLoc.name}`, pose_note: firstBeat.action_summary },
        },
      ];

      proj.cards.starter_generated = true;
      proj.cards.items = cards;
      proj.cards.alerts = await computeOrthogonalAlerts(proj.project_id, cards);
      proj.cards.last_validated_at = nowIso();
      pushActivity(proj, 'cards', `Synthesized ${cards.length} engine-made orthogonal starter cards.`);
      await saveProject(proj);
      return { cards: proj.cards.items, alerts: proj.cards.alerts };
    });
  }

  async function computeOrthogonalAlerts(projectId, cards) {
    const adapters = await loadSiblingAdapters();
    const alerts = [];
    const cardById = new Map(cards.map((c) => [c.cardId, c]));

    // Check layout card for mood/lighting bleed
    for (const card of cards) {
      if (card.cardType === 'layout') {
        const atmo = String(card.facets?.atmosphere || card.facets?.geometry || '');
        if (/\b(gloomy|moody|eerie|candlelight|warm glow|foggy|desaturated|rainy)\b/i.test(atmo)) {
          alerts.push({
            contract: 'contract.conflict_alert/1',
            alertId: `alert_${card.cardId}_layout_bleed`,
            projectId,
            origin: 'checker',
            blocking: false,
            code: 'orthogonal_layout_bleed',
            message: `Layout card "${card.label}" contains lighting/mood wording that belongs on Color or Visual Style.`,
            whereToFix: {
              primaryCardId: card.cardId,
              primaryCardType: 'layout',
              primaryFacet: card.facets?.atmosphere ? 'atmosphere' : 'geometry',
            },
            howToFix: 'Remove mood/lighting words from the Layout card and keep geometry/openings strictly spatial.',
            suggestedPatches: [
              {
                operation: 'replace',
                cardId: card.cardId,
                facet: card.facets?.atmosphere ? 'atmosphere' : 'geometry',
                suggestedValueHint: card.facets?.atmosphere ? '' : '12m x 10m spatial footprint and interior alcove with symmetric doorway',
              },
            ],
          });
        }
      }

      if (card.cardType === 'performance') {
        const cue = String(card.facets?.camera_cue || card.facets?.acting || '');
        if (/\b(dolly|pan|tilt|zoom|close-up|wide shot|tracking shot|crane)\b/i.test(cue)) {
          alerts.push({
            contract: 'contract.conflict_alert/1',
            alertId: `alert_${card.cardId}_camera_bleed`,
            projectId,
            origin: 'checker',
            blocking: false,
            code: 'orthogonal_performance_camera_bleed',
            message: `Performance card "${card.label}" includes camera instructions; camera motion belongs on Movement/Shot.`,
            whereToFix: {
              primaryCardId: card.cardId,
              primaryCardType: 'performance',
              primaryFacet: card.facets?.camera_cue ? 'camera_cue' : 'acting',
            },
            howToFix: 'Move camera framing cues out of Performance so acting prose leads cleanly.',
            suggestedPatches: [
              {
                operation: 'replace',
                cardId: card.cardId,
                facet: card.facets?.camera_cue ? 'camera_cue' : 'acting',
                suggestedValueHint: card.facets?.camera_cue ? '' : 'Guarded vigilance; steady breath and watchful posture.',
              },
            ],
          });
        }
      }
    }

    // Also run @morpheus/skills detectPromptAndWardrobeConflicts when wardrobe & state cards exist
    const charCard = cards.find((c) => c.cardType === 'character_sheet');
    const stateCard = cards.find((c) => c.cardType === 'state_reference');
    if (adapters.skillsAlerts?.detectPromptAndWardrobeConflicts && charCard && stateCard) {
      try {
        const skillAlerts = adapters.skillsAlerts.detectPromptAndWardrobeConflicts({
          projectId,
          wardrobeCard: { cardId: charCard.cardId, facets: charCard.facets },
          stateCard: { cardId: stateCard.cardId, facets: stateCard.facets },
          shotCards: [],
        });
        if (Array.isArray(skillAlerts)) {
          for (const a of skillAlerts) {
            if (!alerts.some((x) => x.code === a.code && x.whereToFix?.primaryCardId === a.whereToFix?.primaryCardId)) {
              alerts.push({ ...a, projectId, blocking: false });
            }
          }
        }
      } catch {
        // ignore optional mismatch
      }
    }

    void cardById;
    return alerts;
  }

  async function validateCards(projectId, incomingCards = null) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      if (Array.isArray(incomingCards)) proj.cards.items = incomingCards;
      proj.cards.alerts = await computeOrthogonalAlerts(projectId, proj.cards.items);
      proj.cards.last_validated_at = nowIso();
      await saveProject(proj);
      return { cards: proj.cards.items, alerts: proj.cards.alerts };
    });
  }

  async function applyCardPatch(projectId, { patch, cardId, facet, value }) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const targetId = patch?.cardId ?? cardId;
      const targetFacet = patch?.facet ?? facet;
      const nextValue = value !== undefined ? value : patch?.suggestedValueHint ?? '';
      const card = proj.cards.items.find((c) => c.cardId === targetId);
      if (!card) throw Object.assign(new Error(`Card ${targetId} not found`), { status: 404 });
      card.facets = { ...(card.facets || {}), [targetFacet]: nextValue };
      proj.cards.alerts = await computeOrthogonalAlerts(projectId, proj.cards.items);
      proj.cards.last_validated_at = nowIso();
      pushActivity(proj, 'references', `Patched ${targetId}.${targetFacet} cleanly.`);
      await saveProject(proj);
      return { card, cards: proj.cards.items, alerts: proj.cards.alerts };
    });
  }

  // ---------------- SpatialLang 7-Stage 3D Previs + CheckReport + Renders ----------------
  function buildSpatialLangScopes(proj, tp, blocking) {
    const locName = proj.story.locations[0]?.name || proj.story.scenes[0]?.title || 'Main Set';
    const propName = proj.story.props[0]?.name || 'Key Prop';
    const charName = proj.story.characters[0]?.name || 'Lead';
    const dur = Number(tp.duration_seconds);
    const point = (value, fallback) => {
      if (value == null) return fallback;
      if (!Array.isArray(value) || value.length !== 2 || value.some((axis) => !Number.isFinite(axis) || axis < 0 || axis > 14)) {
        throw Object.assign(new Error('invalid_spatial_blocking_coordinates'), { status: 422 });
      }
      return value;
    };
    const start = point(blocking?.from, [4, 6]);
    const end = point(blocking?.to, [8, 6]);
    const facing = blocking?.facing ?? (start[0] > end[0] ? 'W' : 'E');
    if (!['N', 'S', 'E', 'W'].includes(facing)) {
      throw Object.assign(new Error('invalid_spatial_blocking_facing'), { status: 422 });
    }
    if (!Number.isFinite(dur) || dur <= 0 || dur > 8) {
      throw Object.assign(new Error('spatial_shot_duration_unsupported'), { status: 422 });
    }
    const scopes = {
      '/world': {
        id: '/world',
        tag: 'World',
        title: proj.name || 'World',
        parent: null,
        w: 30,
        d: 30,
        heightZ: 3,
        unit: '1m',
        baseBiome: 'URBAN_CORE',
        status: 'ACTIVE',
        regions: [],
        worldEdges: [],
        zones: [],
        routes: [],
        frames: [
          {
            id: 'set_slot',
            x: 5,
            y: 5,
            w: 14,
            d: 14,
            heightZ: 3,
            fill: 'stone_flagstone',
            stroke: 'none',
            enclosure: 'outdoor_deck',
            foundation: 'flatten_terrace',
            childScope: '/world/set',
          },
        ],
        stickers: [],
        actors: [],
        lights: [],
      },
      '/world/set': {
        id: '/world/set',
        tag: 'Scope',
        title: locName,
        parent: '/world',
        w: 14,
        d: 14,
        heightZ: 3,
        unit: '1m',
        baseBiome: 'URBAN_CORE',
        status: 'ACTIVE',
        regions: [],
        worldEdges: [],
        zones: [],
        routes: [],
        frames: [],
        stickers: [
          {
            id: 'prop_main',
            name: propName,
            type: 'CUSTOM',
            x: 6,
            y: 6,
            w: 0.4,
            d: 0.4,
            h: 0.5,
            facing: 'S',
            layer: 'L4',
          },
        ],
        actors: [],
        lights: [
          {
            id: 'cam_main',
            type: 'CAMERA_VIEW',
            x: 7,
            y: 12,
            z: 1.7,
            elevationZ: 1.7,
            yaw: 0,
            pitch: -8,
            fov: 55,
          },
        ],
      },
    };
    const safeActorId = charName.toLowerCase().replace(/[^a-z0-9]+/g, '_') || 'lead';
    const sceneJsx = `<Scene id="shot_1" at="/world/set" duration={${dur}} fps={24}>
  <Cast><Actor id="${safeActorId}" name="${xmlSafe(charName)}" at={${JSON.stringify(start)}} facing="${facing}" /></Cast>
  <Beat t={0} duration={${dur}} tpId="${xmlSafe(tp.tp_id)}" label="Approach">
    <Shot camera="#cam_main" />
    <Walk actor="${safeActorId}" to={${JSON.stringify(end)}} end={${dur}} />
  </Beat>
</Scene>`;
    return { scopes, sceneJsx, safeActorId, locName, propName, charName, dur };
  }

  function buildDefaultSceneGraph(proj) {
    const locName = proj.story.locations[0]?.name || proj.story.scenes[0]?.title || 'Main Set';
    const charName = proj.story.characters[0]?.name || 'Lead';
    const propName = proj.story.props[0]?.name || 'Key Prop';
    return {
      world: { id: 'world_main', name: proj.name, bounds: { width: 12, depth: 10, height: 4.5 } },
      places: [
        { id: 'place_outer', name: locName, within: null, bounds: { x: 0, y: 0, z: 0, w: 12, d: 10 } },
        { id: 'place_inner', name: 'Interior Alcove', within: 'place_outer', bounds: { x: 6, y: 0, z: 1, w: 5, d: 6 } },
      ],
      openings: [
        { id: 'open_door_1', from: 'place_outer', to: 'place_inner', symmetric: true, width: 1.4, height: 2.3 },
      ],
      dressing: [
        { id: 'dress_table', name: 'Chart Table', place: 'place_inner', x: 8.5, y: 0, z: 4.0 },
        { id: 'dress_prop', name: propName, place: 'place_inner', x: 8.5, y: 0.9, z: 4.0 },
      ],
      standIns: [
        { id: 'standin_lead', name: charName, entityId: proj.story.characters[0]?.entityId || 'char_lead', x: 3.0, y: 0, z: 5.0, height: 1.72 },
      ],
      motion: [
        { actorId: 'standin_lead', from: [3.0, 0, 5.0], to: [7.2, 0, 4.2], durationSeconds: proj.story.timePoints[0]?.duration_seconds || 4 },
      ],
      cameras: [
        { id: 'cam_shot_1', label: 'Wide Establishing', position: [1.5, 1.65, 8.8], lookAt: [5.5, 1.2, 4.5], fovDeg: 45 },
      ],
    };
  }

  function sceneGraphToJsx(g) {
    return [
      `<World id="${g.world.id}" name="${g.world.name}">`,
      ...g.places.map((p) => `  <Place id="${p.id}" name="${p.name}"${p.within ? ` within="${p.within}"` : ''} />`),
      ...g.openings.map((o) => `  <Opening id="${o.id}" from="${o.from}" to="${o.to}" symmetric={${o.symmetric}} />`),
      ...g.dressing.map((d) => `  <Prop id="${d.id}" name="${d.name}" at={[${d.x}, ${d.y}, ${d.z}]} />`),
      ...g.standIns.map((s) => `  <StandIn id="${s.id}" name="${s.name}" at={[${s.x}, ${s.y}, ${s.z}]} />`),
      ...g.cameras.map((c) => `  <Camera id="${c.id}" at={[${c.position.join(', ')}]} lookAt={[${c.lookAt.join(', ')}]} />`),
      `</World>`,
    ].join('\n');
  }

  async function evaluateThreeStageCheck(proj, renderedProbe = null) {
    const { spatialNode } = await loadSiblingAdapters();
    const st = proj.spatial.engine_state;
    if (!spatialNode?.runSpatialPipeline || !spatialNode?.runThreeStageCheck || !st) {
      return projectSpatialCheck(null, null, { revision: proj.spatial.revision });
    }
    const pipe = spatialNode.runSpatialPipeline({ ...st, sceneId: proj.spatial.scene_id || 'shot_1' });
    if (!pipe?.handle) throw Object.assign(new Error('spatial_pipeline_unavailable'), { status: 503 });
    const probe = currentSpatialProbe(proj.spatial, proj.story.revision ?? null, pipe.handle,
      renderedProbe ?? proj.spatial.last_rendered_probe);
    const check = spatialNode.runThreeStageCheck(pipe.handle, probe ? { renderedProbe: probe } : {});
    return projectSpatialCheck(check, spatialNode.summarizeCheckReport(check), {
      revision: proj.spatial.revision,
      authored: proj.spatial.blocking_source === 'authored',
      provenance: probe ? proj.spatial.captureProvenance : null,
    });
  }

  async function buildSpatialPrevis(projectId, { tpId, blocking, sceneRequest, requestId } = {}, userId) {
    const adapters = await loadSiblingAdapters();
    if (!adapters.spatialNode?.runSpatialPipeline || !adapters.spatialEngine?.createSpatialEngine) {
      throw Object.assign(new Error('spatial_engine_unavailable'), { status: 503 });
    }
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId, { userId });
      const writeCtx = await spatialWriteContext(projectId, userId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const tp = tpId ? proj.story.timePoints.find((item) => item.tp_id === tpId) : proj.story.timePoints[0];
      if (!tp) throw Object.assign(new Error('time_point_required'), { status: 422 });
      const revision = proj.spatial.revision + 1;
      if (sceneRequest && (!sceneRequest.scopes || !sceneRequest.scenes || !sceneRequest.sceneId)) {
        throw Object.assign(new Error('invalid_spatial_scene_request'), { status: 422 });
      }
      const fallback = sceneRequest ? null : buildSpatialLangScopes(proj, tp, blocking ?? tp.spatial_blocking);
      const request = {
        ...(sceneRequest || {}), contract: 'spatial.scene_request/1',
        requestId: `scene_${projectId}_${revision}`, bundleId: `bnd_${projectId}`,
        bundleRevision: revision, sceneRevision: revision,
        scopes: sceneRequest?.scopes ?? fallback.scopes,
        scenes: sceneRequest?.scenes ?? { shot_1: fallback.sceneJsx },
        sceneId: sceneRequest?.sceneId ?? 'shot_1',
      };
      const engine = adapters.spatialEngine.createSpatialEngine();
      const compiled = await engine.compile(request, spatialAssetResolver ?? { has: () => false, resolve: () => null });
      if (!compiled.ok || !compiled.handle) {
        throw Object.assign(new Error('spatial_compile_failed'), { status: 422, errors: compiled.errors });
      }
      const dur = Number(tp.duration_seconds);
      if (!Number.isFinite(dur) || dur <= 0 || dur > 8 || Math.abs(compiled.handle.duration - dur) > 0.002) {
        throw Object.assign(new Error('spatial_time_point_coverage_mismatch'), { status: 422 });
      }
      const pipe = adapters.spatialNode.runSpatialPipeline({
        bundleId: request.bundleId, revision, activeScopeId: sceneRequest?.activeScopeId ?? '/world/set',
        scopes: request.scopes, scenes: request.scenes, sceneId: request.sceneId,
        cameraRigs: request.cameraRigs, neutralBindings: request.neutralBindings, assetDigests: compiled.handle.assetDigests,
      });
      if (!pipe?.ok || !pipe?.state || !pipe?.handle) {
        throw Object.assign(new Error('spatial_pipeline_failed'), { status: 422, errors: pipe?.errors });
      }
      Object.assign(proj.spatial, {
        revision, story_revision: proj.story.revision ?? null, tp_id: tp.tp_id,
        duration_seconds: dur, scene_id: request.sceneId, engineAbiVersion: engine.capabilities().engineAbiVersion,
        blocking_source: sceneRequest || blocking || tp.spatial_blocking ? 'authored' : 'diagnostic_default',
        scene_graph: projectSpatialSceneGraph(pipe.handle, pipe.state, engine), scene_jsx: request.scenes[request.sceneId],
        engine_state: pipe.state, compiledDigest: pipe.handle.contentDigest, assetManifest: request.assetManifest ?? [],
        stages: pipe.stages.map((stage) => ({ stage: stage.stage, status: stage.status })),
        last_rendered_probe: null, captureProvenance: null, captureReceipt: null,
        assets: { locationGrid: null, blockingStill: null, previsVideo: null },
      });
      proj.spatial.checkReport = await evaluateThreeStageCheck(proj);
      await persistSpatialState(proj, writeCtx, requestId);
      return proj.spatial;
    });
  }

  async function patchSpatialScene(projectId, patch = {}, userId) {
    const { spatialNode, spatialEngine } = await loadSiblingAdapters();
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId, { userId });
      const writeCtx = await spatialWriteContext(projectId, userId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const st = proj.spatial.engine_state;
      if (!st || !spatialNode?.amend_scene_graph) throw Object.assign(new Error('current_spatial_scene_required'), { status: 422 });
      const sceneId = proj.spatial.scene_id || 'shot_1';
      const scopeId = st.activeScopeId;
      const ops = Array.isArray(patch.ops) ? structuredClone(patch.ops) : [];
      if (patch.injectWithinCycle || patch.withinCycle || patch.injectAsymmetricOpening) {
        throw Object.assign(new Error('spatial_layout_invalid'), { status: 422 });
      }
      const scene = spatialEngine.parseSceneJSX(st.scenes[sceneId])[0];
      let changedScene = false;
      if (patch.standInPosition !== undefined) {
        const point = patch.standInPosition;
        if (!Array.isArray(point) || point.length !== 3 || point.some((value) => !Number.isFinite(value))) {
          throw Object.assign(new Error('invalid_spatial_blocking_coordinates'), { status: 422 });
        }
        const actor = scene.cast.find((item) => item.id === patch.actorId) ?? (!patch.actorId ? scene.cast[0] : null);
        if (!actor) throw Object.assign(new Error('spatial_actor_not_found'), { status: 422 });
        actor.at = [point[0], point[2]]; actor.z = point[1]; changedScene = true;
      }
      if (typeof patch.cameraLabel === 'string' && patch.cameraLabel.trim() && scene.beats[0]) {
        scene.beats[0].label = patch.cameraLabel.trim(); changedScene = true;
      }
      if (changedScene) ops.push({ op: 'patch_scene_jsx', sceneId, jsx: spatialEngine.printSceneJSX(scene) });
      if (patch.cameraPosition !== undefined) {
        const point = patch.cameraPosition;
        if (!Array.isArray(point) || point.length !== 3 || point.some((value) => !Number.isFinite(value))) {
          throw Object.assign(new Error('invalid_spatial_camera_coordinates'), { status: 422 });
        }
        const scope = structuredClone(st.scopes[scopeId]);
        const camera = scope.lights.find((item) => ['CAMERA_VIEW', 'CAMERA_PIN'].includes(item.type));
        if (!camera) throw Object.assign(new Error('spatial_camera_not_found'), { status: 422 });
        Object.assign(camera, { x: point[0], y: point[2], z: point[1], elevationZ: point[1] });
        ops.push({ op: 'upsert_scope', scopeId, scope });
      }
      if (typeof patch.addProp === 'string' && patch.addProp.trim()) {
        ops.push({ op: 'upsert_dressing', scopeId, sticker: {
          id: `prop_${crypto.randomUUID()}`, name: patch.addProp.trim(), type: 'CUSTOM',
          x: 4.5, y: 4.5, w: 0.5, d: 0.5, h: 0.4, facing: 'S', layer: 'L4',
        } });
      }
      if (!ops.length) return proj.spatial;
      const amended = spatialNode.amend_scene_graph(st, { expectedRevision: patch.expectedRevision ?? st.revision, ops });
      if (!amended?.ok || !amended.state) throw Object.assign(new Error('spatial_patch_failed'), { status: 422, errors: amended?.errors });
      const compiled = spatialNode.runSpatialPipeline({ ...amended.state, sceneId });
      if (!compiled?.handle) throw Object.assign(new Error('spatial_compile_failed'), { status: 422 });
      if (Math.abs(compiled.handle.duration - proj.spatial.duration_seconds) > 0.002) {
        throw Object.assign(new Error('spatial_time_point_coverage_mismatch'), { status: 422 });
      }
      Object.assign(proj.spatial, {
        scene_graph: projectSpatialSceneGraph(compiled.handle, amended.state, spatialEngine.createSpatialEngine()),
        engine_state: amended.state, revision: amended.revision, compiledDigest: compiled.handle.contentDigest,
        scene_jsx: amended.state.scenes[sceneId], last_rendered_probe: null,
        captureProvenance: null, captureReceipt: null,
        assets: { locationGrid: null, blockingStill: null, previsVideo: null },
      });
      proj.spatial.patch_history.unshift({ revision: proj.spatial.revision, at: nowIso(), mode: 'amend_scene_graph', patch });
      proj.spatial.stages = compiled.stages.map((stage) => ({ stage: stage.stage, status: stage.status }));
      proj.spatial.checkReport = await evaluateThreeStageCheck(proj);
      await persistSpatialState(proj, writeCtx, patch.requestId);
      return proj.spatial;
    });
  }

  async function checkSpatialScene(projectId, { requestId } = {}, userId) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId, { userId });
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      // Availability is a read-only observation. An unconfigured host cannot
      // author a fallback scene or persist a check in the Studio projection.
      if (!spatialOwner && !diagnosticSpatialStore) {
        return { ...projectSpatialCheck(null, null, { revision: proj.spatial.revision }), ownerUnavailable: true };
      }
      const writeCtx = await spatialWriteContext(projectId, userId);
      if (!proj.spatial.scene_graph) {
        proj.spatial.scene_graph = buildDefaultSceneGraph(proj);
        proj.spatial.revision = Math.max(1, proj.spatial.revision);
        proj.spatial.scene_jsx = sceneGraphToJsx(proj.spatial.scene_graph);
      }
      proj.spatial.checkReport = await evaluateThreeStageCheck(proj);
      await persistSpatialState(proj, writeCtx, requestId);
      return proj.spatial.checkReport;
    });
  }

  async function renderSpatialCaptures(projectId, { ownerContext } = {}, userId) {
    const adapters = await loadSiblingAdapters();
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId, { userId });
      const writeCtx = await spatialWriteContext(projectId, userId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      if (!proj.spatial.engine_state || proj.spatial.story_revision !== (proj.story.revision ?? null)) {
        throw Object.assign(new Error('current_spatial_scene_required'), { status: 422 });
      }

      let gridPng = null;
      let stillBytes = null;
      let mp4Buf = null;
      let mp4Path = null;
      let renderedProbe = null;
      let captureHandle = null;

      if (
        adapters.spatialNode?.renderActorFreeLocationGrid &&
        adapters.spatialNode?.renderShotBlockingStill &&
        adapters.spatialNode?.renderShotPrevisVideo &&
        proj.spatial.engine_state
      ) {
        try {
          const st = proj.spatial.engine_state;
          const pipe = adapters.spatialNode.runSpatialPipeline({
            bundleId: st.bundleId,
            revision: st.revision,
            activeScopeId: st.activeScopeId,
            scopes: st.scopes,
            scenes: st.scenes,
            sceneId: proj.spatial.scene_id || 'shot_1',
            cameraRigs: st.cameraRigs, layoutCards: st.layoutCards, neutralBindings: st.neutralBindings, assetDigests: st.assetDigests,
          });
          captureHandle = pipe.handle;
          const sceneDuration = Number(proj.spatial.duration_seconds);
          if (!Number.isFinite(sceneDuration) || sceneDuration <= 0 || sceneDuration > 8) {
            throw Object.assign(new Error('spatial_shot_duration_unsupported'), { status: 422 });
          }
          const gridRes = await adapters.spatialNode.renderActorFreeLocationGrid({
            scopes: st.scopes,
            scopeId: st.activeScopeId,
            title: proj.story.locations[0]?.name || 'Location Set',
          });
          if (gridRes?.ok && gridRes.pngBytes) gridPng = Buffer.from(gridRes.pngBytes);

          const stillRes = await adapters.spatialNode.renderShotBlockingStill({
            handle: pipe.handle,
            scopes: st.scopes,
            scenes: st.scenes,
            sceneId: proj.spatial.scene_id || 'shot_1',
            t: sceneDuration / 2,
            includeBanner: true,
            bannerText: VERBATIM_BLOCKING_STILL_BANNER,
          });
          if (stillRes?.ok && stillRes.pngBytes) stillBytes = Buffer.from(stillRes.pngBytes);

          const targetMp4 = path.join(assetsDir, sanitizeId(projectId), `previs_rev${proj.spatial.revision}.mp4`);
          await fsp.mkdir(path.dirname(targetMp4), { recursive: true });
          const vidRes = await adapters.spatialNode.renderShotPrevisVideo({
            handle: pipe.handle,
            scopes: st.scopes,
            scenes: st.scenes,
            sceneId: proj.spatial.scene_id || 'shot_1',
            startT: 0,
            endT: sceneDuration,
            fps: 12,
            outputPath: targetMp4,
            includeBanner: true,
            bannerText: VERBATIM_PREVIS_VIDEO_BANNER,
          });
          if (vidRes?.ok && vidRes.mp4Bytes) {
            mp4Buf = Buffer.from(vidRes.mp4Bytes);
            mp4Path = targetMp4;
            renderedProbe = vidRes.renderedProbe ?? null;
          }
        } catch (error) {
          if (error?.status) throw error;
          throw Object.assign(new Error('spatial_capture_failed', { cause: error }), { status: 503 });
        }
      }

      if (!gridPng || !stillBytes || !mp4Buf || !renderedProbe || !captureHandle) {
        throw Object.assign(new Error('spatial_capture_unavailable'), { status: 503 });
      }
      const gridSaved = await registerOwnedAsset(projectId, userId, { ownerContext, requestId: `spatial:${projectId}:${proj.spatial.revision}:grid`, assetId: `spatial_${projectId}_${proj.spatial.revision}_grid`, bytes: gridPng, mimeType: 'image/png', assetRole: 'SpatialCapture', expectedSha256: crypto.createHash('sha256').update(gridPng).digest('hex') });
      const stillSaved = await registerOwnedAsset(projectId, userId, { ownerContext, requestId: `spatial:${projectId}:${proj.spatial.revision}:still`, assetId: `spatial_${projectId}_${proj.spatial.revision}_still`, bytes: stillBytes, mimeType: 'image/png', assetRole: 'SpatialCapture', expectedSha256: crypto.createHash('sha256').update(stillBytes).digest('hex') });
      const mp4Name = `previs_rev${proj.spatial.revision}.mp4`;


      const probe = mp4Path ? await runFfprobe(mp4Path).catch(() => ({})) : {};
      const mp4Owned = await registerOwnedAsset(projectId, userId, { ownerContext, requestId: `spatial:${projectId}:${proj.spatial.revision}:video`, assetId: `spatial_${projectId}_${proj.spatial.revision}_video`, bytes: mp4Buf, mimeType: 'video/mp4', assetRole: 'SpatialCapture', expectedSha256: crypto.createHash('sha256').update(mp4Buf).digest('hex'), ...(Number(probe?.format?.duration) > 0 ? { durationSeconds: Number(probe.format.duration) } : {}) });
      const mp4Meta = {
        ...mp4Owned,
        banner: VERBATIM_PREVIS_VIDEO_BANNER,
        duration_seconds: Number(probe?.format?.duration) || null,
      };

      proj.spatial.assets = {
        locationGrid: { ...gridSaved, actorFree: true, slot: '@image1' },
        blockingStill: { ...stillSaved, banner: VERBATIM_BLOCKING_STILL_BANNER },
        previsVideo: mp4Meta,
      };
      const artifactSpecs = [
        { role: 'location_grid', pass: 'clean_color', dto: gridSaved, bytes: gridPng, mimeType: 'image/png' },
        { role: 'blocking_still', pass: 'callout_color', dto: stillSaved, bytes: stillBytes, mimeType: 'image/png' },
        { role: 'previs_video', pass: 'clean_color', dto: mp4Meta, bytes: mp4Buf, mimeType: 'video/mp4' },
      ];
      const plan = {
        driver: 'spatiallang-node-previs/1', engineAbiVersion: adapters.spatialEngine.ENGINE_ABI_VERSION,
        contentDigest: captureHandle.contentDigest, sceneId: proj.spatial.scene_id || 'shot_1',
        sceneRevision: proj.spatial.revision, storyRevision: proj.story.revision ?? null,
        timePointId: proj.spatial.tp_id, interval: { startT: 0, endT: Number(proj.spatial.duration_seconds) },
        fps: renderedProbe.fps, roles: artifactSpecs.map((item) => item.role),
      };
      const planDigest = adapters.spatialEngine.computeJcsDigest(plan);
      const captureId = `cap_${planDigest.slice(0, 24)}`;
      const canRegister = artifactSpecs.every((item) => item.dto.ownerRegistered === true);
      const registration = artifactSpecs.map((item) => item.dto);
      const receipt = {
        contract: 'spatial.capture_receipt/1', captureId, planDigest, terminalStatus: 'complete',
        artifacts: artifactSpecs.map((item) => ({ artifactId: item.dto.assetId, pass: item.pass,
          sha256: item.dto.sha256, byteLength: item.bytes.length })),
      };
      const validReceipt = adapters.spatialEngine.validateSpatialContract('spatial.capture_receipt/1', receipt);
      if (!validReceipt.valid) throw Object.assign(new Error('spatial_capture_receipt_invalid'), { status: 503 });
      proj.spatial.captureReceipt = receipt;
      proj.spatial.captureProvenance = {
        ...plan, planDigest, captureId, receipt, registration,
        registrationStatus: canRegister ? 'registered' : 'diagnostic_local_only',
        artifacts: artifactSpecs.map((item) => ({ role: item.role, assetId: item.dto.assetId,
          sha256: item.dto.sha256, byteLength: item.bytes.length, mimeType: item.mimeType })),
      };
      const evidence = { ...renderedProbe, revision: proj.spatial.revision,
        storyRevision: proj.story.revision ?? null, contentDigest: captureHandle.contentDigest,
        coveredInterval: plan.interval, captureId };
      proj.spatial.last_rendered_probe = evidence;
      proj.spatial.checkReport = await evaluateThreeStageCheck(proj, evidence);

      proj.references.location_reference = {
        ...proj.spatial.assets.locationGrid,
        promptHint: VERBATIM_LOCATION_REF_PROMPT,
      };
      pushActivity(proj, 'scenes', 'Rendered Actor-Free Location Grid (@image1), Blocking Still, and Previs MP4.');
      await persistSpatialState(proj, writeCtx);
      return { ...proj.spatial.assets, checkReport: proj.spatial.checkReport, captureReceipt: receipt, provenance: proj.spatial.captureProvenance };
    });
  }

  // ---------------- References: Style Collage & EXIF-1/D9 Restamp ----------------
  async function buildStyleCollage(projectId) {
    const adapters = await loadSiblingAdapters();
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const palette = ['#202c48', '#2a3d66', '#3c4c7a', '#1c2842', '#121a30', '#3a2d44', '#1d3247', '#0e1526'];
      const envs = ['Interior', 'Street', 'Countryside', 'Forest', 'Coastline', 'Portrait', 'Landscape', 'Object'];
      let rects = '';
      for (let i = 0; i < 8; i++) {
        const col = i % 4;
        const row = Math.floor(i / 4);
        const x = 20 + col * 232;
        const y = 20 + row * 255;
        rects += `<rect x="${x}" y="${y}" width="220" height="240" rx="8" fill="${palette[i]}" stroke="#8df0ff" stroke-width="1.5"/>`;
        rects += `<text x="${x + 12}" y="${y + 224}" fill="#f4f6fa" font-size="14" font-family="Arial">${envs[i]}</text>`;
      }
      const raw = await renderSvgToPng({ width: 960, height: 540, background: '#090d18', svgInner: rects });
      const deriv = await stampExifDerivative({
        cleanOriginalBytes: raw,
        staplingPolicy: 'center_yellow_style_exclusion',
        bannerText: VERBATIM_STYLE_EXCLUSION_BANNER,
      });
      const stampedBytes = deriv.bytes;
      const saved = await saveAsset(projectId, `style_collage_${Date.now()}.png`, stampedBytes);
      proj.references.style_collage = {
        ...saved,
        banner: VERBATIM_STYLE_EXCLUSION_BANNER,
        slot: '@image4',
      };
      pushActivity(proj, 'references', 'Built fixed 2x4 Style Collage Sheet with yellow exclusion banner.');
      await saveProject(proj);
      return proj.references.style_collage;
    });
  }

  async function exifRestampReference(projectId, { entityId, label }) {
    const adapters = await loadSiblingAdapters();
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const entity =
        proj.story.characters.find((c) => c.entityId === entityId) ||
        proj.story.props.find((p) => p.entityId === entityId) ||
        { entityId: entityId || 'ent_ref', name: label || 'Reference', role: 'character' };
      const finalLabel = String(label || entity.name || 'Reference').trim();
      const raw = await renderSvgToPng({
        width: 512,
        height: 512,
        background: '#161f38',
        svgInner: `
          <rect x="40" y="40" width="432" height="432" rx="16" fill="#202c4d" stroke="#c4a6ff" stroke-width="3"/>
          <circle cx="256" cy="200" r="68" fill="#8df0ff" fill-opacity="0.3" stroke="#8df0ff" stroke-width="3"/>
          <rect x="176" y="286" width="160" height="140" rx="20" fill="#7b5cff" fill-opacity="0.35" stroke="#c4a6ff" stroke-width="2"/>
          <text x="256" y="454" text-anchor="middle" fill="#f4f6fa" font-size="18" font-family="Arial">${xmlSafe(finalLabel)}</text>
        `,
      });
      const deriv = await stampExifDerivative({
        cleanOriginalBytes: raw,
        staplingPolicy: 'top_right_label',
        label: finalLabel,
      });
      const outBytes = deriv.bytes;
      const exifOrientation = deriv.orientation ?? 1;
      const cleanOriginalSha256 = deriv.cleanOriginalSha256;
      const saved = await saveAsset(projectId, `ref_${sanitizeId(entity.entityId)}_${Date.now()}.png`, outBytes);
      const stampRecord = {
        entityId: entity.entityId,
        label: finalLabel,
        role: entity.role,
        orientation: exifOrientation,
        cleanOriginalSha256,
        ...saved,
      };
      proj.references.entity_stamps = [
        stampRecord,
        ...proj.references.entity_stamps.filter((s) => s.entityId !== entity.entityId),
      ];
      pushActivity(proj, 'references', `EXIF-1 normalized & D9 stamped "${finalLabel}".`);
      await saveProject(proj);
      return stampRecord;
    });
  }

  // ---------------- Production: Video Gate, 7-Part Compile, Generate, Comic Patch, Flipbook ----------------
  async function approveVideoGate(projectId, { resolution = '720p', duration_seconds, durationSeconds } = {}) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const resKey = VIDEO_QUALITY_RATES[resolution] ? resolution : '720p';
      const dur = Number(duration_seconds ?? durationSeconds);
      if (!Number.isInteger(dur) || dur < 4 || dur > 30) {
        throw Object.assign(new Error('video_duration_must_be_4_to_30_whole_seconds'), { status: 422 });
      }
      const token = 'vgate_' + crypto.randomUUID().replace(/-/g, '').slice(0, 16);
      proj.production.video_gate = {
        resolution: resKey,
        duration_seconds: dur,
        approved: true,
        approval_token: token,
        approved_at: nowIso(),
      };
      pushActivity(proj, 'production', `Approved Video Quality Gate (${resKey}, ${dur}s).`);
      await saveProject(proj);
      return {
        approved: true,
        approval_token: token,
        video_gate: proj.production.video_gate,
        table: buildVideoQualityTable(dur, resKey),
      };
    });
  }

  async function compileShotPacket(projectId, opts = {}, userId) {
    const { mediaShot } = await loadSiblingAdapters();
    if (!mediaShot?.compileShotPacket) {
      throw Object.assign(new Error('media_compiler_unavailable'), { status: 503 });
    }
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const medium = opts.medium ?? 'film_cut';
      // Hard 3D Gate (PLAN-022 T32): a previs-guided shot needs a passed scene check and its captures before anything else.
      if (medium !== 'comic_book') {
        const requiresPrevisVideo = ['film_cut', 'trailer', 'music_video'].includes(medium);
        const missing = [];
        if (!proj.spatial.checkReport?.passed) missing.push('spatial_check_report');
        if (!proj.spatial.assets?.locationGrid) missing.push('actor_free_location_grid');
        if (requiresPrevisVideo && !proj.spatial.assets?.previsVideo) missing.push('previs_video');
        if (!requiresPrevisVideo && !proj.spatial.assets?.blockingStill) missing.push('blocking_still');
        if (missing.length) {
          throw Object.assign(new Error(`Hard 3D Gate blocked compilation: missing ${missing.join(', ')}.`), {
            status: 422, code: 'missing_spatial_previs_grounding', missing,
            remediation: 'Open Scenes, stage the shot, pass the scene check and render its captures first.',
          });
        }
      }
      const tp = opts.tpId
        ? proj.story.timePoints.find((candidate) => candidate.tp_id === opts.tpId)
        : proj.story.timePoints[0];
      if (!tp) throw Object.assign(new Error('time_point_required'), { status: 422 });
      const method = opts.method ?? (medium === 'comic_book' ? 'reference_guided' : medium === 'storyboard' ? 'storyboard_guided' : 'previs_video_guided');
      if (medium !== 'comic_book' && (proj.spatial.tp_id !== tp.tp_id
        || proj.spatial.story_revision !== (proj.story.revision ?? null)
        || proj.spatial.blocking_source !== 'authored')) {
        throw Object.assign(new Error('current_authored_blocking_required'), { status: 422 });
      }
      const reference = (role, asset, details = {}) => asset?.assetId && asset.sha256 ? [{
        role,
        assetId: asset.assetId,
        cleanOriginalSha256: asset.cleanOriginalSha256 ?? asset.sha256,
        derivativeSha256: asset.sha256,
        url: asset.url,
        ...details,
      }] : [];
      const approvedEntities = proj.references.entity_stamps.filter((item) => item.approved === true);
      const references = [
        ...reference('location_reference', proj.spatial.assets.locationGrid, {
          actorFree: proj.spatial.assets.locationGrid?.actorFree === true,
        }),
        ...approvedEntities.flatMap((item) => reference(item.role, item, { displayLabel: item.displayLabel })),
        ...(['continues', 'closes'].includes(opts.continuityMode)
          ? reference('previous_output', proj.production.previousOutput)
          : []),
        ...(method === 'previs_video_guided'
          ? reference('previs_video', proj.spatial.assets.previsVideo)
          : reference('blocking_still', proj.spatial.assets.blockingStill)),
        ...reference('style_sheet', proj.references.style_collage?.approved ? proj.references.style_collage : null),
      ];
      const compiled = await mediaShot.compileShotPacket({
        projectId,
        outputWorkspaceId: opts.outputWorkspaceId ?? proj.outputs.find((item) => item.output === medium)?.id ?? proj.outputs[0]?.id,
        shotId: tp.tp_id,
        medium,
        method,
        continuityMode: opts.continuityMode === 'starts' ? 'opens' : opts.continuityMode ?? 'standalone',
        continuesFrom: ['continues', 'closes'].includes(opts.continuityMode)
          ? proj.production.previousOutput?.shotId
          : null,
        presentationPlanRevision: proj.story.revision ?? 1,
        resolution: proj.production.video_gate.resolution,
        timePoints: [tp],
        timeAnchorMode: tp.timeAnchorMode ?? 'opus_context',
        suppliedAudioAnchors: tp.audio_anchor_asset_id ? { [tp.tp_id]: {
          assetId: tp.audio_anchor_asset_id,
          durationSeconds: tp.duration_seconds,
          sha256: tp.audio_anchor_sha256,
          url: tp.audio_url,
        } } : {},
        spatialCheckReport: proj.spatial.checkReport,
        references,
        entityBindings: proj.references.entityBindings ?? [],
        actionProse: tp.action_summary ?? '',
        shotSpec: opts.shotSpec,
        camera: opts.camera,
        composition: opts.composition,
        ambience: opts.moment,
        action: opts.action,
        performance: opts.performance,
        grade: opts.grade,
        panels: opts.panels,
      });
      const ownedPacket = mediaExecution ? await mediaExecution.prepare(await mediaContext(projectId,userId), {
        requestId: opts.requestId ?? 'freeze:' + compiled.shotPacket.dependencyDigest + ':' + medium,
        compiled, metadata: { medium, sourceId:proj.story.source_id, tpId:tp.tp_id, tpRevision:tp.revision,
          storyRevision:proj.story.revision??null, spatialRevision:proj.spatial.revision },
      }) : null;
      const request = compiled.dispatchManifest[['comic_book', 'storyboard'].includes(medium) ? 'image' : 'video'];
      const packet = {
        packet_id: ownedPacket?.packetId ?? 'pkt_' + crypto.randomUUID().slice(0, 10),
        owner_registered: Boolean(ownedPacket),
        shot_packet: compiled.shotPacket,
        packet_digest: compiled.shotPacket.dependencyDigest,
        tp_id: tp.tp_id,
        medium,
        duration_seconds: tp.duration_seconds,
        assembled_prompt: request.payload.prompt,
        slot_strip: request.references.map((ref) => ({
          role: ref.role, slot: ref.ordinal, label: ref.role, url: ref.url,
        })),
        dispatch_manifest: compiled.dispatchManifest,
        story_revision: proj.story.revision ?? null,
        spatial_revision: proj.spatial.revision,
        compiled_at: nowIso(),
      };
      proj.production.shot_packets = [packet, ...proj.production.shot_packets.slice(0, 19)];
      await saveProject(proj);
      return packet;
    });
  }

  function executionGeneration(view) {
    const state = view.asset && ['collected_unlinked','completed'].includes(view.status) ? 'completed' : ({submitted:'in_progress',running:'in_progress',dispatch_uncertain:'needs_check',retry_queued:'retry_ready',gave_up:'failed'}[view.status] ?? view.status);
    return {generation_id:view.jobId,media_job_id:view.jobId,request_id:view.requestId,kind:view.kind,
      status:state,owner_status:view.status,packet_id:view.packetId??null,diagnostic_code:view.diagnosticCode,model_or_endpoint:view.modelId,provider_job_id:view.providerJobId,
      provider_request_id:view.providerRequestId,prepared_request:view.preparedRequest,effect_permit_id:view.permitId,request_digest_sha256:view.preparedRequest?.requestDigestSha256,
      measured_review_status:view.reviewStatus,metadata:view.metadata,
      ...(view.asset?{assetId:view.asset.assetId,sha256:view.asset.sha256,bytes:view.asset.byteSize,mimeType:view.asset.mimeType,
        url:'/studio-api/v2/projects/'+encodeURIComponent(view.metadata.projectId)+'/assets/'+encodeURIComponent(view.asset.assetId)}:{})};
  }

  function cacheExecutionView(proj,view) {
    const generation=executionGeneration({...view,metadata:{...view.metadata,projectId:proj.project_id}});
    proj.production.generations=[generation,...proj.production.generations.filter(item=>item.generation_id!==generation.generation_id)].slice(0,30);
    return generation;
  }

  async function dispatchOwnedGeneration(projectId,opts,userId) {
    return withProjectLock(projectId,async()=>{
      const proj=await loadProject(projectId,{userId});
      if(!proj)throw Object.assign(new Error('not_found'),{status:404});
      const ctx=await mediaContext(projectId,userId);
      const packetId=opts.packetId ?? proj.production.shot_packets[0]?.packet_id;
      const frozen=packetId?await mediaExecution.getPacket(ctx,packetId):null;
      if(!frozen?.manifest)throw Object.assign(new Error('owned_shot_manifest_required'),{status:422});
      if(opts.packetDigest && opts.packetDigest!==frozen.packetDigest)throw Object.assign(new Error('shot_packet_digest_mismatch'),{status:409});
      if(opts.prompt!==undefined||opts.shotPrompt!==undefined||opts.endpoint!==undefined)throw Object.assign(new Error('prepared_input_override_forbidden'),{status:422});
      const metadata=frozen.metadata;
      if(metadata.storyRevision!==(proj.story.revision??null)||metadata.spatialRevision!==proj.spatial.revision)throw Object.assign(new Error('current_shot_manifest_required'),{status:409});
      const kind=opts.kind??'image',request=frozen.manifest[kind==='video'?'video':'image'];
      if(!['image','video','storyboard','comic_page'].includes(kind))throw Object.assign(new Error('unsupported_generation_kind'),{status:422});
      if(!request || opts.modelId && opts.modelId!==request.modelId)throw Object.assign(new Error('pinned_model_required'),{status:422});
      if(kind==='video'){
        const gate=proj.production.video_gate;
        if(!gate.approved||opts.approvalToken!==gate.approval_token||gate.resolution!==request.payload.resolution||gate.duration_seconds!==request.payload.duration)throw Object.assign(new Error('video_quality_gate_required'),{status:422});
      }
      if(opts.dryRun||opts.simulateOnly)return {status:'prepared',request,timing:frozen.manifest.timing};
      const connectionProvider=opts.connectionProvider ?? (kind==='video'&&await hasConnectedProvider(userId,'higgsfield_api_key')?'higgsfield_api_key':'higgsfield_connector');
      let submissionRequestId=opts.requestId??'req_'+crypto.randomUUID();
      if(opts.submissionRequestId){
        if(opts.retry!==true)throw Object.assign(new Error('retry_identity_requires_explicit_retry'),{status:422});
        const original=await mediaExecution.findByRequest(ctx,opts.submissionRequestId);
        if(!original||original.packetId!==packetId||original.kind!==kind||original.connectionProvider!==connectionProvider)throw Object.assign(new Error('retry_original_submission_mismatch'),{status:409});
        submissionRequestId=original.requestId;
      }
      const view=await mediaExecution.submit(ctx,{requestId:submissionRequestId,packetId,kind,connectionProvider,retry:opts.retry===true,
        metadata:{...metadata,timing:frozen.manifest.timing}});
      const generation=cacheExecutionView(proj,view);await saveProject(proj);
      return {status:generation.status,generation};
    });
  }

  async function readGenerationJob(projectId,opts={},userId='local_dev_user') {
    if(!mediaExecution)throw Object.assign(new Error('media_execution_owner_unavailable'),{status:503});
    const ctx=await mediaContext(projectId,userId,{access:'read'});
    const id=opts.generationId??opts.generation_id??opts.jobId;
    const view=id?await mediaExecution.get(ctx,id):opts.submissionRequestId?await mediaExecution.findByRequest(ctx,opts.submissionRequestId):null;
    if(!view)throw Object.assign(new Error('owned_media_job_not_found'),{status:404});
    return {generation:executionGeneration({...view,metadata:{...view.metadata,projectId}})};
  }

  async function pollOwnedGeneration(projectId,opts,userId) {
    return withProjectLock(projectId,async()=>{
      const proj=await loadProject(projectId,{userId});if(!proj)throw Object.assign(new Error('not_found'),{status:404});
      const ctx=await mediaContext(projectId,userId);
      const id=opts.generationId??opts.generation_id??opts.jobId;
      let view=id?await mediaExecution.get(ctx,id):(opts.submissionRequestId??opts.requestId)?await mediaExecution.findByRequest(ctx,opts.submissionRequestId??opts.requestId):null;
      if(!view)throw Object.assign(new Error('owned_media_job_required'),{status:404});
      view=await mediaExecution.reconcile(ctx,{jobId:view.jobId});
      let audioStatus;
      if(view.kind==='tts'&&view.asset&&view.status==='collected_unlinked'&&view.reviewStatus!=='flagged'){
        const tp=proj.story.timePoints.find(item=>item.tp_id===view.metadata.tpId);
        try{
          if(!tp||view.metadata.sourceId!==proj.story.source_id)throw Object.assign(new Error('revision_conflict'),{code:'revision_conflict'});
          const saved={...view.asset,url:'/studio-api/v2/projects/'+encodeURIComponent(projectId)+'/assets/'+encodeURIComponent(view.asset.assetId)};
          const updated=await applyOwnedAudioAnchor(proj,tp,saved,'audio_first_tts',userId,'adopt:'+view.providerRequestId,view.metadata.tpRevision);
          await mediaExecution.markLinked(ctx,{jobId:view.jobId,linkReceipt:{tpId:updated.tp_id,revision:updated.revision,assetId:view.asset.assetId}});
          view=await mediaExecution.get(ctx,view.jobId);audioStatus='applied';
        }catch(error){audioStatus=error.code==='revision_conflict'?'out_of_date':'collected_unlinked';}
      }
      const generation=cacheExecutionView(proj,view);if(audioStatus)generation.audio_anchor_status=audioStatus;
      await saveProject(proj);return {status:generation.status,generation};
    });
  }

  function makeHiggsfieldPortForUser(adapters, userId, projectId = null) {
    const resolveCredential = ({ provider }, fn) => withResolvedSecret(userId, provider, fn);
    if (typeof higgsfieldPortFactory === 'function') {
      return higgsfieldPortFactory({ resolveCredential });
    }
    if (!adapters.mediaHiggsfield?.createHiggsfieldProviderPort) {
      throw Object.assign(new Error('Higgsfield provider port unavailable.'), { status: 500 });
    }
    return adapters.mediaHiggsfield.createHiggsfieldProviderPort({
      resolveCredential,
      timeoutMs: 60_000,
      runProviderEffect: projectId && mediaEffectGateway ? entry => mediaEffectGateway({ ...entry, projectId }) : null,
      ...(env.HIGGSFIELD_CONNECTOR_MCP_URL ? { connectorMcpUrl: env.HIGGSFIELD_CONNECTOR_MCP_URL } : {}),
    });
  }

  async function finalizeHiggsfieldJobLocked(proj, projectId, targetGen, polled, hfPort, userId) {
    if (targetGen.status === 'completed' && targetGen.assetId) {
      return { status: 'completed', generation: targetGen };
    }
    if (polled?.status === 'completed' && polled.outputs?.length) {
      const primaryOut =
        (targetGen.kind === 'video'
          ? polled.outputs.find((o) => /video|mp4/i.test(o.mimeType || o.url))
          : polled.outputs[0]) || polled.outputs[0];
      const downloaded = await hfPort.downloadOutput({ url: primaryOut.url });
      const ext = targetGen.kind === 'tts' ? (/wav/i.test(downloaded.mimeType || primaryOut.url) ? '.wav' : '.mp3')
        : targetGen.kind === 'video' ? '.mp4' : '.png';
      const saved = await registerOwnedAsset(projectId, userId, {
        requestId: 'collect:' + targetGen.provider_request_id, assetId: 'output_' + targetGen.generation_id,
        bytes: downloaded.bytes, mimeType: downloaded.mimeType, assetRole: targetGen.kind === 'tts' ? 'AudioMaster' : 'CleanOriginal',
        ...(targetGen.kind === 'tts' ? { audioBinding: { sourceId: targetGen.source_id, tpId: targetGen.tp_id, anchorMode: 'audio_first_tts' } } : {}),
      });

      const rejectsArtifact = async (reason) => {
        targetGen.status = 'failed';
        targetGen.failure_reason = reason;
        targetGen.measured_review_status = 'not_run';
        await saveProject(proj);
        return { status: targetGen.status, generation: targetGen };
      };
      if (targetGen.kind === 'video') {
        const ctx = await mediaContext(projectId, userId, { access: 'read' });
        const metadata = (await mediaAssets.readMediaMetadata(ctx, { assetId: saved.assetId, expectedSha256: saved.sha256 }).catch(() => null))?.metadata;
        const stream = metadata?.streams?.find((item) => item.codec_type === 'video');
        const duration = Number(metadata?.format?.duration);
        if (!stream || !Number.isFinite(duration) || duration <= 0) {
          return rejectsArtifact('video_stream_unreadable');
        }
        const requestedPixels = parseInt(targetGen.resolution, 10);
        if (Number.isFinite(requestedPixels) && Math.min(stream.width, stream.height) !== requestedPixels) {
          return rejectsArtifact('video_resolution_mismatch');
        }
        targetGen.observed_media = { width: stream.width, height: stream.height, duration_seconds: duration };
      } else if (targetGen.kind !== 'tts') {
        const metadata = await sharp(downloaded.bytes).metadata().catch(() => null);
        if (!metadata?.width || !metadata?.height) return rejectsArtifact('image_unreadable');
        if (targetGen.resolution === '4k' && Math.max(metadata.width, metadata.height) < 3800) {
          return rejectsArtifact('image_resolution_mismatch');
        }
        targetGen.observed_media = { width: metadata.width, height: metadata.height };
      }

      if (targetGen.kind === 'tts') {
        const tp = proj.story.timePoints.find(item => item.tp_id === targetGen.tp_id);
        try {
          if (!tp || targetGen.source_id !== proj.story.source_id) throw Object.assign(new Error('revision_conflict'), { code: 'revision_conflict' });
          await applyOwnedAudioAnchor(proj, tp, saved, 'audio_first_tts', userId, 'adopt:' + targetGen.provider_request_id, targetGen.tp_revision);
          targetGen.audio_anchor_status = 'applied';
        } catch (error) {
          targetGen.audio_anchor_status = error.code === 'revision_conflict' ? 'out_of_date' : 'collected_unlinked';
          targetGen.audio_anchor_error = error.code ?? error.message;
        }
      }
      Object.assign(targetGen, saved, {
        status: 'completed',
        mimeType: MIME_BY_EXT[ext] ?? 'application/octet-stream',
        completed_at: nowIso(),
        measured_review_status: 'not_run',
      });

      if (targetGen.kind === 'comic_page' || (targetGen.kind === 'image' && targetGen.aspect_ratio === '2:3')) {
        const page = await ensureInitialComicPage(proj);
        page.clean_art_asset_id = saved.assetId;
        page.composited_asset_id = saved.assetId;
        page.image_url = saved.url;
      }
      pushActivity(proj, 'production', `Higgsfield ${targetGen.model_or_endpoint} returned an artifact for review.`);
      await saveProject(proj);
      return { status: 'completed', generation: targetGen };
    }

    if (polled?.terminal) {
      targetGen.status = 'failed';
      targetGen.failure_reason = polled.failureReason || polled.status || 'failed';
      targetGen.completed_at = nowIso();
      pushActivity(proj, 'production', `Higgsfield job ${targetGen.provider_job_id} ended (${targetGen.status}: ${targetGen.failure_reason}).`);
      await saveProject(proj);
      return { status: targetGen.status, generation: targetGen };
    }

    return { status: 'in_progress', generation: targetGen };
  }

  async function pollGenerationJob(projectId, opts = {}, userId = 'local_dev_user') {
    if(mediaExecution)return pollOwnedGeneration(projectId,opts,userId);
    const adapters = await loadSiblingAdapters();
    const hfPort = makeHiggsfieldPortForUser(adapters, userId, projectId);
    const ownerUuid = toDeterministicUuid(userId);
    const generationId = opts?.generationId || opts?.generation_id || null;
    const providerJobId = opts?.providerJobId || opts?.provider_job_id || null;
    const requestId = opts?.requestId || opts?.request_id || null;
    if (!generationId && !providerJobId && !requestId) {
      throw Object.assign(new Error('generationId, providerJobId, or requestId is required to poll.'), { status: 400 });
    }

    const prep = await withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const gen = proj.production.generations.find(
        (g) =>
          (generationId && g.generation_id === generationId) ||
          (providerJobId && g.provider_job_id === providerJobId) ||
          (requestId && g.request_id === requestId),
      );
      if (!gen) {
        throw Object.assign(new Error('Generation job not found.'), { status: 404 });
      }
      if (gen.status === 'completed' && gen.assetId) {
        return { done: true, result: { status: 'completed', generation: gen } };
      }
      if (gen.error_code === 'higgsfield_request_changed'
        || gen.status === 'failed'
        || !gen.provider_job_id && gen.connection_provider === 'higgsfield_connector') {
        return { done: true, result: { status: gen.status, generation: gen } };
      }
      return {
        done: false,
        generationId: gen.generation_id,
        providerJobId: gen.provider_job_id,
        requestId: gen.provider_request_id ?? gen.request_id,
        genSnapshot: { ...gen },
      };
    });

    if (prep.done) return prep.result;

    const maxWaitMs = Math.min(600_000, Math.max(0, Number(opts?.waitMs ?? opts?.maxPollMs) || 0));
    const pollIntervalMs = Math.max(50, Number(opts?.pollIntervalMs) || 2500);
    const startedAt = Date.now();
    let polled = null;

    do {
      polled = await hfPort.pollJob({
        ownerAuthId: ownerUuid,
        connection: { provider: prep.genSnapshot.connection_provider ?? 'higgsfield_api_key' },
        providerJobId: prep.providerJobId,
        requestId: prep.requestId,
      });
      if (polled?.terminal || maxWaitMs === 0 || !prep.providerJobId) break;
      await new Promise((r) => setTimeout(r, pollIntervalMs));
    } while (Date.now() - startedAt < maxWaitMs);

    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const targetGen = proj.production.generations.find((g) => g.generation_id === prep.generationId);
      if (!targetGen) throw Object.assign(new Error('Generation job disappeared'), { status: 404 });
      if (polled?.providerJobId && !targetGen.provider_job_id) {
        targetGen.provider_job_id = polled.providerJobId;
        targetGen.status = 'in_progress';
        await saveProject(proj);
      }
      if (!polled?.terminal) {
        const status = targetGen.provider_job_id ? 'in_progress' : 'needs_check';
        return { status, generation: targetGen };
      }
      return finalizeHiggsfieldJobLocked(proj, projectId, targetGen, polled, hfPort, userId);
    });
  }

  async function dispatchGeneration(projectId, opts = {}, userId = 'local_dev_user') {
    if(mediaExecution)return dispatchOwnedGeneration(projectId,opts,userId);
    const kind = opts.kind ?? 'image';
    if (!['image', 'video', 'storyboard', 'comic_page'].includes(kind)) {
      throw Object.assign(new Error('unsupported_generation_kind'), { status: 422 });
    }
    const adapters = await loadSiblingAdapters();
    if (!adapters.mediaShot?.materializeShotRequest) {
      throw Object.assign(new Error('media_transport_unavailable'), { status: 503 });
    }
    if (!opts.dryRun && !opts.simulateOnly && (!mediaAssets || !mediaContext)) throw Object.assign(new Error('media_owner_unavailable'), { status: 503 });
    const requestId = opts.requestId || `req_${crypto.randomUUID()}`;
    const result = await withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const existing = proj.production.generations.find((job) => job.request_id === requestId);
      if (existing) {
        if (existing.kind !== kind || (opts.packetId && opts.packetId !== existing.packet_id)) {
          throw Object.assign(new Error('request_payload_conflict'), { status: 409 });
        }
        return { status: existing.status, generation: existing };
      }
      const packet = opts.packetId
        ? proj.production.shot_packets.find((candidate) => candidate.packet_id === opts.packetId)
        : proj.production.shot_packets[0];
      const manifest = packet?.dispatch_manifest;
      if (!manifest || packet.spatial_revision !== proj.spatial.revision
        || packet.story_revision !== (proj.story.revision ?? null)) {
        throw Object.assign(new Error('current_shot_manifest_required'), { status: 422 });
      }
      const request = manifest[kind === 'video' ? 'video' : 'image'];
      if (!request || (opts.modelId && opts.modelId !== request.modelId)) {
        throw Object.assign(new Error('pinned_model_required'), { status: 422 });
      }
      if (kind === 'video') {
        const gate = proj.production.video_gate;
        if (!gate.approved || opts.approvalToken !== gate.approval_token
          || gate.resolution !== request.payload.resolution
          || gate.duration_seconds !== request.payload.duration) {
          throw Object.assign(new Error('video_quality_gate_required'), { status: 422 });
        }
      }
      if (opts.dryRun || opts.simulateOnly) return { status: 'prepared', request, timing: manifest.timing };
      const useApi = kind === 'video' && (opts.connectionProvider === 'higgsfield_api_key'
        || !opts.connectionProvider && await hasConnectedProvider(userId, 'higgsfield_api_key'));
      const provider = useApi ? 'higgsfield_api_key' : 'higgsfield_connector';
      if (!higgsfieldPortFactory && !await hasConnectedProvider(userId, provider)) {
        throw Object.assign(new Error('pinned_higgsfield_route_unavailable'), { status: 422 });
      }
      const hfPort = makeHiggsfieldPortForUser(adapters, userId, projectId);
      const ownerAuthId = toDeterministicUuid(userId);
      const connection = { provider };
      const bytesByAsset = new Map();
      for (const ref of request.references) {
        const asset = await readAsset(projectId, ref.assetId, userId);
        if (!asset) throw Object.assign(new Error('shot_reference_unavailable'), { status: 422 });
        const sha256 = crypto.createHash('sha256').update(asset.bytes).digest('hex');
        if (sha256 !== ref.derivativeSha256) {
          throw Object.assign(new Error('shot_reference_digest_mismatch'), { status: 422 });
        }
        bytesByAsset.set(ref.assetId, { ...asset, sha256 });
      }
      const materialized = await adapters.mediaShot.materializeShotRequest(request, async (ref) => {
        const asset = bytesByAsset.get(ref.assetId);
        const upload = await hfPort.uploadMedia({ ownerAuthId, connection, bytes: asset.bytes, contentType: asset.contentType });
        return { value: upload.mediaId ?? upload.public_url, sha256: asset.sha256 };
      });
      if (typeof hfPort.prepareJob !== 'function') throw Object.assign(new Error('media_provider_preparation_unavailable'), { status: 503 });
      const preparedRequest = hfPort.prepareJob({ connection, ...materialized });
      const job = {
        generation_id: 'gen_' + crypto.randomUUID().slice(0, 10),
        request_id: requestId,
        provider_request_id: providerRequestKey(ownerAuthId, projectId, requestId),
        packet_id: packet.packet_id,
        prepared_request: preparedRequest,
        input_fingerprint_sha256: crypto.createHash('sha256').update(adapters.contracts.canonicalizeJcs({
          request: preparedRequest,
          references: request.references.map(({ ordinal, assetId, derivativeSha256 }) => ({ ordinal, assetId, derivativeSha256 })),
          storyRevision: packet.story_revision, spatialRevision: packet.spatial_revision,
        })).digest('hex'),
        model_or_endpoint: request.modelId,
        connection_provider: provider,
        status: 'submit_pending',
        kind,
        dry_run: false,
        live: true,
        timing: manifest.timing,
        aspect_ratio: materialized.payload.aspect_ratio,
        resolution: materialized.payload.resolution,
        mimeType: kind === 'video' ? 'video/mp4' : 'image/png',
        created_at: nowIso(),
      };
      proj.production.generations.unshift(job);
      await saveProject(proj);
      const submission = await hfPort.submitJob({
        ownerAuthId, connection, requestId: job.provider_request_id, ...materialized,
        expectedRequestDigestSha256: job.prepared_request.requestDigestSha256,
      });
      job.status = submission.status === 'submitted' && submission.providerJobId ? 'in_progress'
        : (submission.status === 'dispatch_uncertain' || submission.providerJobId) ? 'needs_check' : 'failed';
      job.provider_job_id = submission.providerJobId ?? null;
      job.effect_permit_id = submission.permitId ?? null;
      job.error_code = submission.code ?? submission.uncertaintyReason ?? null;
      await saveProject(proj);
      return { status: job.status, generation: job };
    });
    return result;
  }

  async function ensureInitialComicPage(proj) {
    if (proj.production.comic_pages.length > 0) return proj.production.comic_pages[0];
    const basePng = await renderSvgToPng({
      width: 720,
      height: 1080,
      background: '#171f36',
      svgInner: `
        <rect x="30" y="30" width="660" height="480" rx="10" fill="#232f54" stroke="#8df0ff" stroke-width="3"/>
        <rect x="30" y="540" width="660" height="510" rx="10" fill="#1b2542" stroke="#c4a6ff" stroke-width="3"/>
        <circle cx="360" cy="280" r="80" fill="#8df0ff" fill-opacity="0.25" stroke="#8df0ff" stroke-width="2"/>
        <text x="360" y="960" text-anchor="middle" fill="#f4f6fa" font-size="22" font-family="Arial">${xmlSafe(proj.name)} · Page 1</text>
      `,
    });
    const saved = await saveAsset(proj.project_id, 'comic_page_1_clean.png', basePng);
    const page = {
      page_shot_id: 'page_1',
      page_number: 1,
      tp_span: [proj.story.timePoints[0]?.tp_id || 'tp_0001', proj.story.timePoints[0]?.tp_id || 'tp_0001'],
      duration_seconds: proj.story.timePoints[0]?.duration_seconds || 4,
      clean_art_asset_id: saved.assetId,
      composited_asset_id: saved.assetId,
      image_url: saved.url,
      audio_segments: [
        {
          segment_id: 'seg_1_1',
          start_seconds: 0,
          end_seconds: Math.min(3.5, proj.story.timePoints[0]?.duration_seconds || 4),
          speaker_label: proj.story.characters[0]?.name || 'Mara',
          audio_asset_id: proj.story.timePoints[0]?.audio_anchor_asset_id || 'tts_default',
          audio_url: proj.story.timePoints[0]?.audio_url || null,
          text: proj.story.timePoints[0]?.dialogue?.[0]?.text || 'The boat is late.',
        },
      ],
    };
    proj.production.comic_pages = [page];
    return page;
  }

  async function applyComicBalloonPatch(patch) {
    const projectId = patch?.projectId;
    if (!projectId) throw Object.assign(new Error('projectId is required'), { status: 400 });
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const page = await ensureInitialComicPage(proj);
      const requestedCleanId = patch?.clean_art_asset_id || patch?.cleanArtAssetId || null;
      if (requestedCleanId) {
        const candidateClean = await readAsset(projectId, requestedCleanId);
        if (!candidateClean?.bytes) {
          throw Object.assign(new Error(`Clean art asset "${requestedCleanId}" not found.`), { status: 404 });
        }
        page.clean_art_asset_id = requestedCleanId;
      }
      const cleanAsset = await readAsset(projectId, page.clean_art_asset_id);
      const existingPatches = proj.production.balloon_patches.filter((p) => p.patch_id !== patch.patch_id);
      const nextPatches = [...existingPatches, { ...patch, page_shot_id: patch.page_shot_id || page.page_shot_id }];
      proj.production.balloon_patches = nextPatches;

      let pixelStats = { outside_changed_pixels: 0, inside_changed_pixels: 0, width: 720, height: 1080 };
      if (cleanAsset?.bytes) {
        const meta = await sharp(cleanAsset.bytes).metadata();
        const w = meta.width || 720;
        const h = meta.height || 1080;
        const boxList = [];
        const overlays = nextPatches
          .filter((p) => p.page_shot_id === page.page_shot_id)
          .map((p) => {
            const unitNorm = p.balloon_bbox?.unit === 'normalized';
            const bx = Math.round((p.balloon_bbox?.x ?? 0.1) * (unitNorm ? w : 1));
            const by = Math.round((p.balloon_bbox?.y ?? 0.08) * (unitNorm ? h : 1));
            const bw = Math.max(80, Math.round((p.balloon_bbox?.width ?? 0.45) * (unitNorm ? w : 1)));
            const bh = Math.max(44, Math.round((p.balloon_bbox?.height ?? 0.14) * (unitNorm ? h : 1)));
            const left = Math.max(0, Math.min(w - bw, bx));
            const top = Math.max(0, Math.min(h - bh, by));
            const fontSize = Math.max(12, Number(p.font_spec?.size_px) || 18);
            const svg = Buffer.from(
              `<svg xmlns="http://www.w3.org/2000/svg" width="${bw}" height="${bh}">` +
                `<rect x="2" y="2" width="${bw - 4}" height="${bh - 4}" rx="18" fill="#ffffff" stroke="#111111" stroke-width="3"/>` +
                `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-family="Arial" font-size="${fontSize}" font-weight="bold" fill="#111111">${xmlSafe(p.normalized_text || '')}</text>` +
                `</svg>`,
            );
            boxList.push({ left, top, width: bw, height: bh });
            return { input: svg, left, top };
          });

        const composited = overlays.length
          ? await sharp(cleanAsset.bytes).rotate().composite(overlays).png().toBuffer()
          : cleanAsset.bytes;
        pixelStats = await countChangedPixelsOutsideBoxes(cleanAsset.bytes, composited, boxList);
        const compSaved = await saveAsset(projectId, `comic_page_1_comp_${Date.now()}.png`, composited);
        page.composited_asset_id = compSaved.assetId;
        page.image_url = compSaved.url;
      }

      pushActivity(
        proj,
        'production',
        `Applied comic balloon patch "${patch.normalized_text?.slice(0, 40) || patch.patch_id}" (outside_changed_pixels=${pixelStats.outside_changed_pixels}).`,
      );
      await saveProject(proj);
      return {
        patch,
        page,
        balloonPatches: proj.production.balloon_patches,
        ...pixelStats,
      };
    });
  }

  async function buildVoicedFlipbook(projectId, opts = {}) {
    return withProjectLock(projectId, async () => {
      const proj = await loadProject(projectId);
      if (!proj) throw Object.assign(new Error('not_found'), { status: 404 });
      const page = await ensureInitialComicPage(proj);
      const pageAsset = await readAsset(projectId, page.composited_asset_id);
      if (!pageAsset?.path) throw Object.assign(new Error('Comic page image missing'), { status: 500 });

      const tp = proj.story.timePoints.find((t) => t.tp_id === opts?.tpId) || proj.story.timePoints[0] || null;
      const audioAssetId = opts?.audio_asset_id || tp?.audio_anchor_asset_id || page.audio_segments?.[0]?.audio_asset_id || null;
      const audioAsset = audioAssetId && audioAssetId !== 'tts_default' ? await readAsset(projectId, audioAssetId) : null;

      if (!audioAsset?.path || tp?.duration_source !== 'measured_audio') {
        throw Object.assign(new Error('measured_dialogue_audio_required'), { status: 422 });
      }
      const duration = await probeMediaDurationSeconds(audioAsset.path);
      const mp4Name = `flipbook_${Date.now()}.mp4`;
      const mp4Path = path.join(assetsDir, sanitizeId(projectId), mp4Name);
      await runFfmpeg([
        '-y',
        '-loop', '1', '-i', pageAsset.path,
        '-i', audioAsset.path,
        '-map', '0:v:0', '-map', '1:a:0',
        '-t', duration.toFixed(3),
        '-vf', 'scale=720:1080:force_original_aspect_ratio=decrease,pad=720:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p',
        '-c:v', 'libx264', '-c:a', 'aac', '-shortest',
        '-movflags', '+faststart', mp4Path,
      ]);
      const mp4Buf = await fsp.readFile(mp4Path);
      const anchorSource = tp.anchor_source;
      const flipbook = {
        contract: 'media.comic_flipbook/1',
        flipbook_id: 'fb_' + crypto.randomUUID().slice(0, 10),
        projectId: proj.project_id,
        outputWorkspaceId: 'ws_comic_1',
        presentation_plan_revision: 1,
        timeAnchorMode: tp?.timeAnchorMode || 'audio_first_tts',
        anchor_source: anchorSource,
        audio_anchor_asset_id: audioAssetId,
        audio_timing_note: VERBATIM_SUPPLY_VOCAL_NOTE,
        audio_timing_instruction: VERBATIM_AUDIO_MASTER_TIMING,
        aspect_ratio: '2:3',
        total_duration_seconds: duration,
        pages: [page],
        export_formats: ['mp4', 'interactive_flipbook'],
        output_asset_id: mp4Name,
        mp4_url: `/studio-api/v2/projects/${encodeURIComponent(proj.project_id)}/assets/${encodeURIComponent(mp4Name)}`,
        bytes: mp4Buf.length,
      };
      proj.production.flipbook = flipbook;
      pushActivity(proj, 'production', `Assembled voiced comic flipbook MP4 (${duration}s, anchor=${anchorSource}, ${(mp4Buf.length / 1024).toFixed(1)} KB).`);
      await saveProject(proj);
      return flipbook;
    });
  }

  async function buildOverviewPayload(projectId, userId = 'local_dev_user') {
    const proj = await withProjectLock(projectId, async () => {
      const p = await loadProject(projectId);
      if (!p) return null;
      return p;
    });
    if (!proj) return null;
    const connectedProviders = {
      anthropic: await hasConnectedProvider(userId, 'anthropic_api_key'),
      openai: await hasConnectedProvider(userId, 'openai_api_key'),
      higgsfield:
        (await hasConnectedProvider(userId, 'higgsfield_api_key')) ||
        (await hasConnectedProvider(userId, 'higgsfield_connector')),
    };
    const page = proj.production.comic_pages[0];
    const flipbook = proj.production.flipbook || {
      contract: 'media.comic_flipbook/1',
      flipbook_id: 'fb_preview_1',
      projectId: proj.project_id,
      outputWorkspaceId: 'ws_comic_1',
      presentation_plan_revision: 1,
      timeAnchorMode: proj.story.timePoints[0]?.timeAnchorMode || 'opus_context',
      aspect_ratio: '2:3',
      total_duration_seconds: page?.duration_seconds || 4,
      pages: page ? [page] : [],
      export_formats: ['mp4', 'interactive_flipbook'],
      mp4_url: null,
    };

    return {
      projectId: proj.project_id,
      name: proj.name,
      outputs: proj.outputs,
      queue: buildGuidedHarness(proj),
      connected_providers: connectedProviders,
      story: {
        source_name: proj.story.source_name,
        source_format: proj.story.source_format,
        word_count: proj.story.word_count,
        comprehended_at: proj.story.comprehended_at,
        proposal: proj.story.comprehension_proposal ? {
          proposalId: proj.story.comprehension_proposal.proposalId,
          status: proj.story.comprehension_proposal.status,
          coverage: proj.story.comprehension_proposal.coverage ?? null,
        } : null,
        scenes: proj.story.scenes,
        characters: proj.story.characters,
        locations: proj.story.locations,
        props: proj.story.props,
        timePoints: proj.story.timePoints,
      },
      cards: proj.cards,
      spatial: proj.spatial,
      references: proj.references,
      production: {
        video_gate: proj.production.video_gate,
        video_quality_table: buildVideoQualityTable(
          proj.production.video_gate.duration_seconds,
          proj.production.video_gate.resolution,
        ),
        continuity_mode: proj.production.continuity_mode,
        shot_packets: proj.production.shot_packets,
        generations: proj.production.generations,
        balloon_patches: proj.production.balloon_patches,
        flipbook,
      },
      presentation_plans: proj.presentation_plans ?? {},
      activity_log: proj.activity_log,
    };
  }

  async function buildDeliveryScorecard(projectId) {
    const proj = await loadProject(projectId);
    if (!proj) return null;
    const checks = [
      { id: 'story_comprehension', label: 'Two-Step Story Comprehension', passed: proj.story.timePoints.length > 0 },
      { id: 'orthogonal_cards', label: 'Orthogonal Starter Cards (0 conflicts)', passed: proj.cards.items.length > 0 && proj.cards.alerts.length === 0 },
      { id: 'spatial_3d_check', label: 'SpatialLang 3-Stage CheckReport (>=60% & 0 dead frames)', passed: Boolean(proj.spatial.checkReport?.passed) },
      { id: 'actor_free_loc_grid', label: 'Actor-Free 3D Location Grid (@image1)', passed: Boolean(proj.spatial.assets.locationGrid) },
      { id: 'previs_renders', label: 'Blocking Still & 3D Previs MP4', passed: Boolean(proj.spatial.assets.blockingStill && proj.spatial.assets.previsVideo) },
      { id: 'style_collage', label: 'Style Collage Sheet (Yellow Exclusion Banner)', passed: Boolean(proj.references.style_collage) },
      { id: 'seven_part_shot', label: '7-Part Shot Packet Compiled', passed: proj.production.shot_packets.length > 0 },
      { id: 'voiced_flipbook', label: 'Voiced Flipbook MP4 / Comic Correction', passed: Boolean(proj.production.flipbook?.mp4_url) },
    ];
    const passedCount = checks.filter((c) => c.passed).length;
    const completionPct = Math.round((passedCount / checks.length) * 100);

    const deliverables = [];
    if (proj.spatial.assets.locationGrid) {
      deliverables.push({ id: 'deliv_loc_grid', label: 'Actor-Free Location Grid PNG (@image1)', url: proj.spatial.assets.locationGrid.url, kind: 'image/png' });
    }
    if (proj.spatial.assets.blockingStill) {
      deliverables.push({ id: 'deliv_blocking', label: 'Per-Shot Blocking Still PNG', url: proj.spatial.assets.blockingStill.url, kind: 'image/png' });
    }
    if (proj.spatial.assets.previsVideo) {
      deliverables.push({ id: 'deliv_previs_mp4', label: 'Per-Shot 3D Previs MP4', url: proj.spatial.assets.previsVideo.url, kind: 'video/mp4' });
    }
    if (proj.references.style_collage) {
      deliverables.push({ id: 'deliv_style', label: 'Style Collage Sheet PNG', url: proj.references.style_collage.url, kind: 'image/png' });
    }
    if (proj.production.flipbook?.mp4_url) {
      deliverables.push({ id: 'deliv_flipbook_mp4', label: 'Voiced Comic Flipbook MP4', url: proj.production.flipbook.mp4_url, kind: 'video/mp4' });
    }

    for (const g of proj.production.generations || []) {
      if (!g.url) continue;
      deliverables.push({
        id: g.generation_id,
        label: `${g.kind.toUpperCase()} (${g.dry_run ? 'preview' : 'live'})`,
        url: g.url,
        kind: g.mimeType || (g.url?.endsWith('.mp4') ? 'video/mp4' : 'image/png'),
      });
    }

    return {
      project_id: proj.project_id,
      scorecard: {
        quality_score: null,
        accuracy_score: null,
        measured_review_status: 'not_run',
        completion_score: completionPct,
        passed_checks: passedCount,
        total_checks: checks.length,
        checks,
      },
      deliverables,
    };
  }


  return {
    savePresentationPlan,
    listProjects,
    createProject,
    loadProject,
    updateProjectMeta,
    readAsset,
    listConnections,
    setConnection,
    removeConnection,
    verifyConnection,
    withResolvedSecret,
    intakeStory,
    comprehendStory,
    adoptStoryProposal,
    patchTimePoint,
    listHiggsfieldVoices,
    generateAudioFirst,
    uploadSuppliedAudio,
    synthesizeStarterCards,
    validateCards,
    applyCardPatch,
    buildSpatialPrevis,
    patchSpatialScene,
    checkSpatialScene,
    renderSpatialCaptures,
    buildStyleCollage,
    exifRestampReference,
    approveVideoGate,
    compileShotPacket,
    dispatchGeneration,
    pollGenerationJob,
    readGenerationJob,
    applyComicBalloonPatch,
    buildVoicedFlipbook,
    buildOverviewPayload,
    buildDeliveryScorecard,
    buildGraphSnapshot: buildStoryGraph,
  };
}
