// Verbatim copy of answerOf from studio/pregraph.mjs at 8b8d83f (b1-restore). Copied because the current pregraph.mjs
// changed this function; the legacy binding imports this copy so its parsing is unchanged.

export function answerOf(text) {
  const body = text.replace(/<think>[\s\S]*?<\/think>/g, '').replace(/```(?:json)?/g, '');
  // The first complete object: a reply can carry text or a second object after it.
  const start = body.indexOf('{');
  if (start < 0) throw new Error('no JSON object in the reply');
  let depth = 0, quoted = false, escaped = false;
  for (let i = start; i < body.length; i++) {
    const c = body[i];
    if (quoted) { if (escaped) escaped = false; else if (c === '\\') escaped = true; else if (c === '"') quoted = false; continue; }
    if (c === '"') quoted = true;
    else if (c === '{') depth++;
    else if (c === '}' && --depth === 0) return JSON.parse(body.slice(start, i + 1));
  }
  throw new Error('the JSON object in the reply is not closed');
}
