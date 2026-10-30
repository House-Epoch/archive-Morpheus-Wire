import { useEffect, useRef, useState, type SyntheticEvent } from 'react';
import { StateBadge } from './ChatMessage';
import { acknowledgeExplorePresentation, activatePresentationLifetime, recordSuccessfulExploreLoad, matchesSuccessfulExploreLoad } from './explore-presentation.mjs';

/** The chat sends only the id and the label; the image address is built here, never written into the chat. */
export type ExploreImage = { id: string; label: string };

const exploreUrl = (id: string, conversationId?: string) => '/studio-api/explore/' + encodeURIComponent(id)
  + (conversationId ? '?conversation_id=' + encodeURIComponent(conversationId) : '');
type AckState = { key: string; status: 'pending' | 'shown' | 'failed' };
type LoadEvidence = { presentationKey: string; requestKey: string; src: string };

/** Loads one explore image with the person's token; the blob URL is released when the card goes away. */
function ExploreTile({ token, image, project, nodeId, conversationId, showCaption = true }: { token: string; image: ExploreImage; project?: string; nodeId?: string; conversationId?: string; showCaption?: boolean }) {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<{ key: string; url: string } | null>(null);
  const [failedKey, setFailedKey] = useState('');
  const [ackState, setAckState] = useState<AckState | null>(null);
  const imageRef = useRef<HTMLImageElement | null>(null);
  const loadedEvidence = useRef<LoadEvidence | null>(null);
  const active = useRef(true);
  const currentScope = useRef('');
  const sent = useRef(new Set<string>());
  const acknowledgement = useRef<AbortController | null>(null);
  const acknowledgementScope = useRef('');
  const requestKey = JSON.stringify([token, image.id, conversationId ?? '', attempt]);
  const presentationKey = JSON.stringify([token, project ?? '', conversationId ?? '', nodeId ?? '', image.id]);
  currentScope.current = presentationKey;
  const src = loaded?.key === requestKey ? loaded.url : '';
  const failed = failedKey === requestKey;
  const visibleAck = ackState?.key === presentationKey ? ackState.status : null;
  const currentLoad = { presentationKey, requestKey, src };
  if (loadedEvidence.current && !matchesSuccessfulExploreLoad(loadedEvidence.current, currentLoad, imageRef.current?.naturalWidth ?? 0)) loadedEvidence.current = null;

  useEffect(() => {
    const controller = new AbortController();
    let url = '', live = true;
    fetch(exploreUrl(image.id, conversationId), { headers: { Authorization: 'Bearer ' + token }, cache: 'no-store', signal: controller.signal })
      .then(r => { if (!r.ok) throw Error('file'); return r.blob(); })
      .then(blob => {
        if (!blob.type.startsWith('image/')) throw Error('image');
        const nextUrl = URL.createObjectURL(blob);
        if (live) { url = nextUrl; setLoaded({ key: requestKey, url }); }
        else URL.revokeObjectURL(nextUrl);
      })
      .catch(error => { if (live && error?.name !== 'AbortError') setFailedKey(requestKey); });
    return () => { live = false; controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [token, image.id, requestKey]);

  useEffect(() => activatePresentationLifetime(active, acknowledgement), []);

  useEffect(() => () => {
    if (acknowledgementScope.current === presentationKey && acknowledgement.current) {
      acknowledgement.current.abort();
      acknowledgement.current = null;
      acknowledgementScope.current = '';
      sent.current.delete(presentationKey);
    }
  }, [presentationKey, requestKey]);

  const acknowledgeLoadedImage = (evidence: LoadEvidence, naturalWidth: number) => {
    if (!active.current || currentScope.current !== presentationKey || !matchesSuccessfulExploreLoad(evidence, { presentationKey, requestKey, src }, naturalWidth)) return;
    if (!token || !project?.trim() || !nodeId?.trim() || !conversationId?.trim() || sent.current.has(presentationKey)) return;
    sent.current.add(presentationKey);
    const controller = new AbortController();
    acknowledgement.current?.abort();
    acknowledgement.current = controller;
    acknowledgementScope.current = presentationKey;
    setAckState({ key: presentationKey, status: 'pending' });
    const presentationInput = {
      explorationId: image.id, token, project, nodeId, conversationId, naturalWidth, signal: controller.signal,
    };
    void acknowledgeExplorePresentation(presentationInput).then(receipt => {
      if (controller.signal.aborted || !active.current || currentScope.current !== presentationKey) return;
      if (!receipt) {
        sent.current.delete(presentationKey);
        setAckState({ key: presentationKey, status: 'failed' });
        return;
      }
      setAckState({ key: presentationKey, status: 'shown' });
    }).catch(() => {
      if (controller.signal.aborted || !active.current || currentScope.current !== presentationKey) return;
      sent.current.delete(presentationKey);
      setAckState({ key: presentationKey, status: 'failed' });
    }).finally(() => {
      if (acknowledgement.current === controller) {
        acknowledgement.current = null;
        acknowledgementScope.current = '';
      }
    });
  };

  const imageLoaded = (event: SyntheticEvent<HTMLImageElement>) => {
    const element = event.currentTarget;
    const evidence = recordSuccessfulExploreLoad({ presentationKey, requestKey, src, naturalWidth: element.naturalWidth });
    if (!evidence || element.src !== src) return;
    loadedEvidence.current = evidence;
    acknowledgeLoadedImage(evidence, element.naturalWidth);
  };

  const retryPresentationConfirmation = () => {
    const evidence = loadedEvidence.current;
    const element = imageRef.current;
    if (!evidence || !element || element.src !== src || !matchesSuccessfulExploreLoad(evidence, { presentationKey, requestKey, src }, element.naturalWidth)) return;
    acknowledgeLoadedImage(evidence, element.naturalWidth);
  };

  const imageFailed = (event: SyntheticEvent<HTMLImageElement>) => {
    if (event.currentTarget.src !== src) return;
    loadedEvidence.current = null;
    if (src) URL.revokeObjectURL(src);
    setLoaded(null);
    setFailedKey(requestKey);
  };

  return (
    <figure data-testid="explore-image" aria-busy={!src && !failed} style={{ margin: 0, minWidth: 0 }}>
      {src ? <img ref={imageRef} src={src} alt={image.label} onLoad={imageLoaded} onError={imageFailed} style={{ width: '100%', height: 'auto', display: 'block', borderRadius: 8 }} /> : failed
        ? <div role="alert" style={{ minHeight: 96, display: 'grid', placeContent: 'center', justifyItems: 'center', gap: 8, padding: 12, borderRadius: 8, background: 'rgba(170, 186, 230, 0.08)', textAlign: 'center' }}>
          <span>This example couldn’t load.</span>
          <button type="button" className="cc-btn-quiet" onClick={() => setAttempt(n => n + 1)}>Retry loading example</button>
        </div>
        : <div role="status" aria-live="polite" style={{ aspectRatio: '1 / 1', display: 'grid', placeContent: 'center', borderRadius: 8, background: 'rgba(170, 186, 230, 0.08)' }}>Loading example…</div>}
      {src && visibleAck === 'pending' ? <small role="status" aria-live="polite">Confirming this example was displayed…</small> : null}
      {src && visibleAck === 'shown' ? <small role="status">Display confirmed.</small> : null}
      {src && visibleAck === 'failed' ? <div role="alert"><span>Couldn’t confirm this example was displayed.</span> <button type="button" className="cc-btn-quiet" onClick={retryPresentationConfirmation}>Retry display confirmation</button></div> : null}
      {showCaption ? <figcaption style={{ marginTop: 6, fontSize: 13, lineHeight: 1.4 }}>{image.label}</figcaption> : null}
    </figure>
  );
}

/** The press on a card, and what it became: the stamp is read back from the chat after a reload (card-decision.mjs). */
export type CardDecision = 'approve' | 'reject';
type Step = 'idle' | 'saving' | 'approved' | 'asking' | 'sending' | 'rejected';
// Morpheus Wire's table price for one cast_edit (Nano Banana 2.1 at 1k), the cost a character picture change shows before its press.
const CAST_EDIT_CREDITS = 1.5;

/**
 * Style reference (6 images; Approve saves them as the 16:9 style reference sheet) or one suggested picture named for the character,
 * place or prop (Approve saves it on their card). Approve writes to the story at once, with no chat turn; Not this asks what to change.
 */
export function ExploreCard({
  token,
  images,
  project,
  nodeId,
  nodeName,
  exploreType,
  conversationId,
  decided = null,
  onApprove,
  onReject,
}: {
  token: string;
  images: ExploreImage[];
  project?: string;
  nodeId?: string;
  nodeName?: string;
  exploreType?: string;
  conversationId?: string;
  decided?: CardDecision | null;
  onApprove?: (shown: ExploreImage[]) => Promise<void>;
  onReject?: (shown: ExploreImage[], change: string | null) => Promise<void>;
}) {
  const [step, setStep] = useState<Step>('idle');
  const [change, setChange] = useState('');
  const [error, setError] = useState('');
  const cleanName = typeof nodeName === 'string' && nodeName.trim() && nodeName.trim().toLowerCase() !== 'the story look' ? nodeName.trim() : '';
  const isStyle = exploreType === 'style' || (!cleanName && images.length >= 6);
  const shown = isStyle ? images.slice(0, 6) : images.slice(0, 1);
  const headerTitle = isStyle ? 'Style reference' : (cleanName || shown[0]?.label || 'Suggested look');
  const gridCols = isStyle ? 'repeat(3, minmax(0, 1fr))' : 'minmax(0, 1fr)';
  // A change to a character's picture is a paid edit on the person's own Higgsfield account (Nik 2026-10-30, option A): the button
  // says so before the press, and the press is the approval.
  const paidEdit = exploreType === 'cast';
  // The stamp the chat holds wins over this page's own step (a press made on another device, or before a reload).
  const shownStep: Step = decided === 'approve' ? 'approved' : decided === 'reject' && step !== 'sending' ? 'rejected' : step;
  const what = isStyle ? 'these six as the look of your story' : `this as ${cleanName || 'the'}${cleanName ? '’s' : ''} picture`;
  const badge = shownStep === 'approved' ? <StateBadge tone="mint" label="Approved" />
    : shownStep === 'rejected' ? <StateBadge tone="muted" label="Change asked" />
    : onApprove ? <StateBadge tone="amber" label="Needs your OK" /> : null;

  const approve = async () => {
    if (!onApprove) return;
    setError(''); setStep('saving');
    try { await onApprove(shown); setStep('approved'); }
    catch { setStep('idle'); setError('Couldn’t save. Nothing changed; try again.'); }
  };
  const reject = async (fresh: boolean) => {
    if (!onReject) return;
    const words = fresh ? null : change.trim();
    if (!fresh && !words) return;
    setError(''); setStep('sending');
    try { await onReject(shown, words); setStep('rejected'); }
    catch { setStep('asking'); setError('Couldn’t send. Try again.'); }
  };

  return (
    <div className="st-approve st-image-card" data-testid="explore-card" data-decision={shownStep}>
      <div className="st-card-head"><strong>{headerTitle}</strong>{badge}</div>
      <div style={{ display: 'grid', gridTemplateColumns: gridCols, gap: 10, marginTop: 8 }}>
        {shown.map(img => (
          <ExploreTile
            key={img.id}
            token={token}
            image={img}
            project={project}
            nodeId={nodeId}
            conversationId={conversationId}
            showCaption={isStyle || (Boolean(img.label) && img.label.trim().toLowerCase() !== headerTitle.trim().toLowerCase())}
          />
        ))}
      </div>
      {!onApprove ? <small className="st-image-caption">Example only</small>
        : shownStep === 'approved' ? <p className="st-card-done" role="status" data-testid="explore-approved">✓ Saved to your story{isStyle ? ' as the style reference sheet.' : '.'}</p>
        : shownStep === 'rejected' ? <p className="st-card-done is-neutral" role="status" data-testid="explore-rejected">Not used. Your change went to Morpheus.</p>
        : shownStep === 'asking' || shownStep === 'sending' ? (
          <form className="st-card-ask" onSubmit={e => { e.preventDefault(); void reject(false); }}>
            <label htmlFor={'chg-' + shown[0]?.id}>What should change?</label>
            <textarea id={'chg-' + shown[0]?.id} data-testid="explore-change" rows={2} maxLength={500} value={change} autoFocus
              placeholder={isStyle ? 'e.g. warmer light, less grain' : 'e.g. shorter hair, a green coat'} onChange={e => setChange(e.target.value)} disabled={shownStep === 'sending'} />
            <div className="st-card-row">
              <button type="submit" className="splash-button" data-testid="explore-send-change" disabled={!change.trim() || shownStep === 'sending'}>{shownStep === 'sending' ? 'Sending…' : paidEdit ? `Make this change · ${CAST_EDIT_CREDITS} credits` : 'Make this change'}</button>
              <button type="button" className="cc-btn-quiet" data-testid="explore-fresh" disabled={shownStep === 'sending'} onClick={() => void reject(true)}>New image instead</button>
              <button type="button" className="cc-btn-quiet" disabled={shownStep === 'sending'} onClick={() => { setStep('idle'); setError(''); }}>Back</button>
            </div>
            {paidEdit ? <small className="st-image-caption" data-testid="explore-edit-cost">The change runs on your Higgsfield account ({CAST_EDIT_CREDITS} credits). A new image instead is free.</small> : null}
          </form>
        ) : (
          <div className="st-card-row">
            <button type="button" className="splash-button" data-testid="explore-yes" disabled={shownStep === 'saving'} onClick={() => void approve()}>{shownStep === 'saving' ? 'Saving…' : '✓ Approve'}</button>
            <button type="button" className="cc-btn-quiet" data-testid="explore-no" disabled={shownStep === 'saving'} onClick={() => { setStep('asking'); setError(''); }}>✕ Not this</button>
            <small className="st-image-caption">Approve saves {what}.</small>
          </div>
        )}
      {error ? <p role="alert" className="st-card-error">{error}</p> : null}
    </div>
  );
}
