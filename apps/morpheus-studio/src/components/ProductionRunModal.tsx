import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';
import API, { type ProductionBootstrap, type ProductionRun, type ProductionReview, type ProductionDiagnostic } from '../services/api';
import { useOverlayLock } from '../hooks/useOverlayLock';
import { productionReviewIdentity, productionStateIdentity, PRODUCTION_STATE_POLL_MS, PRODUCTION_PREVIEW_REFRESH_MS } from '../lib/productionReviewState';

interface Props {
  projectId: string;
  stage: 'frames' | 'clips';
  onClose(): void;
  onChanged(): void;
}

function evidenceText(value: unknown): string {
  if (typeof value === 'string') return value;
  if (value && typeof value === 'object') {
    const row = value as Record<string, unknown>;
    for (const key of ['description', 'summary', 'detail', 'reason']) if (typeof row[key] === 'string') return row[key];
    if (typeof row.observed === 'string') {
      return `${row.severity === 'blocking' ? 'Needs repair: ' : ''}${row.observed}${typeof row.expected === 'string' ? ` Intended: ${row.expected}` : ''}`;
    }
  }
  return JSON.stringify(value);
}

function visibleReview(reviews: ProductionReview[]): ProductionReview | undefined {
  return [...reviews].reverse().find(item => item.machine_managed)
    || reviews.find(item => item.decision === 'pending' && item.current !== false);
}

