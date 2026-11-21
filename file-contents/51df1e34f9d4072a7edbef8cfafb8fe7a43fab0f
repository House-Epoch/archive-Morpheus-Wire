import {useEffect,useState} from 'react';
import {Shield,Users} from 'lucide-react';

type Api=(path:string,method?:string,body?:unknown)=>Promise<any>;
type Member={id:string;display_name:string;status:string;created_at:string;roles:string[];active_projects:number;balance_millicredits:string;provider_cost_estimate_usd:string;last_activity_at:string|null};
const roleLabels:Record<string,string>={member:'Member',beta:'Beta',promoter:'Promoter',it:'IT',admin:'Admin',super_admin:'Super admin'};
const credits=(millicredits:string)=>(Number(millicredits)/1000).toLocaleString(undefined,{maximumFractionDigits:3});

/** Member management: roles are staff bundles, not plans; balances change only through new ledger entries. */
export function AdminMembersPanel({api,isSuperAdmin}:{api:Api;isSuperAdmin:boolean}){
 const [members,setMembers]=useState<Member[]>([]),[actions,setActions]=useState<any[]>([]),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
 const [reason,setReason]=useState(''),[grant,setGrant]=useState<{account:string;amount:string;basis:'promotion'|'correction'}|null>(null);
 async function load(){try{const data=await api('/admin/members');setMembers(data.members);setActions(data.recent_admin_actions);}catch(e){setError((e as Error).message);}}
 useEffect(()=>{void load();},[]);
 async function run(work:()=>Promise<void>,done:string){if(busy)return;setBusy(true);setError('');setNotice('');try{await work();setNotice(done);await load();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <section className="account-card admin-members" aria-label="Members">
  <div className="account-card-heading"><div><h2><Users size={18}/> Members · {members.length}</h2><p className="muted">Roles control staff access. Plans and subscriptions are not configured, so no tier is shown.</p></div></div>
  {error&&<p className="feedback error" role="alert">{error}</p>}{notice&&<p className="feedback" role="status">{notice}</p>}
  <label className="admin-reason">Reason for the next change<input value={reason} maxLength={2000} onChange={e=>setReason(e.target.value)} placeholder="Recorded in the audit log with every grant or revoke"/></label>
  <div className="account-table-wrap"><table><thead><tr><th>Workspace</th><th>Roles</th><th>Stories</th><th>Credits</th><th>Provider cost (est.)</th><th>Last activity</th><th>Actions</th></tr></thead><tbody>
   {members.map(m=><tr key={m.id}><td><strong>{m.display_name}</strong><small className="muted">{m.status} · joined {new Date(m.created_at).toLocaleDateString()}</small></td>
    <td>{m.roles.length?m.roles.map(r=><span key={r} className="account-badge">{roleLabels[r]??r}</span>):<span className="muted">Member</span>}</td>
    <td>{m.active_projects}</td><td>{credits(m.balance_millicredits)}</td><td>${Number(m.provider_cost_estimate_usd).toFixed(2)}</td><td>{m.last_activity_at?new Date(m.last_activity_at).toLocaleDateString():'—'}</td>
    <td className="admin-actions">
     <select aria-label={`Change roles for ${m.display_name}`} disabled={busy||!reason.trim()} value="" onChange={e=>{const [action,role]=e.target.value.split(':');if(!role)return;void run(()=>api(`/admin/members/${m.id}/roles`,'POST',{role,action,reason:reason.trim()}),`${action==='grant'?'Granted':'Revoked'} ${roleLabels[role]??role} for ${m.display_name}.`);}}>
      <option value="">Roles…</option>
      {['beta','promoter','it',...(isSuperAdmin?['admin','super_admin']:[])].map(role=><option key={role} value={`${m.roles.includes(role)?'revoke':'grant'}:${role}`}>{m.roles.includes(role)?'Revoke':'Grant'} {roleLabels[role]}</option>)}
     </select>
     <button className="secondary" disabled={busy||!reason.trim()} onClick={()=>setGrant({account:m.id,amount:'',basis:'promotion'})}>Credits</button>
     {grant?.account===m.id&&<form className="admin-grant" onSubmit={e=>{e.preventDefault();const amount=Number(grant.amount);if(!Number.isInteger(amount)||amount===0)return;void run(()=>api(`/admin/members/${m.id}/credits`,'POST',{amount_credits:amount,basis:grant.basis,reason:reason.trim()}),`Recorded ${amount>0?'+':''}${amount} credits (${grant.basis}) for ${m.display_name}.`).then(()=>setGrant(null));}}>
      <input type="number" step="1" aria-label="Credits" value={grant.amount} onChange={e=>setGrant({...grant,amount:e.target.value})} placeholder="± credits"/>
      <select aria-label="Basis" value={grant.basis} onChange={e=>setGrant({...grant,basis:e.target.value as 'promotion'|'correction'})}><option value="promotion">Promotion</option><option value="correction">Correction</option></select>
      <button className="primary" disabled={busy}>Record entry</button><button type="button" className="secondary" onClick={()=>setGrant(null)}>Cancel</button>
     </form>}
    </td></tr>)}
  </tbody></table></div>
  <details><summary><Shield size={14}/> Recent privileged actions · {actions.length}</summary><ul className="dossier-list">{actions.map((a,i)=><li key={i}>{new Date(a.created_at).toLocaleString()} · {a.action.replaceAll('.',' › ').replaceAll('_',' ')}</li>)}</ul></details>
 </section>;
}
