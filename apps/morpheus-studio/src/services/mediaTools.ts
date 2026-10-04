// Media-tools bridge — operation dispatch + status polling.
// Mirrors the backend surface in web/routes/media_tools.py.

import { bridgeFetch, withBridgeAccessToken } from './bridge';
import { publishObservedHumanEdit } from './api';

export type MassEditScope =
  | 'all_frames'
  | { frame_ids: string[] };

export interface RunMassEditRequest {
  scope?: MassEditScope;
  chunk_size?: number;
}

export interface RunMassEditResponse {
  job_id: string;
  status_url: string;
}

export type OperationStatus = 'queued' | 'running' | 'complete' | 'error';

export interface ChunkResultSummary {
  chunk_index: number;
  status: 'committed' | 'failed' | 'skipped_no_edits';
  skill_results?: Array<{ output_rel_path?: string; prediction_id?: string | null }>;
  failure_reason?: string | null;
  evaluation?: {
    chunk_index: number;
    frame_ids: string[];
    directives: Array<{
      frame_id: string;
      needs_edit: boolean;
      edit_prompt?: string | null;
      issues?: Array<{ kind: string; description: string }>;
      reference_frame_ids?: string[];
    }>;
  };
}

export interface MassEditResultBody {
  project_id: string;
  chunks: ChunkResultSummary[];
  total_frames_edited: number;
  halted_at_chunk_index: number | null;
}

export interface OperationStatusResponse {
  job_id: string;
  project_id: string;
  status: OperationStatus;
  progress: number;
  message: string;
  result: MassEditResultBody | Record<string, unknown>;
  updated_at?: string | null;
  completed_at?: string | null;
}

export async function runMassEdit(
  projectId: string,
  body: RunMassEditRequest,
): Promise<RunMassEditResponse> {
  return bridgeFetch<RunMassEditResponse>(
    `/bridge/projects/${encodeURIComponent(projectId)}/operations/mass_edit`,
    {
      method: 'POST',
      body: JSON.stringify({
        scope: body.scope ?? 'all_frames',
        chunk_size: body.chunk_size ?? 8,
      }),
    },
  );
}

export async function getOperationStatus(
  projectId: string,
  jobId: string,
): Promise<OperationStatusResponse> {
  return bridgeFetch<OperationStatusResponse>(
    `/bridge/projects/${encodeURIComponent(projectId)}/operations/${encodeURIComponent(jobId)}`,
  );
}

export interface FrameMutationResult {
  frame_id: string;
  head_rel_path: string;
  artifact_id?: string;
  prediction_id?: string | null;
  model?: string | null;
  manifest_commit_id?: string;
  prompt_used?: string;
  image_url?: string | null;
  thumbnail_url?: string | null;
}

export interface FrameReferenceAsset {
  id: string;
  rel_path: string;
  image_url: string | null;
  thumbnail_url?: string | null;
  full_image_url?: string | null;
  label: string;
  kind: string;
  active?: boolean;
}

function normalizeFrameMutationResult(result: FrameMutationResult): FrameMutationResult {
  return {
    ...result,
    image_url: withBridgeAccessToken(result.image_url),
    thumbnail_url: withBridgeAccessToken(result.thumbnail_url || result.image_url),
  };
}

export interface FrameReferenceAssetsResponse {
  frame_id?: string;
  context_id?: string;
  active: FrameReferenceAsset[];
  available: FrameReferenceAsset[];
}

export interface FrameReferenceUploadResponse {
  frame_id: string;
  asset: FrameReferenceAsset;
}

export interface FrameReferenceMutationOptions {
  referenceRelPaths?: string[];
}

export interface FrameRevertResult {
  frame_id: string;
  head_rel_path: string;
  revisions_remaining: number;
  reverted: boolean;
}

function normalizeFrameReferenceAsset(asset: FrameReferenceAsset): FrameReferenceAsset {
  return {
    ...asset,
    image_url: withBridgeAccessToken(asset.image_url),
    thumbnail_url: withBridgeAccessToken(asset.thumbnail_url),
    full_image_url: withBridgeAccessToken(asset.full_image_url),
  };
}

function normalizeFrameReferenceAssetsResponse(payload: FrameReferenceAssetsResponse): FrameReferenceAssetsResponse {
  return {
    ...payload,
    active: payload.active.map(normalizeFrameReferenceAsset),
    available: payload.available.map(normalizeFrameReferenceAsset),
  };
}

function normalizeFrameReferenceUploadResponse(payload: FrameReferenceUploadResponse): FrameReferenceUploadResponse {
  return {
    ...payload,
    asset: normalizeFrameReferenceAsset(payload.asset),
  };
}

