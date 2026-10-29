const EXPLORE_ID = /^ex_[0-9a-f]{12}$/;

/** Acknowledge only a decoded image with an authenticated, canonical owner/project/node scope. */
export async function acknowledgeExplorePresentation({ explorationId, token, project, nodeId, conversationId, naturalWidth, fetchImpl = fetch, signal }) {
  if (!Number.isFinite(naturalWidth) || naturalWidth <= 0) return null;
  if (typeof token !== 'string' || !token || typeof project !== 'string' || !project.trim() || typeof nodeId !== 'string' || !nodeId.trim()) return null;
  if (conversationId !== undefined && (typeof conversationId !== 'string' || !conversationId.trim())) return null;
  if (typeof explorationId !== 'string' || !EXPLORE_ID.test(explorationId)) return null;

  const response = await fetchImpl(`/studio-api/explore/${encodeURIComponent(explorationId)}/presented`, {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    cache: 'no-store',
    body: JSON.stringify({ project, node_id: nodeId, ...(conversationId ? { conversation_id: conversationId } : {}) }),
    signal,
  });
  const body = await response.json().catch(() => null);
  if (!response.ok || body?.ok !== true || typeof body.presentation_id !== 'string' || !body.presentation_id.trim()) {
    throw new Error('explore_presentation_failed');
  }
  return body;
}


// Mirrors an effect setup/cleanup pair, including React StrictMode's replay.
export function activatePresentationLifetime(activeRef, acknowledgementRef) {
  activeRef.current = true;
  return () => {
    activeRef.current = false;
    acknowledgementRef.current?.abort();
  };
}


/** Records only a successful onLoad and binds it to the exact request and display scope. */
export function recordSuccessfulExploreLoad({ presentationKey, requestKey, src, naturalWidth }) {
  if (typeof presentationKey !== 'string' || !presentationKey || typeof requestKey !== 'string' || !requestKey || typeof src !== 'string' || !src || !Number.isFinite(naturalWidth) || naturalWidth <= 0) return null;
  return { presentationKey, requestKey, src };
}

/** A retry may reuse a prior onLoad only while every identity and decoded-image check still matches. */
export function matchesSuccessfulExploreLoad(evidence, current, naturalWidth) {
  return !!evidence && Number.isFinite(naturalWidth) && naturalWidth > 0 &&
    evidence.presentationKey === current.presentationKey &&
    evidence.requestKey === current.requestKey && evidence.src === current.src;
}
