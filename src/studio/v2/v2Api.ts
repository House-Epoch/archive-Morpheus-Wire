import type { VoiceSelection } from './TimeAnchorControls';
import { studio } from '../api';
import type { ConflictAlertItem, ConflictSuggestedPatch } from './ConflictAlertCard';
import type { TimePointAnchorItem } from './TimeAnchorControls';
import type { ComicBalloonPatchItem, ComicFlipbookData } from './ComicFlipbookPlayer';

export type HarnessStepItem = {
  step_id: string;
  destination: 'overview' | 'story' | 'scenes' | 'references' | 'production' | 'delivery';
  label: string;
  status: 'ready' | 'pending' | 'completed';
  prerequisite_notice: string | null;
};

export type GuidedHarnessQueue = {
  ready: HarnessStepItem[];
  pending: HarnessStepItem[];
  completed: HarnessStepItem[];
  prerequisite_notices: Array<{
    step_id: string;
    destination: HarnessStepItem['destination'];
    status: string;
    notice: string;
  }>;
  steps: HarnessStepItem[];
};

export type SpendLedger = {
  usd_cap: number;
  spent_usd: number;
  remaining_usd: number;
  by_provider: { anthropic: number; openai: number; higgsfield: number };
  entries: Array<{ id: string; at: string; provider: string; operation: string; usd: number; dry_run: boolean }>;
};

export type StoryEntityItem = {
  entityId: string;
  name: string;
  role: string;
  appearance?: string;
  description?: string;
};

export type StarterCardItem = {
  cardId: string;
  cardType: string;
  entityId?: string;
  label: string;
  facets: Record<string, unknown>;
};

export type CheckReportV2 = {
  contract: string;
  reportId?: string;
  revision: number;
  passed: boolean;
  static: { status: string; passed?: boolean; boundsOk?: boolean; collisionsOk?: boolean; sightlinesOk?: boolean };
  sampled_state: { status: string; passed?: boolean; keyframesChecked?: number; avgSubjectInFramePct?: number };
  rendered: {
    status: string;
    passed?: boolean;
    subjectInFramePct: number;
    minSubjectInFramePct: number;
    deadFrames: number;
    zeroDeadFrames: boolean;
  };
};

export type SpatialAssetRef = {
  assetId: string;
  url: string;
  bytes: number;
  sha256: string;
  actorFree?: boolean;
  slot?: string;
  banner?: string;
  duration_seconds?: number;
};

export type SpatialStateV2 = {
  revision: number;
  stages: Array<{ stage: string; status: string }>;
  scene_graph: Record<string, unknown> | null;
  scene_jsx: string;
  patch_history: Array<{ revision: number; at: string; mode: string; patch: Record<string, unknown> }>;
  checkReport: CheckReportV2 | null;
  assets: {
    locationGrid: SpatialAssetRef | null;
    blockingStill: SpatialAssetRef | null;
    previsVideo: SpatialAssetRef | null;
  };
};

export type ReferenceStampItem = {
  entityId: string;
  label: string;
  role: string;
  orientation: number;
  cleanOriginalSha256: string;
  assetId: string;
  url: string;
  sha256: string;
};

export type VideoQualityRow = {
  resolution: '480p' | '720p' | '1080p';
  credits_per_second: number;
  duration_seconds: number;
  total_credits: number;
  estimated_usd: number;
  selected: boolean;
};

export type ShotPacketV2 = {
  packet_id: string;
  tp_id: string;
  medium: string;
  continuity_mode: string;
  time_anchor_mode: string;
  duration_seconds: number;
  seven_parts: {
    camera: string;
    composition: string;
    moment_ambience: string;
    action_movement: string;
    performance: string;
    dialogue_and_vocals: string;
    grade_color: string;
  };
  decoupling_instruction: string;
  continuity_instruction: string | null;
  audio_timing_instruction: string | null;
  slot_strip: Array<{ slot: string; role: string; banner: string; label: string; url?: string | null }>;
  assembled_prompt: string;
  compiled_at: string;
};

