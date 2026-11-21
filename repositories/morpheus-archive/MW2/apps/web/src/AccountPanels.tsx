import React, { useEffect, useState } from 'react';
import { ArrowUpRight, Bell, BookOpen, Check, CreditCard, Link2, LoaderCircle, Plus, Shield, Wallet } from 'lucide-react';
import './account-panels.css';
import { ConnectionsPanel } from './ConnectionsPanel';
import { OperationsPanel } from './OperationsPanel';
import { GovernanceAdminPanel,TrainingGovernancePanel } from './TrainingGovernancePanel';
import { DeletionRequestsPanel } from './ProjectDeletionPanel';
import { AdminMembersPanel } from './AdminMembersPanel';
import { AdminPromotionsPanel, SharePanel, TrialCard } from './PromotionsPanel';

type Api = (path:string,method?:string,body?:unknown)=>Promise<any>;
type Props = {page:string;api:Api;sessionEmail:string;account:any;onAccountChange?:(account:any)=>void};
const labels:Record<string,string> = {Settings:'Your account',Privacy:'Privacy & consent',Legal:'Terms & privacy',Library:'Your library',Wallet:'Wallet & usage',Notifications:'Activity',Connections:'Connected applications',Updates:'What’s new',Share:'Share trial access',Admin:'Administration'};
const descriptions:Record<string,string> = {
  Settings:'The details and preferences behind your creative workspace.',Privacy:'Choose how your work may be used. Optional permissions remain yours to change.',
  Legal:'Published policies and the versions you have accepted.',Library:'Carry reusable identities between stories while keeping each story independent.',
  Wallet:'Your balance, reserved credits and recorded usage in one place.',Notifications:'Recent outcomes from your studio’s durable operations.',
  Connections:'Review applications that can access your workspace.',Updates:'Product news, published by the Morpheus Wire team.',Admin:'Live operational and financial projections for authorized staff.',
};
const dates = (v:string) => new Date(v).toLocaleString();
const credits = (v:string|number) => {
  const amount=BigInt(v),abs=amount<0n?-amount:amount,decimal=(abs%1000n).toString().padStart(3,'0').replace(/0+$/,'');
  return `${amount<0n?'-':''}${(abs/1000n).toLocaleString()}${decimal?`.${decimal}`:''}`;
};
function Empty({icon:Icon=BookOpen,title,children}:{icon?:typeof BookOpen;title:string;children:React.ReactNode}) {
  return <div className="account-empty"><Icon size={28}/><h3>{title}</h3><p>{children}</p></div>;
}
function Note({children}:{children:React.ReactNode}) { return <div className="account-note">{children}</div>; }

