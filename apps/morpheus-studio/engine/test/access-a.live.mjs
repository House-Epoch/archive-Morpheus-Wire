// ACCESS POINT A (live): an outside MCP app uses a project through the config the app hands out (GET /api/projects/:id/mcp-config).
// A plain MCP client (no model) launches both servers from that JSON exactly as Claude Desktop / any MCP host would,
// lists the tools and calls real ones against the real project. While the engine has the project open, the stdio servers
// forward to it (one writer).   node engine/test/access-a.live.mjs <projectId> [engine=http://127.0.0.1:7700]
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const [projectId, engineUrl = 'http://127.0.0.1:7700'] = process.argv.slice(2);
const results = [];
const check = (name, ok, detail) => { results.push({ name, ok: Boolean(ok) }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail !== undefined ? '  ' + JSON.stringify(detail).slice(0, 300) : '')); };

const cfg = await (await fetch(`${engineUrl}/api/projects/${projectId}/mcp-config`)).json();
check('app hands out an MCP config with both servers', cfg.mcpServers?.['story-atom'] && cfg.mcpServers?.['morpheus-wire'], Object.keys(cfg.mcpServers || {}));

const text = r => (r.content || []).map(c => c.text || '').join('\n');
for (const [name, spec] of Object.entries(cfg.mcpServers)) {
  const client = new Client({ name: 'outside-mcp-app', version: '1.0.0' });
  await client.connect(new StdioClientTransport({ command: spec.command, args: spec.args, env: { ...process.env, ...spec.env }, stderr: 'ignore' }));
  const tools = (await client.listTools()).tools.map(t => t.name);
  check(`${name}: tools listed`, tools.length > 5, tools.length);
  if (name === 'story-atom') {
    const list = await client.callTool({ name: 'story_atom_projects', arguments: { action: 'list' } });
    const ids = (list.structuredContent?.projects || []).map(p => p.project_id);
    check('story-atom: sees the project', ids.length === 1, ids);
    const overview = await client.callTool({ name: 'story_atom_projects', arguments: { action: 'open', project_id: ids[0] } });
    check('story-atom: real overview of the graph', /time_points|nodes/.test(text(overview)), text(overview).slice(0, 200));
  } else {
    const prof = await client.callTool({ name: 'get_profile', arguments: {} });
    check('morpheus-wire: answers as the local person', !prof.isError, text(prof).slice(0, 120));
  }
  await client.close();
}
const failed = results.filter(r => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} passed`);
process.exit(failed ? 1 : 0);
