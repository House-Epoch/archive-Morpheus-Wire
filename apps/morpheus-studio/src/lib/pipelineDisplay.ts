import type {
  ExecutionState,
  ProjectStatus,
  WorkerCurrentActivity,
  WorkerSubProgress,
} from '../types';

export type WorkflowGate = 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video';

/**
 * What a project is doing right now, in the words a customer would use.
 *
 * These read on project cards next to a percentage, so they are short and
 * describe the work rather than the machinery behind it — a reader should
 * not need to know what an entity, an atom, or a spatial graph is.
 */
export const PROJECT_STATUS_LABELS: Record<ProjectStatus, string> = {
  draft: 'Draft',
  onboarding: 'Setting up',
  skeleton_review: 'Outline ready',
  generating_assets: 'Planning the scenes',
  entity_review: 'Add your references',
  generating_references: 'Making reference images',
  reference_review: 'References ready',
  generating_script: 'Writing the script',
  script_review: 'Script ready',
  generating_frames: 'Drawing the frames',
  timeline_review: 'Timeline ready',
  generating_video: 'Rendering the video',
  video_review: 'Video ready',
  generating_export: 'Packaging your film',
  complete: 'Complete',
};

export const GENERATING_PROJECT_STATUSES: readonly ProjectStatus[] = [
  'generating_assets',
  'generating_references',
  'generating_script',
  'generating_frames',
  'generating_video',
  'generating_export',
];

export const WORKFLOW_GATE_LABELS: Record<WorkflowGate, string> = {
  skeleton: 'Outline review',
  entity_review: 'Reference upload',
  references: 'Reference review',
  script: 'Script review',
  timeline: 'Timeline review',
  video: 'Final review',
};

/**
 * Scope overrides for the two places the film vocabulary is actively wrong.
 *
 * A comic renders pages, not clips, and its final gate approves an issue; a
 * trailer renders a cut. Every other stage is shared and keeps its label, so
 * this deliberately covers the render stage and the final gate only rather
 * than forking the whole ladder.
 *
 * Keys are wire `projectScope` values. A scope with no entry, or a mix that
 * spans several, falls through to the film-shaped defaults above — a mix does
 * render film clips, so the default is correct for it.
 */
const SCOPE_STATUS_LABELS: Record<string, Partial<Record<ProjectStatus, string>>> = {
  comic: {
    generating_frames: 'Laying out the pages',
    // A comic has no timeline: its stage-5 gate reviews the page layout and
    // its panels, and the checkpoint body already says so ("The page layout
    // is ready ... accept it to draw the issue"). Only the heading still read
    // like a timeline, over a strip captioned "0 of 11 pages drawn".
    timeline_review: 'Page layout ready',
    generating_video: 'Drawing the pages',
    video_review: 'Pages ready',
  },
  trailer: {
    // A trailer's stage 1 runs world/story/enrich and stops: there is no
    // scene outline to approve, because the `cut` phase builds the containers
    // at stage 3. The first rung approves the world, the second the cut.
    generating_assets: 'Building the world',
    skeleton_review: 'World ready',
    generating_script: 'Building the cut',
    script_review: 'Cut ready',
    generating_video: 'Rendering the trailer',
    video_review: 'Trailer ready',
  },
};

const SCOPE_GATE_LABELS: Record<string, Partial<Record<WorkflowGate, string>>> = {
  comic: {
    // The authored layout, before any of it is drawn. The `video` gate below
    // approves the drawn pages; two different things to look at, so two names.
    timeline: 'Page layout review',
    video: 'Page review',
  },
  trailer: {
    skeleton: 'World review',
    script: 'Cut review',
    video: 'Trailer review',
  },
};

/** The single scope driving shell copy, or null when a mix has no single answer. */
function soleScope(scopes: readonly string[] | null | undefined): string | null {
  const active = [...new Set((scopes || []).map((scope) => String(scope || '').trim().toLowerCase()).filter(Boolean))];
  return active.length === 1 ? active[0] : null;
}

/** Status label for a project, in the vocabulary of the scope it ships. */
export function statusLabelForScopes(
  status: ProjectStatus,
  scopes?: readonly string[] | null,
): string {
  const scope = soleScope(scopes);
  return (scope && SCOPE_STATUS_LABELS[scope]?.[status]) || PROJECT_STATUS_LABELS[status];
}

/** Gate label for a project, in the vocabulary of the scope it ships. */
export function gateLabelForScopes(
  gate: WorkflowGate | string,
  scopes?: readonly string[] | null,
): string {
  const scope = soleScope(scopes);
  const override = scope && SCOPE_GATE_LABELS[scope]?.[gate as WorkflowGate];
  return override || checkpointLabelForGate(gate);
}