export type V2ProjectOverview = {
  projectId: string;
  name: string;
  outputs: Array<{ id: string; name: string; output: string; aspect_ratio?: string }>;
  queue: GuidedHarnessQueue;
  connected_providers?: { anthropic: boolean; openai: boolean; higgsfield: boolean };
  story: {
    source_name: string | null;
    source_format: string | null;
    word_count: number;
    comprehended_at: string | null;
    proposal?: { proposalId: string; status: string; coverage?: { expected: number; accepted: number } | null } | null;
    scenes: Array<{ sceneId: string; title: string; summary?: string; locationId?: string }>;
    characters: StoryEntityItem[];
    locations: StoryEntityItem[];
    props: StoryEntityItem[];
    timePoints: Array<TimePointAnchorItem & { action_summary?: string; dialogue?: Array<{ speaker: string; text: string }>; audio_url?: string | null }>;
  };
  cards: {
    starter_generated: boolean;
    items: StarterCardItem[];
    alerts: ConflictAlertItem[];
    last_validated_at: string | null;
  };
  spatial: SpatialStateV2;
  references: {
    style_collage: SpatialAssetRef | null;
    location_reference: (SpatialAssetRef & { promptHint?: string }) | null;
    entity_stamps: ReferenceStampItem[];
  };
  production: {
    video_gate: {
      resolution: '480p' | '720p' | '1080p';
      duration_seconds: number;
      approved: boolean;
      approval_token: string | null;
      approved_at: string | null;
    };
    video_quality_table: VideoQualityRow[];
    continuity_mode: string;
    shot_packets: ShotPacketV2[];
    generations: Array<{
      generation_id: string;
      kind: string;
      status?: 'in_progress' | 'completed' | 'failed';
      dry_run: boolean;
      mimeType?: string;
      model_or_endpoint?: string;
      provider_job_id?: string;
      url?: string;
      failure_reason?: string;
      created_at: string;
    }>;
    balloon_patches: ComicBalloonPatchItem[];
    flipbook: ComicFlipbookData | null;
  };
  activity_log: Array<{ id: string; at: string; stage: string; summary: string }>;
  presentation_plans?: Record<string, { planRevision: number; medium: string; items: Array<{ shotOrPageId: string; orderIndex: number; tpSpan: [string, string]; duration_seconds: number }> }>;
};

/** A freshly signed link for an asset whose link expired: same asset id, no new generation. */
export const refreshAssetUrl = (token: string, projectId: string, assetId: string) =>
  studio<{ assetId: string; url: string }>(token, `/v2/projects/${encodeURIComponent(projectId)}/assets/${encodeURIComponent(assetId)}/url`);

export const savePresentationPlan = (token: string, projectId: string, payload: { outputWorkspaceId: string; order: string[]; expectedRevision: number | null }) =>
  studio<{ plan: unknown }>(token, `/v2/projects/${encodeURIComponent(projectId)}/story/presentation-plan`, {
    method: 'POST',
    body: JSON.stringify({ ...payload, requestId: crypto.randomUUID() }),
  });

export type V2DeliveryScorecard = {
  project_id: string;
  scorecard: {
    measured_review_status: 'not_run';
    completion_score: number;
    passed_checks: number;
    total_checks: number;
    checks: Array<{ id: string; label: string; passed: boolean }>;
  };
  deliverables: Array<{ id: string; label: string; url: string; kind: string }>;
};

export const fetchV2Overview = (token: string, projectId: string) =>
  studio<V2ProjectOverview>(token, `/v2/projects/${encodeURIComponent(projectId)}/overview`);

export const synthesizeStarterCards = (token: string, projectId: string) =>
  studio<{ cards: StarterCardItem[]; alerts: ConflictAlertItem[] }>(
    token,
    `/v2/projects/${encodeURIComponent(projectId)}/cards/starter`,
    { method: 'POST', body: '{}' },
  );

export const uploadStoryIntake = (
  token: string,
  projectId: string,
  payload: { fileName: string; mimeType?: string; contentBase64?: string; text?: string },
) =>
  studio<{ fileName: string; format: string; wordCount: number; excerpt: string }>(
    token,
    `/v2/projects/${encodeURIComponent(projectId)}/story/intake`,
    { method: 'POST', body: JSON.stringify(payload) },
  );

export const runStoryComprehend = (
  token: string,
  projectId: string,
  opts?: { proposalId?: string },
) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/story/comprehend`, {
    method: 'POST',
    body: JSON.stringify(opts || {}),
  });

export const adoptStoryProposal = (token: string, projectId: string, proposalId: string) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/story/adopt`, {
    method: 'POST',
    body: JSON.stringify({ proposalId }),
  });

export const listHiggsfieldVoices = (token: string, cursor?: string) =>
  studio<{ voices: VoiceSelection[]; next_cursor?: string | null }>(token,
    '/v2/voices/higgsfield' + (cursor ? '?cursor=' + encodeURIComponent(cursor) : ''));

