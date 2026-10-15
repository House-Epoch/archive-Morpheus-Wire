import { App } from '@modelcontextprotocol/ext-apps';

// One interface over both inline-app hosts:
//  - ChatGPT (Apps SDK, text/html+skybridge): window.openai, results in toolOutput / toolResponseMetadata.
//  - MCP Apps hosts such as Claude (text/html;profile=mcp-app): JSON-RPC over postMessage through App.
// Tool results carry the workspace payload in _meta['mw/payload'], which hosts give to the app, not the model.
export async function connectHost(onResult) {
  const openai = window.openai;
  if (openai) {
    const current = () => (openai.toolOutput || openai.toolResponseMetadata ? { structuredContent: openai.toolOutput, _meta: openai.toolResponseMetadata || {} } : null);
    window.addEventListener('openai:set_globals', () => { const r = current(); if (r) onResult(r); });
    const first = current();
    if (first) onResult(first);
    return {
      kind: 'chatgpt',
      theme: () => openai.theme || 'dark',
      call: async (name, args) => {
        const r = await openai.callTool(name, args);
        return { ...r, _meta: r?._meta || r?.meta || {} };
      },
      ask: text => openai.sendFollowUpMessage({ prompt: text }),
      // ChatGPT has no model-context call; widget state is what it reads back on the next turn.
      remember: state => openai.setWidgetState?.(state),
      fullscreen: () => openai.requestDisplayMode?.({ mode: 'fullscreen' }),
    };
  }
  const app = new App({ name: 'Morpheus Wire', version: '0.4.0' }, {});
  app.ontoolresult = result => onResult(result);
  await app.connect();
  return {
    kind: 'mcp-app',
    theme: () => app.getHostContext()?.theme || 'dark',
    call: (name, args) => app.callServerTool({ name, arguments: args }),
    ask: text => app.sendMessage({ role: 'user', content: [{ type: 'text', text }] }),
    remember: state => app.updateModelContext({ content: [{ type: 'text', text: state.summary }], structuredContent: state }),
    fullscreen: () => app.requestDisplayMode({ mode: 'fullscreen' }),
  };
}

export const payloadOf = result => result?._meta?.['mw/payload'] ?? result?.structuredContent ?? null;
export const viewOf = result => result?._meta?.['mw/view'] || {};
