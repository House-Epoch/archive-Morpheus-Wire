import { App } from '@modelcontextprotocol/ext-apps';

// One interface over the inline-app hosts:
//  - MCP Apps (text/html;profile=mcp-app): ChatGPT's current Apps SDK and Claude. JSON-RPC over postMessage through App.
//  - window.openai only: hosts still on the older Skybridge globals. Used when no MCP Apps host answers.
// Tool results carry the workspace payload in _meta['mw/payload'], which hosts give to the app, not the model.
// onContext receives { displayMode, available, theme } whenever the host reports a change.
export async function connectHost(onResult, onContext) {
  const openai = window.openai;
  const app = new App({ name: 'Morpheus Wire', version: '0.5.0' }, {});
  app.ontoolresult = result => onResult(result);
  app.onhostcontextchanged = () => onContext(contextOf(app.getHostContext()));
  const answered = await Promise.race([
    app.connect().then(() => true, () => false),
    new Promise(resolve => setTimeout(() => resolve(false), openai ? 2500 : 10000)),
  ]);
  if (answered) {
    onContext(contextOf(app.getHostContext()));
    return {
      kind: 'mcp-app',
      call: (name, args) => app.callServerTool({ name, arguments: args }),
      // The selection (morpheus.selection/v1) becomes model context; it is never written to the server.
      select: payload => app.updateModelContext({ content: [{ type: 'text', text: payload.summary }], structuredContent: payload }),
      display: mode => app.requestDisplayMode({ mode }),
      // A message in the chat as if the person typed it (Undo asks the chat to restore a graph revision).
      message: text => app.sendMessage({ role: 'user', content: [{ type: 'text', text }] }),
    };
  }
  if (!openai) throw Error('No host answered. Open Morpheus Wire from ChatGPT or Claude.');
  // set_globals fires for every global (display mode, theme…); pass a tool result on only when it is a new one.
  let seen = {};
  const deliver = () => {
    const out = openai.toolOutput, meta = openai.toolResponseMetadata;
    if ((!out && !meta) || (out === seen.out && meta === seen.meta)) return;
    seen = { out, meta };
    onResult({ structuredContent: out, _meta: meta || {} });
  };
  const context = () => contextOf({ displayMode: openai.displayMode, theme: openai.theme, safeAreaInsets: openai.safeArea?.insets });
  window.addEventListener('openai:set_globals', () => { onContext(context()); deliver(); });
  onContext(context());
  deliver();
  return {
    kind: 'chatgpt',
    call: async (name, args) => {
      const r = await openai.callTool(name, args);
      return { ...r, _meta: r?._meta || r?.meta || {} };
    },
    // No model-context call here; widget state is what ChatGPT reads back on the next turn.
    select: payload => openai.setWidgetState?.(payload),
    display: mode => openai.requestDisplayMode?.({ mode }),
    message: text => openai.sendFollowUpMessage?.({ prompt: text }),
  };
}

const contextOf = ctx => ({
  displayMode: ctx?.displayMode || 'inline',
  available: ctx?.availableDisplayModes || ['inline', 'fullscreen'],
  theme: ctx?.theme || 'dark',
  // Room the host's own controls take over the app (ChatGPT's composer floats over its full-page view).
  insets: ctx?.safeAreaInsets || { top: 0, right: 0, bottom: 0, left: 0 },
});

export const payloadOf = result => result?._meta?.['mw/payload'] ?? result?.structuredContent ?? null;
export const viewOf = result => result?._meta?.['mw/view'] || {};
// Signed preview URLs: _meta['mw/previews'] in the contracts, _meta.previews in today's core.
export const previewsOf = result => result?._meta?.['mw/previews'] || result?._meta?.previews || null;
// structuredContent alone is the compact summary (the morpheus.llm_digest/v1 the model reads, or older counts):
// the app then asks for the full result.
export const isCompact = payload => Boolean(payload && (payload.kind === 'morpheus.llm_digest/v1'
  || (payload.project && !Array.isArray(payload.graph?.nodes)) || typeof payload.projects === 'number'
  // The compact project list is [{ id, name }]; the full one carries revisions.
  || (Array.isArray(payload.projects) && payload.projects.length > 0 && payload.projects.every(p => p.revision === undefined))));
