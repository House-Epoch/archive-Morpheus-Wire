/** Durable browser intent, not project authority. The gateway verifies owner and CAS atomically. */
import type { Project } from '../types';
import type { ProjectRenameCommand, ProjectRenameReceipt, ProjectRenameResult } from '../types/bridge';
import { getClientUserId } from '../lib/clientIdentity';
import { isCanonicalProjectName, isMetadataRevision, isServerTimestamp } from '../lib/projectMetadata';
import { bridgeService, BridgeRequestError } from './bridge';
import { assertCloudProjectSurface } from './projectSurface';

const PREFIX = 'morpheus:project-rename:v1:';
const INTENT_PREFIX = 'morpheus:project-rename-intent:v1:';
type PendingPhase = 'uncertain' | 'retry' | 'conflict' | 'rejected';
export interface ProjectRenameIntent {
  schema_version: 1;
  owner_id: string;
  project_id: string;
  command: ProjectRenameCommand;
  supersedes_command_id?: string;
}
export interface PendingProjectRename extends ProjectRenameIntent {
  phase: PendingPhase;
}
export interface ObservedProjectMetadata {
  id: string;
  name: string;
  metadataRevision: number;
  updatedAt: Date;
}
const inFlight = new Map<string, Promise<ObservedProjectMetadata>>();
const listeners = new Set<() => void>();
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export class ProjectRenameError extends Error {
  constructor(message: string) { super(message); this.name = 'ProjectRenameError'; }
}

function owner(): string {
  // This ID only partitions browser recovery evidence. It is never sent as
  // proof of authorization; the server derives the owner from its JWT.
  const value = getClientUserId();
  if (!value || !uuid.test(value)) throw new ProjectRenameError('Sign in again before renaming a project.');
  return value;
}

function assertOwner(expected: string): void {
  if (owner() !== expected) throw new ProjectRenameError('The signed-in account changed. Open this project again.');
  assertCloudProjectSurface();
}

function key(ownerId: string, projectId: string): string {
  return PREFIX + ownerId + ':' + encodeURIComponent(projectId);
}

function intentKey(ownerId: string, projectId: string, commandId: string): string {
  return INTENT_PREFIX + ownerId + ':' + encodeURIComponent(projectId) + ':' + commandId;
}

function intentText(item: ProjectRenameIntent): string {
  return JSON.stringify({ schema_version: 1, owner_id: item.owner_id, project_id: item.project_id,
    command: { command_id: item.command.command_id,
      expected_metadata_revision: item.command.expected_metadata_revision, name: item.command.name },
    ...(item.supersedes_command_id ? { supersedes_command_id: item.supersedes_command_id } : {}) });
}

function getStorage(): Storage {
  return typeof window !== 'undefined' && window.localStorage ? window.localStorage : localStorage;
}

function freezeIntent(item: ProjectRenameIntent): void {
  const recordKey = intentKey(item.owner_id, item.project_id, item.command.command_id);
  const text = intentText(item);
  try {
    const storage = getStorage();
    const existing = storage.getItem(recordKey);
    if (existing !== null && existing !== text) throw new Error('immutable_intent_conflict');
    if (existing === null) storage.setItem(recordKey, text);
    if (storage.getItem(recordKey) !== text) throw new Error('intent_not_retained');
  } catch {
    throw new ProjectRenameError('The rename could not be saved for recovery. Keep its original proposal before retrying.');
  }
}

/** Retained proposal evidence belongs to this browser account, not shared authority. */
export function retainedProjectRenameIntent(projectId: string, commandId: string): ProjectRenameIntent | null {
  const ownerId = owner();
  assertOwner(ownerId);
  try {
    if (!uuid.test(commandId)) throw new Error();
    const raw = getStorage().getItem(intentKey(ownerId, projectId, commandId));
    if (raw === null) return null;
    if (raw.length > 16_384) throw new Error();
    const item = JSON.parse(raw) as ProjectRenameIntent;
    if (item.schema_version !== 1 || item.owner_id !== ownerId || item.project_id !== projectId
        || item.command?.command_id !== commandId
        || !isMetadataRevision(item.command.expected_metadata_revision)
        || item.command.expected_metadata_revision >= Number.MAX_SAFE_INTEGER
        || !isCanonicalProjectName(item.command.name)
        || (item.supersedes_command_id !== undefined && (!uuid.test(item.supersedes_command_id)
          || item.supersedes_command_id === commandId))
        || intentText(item) !== raw) throw new Error();
    return item;
  } catch {
    throw new ProjectRenameError('The retained rename proposal could not be verified. Keep it for reconciliation.');
  }
}

