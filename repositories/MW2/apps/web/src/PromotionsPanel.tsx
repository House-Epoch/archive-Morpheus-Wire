import {useEffect,useState} from 'react';
import {Check,Copy,Gift,LoaderCircle,Ticket} from 'lucide-react';

type Api=(path:string,method?:string,body?:unknown)=>Promise<any>;
const dates=(v:string)=>new Date(v).toLocaleDateString();
const friendly:Record<string,string>={trial_code_invalid:'That code is not active.',trial_code_is_your_own:'You cannot redeem your own link.',trial_already_redeemed:'This account has already used a trial.',trial_code_exhausted:'This link has reached its limit.',promotion_link_limit:'You have 50 active links; revoke one before creating another.',promotions_permission_required:'Sharing trials requires a promoter role.'};
const say=(code:string)=>friendly[code]??code.replaceAll('_',' ');

/** Promoter page: create trial links, copy them, see how they are used. Rewards are recorded per redemption. */
export function SharePanel({api}:{api:Api}){
 const [data,setData]=useState<any>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[copied,setCopied]=useState('');
 const load=async()=>{try{setData(await api('/promotions/links'));}catch(e){setError(say((e as Error).message));}};
 useEffect(()=>{void load();},[]);
 async function act(fn:()=>Promise<unknown>){if(busy)return;setBusy(true);setError('');try{await fn();await load();}catch(e){setError(say((e as Error).message));}finally{setBusy(false);}}
 if(!data)return <section className="account-panel">{error?<div className="feedback error" role="alert">{error}</div>:<div className="account-loading" role="status"><LoaderCircle className="spin"/> Loading</div>}</section>;
 const origin=window.location.origin+window.location.pathname;
 return <section className="account-panel">
  <div className="heading-row"><div><p className="eyebrow">YOUR WORKSPACE</p><h1>Share trial access</h1><p className="muted">Give new members a trial period with a link. Every use is recorded against your link.</p></div></div>
  {error&&<div className="feedback error" role="alert">{error}</div>}
  <div className="account-columns">
   <form className="account-card" onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);void act(()=>api('/promotions/links','POST',{label:f.get('label'),trial_days:Number(f.get('trial_days')),max_uses:Number(f.get('max_uses'))}));(e.target as HTMLFormElement).reset();}}>
    <h2><Ticket size={18}/> New trial link</h2>
    <label>Label<input name="label" required maxLength={120} placeholder="Writers' meetup, September"/></label>
    <div className="account-columns"><label>Trial length (days)<input name="trial_days" type="number" min={1} max={90} defaultValue={14} required/></label><label>Maximum uses<input name="max_uses" type="number" min={1} max={500} defaultValue={25} required/></label></div>
    <button className="primary" disabled={busy}>{busy?<LoaderCircle size={14} className="spin"/>:<Gift size={14}/>} Create link</button>
   </form>
   <aside className="account-card"><h2>How rewards work</h2><p>{data.reward_policy}</p><dl className="account-facts"><dt>Links</dt><dd>{data.links.length}</dd><dt>Trials started</dt><dd>{data.redemptions.length}</dd><dt>Rewards pending</dt><dd>{data.redemptions.filter((r:any)=>r.reward_status==='pending_policy').length}</dd></dl></aside>
  </div>
  <div className="account-card"><h2>Your links</h2>{!data.links.length?<p>No links yet.</p>:<div className="account-table-wrap"><table><thead><tr><th>Label</th><th>Link</th><th>Trial</th><th>Uses</th><th>Status</th><th></th></tr></thead><tbody>{data.links.map((l:any)=>{const url=`${origin}${data.share_path}${l.code}`;return <tr key={l.id}><td>{l.label}<small>{dates(l.created_at)}</small></td><td><code>{l.code}</code> <button type="button" className="text-button" aria-label={`Copy link for ${l.label}`} onClick={()=>{void navigator.clipboard?.writeText(url);setCopied(l.id);setTimeout(()=>setCopied(''),1500);}}>{copied===l.id?<Check size={13}/>:<Copy size={13}/>}</button></td><td>{l.trial_days} days</td><td>{l.uses} / {l.max_uses}{l.active_trials?<small>{l.active_trials} active</small>:null}</td><td>{l.status==='active'?'Active':`Revoked · ${l.revoked_reason??''}`}</td><td>{l.status==='active'&&<button type="button" className="secondary" disabled={busy} onClick={()=>{const reason=window.prompt('Why revoke this link?');if(reason)void act(()=>api(`/promotions/links/${l.id}/revoke`,'POST',{reason}));}}>Revoke</button>}</td></tr>;})}</tbody></table></div>}</div>
 </section>;
}