export const generateAudioFirstForTp = (token: string, projectId: string, tpId: string, voice: VoiceSelection) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/story/audio-first`, {
    method: 'POST',
    body: JSON.stringify({ tpId, voice_id: voice.voice_id, voice_type: voice.voice_type, requestId: crypto.randomUUID() }),
  });

export const uploadSuppliedAudioForTp = (
  token: string,
  projectId: string,
  payload: { tpId: string; fileName: string; contentBase64: string },
) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/story/supplied-audio`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export type SpatialBlockingInput = { tpId?: string; blocking: { from: [number, number]; to: [number, number] } };

export const buildSpatialPrevis = (token: string, projectId: string, plan: SpatialBlockingInput) =>
  studio<SpatialStateV2>(token, `/v2/projects/${encodeURIComponent(projectId)}/spatial/build`, {
    method: 'POST',
    body: JSON.stringify(plan),
  });

export const patchSpatialScene = (token: string, projectId: string, patch: Record<string, unknown>) =>
  studio<SpatialStateV2>(token, `/v2/projects/${encodeURIComponent(projectId)}/spatial/patch`, {
    method: 'POST',
    body: JSON.stringify(patch),
  });

export const checkSpatialScene = (token: string, projectId: string) =>
  studio<CheckReportV2>(token, `/v2/projects/${encodeURIComponent(projectId)}/spatial/check`, {
    method: 'POST',
    body: '{}',
  });

export const renderSpatialCaptures = (token: string, projectId: string) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/spatial/render`, {
    method: 'POST',
    body: '{}',
  });

export const buildStyleCollage = (token: string, projectId: string) =>
  studio<SpatialAssetRef>(token, `/v2/projects/${encodeURIComponent(projectId)}/references/style-collage`, {
    method: 'POST',
    body: '{}',
  });

export const exifRestampReference = (token: string, projectId: string, payload: { entityId: string; label: string }) =>
  studio<ReferenceStampItem>(token, `/v2/projects/${encodeURIComponent(projectId)}/references/exif-restamp`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const validateOrthogonalCardsApi = (token: string, projectId: string, cards?: StarterCardItem[]) =>
  studio<{ cards: StarterCardItem[]; alerts: ConflictAlertItem[] }>(
    token,
    `/v2/projects/${encodeURIComponent(projectId)}/references/validate-cards`,
    { method: 'POST', body: JSON.stringify(cards ? { cards } : {}) },
  );

export const applyReferencePatchApi = (
  token: string,
  projectId: string,
  payload: { patch?: ConflictSuggestedPatch; cardId?: string; facet?: string; value?: unknown },
) =>
  studio<{ cards: StarterCardItem[]; alerts: ConflictAlertItem[] }>(
    token,
    `/v2/projects/${encodeURIComponent(projectId)}/references/apply-patch`,
    { method: 'POST', body: JSON.stringify(payload) },
  );

export const approveVideoGateApi = (
  token: string,
  projectId: string,
  payload: { resolution: '480p' | '720p' | '1080p'; duration_seconds: number },
) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/production/video-gate`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const compileShotPacketApi = (
  token: string,
  projectId: string,
  payload: { medium?: string; tpId?: string; continuityMode?: string },
) =>
  studio<ShotPacketV2>(token, `/v2/projects/${encodeURIComponent(projectId)}/production/compile-shot`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const dispatchGenerationApi = (
  token: string,
  projectId: string,
  payload: {
    kind: 'image' | 'storyboard' | 'video' | 'comic_page';
    dryRun?: boolean;
    live?: boolean;
    modelId?: string;
    aspectRatio?: string;
    resolution?: string;
    quality?: string;
    async?: boolean;
    waitMs?: number;
    approvalToken?: string | null;
  },
) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/production/generate`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const pollGenerationApi = (
  token: string,
  projectId: string,
  payload: { generationId?: string; providerJobId?: string; requestId?: string; waitMs?: number },
) =>
  studio(token, `/v2/projects/${encodeURIComponent(projectId)}/production/poll`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const buildVoicedFlipbookApi = (token: string, projectId: string) =>
  studio<ComicFlipbookData>(token, `/v2/projects/${encodeURIComponent(projectId)}/production/flipbook`, {
    method: 'POST',
    body: '{}',
  });

export const fetchDeliveryScorecard = (token: string, projectId: string) =>
  studio<V2DeliveryScorecard>(token, `/v2/projects/${encodeURIComponent(projectId)}/delivery`);
