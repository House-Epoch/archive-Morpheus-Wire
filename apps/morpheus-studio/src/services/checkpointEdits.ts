/** Observed edit authority and exact, owner-scoped command recovery. */
export interface EditPublication {
  gate: string; publicationId: string; inputRevision: string; outputRevision: string;
  reviewAssets: Array<Record<string, unknown>>;
}
export interface EditAuthoritySnapshot {
  ownerUserId: string; approvalRevision: number; publications: EditPublication[];
  sourceAssets: Array<Record<string, unknown>>; sourceContext: Record<string, unknown>;
  nativeRun: Record<string, unknown> | null;
  humanEditPolicies: Array<{ path_pattern: string; gate: string }>;
}
interface EditFrame { id: string; dialogueId?: string | null; sourceFrameId?: string | null }
interface EditDialogue { id: string; linkedFrameIds?: string[] }
export interface EditObservation { authority: EditAuthoritySnapshot; frames: EditFrame[]; dialogue: EditDialogue[] }
const observed = new Map<string, EditObservation>();
const pending = new Map<string, { commandId: string; authority: Record<string, unknown> }>();
const inflight = new Map<string, Promise<unknown>>();
const gates = ['skeleton', 'pre_assets', 'references', 'script', 'timeline', 'video'];
const storagePrefix = 'morpheuswire.observed-edit.v1:';

function clone<T>(value: T): T { return JSON.parse(JSON.stringify(value)) as T; }
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (value && typeof value === 'object') {
    const record = value as Record<string, unknown>;
    return `{${Object.keys(record).filter(k => record[k] !== undefined).sort()
      .map(k => `${JSON.stringify(k)}:${canonical(record[k])}`).join(',')}}`;
  }
  return JSON.stringify(value) ?? 'null';
}
async function digest(value: string | ArrayBuffer): Promise<string> {
  const bytes = typeof value === 'string' ? new TextEncoder().encode(value) : value;
  const sum = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(sum), b => b.toString(16).padStart(2, '0')).join('');
}
function uuid(): string { return crypto.randomUUID(); }
function load(key: string): { commandId: string; authority: Record<string, unknown> } | undefined {
  if (pending.has(key)) return pending.get(key);
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return undefined;
    const value = JSON.parse(raw);
    if (/^[0-9a-f-]{36}$/i.test(value.commandId) && value.authority && typeof value.authority === 'object') {
      pending.set(key, value); return value;
    }
  } catch { /* in-memory recovery remains available */ }
  return undefined;
}
function save(key: string, value: { commandId: string; authority: Record<string, unknown> }): void {
  pending.set(key, value);
  try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* memory only */ }
}
function forget(key: string): void {
  pending.delete(key);
  try { sessionStorage.removeItem(key); } catch { /* memory only */ }
}
export function clearObservedEdits(projectId?: string): void {
  if (projectId) observed.delete(projectId); else observed.clear();
}
export function resetEditCommandState(): void { observed.clear(); pending.clear(); inflight.clear(); }
export function captureEditObservation(projectId: string): EditObservation {
  const value = observed.get(projectId);
  if (!value) throw new Error('Refresh the workspace before editing so its current review can be checked.');
  return clone(value);
}
export function observeEditWorkspace(projectId: string, authority: EditAuthoritySnapshot,
  frames: EditFrame[], dialogue: EditDialogue[] = []): void {
  if (!authority || !authority.ownerUserId || !Number.isSafeInteger(authority.approvalRevision)
      || authority.approvalRevision < 0 || !Array.isArray(authority.publications)
      || !Array.isArray(authority.sourceAssets) || !authority.sourceContext
      || !Array.isArray(authority.humanEditPolicies) || authority.nativeRun === undefined) {
    throw new Error('The workspace edit authority is unavailable. Refresh before editing.');
  }
  observed.set(projectId, { authority: clone(authority), frames: clone(frames), dialogue: clone(dialogue) });
}

