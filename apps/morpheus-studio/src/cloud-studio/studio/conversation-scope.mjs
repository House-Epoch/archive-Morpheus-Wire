/** Build a project and conversation scoped API URL. */
export function conversationUrl(path, project, conversationId) {
  const query = new URLSearchParams({ project, conversation_id: conversationId });
  return `${path}?${query.toString()}`;
}

/** Put conversation scope on every chat request body. */
export function conversationBody(project, conversationId, fields = {}) {
  return { ...fields, project, conversation_id: conversationId };
}

/** Mark a selected conversation and return the generation that owns its async work. */
export function beginConversationScope(scopeRef, project, conversationId) {
  const generation = (scopeRef.current?.generation ?? 0) + 1;
  scopeRef.current = { project, conversationId, generation };
  return generation;
}

/** Ignore responses and stream events after the room has switched conversations. */
export function isCurrentConversationScope(scopeRef, project, conversationId, generation) {
  const current = scopeRef.current;
  return !!current && current.project === project && current.conversationId === conversationId && current.generation === generation;
}

/** Only the absent conversation route permits the legacy single-transcript fallback. */
export function isUnsupportedConversationsEndpoint(error) {
  if (!error || typeof error !== 'object') return false;
  const value = error;
  if (value.status === 404 || value.statusCode === 404 || value.status_code === 404) return true;
  const code = typeof value.code === 'string' ? value.code.toLowerCase() : '';
  if (['not_found', 'route_not_found', 'unsupported_route', 'unsupported_endpoint'].includes(code)) return true;
  const message = typeof value.message === 'string' ? value.message.toLowerCase() : '';
  return /(?:^|\D)404(?:\D|$)/.test(message) || /unsupported (?:route|endpoint)/.test(message);
}
