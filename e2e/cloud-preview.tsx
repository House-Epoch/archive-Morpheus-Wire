// Gateway layout fixture only. Real OAuth integration is covered by runtime_gateway.test.mjs.
import { createRoot } from 'react-dom/client';
import '../src/styles.css';
import { CloudConnectors } from '../src/CloudConnectors';
import { Consent } from '../src/Consent';

const home = window.location.origin;
const services = {
  authorizationOrigin: home,
  story_atom: { name: 'Story Atom', pluginOrigin: 'https://story.test', mcpUrl: 'https://story.test/mcp' },
  morpheus_wire: { name: 'Morpheus Wire', pluginOrigin: 'https://media.test', mcpUrl: 'https://media.test/mcp' },
};
window.fetch = (async (input: RequestInfo | URL) => {
  const path = String(input);
  if (path === '/oauth/connections') return Response.json({ connections: [] });
  if (path.startsWith('/oauth/requests/')) return Response.json({ client_name: 'ChatGPT', scopes: ['projects:read', 'projects:write', 'media:read', 'media:write'], redirect_host: 'chatgpt.com', prior_approval: false, issuer: home });
  return Response.json({ error: 'Layout preview does not authorize connections.' }, { status: 400 });
}) as typeof fetch;
const consent = new URLSearchParams(window.location.search).get('view') === 'consent';
createRoot(document.getElementById('root')!).render(<main className="splash is-compact is-xwide">
  <h1 className="splash-name"><span>MORPHEUS</span><em>WIRE</em></h1>
  <div className="splash-body">{consent
    ? <Consent services={services} token="credential_fixture" request={'authorization_request_' + 'a'.repeat(64)} service={home} canGrant />
    : <CloudConnectors services={services} token="credential_fixture" />}</div>
</main>);
