import React,{useEffect,useState} from 'react';
import { Check,Link2,Shield } from 'lucide-react';

type Props={api:(path:string,method?:string,body?:unknown)=>Promise<any>;data:any;onChange:()=>Promise<void>};
const scopeLabels:Record<string,string>={
 'account:read':'Read your workspace name and account status',
 'projects:read':'Read selected stories and their settings',
 'bible:read':'Read the Bible in selected stories',
 'sources:read':'Read full creative sources in selected stories',
 'sources:write':'Add creative source text to selected stories',
 'productions:write':'Create video or comic production records in selected stories',
 'wallet:read':'Read your credit balance and reserved credits',
 'ops:observe':'Observe operations, traces and provider evidence without changing them',
};
export function ConnectionsPanel({api,data,onChange}:Props) {
 const [pending,setPending]=useState<any>(null),[projects,setProjects]=useState<any[]>([]),[scopes,setScopes]=useState<string[]>([]),[selectedProjects,setSelectedProjects]=useState<string[]>([]);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [requestId,setRequestId]=useState(()=>window.location.hash.match(/connections\/authorize\/([a-f0-9-]{36})/)?.[1]??'');
 useEffect(()=>{const update=()=>setRequestId(window.location.hash.match(/connections\/authorize\/([a-f0-9-]{36})/)?.[1]??'');window.addEventListener('hashchange',update);return()=>window.removeEventListener('hashchange',update);},[]);
 useEffect(()=>{
  let current=true;setPending(null);setError('');
  if(requestId)Promise.all([api(`/account/connections/authorize/${requestId}`),api('/projects')]).then(([authorization,stories])=>{
   if(!current)return;setPending(authorization.request);setProjects(stories.projects.filter((p:any)=>p.status==='active'));setScopes(authorization.request.requested_scopes.includes('account:read')?['account:read']:[]);setSelectedProjects([]);
  }).catch(e=>{if(current)setError(e.message);});
  return()=>{current=false;};
 },[requestId]);
 async function decide(decision:'approve'|'deny') {
  if(busy)return;setBusy(true);setError('');
  try{
   const result=await api('/account/connections/authorize','POST',{request_id:requestId,decision,scopes:decision==='approve'?scopes:[],project_ids:decision==='approve'?selectedProjects:[]});
   window.location.assign(result.redirect_url);
  }catch(e){setError((e as Error).message);setBusy(false);}
 }
 async function revoke(id:string) {
  if(busy)return;setBusy(true);setError('');setNotice('');
  try{await api(`/account/connections/${id}/revoke`,'POST',{});await onChange();setNotice('Application access revoked. Its tokens no longer authorize requests.');}catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 const needsProject=scopes.some(s=>['projects:read','bible:read','sources:read','sources:write','productions:write'].includes(s));
 return <>
  {error&&<div className="feedback error" role="alert">{error}</div>}{notice&&<div className="feedback" role="status"><Check size={16}/>{notice}</div>}
  {pending&&<section className="account-card account-import" aria-label="Authorize external application"><Shield size={25}/><span className="eyebrow">APPLICATION ACCESS REQUEST</span><h2>Connect {pending.client_name}</h2><p>This client supplied its name. Review the destination and requested permissions before granting access.</p><dl className="account-facts"><dt>Returns to</dt><dd>{new URL(pending.redirect_uri).origin}</dd><dt>Access expires</dt><dd>One hour after approval</dd><dt>Provider budget</dt><dd>No spending authority</dd></dl><fieldset><legend>Choose permissions</legend>{pending.requested_scopes.map((scope:string)=><label className="account-check" key={scope}><input type="checkbox" checked={scopes.includes(scope)} onChange={e=>setScopes(previous=>e.target.checked?[...previous,scope]:previous.filter(s=>s!==scope))}/>{scopeLabels[scope]??scope}</label>)}</fieldset>{needsProject&&<fieldset><legend>Choose stories this application may access</legend>{projects.map(p=><label className="account-check" key={p.id}><input type="checkbox" checked={selectedProjects.includes(p.id)} onChange={e=>setSelectedProjects(previous=>e.target.checked?[...previous,p.id]:previous.filter(id=>id!==p.id))}/>{p.name}</label>)}{!projects.length&&<p>No active stories are available. Choose only account permissions or deny this request.</p>}</fieldset>}<p>Adding new stories later does not expand this grant. You can revoke access at any time. This application cannot delete your work, change account settings, authorize payments or run paid generation.</p><div className="account-actions"><button className="secondary" disabled={busy} onClick={()=>void decide('deny')}>Deny</button><button className="primary" disabled={busy||!scopes.length||(needsProject&&!selectedProjects.length)} onClick={()=>void decide('approve')}>{busy?'Connecting…':'Grant selected access'}</button></div></section>}
  <section className="account-card"><Link2 size={24}/><h2>Connect an external assistant</h2><p>{data.reason}</p>{data.endpoint?<><label>MCP server address<input readOnly value={data.endpoint} onFocus={e=>e.target.select()}/></label><p>Add this address to an MCP client that supports OAuth authorization and Streamable HTTP. It will bring you here to select permissions and stories.</p><small>Protocol {data.protocol_version} · Tokens expire after one hour · Reauthorization requires your approval</small></>:<p>Remote access requires the public application address to be configured.</p>}</section>
  <section className="account-card"><h2>Application grants</h2>{!data.connections.length?<p>No external applications have been granted access.</p>:data.connections.map((grant:any)=>{
   const active=!grant.revoked_at&&new Date(grant.expires_at)>new Date();
   return <article className="connection-grant" key={grant.id}><div className="account-card-heading"><div><strong>{grant.client_name}</strong><small>{grant.revoked_at?'Revoked':active?'Active':'Expired'} · {new Date(grant.created_at).toLocaleString()}</small></div>{active&&<button className="secondary" disabled={busy} onClick={()=>void revoke(grant.id)}>Revoke access</button>}</div><p>{grant.scopes.map((s:string)=>scopeLabels[s]??s).join(' · ')}</p><p>Stories: {grant.projects.length?grant.projects.map((p:any)=>p.name).join(', '):'No story access'}</p></article>;
  })}</section>
  {data.activity?.length>0&&<details className="account-card"><summary>Recent application activity</summary>{data.activity.map((entry:any)=><div className="account-activity" key={entry.id}><div><strong>{entry.tool_name.replaceAll('mw2_','').replaceAll('_',' ')}</strong><small>{entry.status} · {new Date(entry.created_at).toLocaleString()}</small><code>{entry.request_id}</code></div></div>)}</details>}
 </>;
}