/** Names for the jobs shown in the activity strip, one plain noun each. */
export const PIPELINE_WORKER_NAMES = {
  /** Story Atom stage 1. The phase set is per-scope; see adapter.stage_phases. */
  creativeOutline: 'Outline',
  atomOutline: 'Outline',
  creativeBuild: 'Scene plan',
  referencePopulate: 'Reference images',
  scriptAuthoring: 'Script',
  frameGeneration: 'Frame images',
  videoGeneration: 'Video render',
  exportAssembly: 'Final package',
} as const;

/** Short labels for the typed execution axis; never inferred from prose. */
export function executionStateLabel(execution?: ExecutionState | null): string | null {
  if (!execution) return null;
  switch (execution.state) {
    case 'awaiting_user_gate': return 'Ready for review';
    case 'replanning': return execution.retryable && execution.action === 'retry'
      ? 'Needs a new plan' : 'Refreshing changes';
    case 'blocked':
      if (execution.reasonCode === 'project_execution_fence_busy') return 'Waiting for project';
      if (execution.reasonCode === 'worker_build_revision_mismatch') return 'Waiting for worker';
      if (execution.reasonCode === 'required_reference_missing') return 'Waiting for references';
      return 'Waiting';
    case 'queued': return 'Waiting in queue';
    case 'generating': return 'In progress';
    case 'failed':
      if (execution.statusClass === 'failed_nonblocking') return 'Earlier attempt failed';
      if (execution.statusClass === 'credit_stop') return 'Out of credits';
      if (execution.statusClass === 'cancelled') return 'Stopped';
      if (execution.statusClass === 'degraded') return 'Continuing with a warning';
      return 'Needs attention';
    case 'paused': return 'Paused';
    case 'complete': return 'Complete';
    case 'idle': return 'Ready to generate';
    default:
      if (execution.statusClass === 'credit_stop') return 'Out of credits';
      if (execution.statusClass === 'cancelled') return 'Stopped';
      if (execution.statusClass === 'failed_nonblocking') return 'Earlier attempt failed';
      return null;
  }
}

/**
 * Queued jobs can outlive a deploy, so their persisted status text may still
 * use retired pipeline terminology. Keep the shell on the current operation
 * vocabulary while those jobs finish; new worker messages already use it.
 */
export function pipelineOperationCopy(value: string | null | undefined): string {
  const text = String(value ?? '').trim();
  if (!text) return '';
  return text
    .replace(/Stage 2 frame authoring/gi, 'Planning the scenes')
    .replace(/Stage 2 node-REP scene construction/gi, 'Planning the scenes')
    .replace(/Stage 2 node-REP scene writers/gi, 'Planning the scenes')
    .replace(/Stage 2 specialist cast\/prop bundles/gi, 'Placing cast and props')
    .replace(/Stage 2 assembling creative output/gi, 'Finishing the scene plan')
    .replace(/Stage 2 frame contracts?/gi, 'scene plan')
    .replace(/node-REP frame contracts?/gi, 'scene plan')
    .replace(/spatial scene (plan|graph)/gi, 'scene plan')
    .replace(/Running scene plan/gi, 'Planning the scenes')
    .replace(/Running Stage 2/gi, 'Planning the scenes')
    .replace(/Building the shot list/gi, 'Planning the scenes')
    // No phase list here: this rewrite is scope-blind, and stage 1 is not the
    // same set for every scope (adapter._SCOPE_STAGE_PHASES). A trailer stops
    // after `enrich` -- its containers come from the stage-3 `cut` -- so naming
    // `scenes` told a live trailer it was running a phase its plan excludes,
    // which reads as a lost scope during exactly the checks meant to catch one.
    // The backend renders the accurate list when it knows the scope
    // (sidecar_pipeline_jobs.atom_outline_phase_list).
    .replace(/Drafting the story outline/gi, 'Writing the outline')
    .replace(/Drafting the scene outline/gi, 'Writing the outline')
    .replace(/Outline Generation/g, 'Outline')
    .replace(/Creative Outline/g, 'Outline')
    .replace(/Atom Outline/g, 'Outline')
    .replace(/skeleton_generation/g, 'atom_outline')
    .replace(/Reference Image Populate/g, 'Reference images')
    .replace(/reference image populate/gi, 'making reference images')
    .replace(/Frame Generation/g, 'Frame images')
    .replace(/frame generation/gi, 'drawing frames')
    .replace(/Video Generation/g, 'Video render')
    .replace(/video generation/gi, 'video rendering');
}

export function checkpointLabelForGate(gate: WorkflowGate | string): string {
  return WORKFLOW_GATE_LABELS[gate as WorkflowGate] ?? `${gate.replace(/_/g, ' ')} review`;
}

export function continueTitleForGate(gate: WorkflowGate): string {
  return `Continue from ${checkpointLabelForGate(gate).toLowerCase()}`;
}

