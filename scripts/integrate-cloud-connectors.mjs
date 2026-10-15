import fs from 'node:fs';
import path from 'node:path';
const root=path.resolve(import.meta.dirname,'..');
function patch(file,before,after){const p=path.join(root,file),text=fs.readFileSync(p,'utf8');if(!text.includes(before))throw Error('Patch anchor missing: '+file);fs.writeFileSync(p,text.replace(before,after));}
patch('src/config.ts',"  chatgpt?: { mcpUrl: string; installUrl: string | null; pluginOrigin: string };","  chatgpt?: { mcpUrl: string; installUrl: string | null; pluginOrigin: string };\n  cloud?: { mcpUrl: string; installUrl: string | null; pluginOrigin: string } | null;");
patch('server.mjs','    chatgpt: chatgptConfig(env),','    chatgpt: chatgptConfig(env),\n    cloud: env.MORPHEUS_CLOUD_ORIGIN ? chatgptConfig({CHATGPT_PLUGIN_ORIGIN:env.MORPHEUS_CLOUD_ORIGIN}) : null,');
patch('src/App.tsx',"import { ChatGPTConnect } from './ChatGPTConnect';","import { ChatGPTConnect } from './ChatGPTConnect';\nimport { CloudConnectors } from './CloudConnectors';");
patch('src/App.tsx',"        {config.chatgpt ? <button type=\"button\" onClick={() => go('chatgpt')}>Install in ChatGPT</button> : null}","        {config.cloud ? <button type=\"button\" className=\"cloud-pulse\" onClick={() => go('connectors')} data-testid=\"nav-cloud-connectors\">Connect your AI</button> : null}\n        {config.chatgpt ? <button type=\"button\" onClick={() => go('chatgpt')}>Earlier ChatGPT plugin</button> : null}");
patch('src/App.tsx',"  if (route.split('?')[0] === 'chatgpt'",`  if (route.split('?')[0] === 'connectors' && config.cloud && token && (me.accepted || !new URLSearchParams(route.split('?')[1] || '').has('review_terms'))) {
    return <Splash stage="connectors" compact wide line="Connect your tools" version={release.version} aside={aside}>
      <CloudConnectors config={config.cloud} token={token} canGrant={me.accepted} request={new URLSearchParams(route.split('?')[1] || '').get('request')} />
    </Splash>;
  }

  if (route.split('?')[0] === 'chatgpt'`);
patch('src/App.tsx',"      {config.chatgpt ? <button type=\"button\" className=\"splash-button is-wide\" onClick={() => go('chatgpt')}>Install in ChatGPT</button> : null}","      {config.cloud ? <button type=\"button\" className=\"splash-button is-wide cloud-pulse\" onClick={() => go('connectors')} data-testid=\"cloud-connectors-link\">Connect your AI</button> : null}\n      {config.chatgpt ? <button type=\"button\" className=\"splash-link\" onClick={() => go('chatgpt')}>Earlier ChatGPT plugin</button> : null}");
patch('src/ChatGPTConnect.tsx',"canGrant=true}:{config:NonNullable<SiteConfig['chatgpt']>;token:string;request:string|null;canGrant?:boolean}","canGrant=true,connectionsOnly=false,termsRoute='chatgpt'}:{config:NonNullable<SiteConfig['chatgpt']>;token:string;request:string|null;canGrant?:boolean;connectionsOnly?:boolean;termsRoute?:'chatgpt'|'connectors'}");
patch('src/ChatGPTConnect.tsx',"useState<Connection[]>([])","useState<Connection[]|null>(null)");
patch('src/ChatGPTConnect.tsx',"href={'#/chatgpt?request='+","href={'#/'+termsRoute+'?request='+");
patch('src/ChatGPTConnect.tsx'," {config.installUrl?<a"," {!connectionsOnly&&<>{config.installUrl?<a");
patch('src/ChatGPTConnect.tsx'," <section className=\"splash-panel\"><h2>Your connections</h2>{!connections.length&&<p className=\"splash-hint\">No connections yet.</p>}"," </>}\n <section className=\"splash-panel\"><h2>Stored authorizations</h2>{connections===null&&!error&&<p role=\"status\" className=\"splash-hint\">Loading authorizations...</p>}{connections!==null&&!connections.length&&!error&&<p className=\"splash-hint\">No authorizations yet.</p>}\n <button type=\"button\" className=\"splash-link\" disabled={busy} onClick={()=>{setBusy(true);setError('');void refresh().catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>Refresh authorizations</button>");
patch('src/ChatGPTConnect.tsx',' {connections.map(c=>',' {(connections||[]).map(c=>');
patch('src/ChatGPTConnect.tsx',' <p className="splash-hint is-quiet">Public ChatGPT and mobile installation have not been verified.</p>',' {!connectionsOnly&&<p className="splash-hint is-quiet">Public ChatGPT and mobile installation have not been verified.</p>}');
console.log('Added optional cloud connectors surface; retained existing sign-in, download and earlier-plugin routes.');
