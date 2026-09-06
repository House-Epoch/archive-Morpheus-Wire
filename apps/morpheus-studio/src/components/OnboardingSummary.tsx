import { useCallback, useEffect, useState } from 'react';
import { Check, Loader2, RotateCcw, Sparkles } from 'lucide-react';
import {
  CreativeConceptAPI,
  MediaStyleAPI,
  WorkersAPI,
  type MediaStyleQuote,
  type MediaStyleState,
} from '../services/api';
import { getEconomyBalance } from '../lib/economyApi';
import { MEDIA_STYLES, type CreativeConcept } from '../types';

/**
 * The onboarding form, shown back to the operator on the Outline tab.
 *
 * Everything the wizard collected disappeared the moment it was submitted:
 * there was no surface anywhere in the studio that said what the project was
 * set to. The media style is the one that matters most — it decides how every
 * image in the project is drawn — so it is the one field here that is also
 * editable.
 *
 * Changing it is free until something has rendered. After that it archives the
 * current media as a branch and quotes a conversion: stills are restyled,
 * video is re-rendered from the restyled frames at the normal video price.
 * Switching back to a style the project already has a branch for is free.
 */

interface OnboardingSummaryProps {
  projectId: string;
  projectDetails?: {
    scenes: number;
    /** Chronicle moments Story Atom authored; scenes are cut later, at the script. */
    moments?: number;
    cast: number;
    locations: number;
    props: number;
    duration?: string;
  };
}

interface PendingStyleMutation {
  jobId: string;
  targetMediaStyle: string;
  mode: MediaStyleQuote['mode'];
  imageCount: number;
}

function scopeLabel(scope: string): string {
  const text = String(scope || '').replace(/_/g, ' ').trim();
  return text ? text.replace(/\b\w/g, (ch) => ch.toUpperCase()) : '';
}

function budgetLabel(value: number | string | undefined): string {
  if (value === undefined || value === null || value === '' || value === 'auto') {
    return 'Auto';
  }
  const count = Number(value);
  return Number.isFinite(count) ? `${count} frames` : String(value);
}