export function continueButtonLabelForGate(gate: WorkflowGate): string {
  switch (gate) {
    case 'skeleton':
      return 'Approve';
    case 'entity_review':
      return 'Approve';
    case 'references':
      return 'Approve';
    case 'script':
      return 'Approve';
    case 'timeline':
      return 'Approve';
    case 'video':
      return 'Approve';
    default:
      return 'Continue';
  }
}

/** Five creative waves shown on the nav ProgressButton. */
export type ProgressWave = 'outlining' | 'casting' | 'scripting' | 'framing' | 'produce';

export type ProgressButtonMode = 'progress' | 'approve' | 'export' | 'retry' | 'complete';

/**
 * Transport control for long media stages plus resumable paused work.
 * Icon reflects current state: play head while media is actioning, pause while
 * any explicitly resumable operation is stopped.
 */
export type ProgressTransport = 'playing' | 'paused' | null;

export interface ProgressButtonViewState {
  wave: ProgressWave;
  mode: ProgressButtonMode;
  /** 0–100 fill for gradient text reveal only (never paints the chrome). */
  fillPercent: number;
  /**
   * True when work is in flight but the backend has not reported any
   * progress yet. The fill stays at the measured 0 — callers render an
   * indeterminate "waiting" treatment instead of inventing a percentage.
   */
  indeterminate: boolean;
  label: string;
  /**
   * Playing is frame/video-only. Paused can represent any operation the
   * backend explicitly stopped and marked resumable.
   * - playing: generation is actioning (show play head)
   * - paused: user stopped the stage (show pause icon; click resumes)
   */
  transport: ProgressTransport;
  /**
   * Approve mode only: the gate is open, but a non-blocking item failed on
   * the way (e.g. one cast age variant returned empty output while every
   * reference still stamped). Approving is still the right primary action;
   * callers surface this in title/aria copy so the failure is not hidden.
   */
  hadFailure?: boolean;
}

/** Frame stills + film clip stages support pause/resume on ProgressButton. */
export function isFrameOrVideoStage(status?: string | null): boolean {
  const s = String(status || '').trim().toLowerCase();
  return s === 'generating_frames' || s === 'generating_video';
}

const WAVE_LABEL: Record<ProgressWave, string> = {
  outlining: 'outlining',
  casting: 'casting',
  scripting: 'scripting',
  framing: 'framing',
  produce: 'produce',
};

/** Approximate wall-clock wait shown while scripting (beats LLM pass). */
export type ScriptWaitMinutes = 10 | 30;

/**
 * Heuristic project-size band for scripting wait copy.
 *
 * Small/medium packs land near ~10 min; large entity/scene/beat packs near ~30 min.
 * Purely presentational — the worker stuck threshold should stay ≥ the large band.
 */
export function scriptWaitMinutesForProjectSize(input: {
  castCount?: number | null;
  locationCount?: number | null;
  propCount?: number | null;
  sceneCount?: number | null;
  beatBudget?: number | string | null;
}): ScriptWaitMinutes {
  const cast = Math.max(0, Number(input.castCount) || 0);
  const locations = Math.max(0, Number(input.locationCount) || 0);
  const props = Math.max(0, Number(input.propCount) || 0);
  const scenes = Math.max(0, Number(input.sceneCount) || 0);
  const rawBeats = input.beatBudget;
  const beats =
    typeof rawBeats === 'number'
      ? rawBeats
      : typeof rawBeats === 'string' && rawBeats.trim() && rawBeats.trim().toLowerCase() !== 'auto'
        ? Number(rawBeats)
        : 0;
  const entities = cast + locations + props;
  // Large: many entities, many scenes, or a high explicit beat budget.
  if (entities >= 18 || scenes >= 10 || (Number.isFinite(beats) && beats >= 16)) {
    return 30;
  }
  return 10;
}

export function scriptWaitLabel(minutes: ScriptWaitMinutes): string {
  return `~${minutes}min wait`;
}

/** Atom outline pass wall-clock band shown on ProgressButton + Outline tab. */
export const OUTLINE_WAIT_MINUTES = 5 as const;

export function outlineWaitLabel(minutes: number = OUTLINE_WAIT_MINUTES): string {
  return `~${minutes}min wait`;
}

/**
 * True while the atom-outline job is in flight (or about to start) and the
 * Outline tab should stay empty. Skeleton review and later statuses own the
 * committed scene cards.
 */
export function isOutlineJobPending(status?: string | null): boolean {
  const s = String(status || '').trim().toLowerCase();
  return s === 'generating_assets' || s === 'onboarding' || s === 'draft' || s === '';
}

/**
 * Operator-safe copy for a worker failure message.
 *
 * The queue persists the pipeline's last stderr line, which is a raw Python
 * exception (`UnicodeDecodeError: 'utf-8' codec can't decode byte 0x89 in
 * position 0`). That string is meaningless to a member and reads as a broken
 * product, so panels render this instead. The raw text stays available for the
 * worker strip and the admin console.
 */