function notify(): void {
  for (const callback of listeners) { try { callback(); } catch { /* subscriber failure cannot change command outcome */ } }
}

function storageChanged(event: StorageEvent): void {
  if (event.key === null || event.key.startsWith(PREFIX)) notify();
}

function normalizeName(value: string): string {
  const normalized = value.replace(/^ +| +$/g, '');
  // Match the server's code-point limit and ASCII-space trimming. URI encoding
  // rejects unpaired UTF-16 surrogates rather than silently replacing bytes.
  try { encodeURIComponent(normalized); }
  catch { throw new ProjectRenameError('The project name contains an invalid character.'); }
  if (!normalized || Array.from(normalized).length > 256 || /[\x00-\x1f\x7f]/.test(normalized)) {
    throw new ProjectRenameError('Use a project name of 1–256 characters without control characters.');
  }
  return normalized;
}

function readPending(ownerId: string, projectId: string): PendingProjectRename | null {
  let raw: string | null;
  let recordKey: string | undefined;
  try {
    // Each command owns its evidence key. Two browser tabs may race their
    // initial read, but they can never replace each other's unknown intent.
    const prefix = key(ownerId, projectId) + ':';
    const keys: string[] = [];
    const storage = getStorage();
    for (let index = 0; index < storage.length; index += 1) {
      const candidate = storage.key(index);
      if (candidate?.startsWith(prefix)) keys.push(candidate);
    }
    recordKey = keys.sort()[0];
    raw = recordKey ? storage.getItem(recordKey) : null;
  } catch { throw new ProjectRenameError('Browser storage is unavailable. The rename has not been sent.'); }
  if (raw === null) return null;
  try {
    if (raw.length > 16_384) throw new Error();
    const item = JSON.parse(raw) as PendingProjectRename;
    if (item.schema_version !== 1 || item.owner_id !== ownerId || item.project_id !== projectId
        || !item.command || !uuid.test(item.command.command_id)
        || recordKey !== key(ownerId, projectId) + ':' + item.command.command_id
        || !isMetadataRevision(item.command.expected_metadata_revision)
        || item.command.expected_metadata_revision >= Number.MAX_SAFE_INTEGER
        || typeof item.command.name !== 'string' || normalizeName(item.command.name) !== item.command.name
        || (item.supersedes_command_id !== undefined && (!uuid.test(item.supersedes_command_id)
          || item.supersedes_command_id === item.command.command_id))
        || !['uncertain', 'retry', 'conflict', 'rejected'].includes(item.phase)) throw new Error();
    return item;
  } catch {
    throw new ProjectRenameError('Saved rename recovery data could not be verified. Keep it for reconciliation.');
  }
}

function savePending(item: PendingProjectRename): void {
  freezeIntent(item); // Write once before sending; queue cleanup never erases the original proposal.
  const recordKey = key(item.owner_id, item.project_id) + ':' + item.command.command_id;
  const text = JSON.stringify(item);
  try {
    const storage = getStorage();
    storage.setItem(recordKey, text);
    if (storage.getItem(recordKey) !== text) throw new Error();
  } catch { throw new ProjectRenameError('The rename could not be saved for recovery. Check browser storage before retrying.'); }
  notify();
}

function clearPending(item: PendingProjectRename): void {
  freezeIntent(item); // Also retain pending records created by an older browser build.
  try { getStorage().removeItem(key(item.owner_id, item.project_id) + ':' + item.command.command_id); }
  catch { throw new ProjectRenameError('The rename was confirmed, but recovery data could not be cleared. Check its receipt again.'); }
  notify();
}

export function pendingProjectRename(projectId: string): PendingProjectRename | null {
  return readPending(owner(), projectId);
}

export function isProjectRenameRunning(projectId: string): boolean {
  return inFlight.has(key(owner(), projectId));
}