function pathsFor(operation: string, payload: Record<string, unknown>, observation: EditObservation): string[] {
  const paths = ['logs/ui_timeline_overrides.json'];
  const promptsForDialogue = (id: unknown) => observation.dialogue.find(d => d.id === id)?.linkedFrameIds || [];
  const videoIds = new Set<string>();
  const updates = operation === 'frame_batch' ? payload.frames as Array<Record<string, unknown>> : [payload];
  if (operation === 'frame' || operation === 'frame_batch') {
    for (const update of updates) {
      if (update.prompt !== undefined && update.prompt !== null) paths.push(`frames/prompts/${update.frameId}_image.json`);
      const frame = observation.frames.find(f => f.id === update.frameId);
      if (update.dialogueId !== undefined && update.dialogueId !== null) {
        promptsForDialogue(frame?.dialogueId).forEach(id => videoIds.add(id));
        promptsForDialogue(update.dialogueId).forEach(id => videoIds.add(id));
      }
      if (update.duration !== undefined && update.duration !== null) {
        const group = promptsForDialogue(update.dialogueId ?? frame?.dialogueId);
        if (group.length) group.forEach(id => videoIds.add(id)); else videoIds.add(String(update.frameId));
      }
    }
  }
  if (operation === 'dialogue' && payload.duration !== undefined && payload.duration !== null) {
    promptsForDialogue(payload.dialogueId).forEach(id => videoIds.add(id));
  }
  if (operation === 'remove') {
    promptsForDialogue(observation.frames.find(f => f.id === payload.frameId)?.dialogueId).forEach(id => videoIds.add(id));
  }
  paths.push(...Array.from(videoIds, id => `video/prompts/${id}_video.json`));
  if (operation === 'upload') {
    const suffix = (String(payload.filename || '.png').match(/\.[A-Za-z0-9]+$/)?.[0] || '.png').toLowerCase();
    const frame = observation.frames.find(f => f.id === payload.frameId);
    if (!frame?.sourceFrameId || frame.sourceFrameId === frame.id) paths.push('graph/production_state.json');
    paths.push(`frames/composed/${payload.frameId}_gen${suffix}`);
  }
  return paths;
}
function envelope(operation: string, payload: Record<string, unknown>, observation: EditObservation): Record<string, unknown> {
  const snapshot = observation.authority;
  const paths = pathsFor(operation, payload, observation);
  const applicable = snapshot.humanEditPolicies.filter(policy => {
    if (!policy.path_pattern.startsWith('^') || !policy.path_pattern.endsWith('$') || !gates.includes(policy.gate)) return false;
    try { return paths.some(path => new RegExp(policy.path_pattern).test(path)); } catch { return false; }
  });
  if (!applicable.length) throw new Error('This edit is not registered for the current workspace. Refresh and review its status.');
  const index = Math.min(...applicable.map(p => gates.indexOf(p.gate)));
  const publication = snapshot.publications.find(p => p.gate === gates[index]);
  if (!publication) throw new Error('This edit needs a current reviewed publication. Refresh the workspace.');
  return { approvalRevision: snapshot.approvalRevision,
    publication: { publicationId: publication.publicationId, inputRevision: publication.inputRevision,
      outputRevision: publication.outputRevision, reviewAssets: publication.reviewAssets,
      affectedPublications: snapshot.publications.filter(p => gates.indexOf(p.gate) >= index), nativeRun: snapshot.nativeRun },
    sourceAssets: snapshot.sourceAssets, sourceContext: snapshot.sourceContext };
}

/** Capture before the first await; retry the original command even after refresh. */
export async function publishObservedEdit<T>(projectId: string, operation: string,
  payload: Record<string, unknown>, send: (headers: Record<string, string>) => Promise<T>, file?: File,
  observationOverride?: EditObservation): Promise<T> {
  const observation = observationOverride || captureEditObservation(projectId);
  const captured = clone(observation);
  const exactPayload = clone(payload);
  const contentHash = file ? await digest(await file.arrayBuffer()) : null;
  const key = storagePrefix + await digest(canonical({ owner: captured.authority.ownerUserId,
    projectId, operation, payload: exactPayload, contentHash }));
  const existing = inflight.get(key) as Promise<T> | undefined;
  if (existing) return existing;
  const work = (async () => {
    const command = load(key) || { commandId: uuid(), authority: envelope(operation, exactPayload, captured) };
    save(key, command);
    try {
      const result = await send({ 'X-Morpheus-Command-Id': command.commandId,
        'X-Morpheus-Edit-Authority': JSON.stringify(command.authority), 'Idempotency-Key': command.commandId });
      forget(key); clearObservedEdits(projectId);
      return result;
    } catch (error) {
      const code = error && typeof error === 'object' && 'code' in error ? String(error.code) : '';
      if (new Set(['human_edit_observed_authority_stale', 'approval_revision_conflict',
          'human_edit_prior_pointer_stale', 'human_edit_affected_publication_stale',
          'human_edit_publication_stale', 'human_edit_publication_invalidated',
          'human_edit_publication_gate_mismatch', 'human_edit_path_unregistered',
          'approval_source_drift', 'approval_source_context_drift', 'approval_asset_drift',
          'human_edit_replayed_obsolete']).has(code)) {
        forget(key); clearObservedEdits(projectId);
      }
      throw error;
    } finally { inflight.delete(key); }
  })();
  inflight.set(key, work);
  return work;
}

/** Native dispatch persists its exact observed run/admission body across lost ACKs. */
export async function publishNativeStage<T>(owner: string, projectId: string, intent: Record<string, unknown>,
  send: (body: Record<string, unknown>, headers: Record<string, string>) => Promise<T>): Promise<T> {
  if (!owner) throw new Error('Sign in and refresh the project before continuing production.');
  const captured = clone(intent);
  const admission = captured.approvalAuthority as Record<string, unknown> | undefined;
  if (!admission?.command_id || !captured.stage) throw new Error('Current checkpoint admission is required.');
  const key = storagePrefix + 'native:' + await digest(canonical({ owner, projectId,
    stage: captured.stage, approvalCommandId: admission.command_id }));
  const existing = inflight.get(key) as Promise<T> | undefined;
  if (existing) return existing;
  const work = (async () => {
    const command = load(key) || { commandId: uuid(), authority: captured };
    save(key, command);
    try {
      const result = await send({ ...command.authority, dispatchCommandId: command.commandId },
        { 'Idempotency-Key': command.commandId });
      forget(key); return result;
    } catch (error) {
      const code = error && typeof error === 'object' && 'code' in error ? String(error.code) : '';
      if (new Set(['native_dispatch_obsolete', 'native_dispatch_command_identity_conflict',
          'native_dispatch_context_stale', 'native_dispatch_publication_stale',
          'native_dispatch_publication_unregistered', 'approval_authority_stale',
          'approval_revision_conflict']).has(code)) forget(key);
      throw error;
    } finally { inflight.delete(key); }
  })();
  inflight.set(key, work);
  return work;
}
