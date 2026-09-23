import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';
import API, { type ProductionBootstrap, type ProductionRun, type ProductionDiagnostic } from '../services/api';
import { useOverlayLock } from '../hooks/useOverlayLock';

interface Props { projectId: string; stage: 'frames' | 'clips'; onClose(): void; onChanged(): void; }

export function ProductionRunModal({ projectId, stage, onClose, onChanged }: Props) {
  useOverlayLock('production-run', true);
  const [run, setRun] = useState<ProductionRun | null>(null);
  const [bootstrap, setBootstrap] = useState<ProductionBootstrap | null>(null);
  const [diagnostic, setDiagnostic] = useState<ProductionDiagnostic | null>(null);
  const [budget, setBudget] = useState<Record<string, unknown> | null>(null);
  const [execution, setExecution] = useState<Awaited<ReturnType<typeof API.productionRuns.get>>['execution']>();
  const [scope, setScope] = useState(''); const [endReason, setEndReason] = useState('');
  const [replacementReason, setReplacementReason] = useState(''); const [replacementApproved, setReplacementApproved] = useState(false);
  const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true); const [ending, setEnding] = useState(false); const [error, setError] = useState('');
  const runId = useRef(crypto.randomUUID()); const inFlight = useRef<Promise<void> | null>(null); const requestInFlight = useRef(false);
  const reload = useCallback(async () => {
    if (inFlight.current) return inFlight.current;
    const pending = (async () => { const current = await API.productionRuns.current(projectId);
      if (current.run) { const full = await API.productionRuns.get(projectId, current.run.run_id); setRun(full.run); setBudget(full.budget); setDiagnostic(full.diagnostic || null); setExecution(full.execution); }
      else { setRun(null); setBudget(null); setDiagnostic(null); setExecution(undefined); const draft = await API.productionRuns.bootstrap(projectId); setBootstrap(draft); setScope(draft.scopes.length === 1 ? draft.scopes[0] : ''); }
    })(); inFlight.current = pending; try { await pending; } finally { if (inFlight.current === pending) inFlight.current = null; }
  }, [projectId]);
  useEffect(() => { let mounted = true; void reload().catch(err => mounted && setError(err instanceof Error ? err.message : String(err))).finally(() => mounted && setLoading(false)); const timer = window.setInterval(() => { if (!requestInFlight.current) void reload().catch(() => {}); }, 15000); return () => { mounted = false; window.clearInterval(timer); }; }, [reload]);
  async function act(action: () => Promise<void>) { if (requestInFlight.current) return; requestInFlight.current = true; setBusy(true); setError(''); try { await action(); onChanged(); } catch (err) { setError(err instanceof Error ? err.message : String(err)); } finally { requestInFlight.current = false; setBusy(false); } }
  async function start() { if (!bootstrap?.tariff_revision || !bootstrap.capability_revision || bootstrap.prerequisites.length || !scope) return; await API.productionRuns.create(projectId, { mode: 'ms.director', director_contract_version: 'storyatom.director_semantics/v2', run_id: runId.current, authoring_revision: bootstrap.authoring_revision, scope }); await reload(); }
  const resolution = diagnostic?.resolution; const recovery = resolution && 'stage' in resolution ? resolution : null;
  const running = execution && ['queued','preparing','generating','examining','repairing','directing','continuing','recovering','assembling'].includes(execution.status);
  const modal = <div className="edit-media-modal-backdrop" data-testid="production-run-modal"><div className="edit-media-modal" role="dialog" aria-modal="true" aria-labelledby="production-run-title">
    <div className="edit-media-modal-header"><span className="edit-media-modal-title" id="production-run-title">{ending ? 'End production' : run ? 'Production progress' : stage === 'clips' ? 'Generate Video' : 'Generate Frames'}</span><button type="button" className="edit-media-modal-close" onClick={onClose} disabled={busy} aria-label="Close"><X size={14} /></button></div>
    <div className="edit-media-modal-body" style={{ overflowY: 'auto' }}>
      {loading ? <p>Loading current production state…</p> : null}{error ? <div role="alert" className="edit-media-modal-error">{error}</div> : null}
      {ending && run ? <><p>End this production before changing the story or visual style. Generated outputs, receipts and charges remain recorded.</p><label>Reason for ending this production<textarea className="edit-media-modal-prompt" value={endReason} maxLength={8000} disabled={busy} onChange={event => setEndReason(event.target.value)} /></label></>
      : run ? <><p role="status">{execution?.message || 'Production is using durable generated-media facts.'}</p>{budget ? <p>Provider costs settled: ${(Number(budget.committed_micro_usd || 0) / 1000000).toFixed(6)}. In-flight reservations: ${(Number(budget.held_micro_usd || 0) / 1000000).toFixed(6)}.</p> : null}{diagnostic ? <div role="alert"><strong>Production needs attention</strong><p>{diagnostic.message}</p><p>Reference: {diagnostic.reference?.artifact_id || diagnostic.job_id}</p></div> : null}{diagnostic?.replacement ? <><label>Replacement request reason<textarea className="edit-media-modal-prompt" value={replacementReason} maxLength={8000} disabled={busy} onChange={event => setReplacementReason(event.target.value)} /></label><label><input type="checkbox" checked={replacementApproved} disabled={busy} onChange={event => setReplacementApproved(event.target.checked)} /> I authorize a separate request; the earlier request remains accounted for.</label></> : null}{run.context.prerequisites.length ? <div><strong>Preparation still required</strong><ul>{run.context.prerequisites.map(item => <li key={item}>{item.replaceAll('_', ' ')}</li>)}</ul></div> : null}</>
      : bootstrap ? <><p>The Director generates media sequentially from the authored story and references. Each generated result is durable before the next operation begins.</p>{bootstrap.prerequisites.length ? <div role="status"><strong>Setup required</strong><ul>{bootstrap.prerequisites.map(item => <li key={item}>{item.replaceAll('_', ' ')}</li>)}</ul></div> : null}{bootstrap.scopes.length > 1 ? <label>Story medium<select className="edit-media-modal-prompt" value={scope} onChange={event => setScope(event.target.value)} disabled={busy}><option value="">Choose the authored medium</option>{bootstrap.scopes.map(value => <option key={value} value={value}>{value}</option>)}</select></label> : <p>Story medium: {scope || bootstrap.scopes[0] || 'unknown'}</p>}</> : null}
      {run && !ending ? <button type="button" className="edit-media-modal-cancel" disabled={busy || !running} onClick={() => void act(async () => { await API.workers.cancelAll(projectId); await reload(); })}>Stop production</button> : null}
    </div><div className="edit-media-modal-footer"><button type="button" className="edit-media-modal-cancel" onClick={onClose} disabled={busy}>Close</button>
      {ending && run ? <button type="button" className="edit-media-modal-apply" disabled={busy || !endReason.trim()} onClick={() => void act(async () => { await API.productionRuns.close(projectId, run, endReason.trim()); setEnding(false); setEndReason(''); await reload(); })}>Confirm end</button>
      : run && diagnostic?.replacement ? <button type="button" className="edit-media-modal-apply" disabled={busy || !replacementApproved || !replacementReason.trim()} onClick={() => void act(async () => { const item = diagnostic.replacement!; await API.productionRuns.authorizeReplacement(projectId, run, item.attempt_id, replacementReason.trim(), ...(item.failure_kind ? [item.failure_kind] as const : [])); await API.productionRuns.approveStage(projectId, run, item.stage); onClose(); })}>Authorize replacement and continue</button>
      : run && diagnostic && recovery ? <button type="button" className="edit-media-modal-apply" disabled={busy} onClick={() => void act(async () => { await API.productionRuns.approveStage(projectId, run, recovery.stage); onClose(); })}>Resume authorized work</button>
      : run ? <><button type="button" className="edit-media-modal-cancel" disabled={busy} onClick={() => setEnding(true)}>End production</button><button type="button" className="edit-media-modal-apply" disabled={busy || loading} onClick={() => void act(async () => { await API.productionRuns.approveStage(projectId, run, run.status === 'pending_preparation' ? 'prepare' : stage); onClose(); })}>Continue generating</button></>
      : <button type="button" className="edit-media-modal-apply" disabled={busy || loading || !bootstrap || bootstrap.prerequisites.length > 0 || !scope} onClick={() => void act(start)}>Generate</button>}</div>
  </div></div>;
  return createPortal(modal, document.body);
}