export function OnboardingSummary({ projectId, projectDetails }: OnboardingSummaryProps) {
  const [concept, setConcept] = useState<CreativeConcept | null>(null);
  const [state, setState] = useState<MediaStyleState | null>(null);
  const [pending, setPending] = useState<MediaStyleQuote | null>(null);
  const [balance, setBalance] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [mutation, setMutation] = useState<PendingStyleMutation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const load = useCallback(async () => {
    if (!projectId) return;
    try {
      const [nextConcept, nextState] = await Promise.all([
        CreativeConceptAPI.get(projectId),
        MediaStyleAPI.get(projectId),
      ]);
      setConcept(nextConcept);
      setState(nextState);
    } catch {
      // The panel is informational; a failed read leaves it hidden rather
      // than putting an error card above the outline the user came to see.
      setConcept(null);
      setState(null);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!projectId) return undefined;
    let cancelled = false;
    void WorkersAPI.getStatus(projectId)
      .then((workers) => {
        if (cancelled) return;
        const worker = workers.find(
          (item) =>
            (item.id === 'media_style_change' || item.id === 'media_restyle') &&
            (item.status === 'queued' || item.status === 'running'),
        );
        if (!worker) return;
        setMutation((current) =>
          current || {
            jobId: worker.id,
            targetMediaStyle: worker.targetMediaStyle || '',
            mode: worker.id === 'media_restyle' ? 'restyle' : 'free',
            imageCount: 0,
          },
        );
        setNotice(worker.message || 'A media-style change is already in progress.');
      })
      .catch(() => {
        // WorkerActivity owns the global queue error surface. This read only
        // reattaches the local style picker after navigation or refresh.
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  useEffect(() => {
    if (!projectId || !mutation) return undefined;
    let cancelled = false;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const [workers, nextState] = await Promise.all([
          WorkersAPI.getStatus(projectId),
          MediaStyleAPI.get(projectId),
        ]);
        if (cancelled) return;
        setState(nextState);
        const worker = workers.find((item) => item.id === mutation.jobId);
        if (worker?.status === 'complete') {
          await load();
          if (cancelled) return;
          const completedTarget = mutation.targetMediaStyle || nextState.mediaStyle;
          const styleName =
            MEDIA_STYLES.find((item) => item.id === completedTarget)?.name ||
            completedTarget ||
            'The new style';
          setMutation(null);
          setNotice(
            mutation.mode === 'restyle'
              ? `${styleName} conversion is complete.`
              : `${styleName} is now active.`,
          );
          return;
        }
        if (worker?.status === 'error' || worker?.status === 'paused') {
          setMutation(null);
          setNotice(null);
          setError(
            worker.execution?.displayMessage ||
              worker.message ||
              'The queued media-style change did not complete. Retry it when ready.',
          );
          return;
        }
        if (worker?.message) setNotice(worker.message);
      } catch {
        // A transient status read must not unlock a conflicting style choice.
        // Keep polling the durable job until a matching terminal state arrives.
      }
      if (!cancelled) timer = window.setTimeout(() => void poll(), 1500);
    };

    void poll();
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [load, mutation, projectId]);

  // The style the project renders in TODAY. media-style reads the graph, which
  // is what the renderer reads; the concept payload is the onboarding record
  // and can lag it after a change.
  const activeStyle = state?.mediaStyle || concept?.mediaStyle || '';
  const activeStyleName =
    MEDIA_STYLES.find((item) => item.id === activeStyle)?.name || activeStyle || 'Not set';
  const styleChangePending = busy || mutation != null;

  const pickStyle = useCallback(
    async (styleId: string) => {
      if (!projectId || styleId === activeStyle || styleChangePending) return;
      setError(null);
      setNotice(null);
      try {
        const quote = await MediaStyleAPI.quote(projectId, styleId);
        if (quote.mode === 'restyle') {
          // Only a paid change asks. A free swap or a branch restore is
          // reversible at no cost, so a dialog would be ceremony.
          const [wallet] = await Promise.all([getEconomyBalance()]);
          setBalance(wallet ? wallet.credits : null);
          setPending(quote);
          return;
        }
        await applyStyle(styleId);
      } catch (exc) {
        setError(exc instanceof Error ? exc.message : 'Could not read the style quote.');
      }
    },
    // applyStyle is defined below and stable for the life of the component.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [projectId, activeStyle, styleChangePending],
  );

  async function applyStyle(styleId: string) {
    setBusy(true);
    setError(null);
    try {
      const result = await MediaStyleAPI.set(projectId, styleId);
      setPending(null);
      if (result.unchanged || result.mode === 'noop') {
        setNotice(`${result.mediaStyle} is already the active media style.`);
      } else if (result.mutationPending && result.job?.id) {
        setMutation({
          jobId: result.job.id,
          targetMediaStyle: result.targetMediaStyle || result.mediaStyle,
          mode: result.mode,
          imageCount: result.imageCount,
        });
        setNotice(
          result.mode === 'restyle'
            ? `Queued ${result.imageCount} image(s) for ${result.mediaStyle}; dependent clips follow the converted frames.`
            : `Queued the switch to ${result.mediaStyle}. It will apply when the project worker owns the pipeline.`,
        );
      } else if (result.mode === 'restore') {
        setNotice(
          `Restored ${result.restoredCount ?? 0} image(s) from your earlier ${result.mediaStyle} render.`,
        );
      } else if (result.needsRestyleJob) {
        setNotice(
          `Converting ${result.imageCount} image(s) to ${result.mediaStyle}. Video re-renders from the new frames.`,
        );
      }
      if (!result.mutationPending) await load();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : 'The style change did not apply.');
    } finally {
      setBusy(false);
    }
  }

  if (!concept && !state) return null;

  const scopes = (concept?.projectScopes || []).map(scopeLabel).filter(Boolean);
  const insufficient =
    pending != null &&
    balance != null &&
    pending.affordabilityKnown === true &&
    typeof (pending.requiredHoldCredits ?? pending.totalCredits) === 'number' &&
    balance < (pending.requiredHoldCredits ?? pending.totalCredits ?? 0);

  return (
    <section className="outline-onboarding-summary" data-testid="onboarding-summary">
      <header className="outline-onboarding-head">
        <span className="outline-onboarding-kicker">Project setup</span>
        <button
          type="button"
          className="outline-onboarding-toggle"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
        >
          {expanded ? 'Hide' : 'Change style'}
        </button>
      </header>

      <dl className="outline-onboarding-fields">
        <div>
          <dt>Media style</dt>
          <dd data-testid="onboarding-summary-style">{activeStyleName}</dd>
        </div>
        {scopes.length > 0 ? (
          <div>
            <dt>Format</dt>
            <dd>{scopes.join(', ')}</dd>
          </div>
        ) : null}
        <div>
          <dt>Requested frames</dt>
          <dd>{budgetLabel(concept?.frameBudget)}</dd>
        </div>
        {concept?.creativityLevel ? (
          <div>
            <dt>Creativity</dt>
            <dd>{scopeLabel(concept.creativityLevel)}</dd>
          </div>
        ) : null}
        {concept?.expandPrompt ? (
          <div>
            <dt>Expand story</dt>
            <dd>On</dd>
          </div>
        ) : null}
        {concept?.genre ? (
          <div>
            <dt>Genre</dt>
            <dd>{concept.genre}</dd>
          </div>
        ) : null}
        {concept?.tone ? (
          <div>
            <dt>Tone</dt>
            <dd>{concept.tone}</dd>
          </div>
        ) : null}
        {projectDetails ? (
          <>
            {projectDetails.moments ? (
              <div><dt>Moments</dt><dd>{projectDetails.moments}</dd></div>
            ) : null}
            {/* Scenes are cut at the script wave; a zero before then is not a fact about the story. */}
            {projectDetails.scenes ? (
              <div><dt>Scenes</dt><dd>{projectDetails.scenes}</dd></div>
            ) : null}
            <div><dt>Cast</dt><dd>{projectDetails.cast}</dd></div>
            <div><dt>Locations</dt><dd>{projectDetails.locations}</dd></div>
            <div><dt>Props</dt><dd>{projectDetails.props}</dd></div>
            {projectDetails.duration ? (
              <div><dt>Duration</dt><dd>{projectDetails.duration}</dd></div>
            ) : null}
          </>
        ) : null}
      </dl>

      {expanded ? (
        <div className="outline-style-picker" data-testid="outline-style-picker">
          <p className="outline-style-picker-note">
            {state?.changeIsFree
              ? 'Nothing has rendered yet, so switching is free.'
              : `${state?.renderedStills ?? 0} image(s) and ${state?.renderedClips ?? 0} clip(s) are rendered in ${activeStyleName}. Switching archives them so you can switch back for free.`}
          </p>
          <div className="outline-style-grid">
            {MEDIA_STYLES.map((style) => {
              const isActive = style.id === activeStyle;
              const hasBranch = Boolean(
                state?.branches?.some((branch) => branch.mediaStyle === style.id),
              );
              return (
                <button
                  key={style.id}
                  type="button"
                  className={`outline-style-card${isActive ? ' is-active' : ''}`}
                  onClick={() => void pickStyle(style.id)}
                  disabled={styleChangePending || isActive}
                  title={style.description}
                  data-style-id={style.id}
                >
                  <span className="outline-style-card-name">{style.name}</span>
                  <span className="outline-style-card-model"><Sparkles size={11} aria-hidden="true" /> {style.videoProvider} · {style.videoModel}</span>
                  {isActive ? <Check size={12} aria-hidden="true" /> : null}
                  {!isActive && hasBranch ? (
                    <span className="outline-style-card-branch" title="Already rendered — switching back is free">
                      <RotateCcw size={11} aria-hidden="true" /> saved
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>
        </div>
      ) : null}

      {notice ? (
        <p
          className="outline-onboarding-notice"
          role="status"
          aria-busy={mutation ? 'true' : undefined}
        >
          {mutation ? <Loader2 size={13} className="spin" aria-hidden="true" /> : null}{' '}
          {notice}
        </p>
      ) : null}
      {error ? (
        <p className="outline-onboarding-error" role="alert">
          {error}
        </p>
      ) : null}

      {pending ? (
        <div className="outline-restyle-dialog-backdrop" role="presentation">
          <div
            className="outline-restyle-dialog"
            role="dialog"
            aria-modal="true"
            aria-label="Confirm media style change"
            data-testid="restyle-confirm"
          >
            <h3>Restyle this project?</h3>
            <p>
              Every rendered image is converted to{' '}
              <strong>
                {MEDIA_STYLES.find((item) => item.id === pending.mediaStyle)?.name ||
                  pending.mediaStyle}
              </strong>
              . Your current {pending.currentMediaStyle || 'media'} render is saved, so you can
              switch back to it later for free.
            </p>
            <ul className="outline-restyle-lines">
              <li>
                <span>{pending.imageCount} images restyled</span>
                <strong data-testid="restyle-credits">{pending.restyleCredits} CR</strong>
              </li>
              {pending.clipCount > 0 ? (
                <li>
                  {/* Video cannot be converted, only re-made. Said plainly here
                      because it is the expensive half and it is not included in
                      the credit figure above. */}
                  <span>{pending.clipCount} clip(s) re-rendered from the new frames</span>
                  <strong>
                    {pending.affordabilityKnown && typeof pending.clipCredits === 'number'
                      ? `${pending.clipCredits} CR`
                      : 'checked when queued'}
                  </strong>
                </li>
              ) : null}
              {pending.affordabilityKnown && typeof pending.totalCredits === 'number' ? (
                <li>
                  <span>Estimated charge for this change</span>
                  <strong data-testid="restyle-total-credits">{pending.totalCredits} CR</strong>
                </li>
              ) : null}
              {pending.affordabilityKnown &&
              typeof pending.requiredHoldCredits === 'number' ? (
                <li>
                  <span>Balance required to start (unused reserve is refunded)</span>
                  <strong data-testid="restyle-required-hold">
                    {pending.requiredHoldCredits} CR
                  </strong>
                </li>
              ) : null}
            </ul>
            {insufficient ? (
              <p className="outline-restyle-short" role="alert">
                Your balance is {balance} CR —{' '}
                {(pending.requiredHoldCredits ?? pending.totalCredits ?? 0) -
                  (balance ?? 0)}{' '}
                short.
              </p>
            ) : pending.affordabilityKnown === false ? (
              <p className="outline-style-picker-note" role="status">
                The current package plan is still settling. Your exact balance is checked before
                anything is queued or charged.
              </p>
            ) : null}
            <div className="outline-restyle-actions">
              <button type="button" onClick={() => setPending(null)} disabled={styleChangePending}>
                Cancel
              </button>
              <button
                type="button"
                className="is-primary"
                onClick={() => void applyStyle(pending.mediaStyle)}
                disabled={styleChangePending || insufficient}
              >
                {busy ? <Loader2 size={13} className="spin" aria-hidden="true" /> : null}
                {busy ? 'Starting…' : 'Restyle'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}

export default OnboardingSummary;