export function humanizeMissingMediaRetry(
  message?: string | null,
  retryTargets?: readonly string[] | null,
): string {
  const targets = [...new Set((retryTargets || []).map((item) => String(item || '').trim()).filter(Boolean))];
  if (targets.length === 1) {
    const id = targets[0];
    if (id.startsWith('frame_') || id.startsWith('evt_')) {
      return '1 frame still needs to be drawn. Try again.';
    }
    if (id.startsWith('clip_') || id.startsWith('video_')) {
      return '1 clip still needs to be rendered. Try again.';
    }
    if (id.startsWith('page_') || id.startsWith('panel_')) {
      return '1 page still needs to be drawn. Try again.';
    }
    return '1 media item still needs to be generated. Try again.';
  }
  if (targets.length > 1) {
    const allFrames = targets.every((id) => id.startsWith('frame_') || id.startsWith('evt_'));
    const allClips = targets.every((id) => id.startsWith('clip_') || id.startsWith('video_'));
    if (allFrames) return `${targets.length} frames still need to be drawn. Try again.`;
    if (allClips) return `${targets.length} clips still need to be rendered. Try again.`;
    return `${targets.length} media items still need to be generated. Try again.`;
  }
  return humanizeWorkerFailure(message);
}

export function humanizeWorkerFailure(message?: string | null): string {
  const raw = String(message || '').trim();
  if (!raw) return 'This stopped before it finished.';
  if (/UnicodeDecodeError|codec can't decode/i.test(raw)) {
    return "One of your files couldn't be read. Check the files you uploaded.";
  }
  if (/no readable narrative source/i.test(raw)) {
    return 'No readable story file was found. Upload a .md, .txt, .pdf, or .docx.';
  }
  if (/timed out|timeout/i.test(raw)) return 'This took too long and stopped. Try again.';
  if (/provider_transient|modelratelimiterror|high demand|please try again later|quota|rate limit|429/i.test(raw)) {
    return 'Things are busy right now. Try again in a minute.';
  }
  if (/waiting_for_story_atom|leftover_video_v2|leftover clips|video_produce/i.test(raw)) {
    return 'Some clips are waiting for Story Atom. Ready clips already rendered.';
  }
  if (/storyatom_package_incomplete|retry after story atom finishes authoring/i.test(raw)) {
    return 'The story package was not ready for this step.';
  }
  if (/insufficient credit|balance/i.test(raw)) return 'You ran out of credits. Add more to keep going.';
  if (/EntityTooLarge|Payload too large|\b413\b/i.test(raw)) {
    return 'This project is too big to package in one file. Download it in parts from the Output tab.';
  }
  // Unknown failure: keep it short and non-technical rather than leaking a
  // traceback line. `exit 1` style text tells a customer nothing actionable.
  if (/Traceback|Error:|exit \d+/i.test(raw)) return 'Something went wrong. Try again.';
  if (/\b(?:Replicate|Supabase|Railway|FastAPI|PostgREST|boto3|httpx)\b/i.test(raw)) {
    return 'Something went wrong. Try again.';
  }
  // Anything still carrying machine debris — a JSON body, an HTTP verb and
  // status, a storage path, a URL — is not a sentence anyone can act on.
  // Seen live in the top bar: `Worker error: Supabase request failed: PUT
  // /storage/v1/object/project-assets/…zip -> 400 {"statusCode":"413",…}`.
  // The known shapes above get real answers; this is the backstop for the
  // rest, and it fails closed rather than pasting the wire format onto the
  // page.
  if (
    /\{"|https?:\/\/|\s->\s|\/storage\/v1\/|\/rest\/v1\/|<project>[\\/]|\/private\/|[A-Za-z]:\\|\b[A-Z]{3,6}\s+\//.test(raw)
  ) {
    return 'Something went wrong. Try again.';
  }
  return raw;
}

/** What a phase content panel should render, derived from real job rows. */
export type PhasePanelStateKind = 'ready' | 'pending' | 'failed' | 'empty';

export interface PhasePanelState {
  kind: PhasePanelStateKind;
  /** Humanized failure copy. Null unless `kind === 'failed'`. */
  reason: string | null;
}

/**
 * The slice of `WorkerStatus` this selector needs. Kept structural so callers
 * can pass queue rows, WS job events, or test fixtures without adapting them.
 */
export interface PhaseJobRow {
  /** Queue job key (`atom_outline`, `video_generation`, ...). */
  id?: string | null;
  status?: string | null;
  message?: string | null;
  subProgress?: WorkerSubProgress | null;
  execution?: ExecutionState | null;
}

/**
 * Queue job keys behind each content panel, for `phasePanelState`.
 *
 * `skeleton_generation` is the retired alias for the same job. Queue rows
 * outlive deploys, and the backend still accepts it for in-flight jobs
 * (`pipeline/ensemble/worker_bridge.py` `DIRECT_PHASE_BY_OPERATION`) and treats
 * it as an outline job (`web/sidecar_pipeline_jobs.py` `_is_atom_outline_job`).
 * Omitting it would let a failed legacy row fall through to the status-derived
 * fallback -- recreating the exact "Outline is generating" hang this fixes.
 */
export const OUTLINE_JOB_KEYS = ['atom_outline', 'skeleton_generation'] as const;

/**
 * Real job state for a phase content panel.
 *
 * Panels used to derive "generating" from `project.status` alone, so a failed
 * atom-outline job (project stuck at `generating_assets`) rendered "Outline is
 * generating -- typical wait is about 5 minutes" forever while the header
 * simultaneously showed a red retry button. Job rows are the source of truth;
 * project status is only the fallback when no job row contradicts it.
 *
 * A failed `/workers` poll is a connectivity blip, not a failed pipeline job --
 * its synthetic row carries `subProgress.kind === 'status_unavailable'` and is
 * ignored here for the same reason `Navigation` ignores it.
 */
export function phasePanelState(input: {
  status?: string | null;
  workers?: ReadonlyArray<PhaseJobRow | null> | null;
  /**
   * Queue job keys this panel owns (e.g. `OUTLINE_JOB_KEYS`). Required for a
   * correct answer: `workers` is the whole project's queue, so without it an
   * unrelated running job would mask this phase's failure and an unrelated
   * error would be reported as this phase failing.
   */
  jobKeys: readonly string[];
  /** True when the panel already has committed content to show. */
  hasContent?: boolean;
}): PhasePanelState {
  // Committed content wins over every job signal. A failure in a LATER phase
  // must not relabel a phase whose output already landed ("Outline failed"
  // over a populated scene pack).
  if (input.hasContent) return { kind: 'ready', reason: null };

  const owned = new Set(input.jobKeys.map((key) => key.toLowerCase()));
  const rows = (input.workers ?? []).filter(
    (worker): worker is PhaseJobRow =>
      Boolean(worker) &&
      String(worker?.subProgress?.kind || '') !== 'status_unavailable' &&
      owned.has(String(worker?.id || '').toLowerCase()),
  );
  const inFlight = rows.some((worker) => {
    if (
      worker.execution &&
      ['queued', 'generating', 'replanning', 'blocked', 'awaiting_user_gate'].includes(
        worker.execution.state,
      )
    ) {
      return true;
    }
    const s = String(worker.status || '').toLowerCase();
    return s === 'running' || s === 'queued' || s === 'idle';
  });
  const failed = rows.find((worker) =>
    worker.execution
      ? worker.execution.state === 'failed'
      : String(worker.status || '').toLowerCase() === 'error',
  );

  // Prefer recovery copy only once nothing is in flight, so an auto-healing
  // retry does not flash a failure at the user mid-run.
  if (failed && !inFlight) {
    return {
      kind: 'failed',
      reason:
        failed.execution?.displayMessage ||
        humanizeWorkerFailure(failed.message || failed.subProgress?.lastFailureMessage || null),
    };
  }
  if (inFlight || isOutlineJobPending(input.status)) return { kind: 'pending', reason: null };
  return { kind: 'empty', reason: null };
}

/**
 * Map project status → creative wave for the ProgressButton.
 *
 * outlining  → atom outline / skeleton gate
 * casting    → entity + reference work
 * scripting  → script authoring
 * framing    → Story Atom frame images
 * produce    → film render / export
 */
export function progressWaveForStatus(
  status?: string | null,
  activeTargetPhase?: number | null,
): ProgressWave {
  const s = String(status || '').trim().toLowerCase();
  if (
    s === 'generating_script' ||
    s === 'script_review'
  ) {
    return 'scripting';
  }
  if (
    s === 'generating_frames' ||
    s === 'timeline_review'
  ) {
    return 'framing';
  }
  if (
    s === 'generating_video' ||
    s === 'complete' ||
    s === 'video_review' ||
    s === 'generating_export'
  ) {
    return 'produce';
  }
  if (
    s === 'entity_review' ||
    s === 'generating_references' ||
    s === 'reference_review'
  ) {
    return 'casting';
  }
  // `generating_assets` is emitted at TWO different points of the gate ladder
  // (web/workspace_progress_v5.ensemble_phase_status): once before any scene
  // exists, while atom_outline runs, and again after the outline gate is
  // approved while spatial is still building -- i.e. stage 2,
  // preproduction_build. The status alone cannot tell them apart.
  //
  // Without the phase hint both collapse to 'outlining', so approving the
  // outline gate flipped the button from "Approve outlining and continue"
  // straight back to "Outlining in progress". Nothing was being redone -- the
  // work had moved on to spatial + entity prep, and the ~1 minute wait is real
  // preproduction_build time -- but it read as bouncing into a stage the user
  // had just signed off, and because approve mode pins the fill to 100% the
  // bar collapsed to the 30% band in the same instant.
  //
  // The active job's target phase is the discriminator: atom_outline runs at
  // phase 1, preproduction_build at phase 3+. The northstar treats stage 2 as
  // one unit (preproduction + refs, a single human wait at GATE references),
  // so the post-approval span reads as 'casting' throughout.
  if (s === 'generating_assets' && (activeTargetPhase ?? 0) >= 3) {
    return 'casting';
  }
  // onboarding, draft, generating_assets (pre-outline), skeleton_review, default
  return 'outlining';
}

export function isReviewStatus(status?: string | null): boolean {
  const s = String(status || '').trim().toLowerCase();
  return (
    s === 'skeleton_review' ||
    s === 'entity_review' ||
    s === 'reference_review' ||
    s === 'script_review' ||
    s === 'timeline_review' ||
    s === 'video_review'
  );
}

function clampProgressPercent(value: number): number {
  return Math.max(0, Math.min(100, value));
}

/**
 * Each creative wave owns one slice of the 0–100 staircase
 * (`STATUS_PROGRESS` on the backend). The ProgressButton remaps that slice
 * onto the current word so "framing" fills 0→100 while frames draw, instead
 * of sitting at 70–74% of the letters until the whole film is done.
 *
 * Ends match the review-gate constants so a lane that has just opened still
 * reads as the start of its word.
 */
export const WAVE_PROGRESS_SLICE: Record<ProgressWave, { start: number; end: number }> = {
  outlining: { start: 0, end: 20 },
  casting: { start: 30, end: 58 },
  scripting: { start: 62, end: 66 },
  framing: { start: 70, end: 75 },
  produce: { start: 85, end: 100 },
};

/**
 * 0–100 fill for the current wave word.
 *
 * An enumerable `done/expected` counter is the honest slice (17/26 frames).
 * Otherwise the global staircase is remapped into this wave's band. A
 * finished count still stops short of 100 — 100 is reserved for the open
 * gate (approve), so the last unit never looks like the stage already ended.
 */
export function sliceFillPercent(input: {
  wave: ProgressWave;
  measured: number;
  done?: number | null;
  expected?: number | null;
}): number {
  const done = input.done;
  const expected = input.expected;
  if (
    done != null &&
    expected != null &&
    Number.isFinite(done) &&
    Number.isFinite(expected) &&
    expected > 0
  ) {
    const raw = (Math.max(0, done) / expected) * 100;
    return clampProgressPercent(Math.min(raw, 96));
  }
  const { start, end } = WAVE_PROGRESS_SLICE[input.wave];
  const span = end - start;
  if (span <= 0) return clampProgressPercent(input.measured);
  return clampProgressPercent(((input.measured - start) / span) * 100);
}

/**
 * Prefer the higher of worker/project progress so a lagging project row
 * cannot hide a live worker fill (and vice versa).
 */
export function measuredProgressPercent(input: {
  projectProgress?: number | null;
  workerProgress?: number | null;
}): number {
  const fromWorker =
    input.workerProgress != null && Number.isFinite(input.workerProgress)
      ? Number(input.workerProgress)
      : null;
  const fromProject =
    input.projectProgress != null && Number.isFinite(input.projectProgress)
      ? Number(input.projectProgress)
      : null;
  if (fromWorker != null && fromProject != null) {
    return clampProgressPercent(Math.max(fromWorker, fromProject));
  }
  if (fromWorker != null) return clampProgressPercent(fromWorker);
  if (fromProject != null) return clampProgressPercent(fromProject);
  return 0;
}

/**
 * subProgress kinds that carry a terminal-state sentinel instead of an
 * enumerable counter. They must never render as "17/26" — WorkerActivity
 * gives them their own affordance and the ProgressButton simply ignores them.
 */
const SUB_PROGRESS_SENTINEL_KINDS: ReadonlySet<string> = new Set([
  'failure',
  'paused',
  'stalled',
  'status_unavailable',
]);

/** Human label for each known subProgress kind. */
export function subProgressKindLabel(kind: string): string {
  switch (kind) {
    case 'scenes_written': return 'scenes';
    case 'frame_contracts': return 'shots';
    case 'reference_entities': return 'references';
    case 'frames_composed': return 'frames';
    case 'clips_rendered': return 'clips';
    default: return kind.replace(/_/g, ' ');
  }
}

/**
 * Compact "~4m left" ETA for the narrow nav pill. WorkerActivity keeps the
 * longer "~4m remaining" phrasing because its strip has room for it.
 */
export function formatEtaCompact(seconds: number): string | null {
  if (!Number.isFinite(seconds) || seconds <= 0) return null;
  if (seconds < 45) return `~${Math.max(1, Math.round(seconds))}s left`;
  if (seconds < 90) return '~1m left';
  // Round the total once, then split. Rounding the minute and hour parts
  // independently overflows on the boundary ("~60m left", "~1h 60m left").
  const totalMinutes = Math.round(seconds / 60);
  if (totalMinutes < 60) return `~${totalMinutes}m left`;
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return minutes > 0 ? `~${hours}h ${minutes}m left` : `~${hours}h left`;
}

/**
 * Real backend progress detail for the ProgressButton.
 *
 * `counter` mirrors the enumerable {kind, done, expected} sub-counter
 * ("17/26 frames"); `eta` is the worker's linear projection. Either is null
 * when the backend has not populated that signal (older queue rows,
 * non-enumerable phases) — callers fall back to the client-side wait band
 * only in that case.
 */
export interface ProgressDetailLabels {
  counter: string | null;
  eta: string | null;
}

/**
 * Live fan-out position from the worker's `[ACTIVITY]` marker: the item in
 * flight and how many the lane owes ("clip 3/7"). Only markers that carry a
 * done/total counter qualify -- liveness pings (Story Atom's elapsed marker)
 * and single-item activities have no total and must not invent one.
 */
export function activityCounter(activity?: WorkerCurrentActivity | null): {
  done: number;
  total: number;
} | null {
  if (!activity) return null;
  if (!String(activity.kind ?? '').trim()) return null;
  const done = Number(activity.done);
  const total = Number(activity.total);
  if (!Number.isFinite(done) || !Number.isFinite(total) || total <= 0) return null;
  return { done: Math.max(0, Math.round(done)), total: Math.round(total) };
}

/** "clip 3/7": the item in flight (done + 1) over the lane total. */
export function activityCounterLabel(activity?: WorkerCurrentActivity | null): string | null {
  const counter = activityCounter(activity);
  if (!counter || !activity) return null;
  const position = Math.min(counter.done + 1, counter.total);
  return `${String(activity.kind).trim().replace(/_/g, ' ')} ${position}/${counter.total}`;
}

export function progressDetailLabels(input: {
  subProgress?: WorkerSubProgress | null;
  etaSeconds?: number | null;
  /**
   * The worker's live "currently doing" pointer. Fills the counter slot when
   * the lane has no enumerable subProgress -- the clip render lane is the
   * observed case: 13 minutes of "waiting to start" with seven clips landing.
   */
  currentActivity?: WorkerCurrentActivity | null;
}): ProgressDetailLabels {
  const sub = input.subProgress ?? null;
  const kind = String(sub?.kind ?? '').trim();
  const done = Number(sub?.done);
  const expected = Number(sub?.expected);
  const counter =
    kind &&
    !SUB_PROGRESS_SENTINEL_KINDS.has(kind) &&
    Number.isFinite(done) &&
    Number.isFinite(expected) &&
    expected > 0
      ? `${Math.max(0, Math.round(done))}/${Math.round(expected)} ${subProgressKindLabel(kind)}`
      : activityCounterLabel(input.currentActivity);
  const rawEta = input.etaSeconds;
  const eta =
    rawEta != null && Number.isFinite(Number(rawEta)) ? formatEtaCompact(Number(rawEta)) : null;
  return { counter, eta };
}

/**
 * Resolve ProgressButton presentation from project + worker progress.
 *
 * - During generating_* / outlining startup: wave label fills L→R with
 *   measured progress (animated theme-gradient over solid white text).
 * - At *_review : solid approve (caller enables click when gate is ready).
 * - On failure : solid retry in red (caller wires re-queue).
 * - complete : produce / export.
 */
export function progressButtonState(input: {
  status?: string | null;
  projectProgress?: number | null;
  workerProgress?: number | null;
  canApprove?: boolean;
  isExport?: boolean;
  exportReady?: boolean;
  /** Pipeline worker error or blocked ledger — surfaces RETRY. */
  hasFailed?: boolean;
  /**
   * An explicit authored-revision fence. This outranks an open review gate:
   * leftover artifacts can open entity_review while preproduction still
   * failed the fence, and Approve would start the next paid stage stale.
   */
  forceRetry?: boolean;
  /**
   * User-paused resumable job. Earlier waves never expose a pause action while
   * running, but they must expose resume after the backend reports a pause.
   */
  isPaused?: boolean;
  /**
   * True when any queue row is running/queued/idle/paused. Marks the button
   * as indeterminate ("waiting") before the first progress report even if
   * project.status has not flipped to generating_* yet (common on cold
   * project-open right after onboarding submit).
   */
  hasActiveWorkers?: boolean;
  /**
   * target_phase of the job currently in flight. Disambiguates the two
   * points at which the ladder emits `generating_assets`: atom_outline
   * (phase 1) vs preproduction_build (phase 3+). Without it, approving
   * the outline gate reads as bouncing back into outlining.
   */
  activeTargetPhase?: number | null;
  /**
   * Enumerable in-lane counter from the running worker. When present this
   * is the slice fill (17 of 26 frames), not the global staircase.
   */
  subProgress?: WorkerSubProgress | null;
  /**
   * Live `[ACTIVITY]` pointer from the running worker. When it carries a
   * done/total counter and subProgress does not, it is the lane counter: the
   * fill becomes the honest 2/7 and the button stops reading indeterminate.
   */
  currentActivity?: WorkerCurrentActivity | null;
}): ProgressButtonViewState {
  const status = String(input.status || '').trim().toLowerCase();
  const wave = progressWaveForStatus(status, input.activeTargetPhase);
  const measured = measuredProgressPercent({
    projectProgress: input.projectProgress,
    workerProgress: input.workerProgress,
  });
  const sub = input.subProgress ?? null;
  const subKind = String(sub?.kind ?? '').trim();
  const subDone = Number(sub?.done);
  const subExpected = Number(sub?.expected);
  const hasSubCounter =
    Boolean(subKind) &&
    !SUB_PROGRESS_SENTINEL_KINDS.has(subKind) &&
    Number.isFinite(subDone) &&
    Number.isFinite(subExpected) &&
    subExpected > 0;
  const fromActivity = hasSubCounter ? null : activityCounter(input.currentActivity);
  const hasLaneCounter = hasSubCounter || fromActivity != null;
  const laneDone = hasSubCounter ? subDone : (fromActivity?.done ?? null);
  const laneExpected = hasSubCounter ? subExpected : (fromActivity?.total ?? null);
  const sliced = sliceFillPercent({
    wave,
    measured,
    done: laneDone,
    expected: laneExpected,
  });
  const frameOrVideo = isFrameOrVideoStage(status);
  const outliningStartup =
    wave === 'outlining' &&
    (isOutlineJobPending(status) || Boolean(input.hasActiveWorkers));
  // Work is in flight but nothing has reported yet. The fill stays at the
  // measured 0 — we never invent a percentage; the caller renders motion
  // instead so the control still reads as "started".
  const awaitingFirstReport =
    !hasLaneCounter &&
    sliced <= 0 &&
    (GENERATING_PROJECT_STATUSES.includes(status as ProjectStatus) ||
      outliningStartup ||
      Boolean(input.hasActiveWorkers));

  // Failure wins over progress so the operator always has a recovery path --
  // but NOT over an open gate. A phase can legitimately reach its review gate
  // while a single non-blocking item failed: observed live on railway-dev
  // 2026-07-24, where reference_build stamped every cast/prop/location and the
  // project advanced to reference_review, yet one cast age variant came back
  // empty_output. The button offered only "Retry failed project", so the sole
  // action available was re-running a phase that had already satisfied its
  // gate -- a dead end exactly where the user needs to move forward. When the
  // gate is open, approve wins and the failure is surfaced in the label copy;
  // per-job retry stays available in the worker strip.
  const gateOpen = isReviewStatus(status) || Boolean(input.canApprove);
  if (input.forceRetry || (input.hasFailed && !gateOpen)) {
    return {
      wave,
      mode: 'retry',
      fillPercent: 100,
      indeterminate: false,
      label: 'retry',
      transport: null,
    };
  }

  if (input.isExport || status === 'complete') {
    return {
      wave: 'produce',
      mode: 'complete',
      fillPercent: 100,
      indeterminate: false,
      label: 'complete',
      transport: null,
    };
  }

  // Paused work: stay on progress chrome (fill freezes) with a resume action.
  // Do not flip to approve while the operation is intentionally stopped.
  // A paused stage is not "waiting on a first report", so never indeterminate.
  if (input.isPaused) {
    return {
      wave,
      mode: 'progress',
      fillPercent: sliced,
      indeterminate: false,
      label: 'resume',
      transport: 'paused',
    };
  }

  if (gateOpen) {
    return {
      wave,
      mode: 'approve',
      fillPercent: 100,
      indeterminate: false,
      label: 'approve',
      transport: null,
      // The gate is open, so approving is the right primary action -- but a
      // non-blocking item did fail, and hiding that would be worse than the
      // dead end we just removed. The caller surfaces it in title/aria copy.
      hadFailure: Boolean(input.hasFailed),
    };
  }

  // Generating / transitional — the current wave word fills L→R. The number
  // is this slice (0–100 of "framing"), not the whole-film staircase.
  return {
    wave,
    mode: 'progress',
    fillPercent: sliced,
    indeterminate: awaitingFirstReport,
    label: WAVE_LABEL[wave],
    // Frame/video: play head while actioning. Other stages: no transport control.
    transport: frameOrVideo ? 'playing' : null,
  };
}
