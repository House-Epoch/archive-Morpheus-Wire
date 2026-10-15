import './cloud-connectors.css';
import {useEffect,useState} from 'react';
import {ChatGPTConnect} from './ChatGPTConnect';
import type {SiteConfig} from './config';
type Host={id:string;name:string;category:string;installUrl:string|null;setupUrl:string|null;instructions:string[];mode:string};
type Provider={id:string;name:string;category:string;mcpUrl:string;configured:boolean};
type Catalog={mcpUrl:string;hosts:Host[];providers:Provider[];config:unknown};
function trustedLink(id:string,value:string|null){
 if(!value)return null;
 try{const url=new URL(value),hosts:Record<string,string[]>={chatgpt:['chatgpt.com'],claude:['claude.ai','claude.com'],gemini:['geminicli.com']};
  return url.protocol==='https:'&&!url.username&&!url.password&&!url.port&&hosts[id]?.includes(url.hostname)?url.href:null;
 }catch{return null;}
}
export function CloudConnectors({config,token,request,canGrant}:{config:NonNullable<SiteConfig['cloud']>;token:string;request:string|null;canGrant:boolean}){
 const [catalog,setCatalog]=useState<Catalog|null>(null),[error,setError]=useState(''),[copied,setCopied]=useState(''),[selected,setSelected]=useState('chatgpt');
 useEffect(()=>{if(request)return;const controller=new AbortController();
  void fetch(config.pluginOrigin+'/connection-catalog',{cache:'no-store',credentials:'omit',signal:controller.signal}).then(async response=>{
   if(!response.ok)throw Error('The connector catalog is unavailable.');const data=await response.json() as Catalog;
   if(data.mcpUrl!==config.mcpUrl||!Array.isArray(data.hosts)||!Array.isArray(data.providers))throw Error('Invalid connector catalog.');setCatalog(data);
  }).catch(e=>{if(!controller.signal.aborted)setError(e instanceof Error?e.message:'Unable to read the connector catalog.');});
  return()=>controller.abort();
 },[config.pluginOrigin,config.mcpUrl,request]);
 const copy=async(value:string,label:string)=>{try{await navigator.clipboard.writeText(value);setCopied(label);}catch{setError('Copy is unavailable. Select and copy the text in the field.');}};
 if(request)return <ChatGPTConnect config={config} token={token} request={request} canGrant={canGrant} termsRoute="connectors"/>;
 const host=catalog?.hosts.find(h=>h.id===selected);
 return <div className="cloud-connectors" data-testid="cloud-connectors">
  <p className="splash-hint cloud-intro">Bring your reasoning host. Keep your projects, graph and media in Morpheus Wire.</p>
  <p className="cloud-capability-note">Cloud workspace and host authorization are available. Media-provider OAuth and generation dispatch are not implemented yet.</p>
  {error&&<p role="alert" className="splash-error">{error}</p>}
  <section aria-labelledby="cloud-reasoning-title">
   <h2 id="cloud-reasoning-title">Reasoning hosts</h2>
   {!catalog&&!error&&<p role="status" className="splash-hint">Loading connector options...</p>}
   <div className="cloud-host-actions">{catalog?.hosts.map(item=>{
    const link=trustedLink(item.id,item.installUrl||item.setupUrl);
    return <div className="cloud-host" key={item.id}>
     <button type="button" className={'cloud-host-select '+(selected===item.id?'is-selected':'')} onClick={()=>setSelected(item.id)} aria-pressed={selected===item.id}>{item.name}</button>
     {link&&<a className="splash-button" href={link} target="_blank" rel="noopener noreferrer" onClick={()=>setSelected(item.id)}>{item.id==='gemini'?'Setup documentation':item.installUrl?'Install':'Open setup'} <span aria-hidden="true">↗</span></a>}
    </div>;
   })}</div>
   {host&&<ol className="cloud-instructions">{host.instructions.map((instruction,index)=><li key={index}>{instruction}</li>)}</ol>}
   <label className="cloud-label" htmlFor="cloud-mcp-url">Copy this MCP server URL</label>
   <div className="cloud-copy"><input id="cloud-mcp-url" value={config.mcpUrl} readOnly onFocus={event=>event.currentTarget.select()} spellCheck={false}/>
    <button type="button" className="splash-button" onClick={()=>void copy(config.mcpUrl,'url')} data-testid="cloud-copy-url">{copied==='url'?'Copied':'Copy URL'}</button></div>
   <p className="splash-hint">Add the URL to your client's custom MCP option, select OAuth, then sign in and approve access. Opening setup alone does not establish a connection.</p>
   <p className="splash-hint is-quiet">Other clients can need their callback URL added to the server configuration. Gemini consumer-web installation is unverified. Local CLI OAuth callbacks are not supported in this release.</p>
   {catalog&&<details className="cloud-config"><summary>Generic MCP configuration</summary><pre>{JSON.stringify(catalog.config,null,2)}</pre>
    <button type="button" className="splash-link" onClick={()=>void copy(JSON.stringify(catalog.config,null,2),'json')}>{copied==='json'?'Copied configuration':'Copy configuration'}</button>
    <p className="splash-hint is-quiet">Client configuration formats differ. This is not a universal one-click install payload.</p></details>}
  </section>
  <section aria-labelledby="cloud-catalog-title"><h2 id="cloud-catalog-title">Connector availability</h2>
   <div className="cloud-table-wrap"><table className="cloud-table"><thead><tr><th scope="col">Category</th><th scope="col">Connector</th><th scope="col">Availability</th></tr></thead><tbody>
    {catalog?.hosts.map(item=><tr key={item.id}><td>Reasoning</td><th scope="row">{item.name}</th><td><span className="cloud-status">{item.id==='gemini'?'Client configuration required':'OAuth setup available'}</span></td></tr>)}
    {catalog?.providers.map(item=><tr key={item.id}><td>Media</td><th scope="row">{item.name}</th><td><button type="button" disabled className="cloud-pending">OAuth implementation pending</button></td></tr>)}
    <tr><td>Drive</td><th scope="row">Custom drive servers</th><td><span className="cloud-status">Not implemented</span></td></tr>
   </tbody></table></div>
  </section>
  <section aria-labelledby="cloud-grants-title"><h2 id="cloud-grants-title">Your authorized hosts</h2>
   <p className="splash-hint is-quiet">These are stored account authorizations, not a live-session indicator. The shared account may also show grants for the earlier Morpheus plugin.</p>
   <ChatGPTConnect config={config} token={token} request={null} canGrant={canGrant} termsRoute="connectors" connectionsOnly/>
  </section>
 </div>;
}
