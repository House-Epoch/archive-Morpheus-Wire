import { useEffect, useRef, useState, type SyntheticEvent } from 'react';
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

/** Style reference (6 images -> 16:9 sheet on Yes) or single suggested identity image (1 image named for the character/place/prop). */
export function ExploreCard({
  token,
  images,
  project,
  nodeId,
  nodeName,
  exploreType,
  conversationId,
  busy = false,
  onDecision,
}: {
  token: string;
  images: ExploreImage[];
  project?: string;
  nodeId?: string;
  nodeName?: string;
  exploreType?: string;
  conversationId?: string;
  busy?: boolean;
  onDecision?: (decision: 'yes' | 'no', shown: ExploreImage[]) => void;
}) {
  const [decided, setDecided] = useState<'yes' | 'no' | null>(null);
  const cleanName = typeof nodeName === 'string' && nodeName.trim() && nodeName.trim().toLowerCase() !== 'the story look' ? nodeName.trim() : '';
  const isStyle = exploreType === 'style' || (!cleanName && images.length >= 6);
  const shown = isStyle ? images.slice(0, 6) : images.slice(0, 1);
  const headerTitle = isStyle ? 'Style reference' : (cleanName || shown[0]?.label || 'Suggested look');
  const gridCols = isStyle ? 'repeat(3, minmax(0, 1fr))' : 'minmax(0, 1fr)';
  return (
    <div className="st-approve st-image-card" data-testid="explore-card">
      <div className="st-card-head"><strong>{headerTitle}</strong></div>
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
      {onDecision ? (
        <div className="st-approve-actions" style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="cc-btn-accent"
            data-testid="explore-yes"
            disabled={busy || decided !== null}
            onClick={() => { setDecided('yes'); onDecision('yes', shown); }}
          >
            {decided === 'yes' ? (isStyle ? 'Approved — Stitching 16:9 sheet…' : 'Approved') : 'Yes'}
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="explore-no"
            disabled={busy || decided !== null}
            onClick={() => { setDecided('no'); onDecision('no', shown); }}
          >
            {decided === 'no' ? 'Declined' : 'No'}
          </button>
          <small className="st-image-caption" style={{ marginLeft: 'auto' }}>
            {isStyle ? 'Yes stitches all 6 into the 16:9 Style Reference Sheet' : 'Single preview — 4-panel sheet builds after approval'}
          </small>
        </div>
      ) : (
        <small className="st-image-caption">Example only</small>
      )}
    </div>
  );
}