/** Settings card: current trial or a place to enter a code. Prefilled when the member arrived through a shared link. */
export function TrialCard({api}:{api:Api}){
 const [data,setData]=useState<any>(null),[code,setCode]=useState(()=>sessionStorage.getItem('mw2.trial_code')??''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState(false);
 const load=async()=>{try{setData(await api('/account/trial'));}catch(e){setError(say((e as Error).message));}};
 useEffect(()=>{void load();},[]);
 async function redeem(){if(busy||!code)return;setBusy(true);setError('');try{await api('/account/trial/redeem','POST',{code:code.trim().toUpperCase()});sessionStorage.removeItem('mw2.trial_code');setDone(true);await load();}catch(e){setError(say((e as Error).message));}finally{setBusy(false);}}
 if(!data)return null;
 return <article className="account-card trial-card"><h2><Gift size={18}/> Trial access</h2>
  {data.trial?<><p>{data.trial.active?`Your trial from “${data.trial.label}” runs until ${dates(data.trial.trial_ends_at)}.`:`Your trial from “${data.trial.label}” ended ${dates(data.trial.trial_ends_at)}.`}</p><small className="muted">{data.entitlement_note}</small></>
  :<><p>Have a trial code from a friend or a promoter? Enter it here.</p><div className="account-actions"><input aria-label="Trial code" value={code} maxLength={10} onChange={e=>setCode(e.target.value.toUpperCase())} placeholder="10-character code"/><button className="primary" disabled={busy||code.length!==10} onClick={()=>void redeem()}>{busy?<LoaderCircle size={14} className="spin"/>:null} Start trial</button></div>{done&&<div className="feedback" role="status"><Check size={14}/> Trial started.</div>}</>}
  {error&&<div className="feedback error" role="alert">{error}</div>}
 </article>;
}

/** Admin: who shares links, whether they are used, and reward decisions per redemption. */
export function AdminPromotionsPanel({api}:{api:Api}){
 const [data,setData]=useState<any>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const load=async()=>{try{setData(await api('/admin/promotions'));}catch(e){setError(say((e as Error).message));}};
 useEffect(()=>{void load();},[]);
 async function decide(id:string,status:'granted'|'withheld'){const note=window.prompt(status==='granted'?'Reward granted — note the basis (credits move through the member grant tool):':'Reward withheld — reason:');if(!note||busy)return;setBusy(true);setError('');try{await api(`/admin/promotions/redemptions/${id}/reward`,'POST',{status,note});await load();}catch(e){setError(say((e as Error).message));}finally{setBusy(false);}}
 if(!data)return <article className="account-card"><h2>Promotions</h2>{error?<div className="feedback error">{error}</div>:<p className="muted"><LoaderCircle size={12} className="spin"/> Loading</p>}</article>;
 return <article className="account-card"><h2>Promotions</h2><p className="muted">{data.reward_policy}</p>{error&&<div className="feedback error" role="alert">{error}</div>}
  {!data.promoters.length?<p>No promoters or links yet.</p>:<div className="account-table-wrap"><table><thead><tr><th>Promoter</th><th>Links</th><th>Uses</th><th>Active trials</th><th>Last 7 days</th><th>Signals</th></tr></thead><tbody>{data.promoters.map((p:any)=><tr key={p.account_id}><td>{p.display_name}</td><td>{p.links_active} active / {p.links_total}</td><td>{p.uses_total}</td><td>{p.active_trials}</td><td>{p.links_last_7_days} links · {p.uses_last_7_days} uses</td><td>{p.signals.length?p.signals.map((s:string)=><span key={s} className="account-badge">{s.replaceAll('_',' ')}</span>):'—'}</td></tr>)}</tbody></table></div>}
  <h3>Redemptions</h3>{!data.redemptions.length?<p>No trials started yet.</p>:<div className="account-table-wrap"><table><thead><tr><th>When</th><th>Link</th><th>Promoter</th><th>Member</th><th>Trial</th><th>Reward</th></tr></thead><tbody>{data.redemptions.map((r:any)=><tr key={r.id}><td>{dates(r.created_at)}</td><td>{r.label}<code>{r.code}</code></td><td>{r.promoter}</td><td>{r.member}</td><td>{dates(r.trial_starts_at)} → {dates(r.trial_ends_at)}</td><td>{r.reward_status==='pending_policy'?<span className="account-actions"><button className="secondary" disabled={busy} onClick={()=>void decide(r.id,'granted')}>Grant</button><button className="secondary" disabled={busy} onClick={()=>void decide(r.id,'withheld')}>Withhold</button></span>:<>{r.reward_status}{r.reward_note?<small>{r.reward_note}</small>:null}</>}</td></tr>)}</tbody></table></div>}
 </article>;
}