export function AccountPanels({page,api,sessionEmail,account,onAccountChange}:Props) {
  const [data,setData]=useState<any>(null),[loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [projects,setProjects]=useState<any[]>([]),[entities,setEntities]=useState<any[]>([]),[sourceProject,setSourceProject]=useState(''),[selectedResource,setSelectedResource]=useState<any>(null),[importProject,setImportProject]=useState('');
  const endpoint = page==='Settings'?'/account/settings':page==='Privacy'||page==='Legal'?'/account/legal':page==='Library'?'/library':page==='Wallet'?'/wallet/activity':page==='Notifications'?'/account/notifications':page==='Connections'?'/account/connections':page==='Updates'?'/updates':page==='Admin'?'/admin/overview':null;
  async function refresh() {
    if (!endpoint) return;
    const next=await api(endpoint);setData(next);
    if (page==='Library') setProjects((await api('/projects')).projects.filter((p:any)=>p.status==='active'));
  }
  useEffect(()=>{
    let active=true;setData(null);setLoading(true);setError('');setNotice('');setSelectedResource(null);setEntities([]);setSourceProject('');
    if(!endpoint){setLoading(false);return;}
    api(endpoint).then(next=>{if(active)setData(next);}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    if(page==='Library')api('/projects').then(r=>{if(active)setProjects(r.projects.filter((p:any)=>p.status==='active'));}).catch(e=>{if(active)setError(e.message);});
    return()=>{active=false;};
  },[page]);
  useEffect(()=>{
    let active=true;setEntities([]);
    if(sourceProject)api(`/projects/${sourceProject}/bible`).then(r=>{if(active)setEntities(r.entities);}).catch(e=>{if(active)setError(e.message);});
    return()=>{active=false;};
  },[sourceProject]);
  async function action(fn:()=>Promise<void>,message:string) {
    if(busy)return;setBusy(true);setError('');setNotice('');
    try{await fn();await refresh();setNotice(message);}catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  const frame=(content:React.ReactNode)=><section className="account-panel">
    <div className="heading-row"><div><p className="eyebrow">YOUR WORKSPACE</p><h1>{labels[page]??page}</h1><p className="muted">{descriptions[page]}</p></div><button className="secondary" disabled={loading||busy} onClick={()=>void action(async()=>{},'Updated from your workspace.')}>Refresh</button></div>
    {error&&<div className="feedback error" role="alert">{error}</div>}{notice&&<div className="feedback" role="status"><Check size={16}/>{notice}</div>}
    {loading?<div className="account-loading" role="status"><LoaderCircle className="spin"/> Loading your workspace</div>:content}
  </section>;
  if(page==='Share')return <SharePanel api={api}/>;
  if(!data)return frame(error?<Note>We couldn’t load this view. Refresh to try again.</Note>:null);
  if(page==='Settings')return frame(<><div className="account-columns"><form className="account-card" key={data.settings.revision_id} onSubmit={event=>{
    event.preventDefault();const form=new FormData(event.currentTarget);
    void action(async()=>{const result=await api('/account/settings','PATCH',{expected_revision_id:data.settings.revision_id,display_name:form.get('display_name'),preferences:{locale:'en',timezone:form.get('timezone'),notifications:{production_completed:form.has('production_completed'),operation_failed:form.has('operation_failed'),product_updates:form.has('product_updates'),approvals_requested:form.has('approvals_requested'),change_propagation_done:form.has('change_propagation_done'),budget_thresholds:form.has('budget_thresholds'),email_enabled:data.mail_transport?.status==='resend'&&form.has('email_enabled'),quiet_hours:{enabled:form.has('quiet_hours'),start:String(form.get('quiet_start')||'22:00'),end:String(form.get('quiet_end')||'08:00')},batching:String(form.get('batching')||'immediate')}}});onAccountChange?.({...account,...result.settings});},'Account settings saved.');
    }}><h2>Profile</h2><label>Workspace name<input name="display_name" required maxLength={120} defaultValue={data.settings.display_name}/></label><label>Email<input value={sessionEmail} readOnly/></label><label>Timezone<input name="timezone" required maxLength={100} defaultValue={data.settings.preferences.timezone} placeholder="America/Phoenix"/><small>Use an IANA timezone, such as America/Phoenix.</small></label><fieldset><legend>Notifications</legend>{[['production_completed','Production completed'],['operation_failed','Operation needs attention'],['product_updates','Product announcements'],['approvals_requested','Approvals requested'],['change_propagation_done','Change propagation finished'],['budget_thresholds','Budget thresholds']].map(([name,label])=><label className="account-check" key={name}><input type="checkbox" name={name} defaultChecked={!!data.settings.preferences.notifications[name!]}/>{label}</label>)}{data.mail_transport?.status==='resend'?<><label className="account-check"><input type="checkbox" name="email_enabled" defaultChecked={!!data.settings.preferences.notifications.email_enabled}/>Email copies</label>{data.mail_transport.from_configured?null:<p className="muted">Email copies can be turned on. Sending stays failed until a verified from-address is configured on the server. Delivery is never assumed from a successful toggle.</p>}</>:<p className="muted">Email copies are unavailable until a mail provider is configured.</p>}<label className="account-check"><input type="checkbox" name="quiet_hours" defaultChecked={!!data.settings.preferences.notifications.quiet_hours?.enabled}/> Quiet hours</label><label>Quiet hours start<input name="quiet_start" defaultValue={data.settings.preferences.notifications.quiet_hours?.start??'22:00'}/></label><label>Quiet hours end<input name="quiet_end" defaultValue={data.settings.preferences.notifications.quiet_hours?.end??'08:00'}/></label><label>Batching<select name="batching" defaultValue={data.settings.preferences.notifications.batching??'immediate'}><option value="immediate">Immediate</option><option value="hourly">Hourly</option><option value="daily">Daily digest</option></select></label></fieldset><button className="primary" disabled={busy}>{busy?'Saving…':'Save preferences'}</button></form><aside className="account-card"><Shield size={24}/><h2>Your workspace</h2><dl className="account-facts"><dt>Account</dt><dd>{data.settings.display_name}</dd><dt>Member since</dt><dd>{new Date(data.settings.created_at).toLocaleDateString()}</dd><dt>Access</dt><dd>{data.roles.map((r:string)=>r.replaceAll('_',' ')).join(', ')}</dd></dl><p>Permissions come from your account. Subscription changes do not grant administrative access.</p></aside></div><TrialCard api={api}/></>);
  if(page==='Privacy'||page==='Legal')return frame(<>
    {data.required_acceptance.length>0&&<Note>Review and accept the required policies below before continuing creative work.</Note>}
    {!data.documents.length?<Empty icon={Shield} title="Policies await publication">Approved policy documents have not been published yet. No legal acceptance or optional consent is inferred.</Empty>:<div className="account-stack">{data.documents.filter((d:any)=>page==='Privacy'?['privacy','training','diagnostics','marketing'].includes(d.kind):true).map((document:any)=><article className="account-card" key={document.id}><div className="account-card-heading"><div><span className="eyebrow">{document.kind} · {document.version}</span><h2>{document.title}</h2></div><span className="account-badge">{document.accepted?'Accepted':document.required?'Required':'Optional'}</span></div><details><summary>Read this version</summary><div className="policy-body">{document.body}</div></details><p className="muted">Effective {new Date(document.effective_at).toLocaleDateString()}</p>{!document.accepted&&['terms','privacy','beta'].includes(document.kind)&&<button className="primary" disabled={busy} onClick={()=>void action(async()=>{await api('/account/legal/accept','POST',{document_id:document.id,content_hash:document.content_hash,accepted:true});},'Your acceptance has been recorded.')}>I have read and accept this version</button>}</article>)}</div>}
    <div className="account-card"><h2>Optional use of your content</h2><p>Training and diagnostic access are separate choices. Withdrawing consent is available even when no current notice is published.</p><div className="consent-list">{['training','diagnostics','marketing'].map(purpose=>{
      const current=data.consents.find((c:any)=>c.purpose===purpose),document=data.documents.find((d:any)=>d.kind===purpose&&!d.required),granted=current?.decision==='granted';
      return <div key={purpose}><div><strong>{purpose[0]!.toUpperCase()+purpose.slice(1)}</strong><small>{granted?'Granted':'Not granted'}{current?` · ${dates(current.created_at)}`:''}</small></div><button className="secondary" disabled={busy||(!granted&&!document)} onClick={()=>void action(async()=>{await api('/account/consents','POST',{purpose,decision:granted?'withdrawn':'granted',...(!granted?{document_id:document.id}:{})});},granted?'Consent withdrawn.':'Consent recorded.')}>{granted?'Withdraw consent':document?'Grant consent':'Notice not published'}</button></div>;
    })}</div></div>
    {page==='Privacy'&&<><TrainingGovernancePanel api={api} consentGranted={data.consents.find((c:any)=>c.purpose==='training')?.decision==='granted'}/><DeletionRequestsPanel api={api}/></>}
  </>);
  if(page==='Library')return frame(<>
    <details className="account-card"><summary><Plus size={16}/> Save an identity from a story</summary><form onSubmit={event=>{
      event.preventDefault();const form=new FormData(event.currentTarget),entity=entities.find(e=>e.id===form.get('entity_id'));if(!entity)return;
      void action(async()=>{await api('/library','POST',{project_id:sourceProject,entity_id:entity.id,expected_revision_id:entity.revision_id,rights_note:form.get('rights_note')});},'A reusable identity snapshot was saved to your library.');
    }}><div className="account-columns"><label>Source story<select value={sourceProject} onChange={event=>setSourceProject(event.target.value)} required><option value="">Choose a story</option>{projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label><label>Identity<select name="entity_id" required disabled={!entities.length}><option value="">{sourceProject&&!entities.length?'No published identities in this story':'Choose an identity'}</option>{entities.map(e=><option key={e.id} value={e.id}>{e.display_name} · {e.entity_kind}</option>)}</select></label></div><label>Rights and reuse notes<textarea name="rights_note" required maxLength={4000} rows={2} placeholder="Describe your rights to reuse this identity and any restrictions."/></label><p>Descriptive identity, appearance and voice are preserved as a snapshot. Story relationships, event history, dialogue and psychology stay in their source story.</p><button className="primary" disabled={busy||!entities.length}>Save to library</button></form></details>
    {!data.resources.length?<Empty title="A home for reusable identities">Save an identity from one of your stories to reuse its descriptive details in another story.</Empty>:<div className="account-library-grid">{data.resources.map((r:any)=><article className="account-card" key={r.id}><span className="eyebrow">{r.entity_kind}</span><h2>{r.display_name}</h2><p>{r.descriptive_fields.summary||r.descriptive_fields.appearance||'Saved descriptive identity.'}</p><details><summary>Rights & provenance</summary><p>{r.rights_note}</p><small>Saved {dates(r.created_at)}</small></details><button className="secondary" onClick={()=>{setSelectedResource(r);setImportProject('');}} disabled={busy||!projects.length}>Use in a story <ArrowUpRight size={15}/></button></article>)}</div>}
    {selectedResource&&<form className="account-card account-import" aria-label="Import library identity" onSubmit={event=>{
      event.preventDefault();const form=new FormData(event.currentTarget);
      void action(async()=>{await api(`/projects/${importProject}/library-imports`,'POST',{resource_id:selectedResource.id,expected_revision_id:selectedResource.revision_id,display_name:form.get('display_name'),fields:form.getAll('fields'),mode:form.get('mode')||'fork'});setSelectedResource(null);},form.get('mode')==='pin'?'Pinned library identity placed in the story.':'Independent story identity created. Its source remains unchanged.');
    }}><h2>Use {selectedResource.display_name} in a story</h2><label>Destination story<select required value={importProject} onChange={event=>setImportProject(event.target.value)}><option value="">Choose a story</option>{projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label><label>Name in this story<input name="display_name" required maxLength={160} defaultValue={selectedResource.display_name}/></label><fieldset><legend>How to import</legend><label className="account-check"><input type="radio" name="mode" value="fork" defaultChecked/> Fork — independent copy you can edit in this story</label><label className="account-check"><input type="radio" name="mode" value="pin"/> Pin — keep this story identity tied to the library snapshot</label></fieldset><fieldset><legend>Copy these descriptive fields</legend>{['aliases','summary','appearance','voice'].map(field=><label className="account-check" key={field}><input name="fields" type="checkbox" value={field} defaultChecked={field==='appearance'||field==='aliases'}/>{field}</label>)}</fieldset><p>This creates a new story identity with provenance. Changes in either story stay independent unless you pin.</p><div className="account-actions"><button className="secondary" type="button" onClick={()=>setSelectedResource(null)} disabled={busy}>Cancel</button><button className="primary" disabled={busy||!importProject}>Place in story</button></div></form>}
  </>);
  if(page==='Wallet')return frame(<>
    <div className="account-stats"><article><Wallet size={21}/><span>Available</span><strong>{credits(data.available_millicredits)} <small>credits</small></strong></article><article><CreditCard size={21}/><span>Reserved</span><strong>{credits(data.held_millicredits)} <small>credits</small></strong></article><article><BookOpen size={21}/><span>Ledger balance</span><strong>{credits(data.balance_millicredits)} <small>credits</small></strong></article></div>
    <Note>Purchases and subscriptions are not available yet. Stripe is a labelled stub and grants no credits. {data.billing.reason}</Note>
    <div className="account-card"><h2>Credit activity</h2>{!data.entries.length?<p>No credit entries yet.</p>:<div className="account-table-wrap"><table><thead><tr><th>Date</th><th>Basis</th><th>Credits</th></tr></thead><tbody>{data.entries.map((r:any)=><tr key={r.id}><td>{dates(r.created_at)}</td><td>{String(r.basis||'').replaceAll('_',' ')}</td><td className={Number(r.amount_millicredits)>0?'credit-positive':''}>{Number(r.amount_millicredits)>0?'+':''}{credits(r.amount_millicredits)}</td></tr>)}</tbody></table></div>}</div>
    <div className="account-card"><h2>Provider usage</h2><p>Provider costs are shown separately from your credit ledger. Pending amounts are not reported as settled charges.</p>{!data.usage.length?<p>No provider usage has been recorded.</p>:<div className="account-table-wrap"><table><thead><tr><th>Provider / model</th><th>Stage</th><th>Status</th><th>Recorded cost</th></tr></thead><tbody>{data.usage.map((r:any)=><tr key={r.id}><td>{r.provider}<small>{r.model}</small></td><td>{r.stage}</td><td>{r.status.replaceAll('_',' ')}</td><td>{r.actual_cost_usd===null?'Awaiting reconciliation':`$${Number(r.actual_cost_usd).toFixed(6)}`}</td></tr>)}</tbody></table></div>}</div>
    <details className="account-card"><summary>Credit reservations · {data.reservations.length}</summary>{data.reservations.map((r:any)=><div className="account-activity" key={r.id}><div><strong>{String(r.operation_type||'Reservation').replaceAll('.',' · ').replaceAll('_',' ')}</strong></div><span>{credits(r.amount_millicredits)} credits · {r.status}</span></div>)}{!data.reservations.length&&<p>No reservations.</p>}</details>
  </>);
  if(page==='Notifications')return frame(<><div className="account-card"><div className="account-card-heading"><h2>Inbox · {data.unread_count} unread</h2>{data.notifications.some((n:any)=>!n.read_at)&&<button className="secondary" disabled={busy} onClick={()=>void action(async()=>{await api('/account/notifications/read','POST',{notification_ids:data.notifications.filter((n:any)=>!n.read_at).map((n:any)=>n.id)});},'Displayed notifications marked as read.')}>Mark displayed as read</button>}</div>{!data.notifications.length?<p>No notifications yet. Your notification preferences control which future operation outcomes appear here.</p>:data.notifications.map((n:any)=><article className={`account-activity ${n.read_at?'':'notification-unread'}`} key={n.id}><div><strong>{n.title.replaceAll('.',' · ').replaceAll('_',' ')}</strong><p>{n.detail?n.detail.replaceAll('_',' '):n.kind.replaceAll('_',' ')}</p><small>{dates(n.created_at)}</small></div>{!n.read_at&&<button className="secondary" disabled={busy} onClick={()=>void action(async()=>{await api('/account/notifications/read','POST',{notification_ids:[n.id]});},'Notification marked as read.')}>Mark as read</button>}</article>)}</div><OperationsPanel api={api}/></>);
  if(page==='Connections')return frame(<ConnectionsPanel api={api} data={data} onChange={refresh}/>);
  if(page==='Updates')return frame(!data.updates.length?<Empty title="You’re up to date">No product announcements have been published yet.</Empty>:<div className="account-stack">{data.updates.map((n:any)=><article className="account-card" key={n.id}><span className="eyebrow">{new Date(n.published_at).toLocaleDateString()}</span><div className="account-card-heading"><h2>{n.title}</h2><span className="account-badge">{n.read_at?'Read':'Unread'}</span></div><div className="policy-body">{n.body}</div>{!n.read_at&&<button className="secondary" disabled={busy} onClick={()=>void action(async()=>{await api(`/updates/${n.id}/read`,'POST',{});},'Update marked as read.')}>Mark as read</button>}</article>)}</div>);
  if(page==='Admin')return frame(<>
    <div className="account-stats"><article><span>Accounts</span><strong>{data.summary.accounts}</strong></article><article><span>Active stories</span><strong>{data.summary.active_projects}</strong></article><article><span>Recorded provider cost</span><strong>${Number(data.summary.recorded_provider_cost_usd).toFixed(4)}</strong></article></div><Note>{data.financial_scope}</Note>
    <div className="account-columns"><article className="account-card"><h2>Operations</h2>{data.operations.map((r:any)=><div className="account-activity" key={r.status}><span>{r.status}</span><strong>{r.count}</strong></div>)}{!data.operations.length&&<p>No operations recorded.</p>}</article><article className="account-card"><h2>Workers</h2>{data.workers.map((r:any)=><div className="account-activity" key={r.worker_id}><div><strong>{r.recently_seen?'Recently seen':'Heartbeat stale'}</strong><small>{dates(r.seen_at)}</small></div></div>)}{!data.workers.length&&<p>No worker heartbeat recorded.</p>}</article></div>
    <article className="account-card"><h2>Provider cost · last 30 days</h2><div className="account-table-wrap"><table><thead><tr><th>Date</th><th>Provider</th><th>Calls</th><th>Recorded USD</th><th>Unsettled</th></tr></thead><tbody>{data.costs.map((r:any)=><tr key={`${r.day}-${r.provider}`}><td>{new Date(r.day).toLocaleDateString()}</td><td>{r.provider}</td><td>{r.calls}</td><td>{r.recorded_cost_usd===null?'Pending':Number(r.recorded_cost_usd).toFixed(6)}</td><td>{r.unsettled_calls}</td></tr>)}</tbody></table></div>{!data.costs.length&&<p>No provider costs recorded in this period.</p>}</article>
    <AdminFinance api={api}/>
    <OperationsPanel api={api} admin/>
    <AdminMembersPanel api={api} isSuperAdmin={!!account?.permissions?.super_admin}/>
    {account?.permissions?.admin&&<AdminPromotionsPanel api={api}/>}
    <GovernanceAdminPanel api={api}/>
  </>);
  return frame(null);
}

function AdminFinance({api}:{api:Api}){
  const [finance,setFinance]=useState<any>(null),[error,setError]=useState('');
  useEffect(()=>{let live=true;api('/admin/finance').then(v=>{if(live)setFinance(v);}).catch(e=>{if(live)setError(e.message);});return()=>{live=false;};},[api]);
  if(error)return <article className="account-card"><h2>Commercial meters</h2><p role="alert">{error}</p></article>;
  if(!finance)return <article className="account-card"><h2>Commercial meters</h2><p>Loading finance meters…</p></article>;
  const m=finance.meters;
  const cogsSeries=finance.charts?.cogs??finance.series??[];
  const max=Math.max(1,...cogsSeries.map((row:any)=>Number(row.usd??row.cogs_usd??0)));
  const chart=(label:string,value:string,bars:{key:string;h:number;title:string}[])=>
    <figure className="finance-chart"><figcaption>{label} · {value}</figcaption><svg viewBox="0 0 320 90" role="img" aria-label={label}>{bars.map((b,i)=><rect key={b.key} x={8+i*Math.max(6,300/Math.max(bars.length,1))} y={80-b.h} width={Math.max(4,280/Math.max(bars.length,1)-2)} height={b.h} fill="#7d9a6a"><title>{b.title}</title></rect>)}</svg></figure>;
  return <article className="account-card"><h2>Commercial meters</h2>
    <p>Stripe remains a labelled stub and grants no credits. MRR stays 0 until live credentials exist. {m.infra?.note}</p>
    <div className="account-stats"><article><span>MRR</span><strong>${Number(m.mrr_usd).toFixed(2)}</strong><small>{m.mrr_note}</small></article><article><span>COGS (recorded)</span><strong>${Number(m.cogs_usd).toFixed(4)}</strong></article><article><span>Unit cost</span><strong>{m.unit_cost_usd==null?'n/a':`$${Number(m.unit_cost_usd).toFixed(4)}`}</strong></article><article><span>Margin vs list</span><strong>{m.margin==null?'n/a':`${(Number(m.margin)*100).toFixed(1)}%`}</strong></article></div>
    {chart('MRR',`$${Number(m.mrr_usd).toFixed(2)}`,[{key:'mrr',h:Math.max(4,Number(m.mrr_usd)),title:'MRR stub'}])}
    {chart('COGS',`$${Number(m.cogs_usd).toFixed(4)}`,cogsSeries.map((row:any)=>({key:String(row.day),h:Math.max(4,(Number(row.usd??row.cogs_usd??0)/max)*70),title:`${row.day}: $${Number(row.usd??row.cogs_usd??0).toFixed(4)}`})))}
    {chart('Unit cost',m.unit_cost_usd==null?'unmeasured':`$${Number(m.unit_cost_usd).toFixed(4)}`,[{key:'unit',h:Math.max(4,Number(m.unit_cost_usd||0)*80),title:'Unit cost'}])}
    {chart('Margin',m.margin==null?'n/a':`${(Number(m.margin)*100).toFixed(1)}%`,[{key:'margin',h:Math.max(4,Math.abs(Number(m.margin||0))*70),title:'Margin vs list'}])}
    <p>Worker classes currently seen: {(finance.workers??[]).map((w:any)=>`${w.resource_class} × ${w.n}`).join(', ')||'none'}</p>
    <AdminUpdates api={api}/>
  </article>;
}

function AdminUpdates({api}:{api:Api}){
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  return <form onSubmit={event=>{event.preventDefault();const form=new FormData(event.currentTarget);setBusy(true);setError('');setNotice('');const scheduled=String(form.get('scheduled_at')||'');void api('/admin/updates','POST',{title:form.get('title'),body:form.get('body'),audience:form.get('audience')||'all',...(scheduled?{scheduled_at:new Date(scheduled).toISOString()}:{})}).then(()=>setNotice('Draft saved. Immediate publication still uses confirmation PUBLISH; a schedule is published by the worker.')).catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>
    <h3>What’s New</h3>
    {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    <label>Title<input name="title" required maxLength={200}/></label>
    <label>Body<textarea name="body" required rows={4} maxLength={20000}/></label>
    <label>Audience<select name="audience" defaultValue="all"><option value="all">Everyone</option><option value="members">Members</option><option value="promoters">Promoters</option><option value="staff">Staff</option></select></label>
    <p>Saves a draft. Optional schedule publishes through the worker. Confirmation PUBLISH is still required for immediate release.</p>
    <label>Schedule (optional)<input name="scheduled_at" type="datetime-local"/></label>
    <button className="secondary" disabled={busy}>Save draft announcement</button>
  </form>;
}