export function subscribeProjectRenames(listener: () => void): () => void {
  if (listeners.size === 0 && typeof window !== 'undefined') window.addEventListener('storage', storageChanged);
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && typeof window !== 'undefined') window.removeEventListener('storage', storageChanged);
  };
}

function receiptMatches(receipt: ProjectRenameReceipt, item: PendingProjectRename): boolean {
  return receipt?.schema_version === 1 && receipt.command_type === 'project.rename'
    && receipt.command_id === item.command.command_id && receipt.project_id === item.project_id
    && receipt.expected_metadata_revision === item.command.expected_metadata_revision
    && receipt.applied_metadata_revision === item.command.expected_metadata_revision + 1
    && receipt.name === item.command.name && /^[0-9a-f]{64}$/.test(receipt.request_sha256)
    && isServerTimestamp(receipt.committed_at);
}

function resultMetadata(result: ProjectRenameResult, item: PendingProjectRename): ObservedProjectMetadata {
  if (result?.envelope_schema_version !== 1 || typeof result.replayed !== 'boolean'
      || !receiptMatches(result.receipt, item) || result.current?.project_id !== item.project_id
      || !isMetadataRevision(result.current.metadata_revision)
      || result.current.metadata_revision < result.receipt.applied_metadata_revision
      || !isCanonicalProjectName(result.current.name)
      || !isServerTimestamp(result.current.updated_at)) throw new Error('unverified_metadata_result');
  const matches = result.current.metadata_revision === result.receipt.applied_metadata_revision;
  if (result.current_matches_receipt !== matches || (!result.replayed && !matches)
      || (matches && result.current.name !== result.receipt.name)) throw new Error('unverified_metadata_result');
  return { id: item.project_id, name: result.current.name,
    metadataRevision: result.current.metadata_revision, updatedAt: new Date(result.current.updated_at) };
}

function phaseAfterError(error: unknown): PendingPhase {
  if (!(error instanceof BridgeRequestError)) return 'uncertain';
  const detail = error.detail;
  if (!detail || detail.outcome_unknown !== false) return 'uncertain';
  if (detail.code === 'project_metadata_conflict') return 'conflict';
  if (detail.retryable === true) return 'retry';
  if ([400, 401, 403, 404, 428].includes(error.status)) return 'rejected';
  return 'uncertain';
}

function phaseMessage(phase: PendingPhase): string {
  return phase === 'conflict' ? 'The project name changed elsewhere. Review the current name before submitting again.'
    : phase === 'rejected' ? 'The rename was not accepted. Review the current project before submitting again.'
    : phase === 'retry' ? 'The rename was not applied. Retry will use the same saved command.'
    : 'The rename result is not yet known. Check its receipt before trying again.';
}

function submit(item: PendingProjectRename): Promise<ObservedProjectMetadata> {
  const recordKey = key(item.owner_id, item.project_id);
  const existing = inFlight.get(recordKey);
  if (existing) return existing;
  const run = Promise.resolve().then(async () => {
    try {
      assertOwner(item.owner_id);
      savePending({ ...item, phase: 'uncertain' });
      const result = await bridgeService.updateProject(item.project_id, item.command);
      assertOwner(item.owner_id);
      const metadata = resultMetadata(result, item);
      clearPending(item);
      return metadata;
    } catch (error) {
      const phase = phaseAfterError(error);
      // Keep the original owner partition even if the active account changed.
      // A failed status update still leaves the pre-send uncertain record.
      try { savePending({ ...item, phase }); } catch { /* preserve the earlier recovery record */ }
      throw new ProjectRenameError(phaseMessage(phase));
    } finally {
      inFlight.delete(recordKey);
      notify();
    }
  });
  inFlight.set(recordKey, run);
  return run;
}