export async function listFrameReferenceAssets(
  projectId: string,
  frameId: string,
): Promise<FrameReferenceAssetsResponse> {
  const payload = await bridgeFetch<FrameReferenceAssetsResponse>(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/reference-assets`,
  );
  return normalizeFrameReferenceAssetsResponse(payload);
}

export interface EditPresetCandidate {
  entity_id?: string;
  entity_name?: string;
  prior_description?: string;
  prompt: string;
}

export interface EditPreset {
  preset_id: string;
  mode: string;
  scope: string;
  placeholders: string[];
  requires_reference: boolean;
  template: string;
  prompt_candidates: EditPresetCandidate[];
}

export interface EditPresetsResponse {
  frame_id: string;
  presets: EditPreset[];
}

export async function listEditPresets(
  projectId: string,
  frameId: string,
): Promise<EditPresetsResponse> {
  return bridgeFetch<EditPresetsResponse>(
    `/bridge/projects/${encodeURIComponent(projectId)}/media/edit-presets?frame_id=${encodeURIComponent(frameId)}`,
  );
}

export async function uploadFrameReferenceAsset(
  projectId: string,
  frameId: string,
  file: File,
): Promise<FrameReferenceUploadResponse> {
  const form = new FormData();
  form.append('image', file);
  const payload = await bridgeFetch<FrameReferenceUploadResponse>(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/reference-assets/upload`,
    { method: 'POST', body: form },
  );
  return normalizeFrameReferenceUploadResponse(payload);
}

function addFrameReferenceQuery(options: { afterFrameId?: string | null; beforeFrameId?: string | null }): string {
  const params = new URLSearchParams();
  if (options.afterFrameId) params.set('after_frame_id', options.afterFrameId);
  if (options.beforeFrameId) params.set('before_frame_id', options.beforeFrameId);
  const query = params.toString();
  return query ? `?${query}` : '';
}

export async function listAddFrameReferenceAssets(
  projectId: string,
  options: { afterFrameId?: string | null; beforeFrameId?: string | null },
): Promise<FrameReferenceAssetsResponse> {
  const payload = await bridgeFetch<FrameReferenceAssetsResponse>(
    `/bridge/projects/${encodeURIComponent(projectId)}/add-frame/reference-assets${addFrameReferenceQuery(options)}`,
  );
  return normalizeFrameReferenceAssetsResponse(payload);
}

export async function uploadAddFrameReferenceAsset(
  projectId: string,
  options: { afterFrameId?: string | null; beforeFrameId?: string | null; file: File },
): Promise<FrameReferenceUploadResponse> {
  const form = new FormData();
  form.append('image', options.file);
  const payload = await bridgeFetch<FrameReferenceUploadResponse>(
    `/bridge/projects/${encodeURIComponent(projectId)}/add-frame/reference-assets/upload${addFrameReferenceQuery(options)}`,
    { method: 'POST', body: form },
  );
  return normalizeFrameReferenceUploadResponse(payload);
}

export async function uploadFrameImage(
  projectId: string,
  frameId: string,
  file: File,
): Promise<FrameMutationResult> {
  const form = new FormData();
  form.append('image', file);
  return publishObservedHumanEdit<FrameMutationResult>(projectId, 'upload', { frameId, filename: file.name },
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/upload`,
    { method: 'POST', body: form }, file,
  ).then(normalizeFrameMutationResult);
}

export async function editFrame(
  projectId: string,
  frameId: string,
  userPrompt: string,
  options: FrameReferenceMutationOptions = {},
): Promise<FrameMutationResult> {
  return bridgeFetch<FrameMutationResult>(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/edit`,
    {
      method: 'POST',
      body: JSON.stringify({
        user_prompt: userPrompt,
        reference_rel_paths: options.referenceRelPaths ?? [],
      }),
    },
  ).then(normalizeFrameMutationResult);
}

export async function regenerateFrame(
  projectId: string,
  frameId: string,
  options: { prompt?: string; reuse_seed?: boolean; seed?: number; referenceRelPaths?: string[] } = {},
): Promise<FrameMutationResult> {
  return bridgeFetch<FrameMutationResult>(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/regenerate`,
    {
      method: 'POST',
      body: JSON.stringify({
        prompt: options.prompt,
        reuse_seed: options.reuse_seed,
        seed: options.seed,
        reference_rel_paths: options.referenceRelPaths ?? [],
      }),
    },
  ).then(normalizeFrameMutationResult);
}

export async function revertFrame(
  projectId: string,
  frameId: string,
  stepsBack = 1,
): Promise<FrameRevertResult> {
  return bridgeFetch<FrameRevertResult>(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/revert`,
    { method: 'POST', body: JSON.stringify({ steps_back: stepsBack }) },
  );
}

export interface ExtendClipResultPayload {
  frame_id: string;
  head_rel_path: string;
  artifact_id?: string;
  prediction_id?: string | null;
  model?: string | null;
  added_seconds?: number;
  manifest_commit_id?: string;
}

