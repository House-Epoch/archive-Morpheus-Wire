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
      ask: text => app.sendMessage({ role: 'user', content: [{ type: 'text', text }] }),
      remember: state => app.updateModelContext({ content: [{ type: 'text', text: state.summary }], structuredContent: state }),
      display: mode => app.requestDisplayMode({ mode }),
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
  const context = () => contextOf({ displayMode: openai.displayMode, theme: openai.theme });
  window.addEventListener('openai:set_globals', () => { onContext(context()); deliver(); });
  onContext(context());
  deliver();
  return {
    kind: 'chatgpt',
    call: async (name, args) => {
      const r = await openai.callTool(name, args);
      return { ...r, _meta: r?._meta || r?.meta || {} };
    },
    ask: text => openai.sendFollowUpMessage({ prompt: text }),
    // No model-context call here; widget state is what ChatGPT reads back on the next turn.
    remember: state => openai.setWidgetState?.(state),
    display: mode => openai.requestDisplayMode?.({ mode }),
  };
}

const contextOf = ctx => ({
  displayMode: ctx?.displayMode || 'inline',
  available: ctx?.availableDisplayModes || ['inline', 'fullscreen'],
  theme: ctx?.theme || 'dark',
});

export const payloadOf = result => result?._meta?.['mw/payload'] ?? result?.structuredContent ?? null;
export const viewOf = result => result?._meta?.['mw/view'] || {};
// structuredContent alone is the compact summary (arrays become counts): the app then asks for the full result.
export const isCompact = payload => Boolean(payload && ((payload.project && !Array.isArray(payload.graph?.nodes)) || typeof payload.projects === 'number'));