export function ProductionRunModal({ projectId, stage, onClose, onChanged }: Props) {
  useOverlayLock('production-run', true);
  const [run, setRun] = useState<ProductionRun | null>(null);
  const [bootstrap, setBootstrap] = useState<ProductionBootstrap | null>(null);
  const [reviews, setReviews] = useState<ProductionReview[]>([]);
  const [diagnostic, setDiagnostic] = useState<ProductionDiagnostic | null>(null);
  const [budget, setBudget] = useState<Record<string, unknown> | null>(null);
  const [execution, setExecution] = useState<Awaited<ReturnType<typeof API.productionRuns.get>>['execution']>();
  const [endingPlan, setEndingPlan] = useState(false);
  const [endReason, setEndReason] = useState('');
  const policy = 'automatic_clear' as const;
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const [replacementReason, setReplacementReason] = useState('');
  const [replacementApproved, setReplacementApproved] = useState(false);
  const [scope, setScope] = useState('');
  const [inspected, setInspected] = useState(false);
  const [loadedMedia, setLoadedMedia] = useState('');
  const [loadedReferences, setLoadedReferences] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [stateReady, setStateReady] = useState(false);
  const [error, setError] = useState('');
  const [refreshError, setRefreshError] = useState('');
  const [mediaErrors, setMediaErrors] = useState<Record<string, string>>({});
  const runId = useRef(crypto.randomUUID());
  const policyAmendmentId = useRef(crypto.randomUUID());
  const requestInFlight = useRef(false);
  const snapshot = useRef<Awaited<ReturnType<typeof API.productionRuns.get>> | null>(null);
  const loadInFlight = useRef<Promise<void> | null>(null);
  const loadGeneration = useRef(0);
  const accessRefreshedAt = useRef(0);
  const lastMediaRetryAt = useRef(0);
  const inspectedIdentity = useRef('');
  const latestReview = useRef<ProductionReview | undefined>(undefined);
  const readyMedia = useRef<Record<string, string>>({});
  const video = useRef<HTMLVideoElement | null>(null);
  const playback = useRef<{ identity: string; time: number; playing: boolean } | null>(null);
  const review = diagnostic ? undefined : visibleReview(reviews);
  const automatic = run?.context.review_policy === 'automatic_clear';
  const humanReview = Boolean(review && !automatic && !review.machine_managed);
  const reviewIdentity = productionReviewIdentity(review);
  const reason = reviewNotes[reviewIdentity] || '';
  const setReason = (value: string) => setReviewNotes(old => ({ ...old, [reviewIdentity]: value }));
  const mediaKey = `${reviewIdentity}:${review?.preview_url || ''}`;
  const mediaLoaded = Boolean(review?.preview_url) && loadedMedia === mediaKey;
  const rejected = reviews.some(item => item.stage === stage && item.decision === 'rejected' && item.current !== false);
  const resolution = diagnostic?.resolution;
  const recovery = resolution?.action === 'resume_saved_work' && ['frames', 'clips'].includes(resolution.stage)
    && Array.isArray(resolution.attempt_ids) && resolution.attempt_ids.length === 1 && typeof resolution.attempt_ids[0] === 'string'
    || resolution?.action === 'resume_authorized_replacement' && ['prepare', 'frames', 'clips'].includes(resolution.stage)
    || resolution?.action === 'resume_authorized_look_repair' && resolution.stage === 'prepare'
    || resolution?.action === 'resume_authorized_contract_repair' && ['frames', 'clips'].includes(resolution.stage)
    || resolution?.action === 'resume_authorized_coverage_repair' && resolution.stage === 'prepare'
    || resolution?.action === 'resume_verified_frame_context' && resolution.stage === 'frames'
    ? resolution : null;

  const reload = useCallback(async (background = false, renewAccess = false) => {
    if (loadInFlight.current) return loadInFlight.current;
    const generation = loadGeneration.current;
    const pending = (async () => {
      try {
        const result = await API.productionRuns.current(projectId);
        if (!result.enabled) throw new Error('Director mode is not enabled for this deployment.');
        if (generation !== loadGeneration.current) return;
        if (result.run) {
          const previous = snapshot.current;
          const summary = background && previous?.run.run_id === result.run.run_id
            ? await API.productionRuns.get(projectId, result.run.run_id, true) : null;
          if (generation !== loadGeneration.current) return;
          const changed = !summary || !previous || productionStateIdentity(summary) !== productionStateIdentity(previous);
          const expiredSoon = Date.now() - accessRefreshedAt.current >= PRODUCTION_PREVIEW_REFRESH_MS;
          if (changed || renewAccess || expiredSoon) {
            const full = await API.productionRuns.get(projectId, result.run.run_id);
            if (generation !== loadGeneration.current) return;
            const next = visibleReview(full.reviews);
            if (video.current && productionReviewIdentity(next) === productionReviewIdentity(visibleReview(previous?.reviews || []))) {
              playback.current = { identity: productionReviewIdentity(next), time: video.current.currentTime,
                playing: !video.current.paused };
            }
            latestReview.current = next;
            snapshot.current = full;
            accessRefreshedAt.current = Date.now();
            setRun(full.run); setReviews(full.reviews); setBudget(full.budget); setDiagnostic(full.diagnostic || null);
            setExecution(full.execution);
          }
        } else if (!background || snapshot.current) {
          snapshot.current = null; latestReview.current = undefined;
          setRun(null); setReviews([]); setDiagnostic(null); setBudget(null);
          const draft = await API.productionRuns.bootstrap(projectId);
          if (generation !== loadGeneration.current) return;
          const complete = Array.isArray(draft.scopes) && Array.isArray(draft.scenes) && Array.isArray(draft.prerequisites);
          const safeDraft = { ...draft, scopes: Array.isArray(draft.scopes) ? draft.scopes : [],
            scenes: Array.isArray(draft.scenes) ? draft.scenes : [],
            prerequisites: [...(Array.isArray(draft.prerequisites) ? draft.prerequisites : []),
              ...(complete ? [] : ['production_setup_response_incomplete'])] };
          setBootstrap(safeDraft);
          setScope(safeDraft.scopes.length === 1 ? safeDraft.scopes[0] : '');
        }
        if (generation === loadGeneration.current) { setStateReady(true); setRefreshError(''); }
      } catch (err) {
        if (generation === loadGeneration.current) {
          setStateReady(false);
          setRefreshError(err instanceof Error ? err.message : String(err));
        }
        if (!background) throw err;
      }
    })();
    loadInFlight.current = pending;
    try { await pending; }
    finally { if (loadInFlight.current === pending) loadInFlight.current = null; }
  }, [projectId]);

  useEffect(() => {
    const generation = ++loadGeneration.current;
    void reload().catch(() => {}).finally(() => {
      if (generation === loadGeneration.current) setLoading(false);
    });
    const refresh = (renewAccess = false) => {
      if (!requestInFlight.current && document.visibilityState !== 'hidden') void reload(true, renewAccess);
    };
    const focus = () => refresh(true);
    const timer = window.setInterval(() => refresh(), PRODUCTION_STATE_POLL_MS);
    window.addEventListener('focus', focus);
    document.addEventListener('visibilitychange', focus);
    return () => {
      loadGeneration.current = generation + 1; loadInFlight.current = null;
      window.clearInterval(timer);
      window.removeEventListener('focus', focus);
      document.removeEventListener('visibilitychange', focus);
    };
  }, [reload]);

  // Reset the prior candidate before the browser can report cached images as
  // loaded. A passive effect can erase a new candidate's completed load event.
  useLayoutEffect(() => {
    setLoadedMedia(''); setLoadedReferences({}); setInspected(false); inspectedIdentity.current = '';
    setMediaErrors({});
  }, [reviewIdentity]);

  function mediaReadyFor(identity: string): boolean {
    const current = latestReview.current;
    if (!current || productionReviewIdentity(current) !== identity) return false;
    return current.stage === 'look' ? Boolean(current.visual_bible) && (current.reference_previews || [])
      .every(item => readyMedia.current[item.artifact_id] === `${identity}:${item.url}`)
      : Boolean(current.preview_url) && readyMedia.current.media === `${identity}:${current.preview_url}`;
  }

  function markMediaReady(key: string, access: string) {
    const current = latestReview.current;
    const url = key === 'media' ? current?.preview_url : current?.reference_previews?.find(item => item.artifact_id === key)?.url;
    if (!url || access !== `${productionReviewIdentity(current)}:${url}`) return;
    readyMedia.current[key] = access;
    setMediaErrors(old => { const next = { ...old }; delete next[key]; return next; });
    if (key === 'media') setLoadedMedia(access);
    else setLoadedReferences(old => ({ ...old, [key]: access }));
  }

  function mediaFailed(message: string, referenceId?: string) {
    delete readyMedia.current[referenceId || 'media'];
    if (referenceId) setLoadedReferences(old => ({ ...old, [referenceId]: '' }));
    else setLoadedMedia('');
    setInspected(false); inspectedIdentity.current = '';
    setMediaErrors(old => ({ ...old, [referenceId || 'media']: `${message} Refreshing access to the same saved media.` }));
    if (!requestInFlight.current && Date.now() - lastMediaRetryAt.current >= 30_000) {
      lastMediaRetryAt.current = Date.now();
      void reload(true, true);
    }
  }

  useEffect(() => {
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape' && !busy) onClose(); };
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, [busy, onClose]);

  async function act(action: () => Promise<void>) {
    if (requestInFlight.current) return;
    requestInFlight.current = true;
    setBusy(true); setError('');
    try { await action(); onChanged(); } catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { requestInFlight.current = false; setBusy(false); }
  }

  async function startProduction() {
    if (!bootstrap?.tariff_revision || !bootstrap.capability_revision || bootstrap.prerequisites.length || !scope) return;
    await API.productionRuns.create(projectId, { mode: 'ms.director', director_contract_version: 'storyatom.director_semantics/v2', run_id: runId.current,
      authoring_revision: bootstrap.authoring_revision, review_policy: policy, scope });
    await reload();
  }

  async function decide(decision: 'approved' | 'rejected') {
    if (!humanReview || !review || !run || !inspected || !readyForDecision || inspectedIdentity.current !== reviewIdentity || !mediaReadyFor(reviewIdentity)) return;
    // A focus/poll response may be in flight, but a decision always performs
    // its own fresh owned read and retains the exact displayed candidate.
    await loadInFlight.current;
    const current = await API.productionRuns.current(projectId);
    if (!current.run || current.run.run_id !== run.run_id) {
      await reload(); throw new Error('The production plan changed. Review its current state before deciding.');
    }
    const fresh = await API.productionRuns.get(projectId, run.run_id, true);
    const pending = fresh.reviews.find(item => item.id === review.id && item.decision === 'pending' && item.current !== false);
    if (!pending || productionReviewIdentity(pending) !== reviewIdentity || fresh.run.version !== run.version
      || fresh.run.status === 'closed' || fresh.run.context.review_policy === 'automatic_clear' || pending.machine_managed) {
      setInspected(false); inspectedIdentity.current = '';
      await reload(); throw new Error('This review changed. Your draft notes are retained for the original review; inspect the current result before deciding.');
    }
    if (inspectedIdentity.current !== reviewIdentity || !mediaReadyFor(reviewIdentity)) throw new Error('The preview is no longer ready. Inspect the current media before deciding.');
    await API.productionRuns.review(projectId, review, decision, reason);
    setInspected(false); setReason('');
    // An accepted review is durable before a new claim is requested. A failed
    // queue response can be resumed without asking the user to approve twice.
    if (decision === 'approved') {
      try { await API.productionRuns.approveStage(projectId, run, review.stage === 'look' ? 'prepare' : review.stage); }
      catch (err) { await reload(); throw err; }
      onClose();
    } else {
      await reload();
    }
  }

  const blockers = bootstrap?.prerequisites || [];
  const lookReviewed = review?.stage === 'look' && Boolean(review.visual_bible)
    && (review.reference_previews || []).every(item => loadedReferences[item.artifact_id] === `${reviewIdentity}:${item.url}`);
  const readyForDecision = review?.stage === 'look' ? lookReviewed : mediaLoaded;
  const unresolvedLook = (review?.visual_bible?.unresolved_decisions.length || 0) > 0;
  const invalidLook = review?.stage === 'look' && review.look_preflight?.valid === false;
  const rendererBlocked = review?.stage === 'look' && review.renderer_capacity?.blocked === true;
  const catalogVariants = review?.catalog?.entries.flatMap(entry => entry.variants) || [];
  const missingVariants = catalogVariants.filter(variant => !variant.assets.some(asset => asset.approval !== 'rejected')).length;
  const startTitle = stage === 'clips' ? 'Generate Video' : 'Generate Frames';
  const modal = <div className="edit-media-modal-backdrop" data-testid="production-run-modal">
    <div className="edit-media-modal" role="dialog" aria-modal="true" aria-labelledby="production-run-title">
      <div className="edit-media-modal-header">
        <span className="edit-media-modal-title" id="production-run-title">{endingPlan ? 'End production' : automatic ? 'Production progress' : review?.stage === 'look' ? 'Review visual bible' : review ? 'Review generated take' : run ? 'Production' : startTitle}</span>
        <button type="button" className="edit-media-modal-close" onClick={onClose} disabled={busy} aria-label="Close"><X size={14} /></button>
      </div>
      <div className="edit-media-modal-body" style={{ overflowY: 'auto' }}>
        {automatic && execution ? <p role="status">{execution.message}</p> : null}
        {automatic && budget ? <p>Spent ${(Number(budget.committed_micro_usd || 0) / 1_000_000).toFixed(6)}.
          Reserved ${(Number(budget.held_micro_usd || 0) / 1_000_000).toFixed(6)}.
          {execution?.status === 'blocked' ? ' Production is blocked; your saved results and reservations are retained.'
            : execution?.status === 'completed' || execution?.status === 'stopped' ? ''
              : ' You can close this view; production continues on the worker.'}</p> : null}
        {automatic && execution && ['queued', 'preparing', 'generating', 'examining', 'repairing', 'directing', 'continuing', 'recovering', 'assembling'].includes(execution.status)
          ? <button type="button" className="edit-media-modal-cancel" disabled={busy || !stateReady}
              onClick={() => void act(async () => { await API.workers.cancelAll(projectId); await reload(); })}>Stop production</button> : null}
        {loading ? <p>Loading current production state…</p> : null}
        {error ? <div role="alert" className="edit-media-modal-error">{error}</div> : null}
        {refreshError ? <div role="alert" className="edit-media-modal-error">{refreshError}</div> : null}
        {Object.entries(mediaErrors).map(([key, message]) => <div key={key} role="alert" className="edit-media-modal-error">{message}</div>)}
        {endingPlan && run ? <>
          <p>End this production before changing the story, reference images or visual style. Prior outputs, reviews and charges remain in its history.</p>
          <p>Active jobs must stop and existing provider requests and wallet charges must be reconciled first.</p>
          <label>Reason for ending this production<textarea className="edit-media-modal-prompt" value={endReason} maxLength={8000} disabled={busy} onChange={event => setEndReason(event.target.value)} /></label>
        </> : !loading && review ? <>
          <p>{review.target_id}</p>
          {review.visual_bible ? <>
            {Object.entries(review.visual_bible.values).map(([key, value]) => <div key={key}><strong>{key.replaceAll('_', ' ')}</strong>
              <p style={{ whiteSpace: 'pre-wrap' }}>{typeof value === 'string' ? value : JSON.stringify(value, null, 2)}</p></div>)}
            <div><strong>Scene overrides</strong><pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(review.visual_bible.overrides, null, 2)}</pre></div>
            <div><strong>Locked choices</strong><pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(review.visual_bible.locks, null, 2)}</pre></div>
            {review.reference_previews?.filter(item => review.visual_bible?.reference_artifact_ids.includes(item.artifact_id)).map(item => <img key={`${item.artifact_id}:${item.url}`} className="edit-media-modal-thumbnail" src={item.url}
              alt={`Visual reference ${item.artifact_id}`} onLoad={() => markMediaReady(item.artifact_id, `${reviewIdentity}:${item.url}`)}
              onError={() => mediaFailed('A visual reference could not load.', item.artifact_id)} />)}
            {unresolvedLook ? <div role="alert"><strong>Visual decisions still required</strong><ul>{review.visual_bible.unresolved_decisions.map(item => <li key={item}>{item}</li>)}</ul></div> : null}
            {invalidLook ? <div role="alert"><strong>Visual preparation needs repair</strong>
              <ul>{review.look_preflight!.issues.map((item, index) => <li key={index}>{item.message}</li>)}</ul>
              <p>{automatic ? 'The worker applies focused repairs within the stored limits.' : 'Request visual changes with your review reason. Another preparation call requires your approval.'}</p></div> : null}
            {rendererBlocked ? <div role="alert"><strong>Renderer capacity needs attention</strong>
              <ul>{review.renderer_capacity!.issues.map((item, index) => <li key={index}>{item.message}</li>)}</ul>
              <p>This is a minimum bound. The complete clip prompt must also fit. {automatic ? 'The worker checks this before generation.' : 'Request visual changes with your review reason.'}</p></div> : null}
            {review.catalog ? <>
              <strong>Entity references</strong>
              <p>{review.catalog.entries.length} entities, {catalogVariants.length} variants, {missingVariants} variants without a usable reference. {automatic ? 'Machine evaluation uses the exact saved reference images.' : 'Approval covers only the exact reference images shown here.'}</p>
              {review.catalog.entries.map(entry => <section key={entry.entity_id}>
                <strong>{entry.display_name} ({entry.kind})</strong><p>{entry.description}</p><p>{entry.entity_id}</p>
                {entry.variants.length === 0 ? <p>No reference variants are available.</p> : null}
                {entry.variants.map(variant => <div key={variant.variant_id}>
                  <strong>{variant.variant_id}</strong><p>Components: {variant.component_ids.map(id => review.component_names?.[id] ? `${review.component_names[id]} (${id})` : id).join(', ') || 'None'}</p>
                  <p>Availability: {variant.availability.replaceAll('_', ' ')}</p>
                  {!!variant.identity_locks.length && <ul>{variant.identity_locks.map(lock => <li key={lock}>{lock}</li>)}</ul>}
                  {variant.assets.length === 0 ? <p>Reference image missing; this variant receives no image approval.</p> : null}
                  {variant.assets.map(asset => {
                    const preview = review.reference_previews?.find(item => item.artifact_id === asset.artifact.artifact_id);
                    return <div key={asset.artifact.artifact_id}><p>{asset.role} reference — {asset.approval}</p>
                      {preview ? <img key={preview.url} className="edit-media-modal-thumbnail" src={preview.url} alt={`${entry.display_name} ${variant.variant_id} ${asset.role} reference`}
                        onLoad={() => markMediaReady(preview.artifact_id, `${reviewIdentity}:${preview.url}`)}
                        onError={() => mediaFailed('An entity reference could not load.', preview.artifact_id)} /> : <p>Reference preview unavailable.</p>}
                    </div>;
                  })}
                </div>)}
              </section>)}
            </> : null}
          </> : null}
          {review.preview_url ? review.stage === 'frames'
            ? <img key={mediaKey} className="edit-media-modal-thumbnail" src={review.preview_url} alt={`Generated take ${review.target_id}`}
                onLoad={() => markMediaReady('media', mediaKey)} onError={() => mediaFailed('Preview could not load.')} />
            : <video key={mediaKey} ref={video} className="edit-media-modal-thumbnail" src={review.preview_url} controls preload="metadata"
                onLoadedMetadata={event => {
                  const saved = playback.current;
                  if (saved?.identity === reviewIdentity && Number.isFinite(event.currentTarget.duration)) {
                    event.currentTarget.currentTime = Math.min(saved.time, event.currentTarget.duration);
                    if (saved.playing) void event.currentTarget.play().catch(() => {});
                    playback.current = null;
                  }
                }}
                onLoadedData={() => markMediaReady('media', mediaKey)} onError={() => mediaFailed('Video could not load.')} /> : null}
          {review.stage === 'clips' && review.renderer && review.video_direction ? <>
            <div><strong>Selected renderer</strong><p>{review.renderer.model} ({review.renderer.provider === 'xai' ? 'xAI' : review.renderer.provider === 'replicate' ? 'Replicate' : review.renderer.provider})</p>
              <p>Profile: {review.renderer.request_profile_id}</p></div>
            <div><strong>Director’s explanation</strong><p style={{ whiteSpace: 'pre-wrap' }}>{review.video_direction.envelope.decision_summary}</p></div>
            <div><strong>How the visual inputs are used</strong>
              <p>Input mode: {review.video_direction.selection.visual_input_mode.replaceAll('_', ' ')}</p>
              <p style={{ whiteSpace: 'pre-wrap' }}>{review.video_direction.selection.visual_guidance}</p>
              {review.video_direction.selection.board_artifact_id ? <p>Storyboard: {review.video_direction.selection.board_artifact_id}</p> : null}</div>
          </> : null}
          <p>{review.observation?.summary}</p>
          {!!review.observation?.differences?.length && <div><strong>Observed differences</strong><ul>{review.observation.differences.map((item, i) => <li key={i}>{evidenceText(item)}</li>)}</ul></div>}
          {!!review.observation?.uncertainties?.length && <div><strong>Uncertain or unobserved</strong><ul>{review.observation.uncertainties.map((item, i) => <li key={i}>{evidenceText(item)}</li>)}</ul></div>}
          {humanReview ? <><label><input type="checkbox" checked={inspected} disabled={!readyForDecision || busy || !stateReady} onChange={event => { setInspected(event.target.checked); inspectedIdentity.current = event.target.checked ? reviewIdentity : ''; }} />
            {review.stage === 'look' ? 'I reviewed every visual choice, lock and shown reference image. Missing references remain unapproved.' : review.stage === 'clips' ? 'I watched the full clip, checked its audio and reviewed these uncertainties.' : 'I inspected this exact image and reviewed these uncertainties.'}</label>
          <label>Review reason<textarea className="edit-media-modal-prompt" value={reason} maxLength={8000} disabled={busy} onChange={event => setReason(event.target.value)} /></label></> : <p>Machine-managed result. Observations inform the next shot automatically.</p>}
        </> : !loading && run ? <>
          <p>{run.context.review_policy === 'automatic_clear'
            ? execution?.status === 'stopped'
              ? 'Production is stopped. Review the saved plan to continue or end it. Your saved requests and generated media remain recorded.'
              : diagnostic
              ? 'Production is paused. Your saved requests and generated media remain recorded.'
              : 'Sequential Director production is running from the current story and accepted media. You can inspect results or intervene at any time.'
            : 'A production run is stored. Continue to let the Director generate sequentially.'}</p>
          {budget ? <p>Provider costs committed: ${(Number(budget.committed_micro_usd || 0) / 1_000_000).toFixed(6)}. Reserved for in-flight requests: ${(Number(budget.held_micro_usd || 0) / 1_000_000).toFixed(6)}.</p> : null}
          {diagnostic ? <div role="alert"><strong>Production needs attention</strong><p>{recovery || resolution?.action === 'operator_attention' || resolution?.action === 'review_production_plan' || diagnostic.replacement ? diagnostic.message : 'Morpheus needs to resolve this production issue before work can continue. Your existing requests remain recorded.'}</p>
            <p>Reference: {diagnostic.reference?.artifact_id || diagnostic.job_id}</p></div> : null}
          {diagnostic?.replacement ? <>
            <label>Replacement request reason<textarea className="edit-media-modal-prompt" value={replacementReason}
              maxLength={8000} disabled={busy} onChange={event => setReplacementReason(event.target.value)} /></label>
            <label><input type="checkbox" checked={replacementApproved} disabled={busy}
              onChange={event => setReplacementApproved(event.target.checked)} />
              I authorize a separate request. The earlier request remains reserved until its cost is known.</label>
          </> : null}
          {run.context.prerequisites.length ? <div><strong>Preparation still required</strong><ul>{run.context.prerequisites.map(item => <li key={item}>{item.replaceAll('_', ' ')}</li>)}</ul></div> : !diagnostic && stateReady ? <p>The exact authored inputs are ready.</p> : null}
          {rejected && !diagnostic ? <p>A take was rejected. Retrying uses your review feedback under the canonical three-retry policy.</p> : null}
        </> : !loading && bootstrap ? <>
          <p>Mode: Sequential Director. The Director authors one media generation at a time from the current story and accepted media. Wallet charges happen per request; there is no generation allotment form.</p>
          {typeof bootstrap.desired_frame_count === 'number'
            ? <p>Target: approximately {bootstrap.desired_frame_count} story frames (pacing guidance, not a scene quota).</p>
            : <p>Target: cover the story efficiently. No numeric frame quota is set.</p>}
          <p>References and story must already be ready from prior gates.</p>
          {blockers.length ? <div role="status"><strong>Setup required</strong><ul>{blockers.map(item => <li key={item}>{item.replaceAll('_', ' ')}</li>)}</ul></div> : null}
          {bootstrap.scopes.length > 1 ? <label>Story medium<select className="edit-media-modal-prompt" style={{ minHeight: 0 }} value={scope} onChange={event => setScope(event.target.value)} disabled={busy}>
            <option value="">Choose the authored medium</option>{bootstrap.scopes.map(value => <option key={value} value={value}>{value}</option>)}
          </select></label> : <p>Story medium: {scope || bootstrap.scopes[0] || 'unknown'}</p>}
        </> : null}
        {run && !loading && !endingPlan ? <button type="button" className="edit-media-modal-cancel" disabled={busy || !stateReady}
          onClick={() => { setEndingPlan(true); setError(''); }}>End production</button> : null}
        {run && run.context.review_policy !== 'automatic_clear' && !loading && !endingPlan ? <>
          <p>Continue this existing run automatically with its current story, source and saved results. Existing provider reservations remain accounted for.</p>
          <button type="button" className="edit-media-modal-cancel" disabled={busy || !stateReady}
            onClick={() => void act(async () => { await API.productionRuns.continueAutomatically(projectId, run,
              policyAmendmentId.current, 'Continue sequential Director production.'); onClose(); })}>Continue automatically</button>
        </> : null}
      </div>
      <div className="edit-media-modal-footer">
        <button type="button" className="edit-media-modal-cancel" onClick={onClose} disabled={busy}>Close</button>
        {!stateReady ? null : endingPlan && run ? <button type="button" className="edit-media-modal-apply" disabled={busy || !endReason.trim()}
          onClick={() => void act(async () => { await API.productionRuns.close(projectId, run, endReason.trim());
            runId.current = crypto.randomUUID();
            setEndingPlan(false); setEndReason(''); await reload(); })}>Confirm end</button> : humanReview && review ? <>
          <button type="button" className="edit-media-modal-cancel" disabled={busy || !inspected || !readyForDecision || !reason.trim()} onClick={() => void act(() => decide('rejected'))}>{review.stage === 'look' ? 'Request visual changes' : 'Reject take'}</button>
          <button type="button" className="edit-media-modal-apply" disabled={busy || !inspected || !readyForDecision || !reason.trim() || unresolvedLook || invalidLook || rendererBlocked} onClick={() => void act(() => decide('approved'))}>{review.stage === 'look' ? 'Approve visual bible' : 'Approve take and continue'}</button>
        </> : run && diagnostic?.replacement ? <button type="button" className="edit-media-modal-apply"
          disabled={busy || loading || !replacementApproved || !replacementReason.trim()}
          onClick={() => void act(async () => {
            const replacement = diagnostic.replacement!;
            await API.productionRuns.authorizeReplacement(projectId, run, replacement.attempt_id, replacementReason.trim(),
              ...(replacement.failure_kind ? [replacement.failure_kind] as const : []));
            try { await API.productionRuns.approveStage(projectId, run, replacement.stage); }
            catch (err) { await reload(); throw err; }
            onClose();
          })}>{busy ? 'Saving…' : 'Authorize replacement and continue'}</button>
        : run && diagnostic ? recovery ? <button type="button" className="edit-media-modal-apply" disabled={busy || loading}
          onClick={() => void act(async () => { await API.productionRuns.approveStage(projectId, run, recovery.stage); onClose(); })}>
          {busy ? 'Resuming…' : recovery.action === 'resume_authorized_contract_repair' ? 'Resume Director repair' : recovery.action === 'resume_saved_work' ? 'Resume saved work' : recovery.action === 'resume_authorized_look_repair' ? 'Resume visual repair' : recovery.action === 'resume_authorized_coverage_repair' ? 'Resume coverage repair' : recovery.action === 'resume_verified_frame_context' ? 'Resume frame generation' : 'Resume authorized replacement'}</button> : null
        : run?.context.review_policy === 'automatic_clear' ? <span role="status">{execution?.status === 'stopped'
          ? 'Production is stopped. Saved results remain available.' : 'Sequential production is running.'}</span>
        : run ? <button type="button" className="edit-media-modal-apply" disabled={busy || loading}
          onClick={() => void act(async () => { await API.productionRuns.approveStage(projectId, run, run.status === 'pending_preparation' ? 'prepare' : stage); onClose(); })}>
          {busy ? 'Saving…' : run.status === 'pending_preparation' ? 'Continue preparation' : rejected ? 'Retry rejected take' : 'Continue generating'}
          </button>
          : <button type="button" className="edit-media-modal-apply" disabled={busy || loading || !bootstrap || blockers.length > 0 || !scope}
              onClick={() => void act(startProduction)}>{busy ? 'Starting…' : 'Generate'}</button>}
      </div>
    </div>
  </div>;
  return createPortal(modal, document.body);
}