export async function extendClip(
  projectId: string,
  frameId: string,
  options: { extend_seconds: number; prompt?: string },
): Promise<ExtendClipResultPayload> {
  return bridgeFetch<ExtendClipResultPayload>(
    `/bridge/projects/${encodeURIComponent(projectId)}/clips/${encodeURIComponent(frameId)}/extend`,
    { method: 'POST', body: JSON.stringify({ extend_seconds: options.extend_seconds, prompt: options.prompt ?? '' }) },
  );
}

export interface TransitionClipsResultPayload {
  output_rel_path?: string;       // backwards-compatible alias for transition_rel_path
  transition_rel_path: string;     // raw seedance clip, preserved for audit
  left_head_rel_path?: string;     // canonical left clip head after commit
  right_head_rel_path?: string;    // canonical right clip head after commit
  new_left_rel_path: string;       // versioned left clip with woven first half
  new_right_rel_path: string;      // versioned right clip with woven second half
  prediction_id?: string | null;
  model: string;
  duration_seconds_requested: number;
  transition_duration_seconds: number;
  left_duration_seconds: number;
  right_duration_seconds: number;
  manifest_commit_id?: string;
}

export interface AddFrameResultPayload {
  frame_id: string;
  output_rel_path: string;
  sequence_index: number;
  artifact_id?: string;
  prediction_id?: string | null;
  model?: string | null;
  after_frame_id?: string | null;
  before_frame_id?: string | null;
  inserted_in_manifest: boolean;
  inserted_in_graph?: boolean;
}

export async function addFrame(
  projectId: string,
  body: {
    prompt: string;
    after_frame_id?: string | null;
    before_frame_id?: string | null;
    size?: string;
    referenceRelPaths?: string[];
  },
): Promise<AddFrameResultPayload> {
  return bridgeFetch<AddFrameResultPayload>(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/add`,
    {
      method: 'POST',
      body: JSON.stringify({
        prompt: body.prompt,
        after_frame_id: body.after_frame_id ?? null,
        before_frame_id: body.before_frame_id ?? null,
        size: body.size ?? 'landscape_16_9',
        reference_rel_paths: body.referenceRelPaths ?? [],
      }),
    },
  );
}

export type TransformKind =
  | 'aspect_ratio'
  | 'video_codec'
  | 'image_format'
  | 'thumbnail'
  | 'strip_audio'
  | 'extract_audio';

export interface TransformMediaRequest {
  frame_id?: string;
  source_rel_path?: string;
  kind: TransformKind;
  target_aspect?: string;
  aspect_mode?: 'pad' | 'crop' | 'stretch';
  pad_color?: string;
  target_video_codec?: 'h264' | 'h265' | 'vp9' | 'prores';
  keep_audio?: boolean;
  target_audio_codec?: 'aac' | 'mp3' | 'wav' | 'opus';
  target_image_format?: 'png' | 'jpg' | 'jpeg' | 'webp';
  image_quality?: number;
  thumbnail_at_seconds?: number;
  thumbnail_width?: number;
  media_kind?: 'image' | 'video';
}

export interface TransformMediaResult {
  kind: TransformKind;
  source_rel_path: string;
  output_rel_path: string;
  output_size_bytes: number;
  output_media_id: string;
  output_media_kind: 'image' | 'video';
}

export async function transformMedia(
  projectId: string,
  body: TransformMediaRequest,
): Promise<TransformMediaResult> {
  return bridgeFetch<TransformMediaResult>(
    `/bridge/projects/${encodeURIComponent(projectId)}/media/transform`,
    { method: 'POST', body: JSON.stringify(body) },
  );
}

export interface FrameRevisionEntry {
  index: number;
  rel_path?: string;
  preview_data_url?: string;
  size_bytes?: number;
  error?: string;
}

export async function listFrameRevisions(
  projectId: string,
  frameId: string,
): Promise<{ frame_id: string; revisions: FrameRevisionEntry[] }> {
  return bridgeFetch(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/revisions`,
  );
}

export async function restoreFrameRevision(
  projectId: string,
  frameId: string,
  index: number,
): Promise<{ frame_id: string; head_rel_path: string; restored_index: number }> {
  return bridgeFetch(
    `/bridge/projects/${encodeURIComponent(projectId)}/frames/${encodeURIComponent(frameId)}/revisions/${index}/restore`,
    { method: 'POST', body: '{}' },
  );
}

export async function transitionClips(
  projectId: string,
  body: {
    left_frame_id: string;
    right_frame_id: string;
    duration_seconds?: number; // -1 lets seedance choose
    user_prompt?: string;
  },
): Promise<TransitionClipsResultPayload> {
  return bridgeFetch<TransitionClipsResultPayload>(
    `/bridge/projects/${encodeURIComponent(projectId)}/clips/transition`,
    {
      method: 'POST',
      body: JSON.stringify({
        left_frame_id: body.left_frame_id,
        right_frame_id: body.right_frame_id,
        duration_seconds: body.duration_seconds ?? -1,
        user_prompt: body.user_prompt ?? '',
      }),
    },
  );
}
