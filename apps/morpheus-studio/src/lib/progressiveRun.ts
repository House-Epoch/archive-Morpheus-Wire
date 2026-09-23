export interface ProgressiveSettlement {
  usageJobId: string;
  operationId?: string | null;
  attemptId?: string | null;
  creditFee: number;
  providerActualCostUsd: number;
  costRoute?: string | null;
}

export interface ProgressiveProvisionalCost {
  operationId: string;
  providerActualCostUsd: number;
  status: 'in_flight';
}

export interface ProgressiveRunEvent {
  scope: 'project' | 'run';
  runId?: string;
  eventId: string;
  sequence: number;
  kind: 'story_atom' | 'reference_asset' | 'frame' | 'video_clip' | 'settled_operation' | 'director_cost_settled' | 'provisional_operation_cost';
  durable: true;
  artifactId?: string;
  payload?: unknown;
  settlement?: ProgressiveSettlement;
}

export function normalizeProgressiveRunEvent(raw: Record<string, unknown>): ProgressiveRunEvent | null {
  const scope = String(raw.scope ?? 'run');
  const row = raw.data && typeof raw.data === 'object' ? raw.data as Record<string, unknown> : raw;
  const eventId = `${scope}:${String(row.eventId ?? row.event_id ?? '').trim()}`;
  const sequence = Number(raw.seq ?? row.sequence ?? 0);
  const kind = String(row.kind ?? '').trim() as ProgressiveRunEvent['kind'];
  if (!eventId || !Number.isSafeInteger(sequence) || sequence < 1 || !kind) return null;
  const metadata = (row.metadata && typeof row.metadata === 'object') ? row.metadata as Record<string, unknown> : {};
  const rawSettlement = metadata.settlement;
  const settlement = rawSettlement && typeof rawSettlement === 'object'
    ? rawSettlement as Record<string, unknown>
    : undefined;
  return {
    scope: scope === 'project' ? 'project' : 'run',
    runId: typeof raw.runId === 'string' ? raw.runId : typeof row.runId === 'string' ? row.runId : typeof row.run_id === 'string' ? row.run_id : undefined,
    eventId,
    sequence,
    kind,
    durable: true,
    artifactId: typeof row.artifactId === 'string' ? row.artifactId : typeof row.artifact_id === 'string' ? row.artifact_id : undefined,
    payload: row.payload ?? metadata,
    settlement: settlement && (typeof settlement.usage_job_id === 'string' || typeof settlement.usageJobId === 'string')
      ? {
          usageJobId: String(settlement.usageJobId ?? settlement.usage_job_id),
          operationId: typeof (settlement.operationId ?? settlement.operation_id) === 'string'
            ? String(settlement.operationId ?? settlement.operation_id) : null,
          attemptId: typeof (settlement.attemptId ?? settlement.attempt_id) === 'string'
            ? String(settlement.attemptId ?? settlement.attempt_id) : null,
          creditFee: Number(settlement.creditFee ?? settlement.credit_fee ?? 0),
          providerActualCostUsd: Number(settlement.providerActualCostUsd ?? settlement.provider_actual_cost_usd ?? 0),
          costRoute: typeof (settlement.costRoute ?? settlement.cost_route) === 'string'
            ? String(settlement.costRoute ?? settlement.cost_route) : null,
        }
      : undefined,
  };
}

export interface ProgressiveRunProjection {
  projectSequence: number;
  runSequence: number;
  runId: string | null;
  eventIds: Set<string>;
  storyAtom: ProgressiveRunEvent[];
  references: Map<string, ProgressiveRunEvent>;
  frames: Map<string, ProgressiveRunEvent>;
  videoClips: Map<string, ProgressiveRunEvent>;
  settlements: Map<string, ProgressiveSettlement>;
  provisionalCosts: Map<string, ProgressiveProvisionalCost>;
}

export function emptyProgressiveRun(): ProgressiveRunProjection {
  return {
    projectSequence: 0,
    runSequence: 0,
    runId: null,
    eventIds: new Set(),
    storyAtom: [],
    references: new Map(),
    frames: new Map(),
    videoClips: new Map(),
    settlements: new Map(),
    provisionalCosts: new Map(),
  };
}

/** Apply only durable, ordered events. Replays and stale events are no-ops. */
export function applyProgressiveRunEvent(
  current: ProgressiveRunProjection,
  event: ProgressiveRunEvent,
): ProgressiveRunProjection {
  if (!event.durable || !event.eventId || current.eventIds.has(event.eventId)) {
    return current;
  }
  const runChanged = event.scope === 'run' && current.runId !== null && event.runId !== current.runId;
  const baseline = event.scope === 'project' ? current.projectSequence : (runChanged ? 0 : current.runSequence);
  if (event.sequence <= baseline) return current;
  const priorRunEventIds = runChanged
    ? [...current.eventIds].filter(id => id.startsWith('project:'))
    : [...current.eventIds];
  const next: ProgressiveRunProjection = {
    projectSequence: event.scope === 'project' ? event.sequence : current.projectSequence,
    runSequence: event.scope === 'run' ? event.sequence : current.runSequence,
    runId: event.scope === 'run' ? event.runId ?? null : current.runId,
    eventIds: new Set(priorRunEventIds).add(event.eventId),
    storyAtom: runChanged
      ? current.storyAtom.filter(item => item.scope === 'project')
      : [...current.storyAtom],
    references: new Map(current.references),
    frames: runChanged ? new Map() : new Map(current.frames),
    videoClips: runChanged ? new Map() : new Map(current.videoClips),
    settlements: runChanged ? new Map() : new Map(current.settlements),
    provisionalCosts: runChanged ? new Map() : new Map(current.provisionalCosts),
  };
  if (event.kind === 'story_atom') next.storyAtom.push(event);
  if (event.kind === 'reference_asset' && event.artifactId) next.references.set(event.artifactId, event);
  if (event.kind === 'frame' && event.artifactId) next.frames.set(event.artifactId, event);
  if (event.kind === 'video_clip' && event.artifactId) next.videoClips.set(event.artifactId, event);
  if ((event.kind === 'settled_operation' || event.kind === 'director_cost_settled') && event.settlement) {
    const key = [event.settlement.operationId, event.settlement.attemptId, event.settlement.usageJobId]
      .filter(Boolean).join(':');
    if (key) next.settlements.set(key, event.settlement);
  }
  // Provisional provider spend is intentionally not included in settledRunCost.
  // It may be shown as estimated/held only until an atomic settlement arrives.
  const provisional = (event.payload as { provisionalCost?: ProgressiveProvisionalCost } | undefined)?.provisionalCost;
  if (provisional?.operationId) next.provisionalCosts.set(provisional.operationId, provisional);
  return next;
}

export function settledRunCost(projection: ProgressiveRunProjection) {
  return [...projection.settlements.values()].reduce(
    (total, item) => ({
      creditFee: total.creditFee + item.creditFee,
      providerActualCostUsd: total.providerActualCostUsd + item.providerActualCostUsd,
    }),
    { creditFee: 0, providerActualCostUsd: 0 },
  );
}
