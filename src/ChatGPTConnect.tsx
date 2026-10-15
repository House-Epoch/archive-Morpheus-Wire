import {useEffect,useState} from 'react';
import type {SiteConfig} from './config';
type Connection={id:string;client_name:string;scopes:string[];revoked_at:string|null};
export function ChatGPTConnect({config,token,request,canGrant=true,connectionsOnly=false,termsRoute='chatgpt'}:{config:NonNullable<SiteConfig['chatgpt']>;token:string;request:string|null;canGrant?:boolean;connectionsOnly?:boolean;termsRoute?:'chatgpt'|'connectors'}){
 const [details,setDetails]=useState<{client_name:string;scopes:string[]}|null>(null),[connections,setConnections]=useState<Connection[]|null>(null),
 [busy,setBusy]=useState(false),[error,setError]=useState(''),[copied,setCopied]=useState(false);
 const valid=(()=>{try{const p=new URL(config.pluginOrigin),m=new URL(config.mcpUrl);
  return p.protocol==='https:'&&!p.username&&!p.password&&p.href===p.origin+'/'&&m.href===p.origin+'/mcp'&&
   (!config.installUrl||(()=>{const i=new URL(config.installUrl);return i.protocol==='https:'&&i.hostname==='chatgpt.com'&&!i.port&&!i.username&&!i.password&&!i.hash;})());}catch{return false;}})();
 const call=async(path:string,body?:unknown)=>{
  if(!valid)throw Error('Connection configuration is unavailable.');
  const r=await fetch(config.pluginOrigin+path,{method:body===undefined?'GET':'POST',headers:{Authorization:'Bearer '+token,...(body===undefined?{}:{'Content-Type':'application/json'})},cache:'no-store',referrerPolicy:'no-referrer',body:body===undefined?undefined:JSON.stringify(body)});
  const data=await r.json();if(!r.ok)throw Error(data.error||'Unable to connect.');return data;
 };
 const refresh=async()=>{const d=await call('/oauth/connections');setConnections(d.connections);};
 useEffect(()=>{let active=true;void (async()=>{try{if(request){if(!/^[A-Za-z0-9_-]{43}$/.test(request))throw Error('Invalid authorization request.');
   const d=await call('/oauth/requests/'+request);if(active)setDetails(d);}
   else await refresh();
  }catch(e){if(active)setError(e instanceof Error?e.message:String(e));}})();return()=>{active=false;};},[request,token,valid]);
 const decide=async(decision:'allow'|'deny')=>{if(busy)return;setBusy(true);setError('');try{
  const d=await call('/oauth/consent',{request,decision});const redirect=new URL(d.redirect);
  // Redirect comes from the stored validated request, never from the hash route.
  if(redirect.protocol!=='https:'||redirect.username||redirect.password||redirect.hash||redirect.searchParams.get('iss')!==config.pluginOrigin)throw Error('Invalid authorization response.');
  window.location.assign(redirect.href);
 }catch(e){setError(e instanceof Error?e.message:String(e));setBusy(false);}};
 return <>{error&&<p role="alert" className="splash-error">{error}</p>}
 {request?<>{details?<><p className="splash-hint">Allow <b>{details.client_name}</b> to use your Morpheus Wire account?</p>
 <>{!canGrant&&<p className="splash-hint">To grant access, <a href={'#/'+termsRoute+'?request='+encodeURIComponent(request)+'&review_terms=1'}>review the current beta terms</a>. You can deny this request without accepting them.</p>}</><ul className="splash-terms">{details.scopes.map(s=><li key={s}>{s}</li>)}</ul>
 <p className="splash-hint">You can revoke this connection here later. Your projects remain yours.</p>
 <div className="splash-actions"><button className="splash-link" disabled={busy} onClick={()=>void decide('deny')}>Deny</button>
 <button className="splash-button" disabled={busy||!canGrant} onClick={()=>void decide('allow')}>{busy?'Connecting…':'Allow connection'}</button></div></>:!error&&<p role="status">Loading authorization request…</p>}</>:<>
 {!connectionsOnly&&<>{config.installUrl?<a className="splash-button" href={config.installUrl} rel="noopener noreferrer">Install in ChatGPT</a>:<>
 <p className="splash-hint">No direct install link configured</p><p className="splash-hint">In ChatGPT, open Plugins, select +, then Add custom MCP server. Paste this URL, select OAuth, then sign in and approve access. Workspace policies may restrict custom MCP servers.</p>
 <p className="splash-hint" style={{overflowWrap:'anywhere'}}>{config.mcpUrl}</p>
 <button className="splash-button" onClick={()=>void navigator.clipboard.writeText(config.mcpUrl).then(()=>setCopied(true)).catch(()=>setError('Copy unavailable; select the URL above.'))}>{copied?'Copied':'Copy MCP URL'}</button></>}
 </>}
 <section className="splash-panel"><h2>Stored authorizations</h2>{connections===null&&!error&&<p role="status" className="splash-hint">Loading authorizations...</p>}{connections!==null&&!connections.length&&!error&&<p className="splash-hint">No authorizations yet.</p>}
 <button type="button" className="splash-link" disabled={busy} onClick={()=>{setBusy(true);setError('');void refresh().catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>Refresh authorizations</button>
 {(connections||[]).map(c=><div className="splash-record" key={c.id}><p>{c.client_name} · {c.revoked_at?'Revoked':c.scopes.join(', ')}</p>
 {!c.revoked_at&&<button className="splash-link" disabled={busy} onClick={()=>{setBusy(true);void call('/oauth/connections/revoke',{id:c.id}).then(refresh).catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>Revoke connection</button>}</div>)}</section>
 {!connectionsOnly&&<p className="splash-hint is-quiet">Public ChatGPT and mobile installation have not been verified.</p>}</>}
 </>;
}