export function renameProject(project: Project, name: string, supersedesCommandId?: string): Promise<ObservedProjectMetadata> {
  if (project.localPath) throw new ProjectRenameError('Local project editing is not available in this build.');
  const ownerId = owner();
  assertOwner(ownerId);
  const normalized = normalizeName(name);
  const pending = readPending(ownerId, project.id);
  if (pending) {
    const running = inFlight.get(key(ownerId, project.id));
    if (running && pending.command.name === normalized) return running;
    throw new ProjectRenameError(phaseMessage(pending.phase));
  }
  if (!isMetadataRevision(project.metadataRevision) || project.metadataRevision >= Number.MAX_SAFE_INTEGER) {
    throw new ProjectRenameError('Refresh and review this project before renaming it.');
  }
  if (supersedesCommandId !== undefined && !retainedProjectRenameIntent(project.id, supersedesCommandId)) {
    throw new ProjectRenameError('The earlier proposal is missing. Keep it for reconciliation before submitting again.');
  }
  const command: ProjectRenameCommand = { command_id: crypto.randomUUID(),
    expected_metadata_revision: project.metadataRevision, name: normalized };
  const item: PendingProjectRename = { schema_version: 1, owner_id: ownerId, project_id: project.id,
    command, phase: 'uncertain', ...(supersedesCommandId ? { supersedes_command_id: supersedesCommandId } : {}) };
  savePending(item); // Refuse before the first HTTP call if durable browser storage fails.
  return submit(item);
}

export function retryProjectRename(projectId: string): Promise<ObservedProjectMetadata> {
  const item = readPending(owner(), projectId);
  if (!item || item.phase !== 'retry') throw new ProjectRenameError('Check the saved rename before retrying it.');
  return submit(item);
}

function requireCurrentProject(project: Project | null, projectId: string): asserts project is Project {
  if (!project || project.id !== projectId || project.localPath || !isMetadataRevision(project.metadataRevision)
      || !isCanonicalProjectName(project.name) || !(project.updatedAt instanceof Date)
      || !Number.isFinite(project.updatedAt.getTime())) {
    throw new ProjectRenameError('The current project metadata could not be verified. Keep the saved rename for recovery.');
  }
}

export async function reconcileProjectRename(projectId: string): Promise<ObservedProjectMetadata | null> {
  const ownerId = owner();
  assertOwner(ownerId);
  const item = readPending(ownerId, projectId);
  if (!item) throw new ProjectRenameError('There is no saved rename to check.');
  if (inFlight.has(key(ownerId, projectId))) throw new ProjectRenameError('Wait for the current rename request before checking its receipt.');
  const response = await bridgeService.getProjectCommand(projectId, item.command.command_id);
  assertOwner(ownerId);
  if (response?.envelope_schema_version !== 1 || !Object.hasOwn(response, 'receipt')) {
    throw new ProjectRenameError('The command receipt could not be verified. Keep the saved rename for recovery.');
  }
  if (response.receipt === null) {
    savePending({ ...item, phase: 'retry' });
    return null;
  }
  if (!receiptMatches(response.receipt, item)) {
    throw new ProjectRenameError('The command receipt does not match this saved rename. Keep it for reconciliation.');
  }
  // Receipt proves the accepted change, not the current display name. Recall
  // the canonical row; the bridge method here has no local/cache fallback.
  const current = await bridgeService.getProjectMetadata(projectId);
  assertOwner(ownerId);
  requireCurrentProject(current, projectId);
  if (current.metadataRevision! < response.receipt.applied_metadata_revision
      || (current.metadataRevision === response.receipt.applied_metadata_revision && current.name !== response.receipt.name)) {
    throw new ProjectRenameError('The current project and saved receipt require reconciliation.');
  }
  clearPending(item);
  return { id: projectId, name: current.name, metadataRevision: current.metadataRevision!, updatedAt: current.updatedAt };
}

/** Only an explicit review after confirmed refusal may retire an unaccepted intent. */
export async function reviewProjectRename(projectId: string): Promise<{ project: Project; draft: string; supersedesCommandId: string }> {
  const ownerId = owner();
  assertOwner(ownerId);
  const item = readPending(ownerId, projectId);
  if (!item || !['conflict', 'rejected'].includes(item.phase)) {
    throw new ProjectRenameError('Check the saved command receipt before starting another rename.');
  }
  const project = await bridgeService.getProjectMetadata(projectId);
  assertOwner(ownerId);
  requireCurrentProject(project, projectId);
  clearPending(item);
  return { project, draft: item.command.name, supersedesCommandId: item.command.command_id };
}
