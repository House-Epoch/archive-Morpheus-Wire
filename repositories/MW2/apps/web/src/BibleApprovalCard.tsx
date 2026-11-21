import {useState} from 'react';
import {CheckCircle2,ShieldCheck,TriangleAlert} from 'lucide-react';
import {label,type ApprovalStatus} from './bible-model';

type Props={approval:ApprovalStatus|undefined;busy:boolean;readOnly:boolean;onApprove:(note:string)=>Promise<void>};
/** Gate 1: the human freeze point before references and location work. Approves an exact snapshot, never "whatever is current". */
export function BibleApprovalCard({approval,busy,readOnly,onApprove}:Props){
 const [note,setNote]=useState(''),[confirm,setConfirm]=useState(false);
 if(!approval)return null;
 const ready=approval.blockers.length===0&&approval.status!=='approved';
 return <section className={`approval-card approval-${approval.status}`} aria-label="Bible approval">
  <header><ShieldCheck size={18}/><div><p className="eyebrow">Bible approval</p><strong>{label(approval.status)}</strong></div></header>
  <ul className="approval-scope">
   <li>{approval.scope.identities} identities</li><li>{approval.scope.events} events</li><li>{approval.scope.dialogues} spoken lines</li>
   <li>{approval.scope.style_revision_id?'Visual direction set':'No visual direction yet'}</li>
  </ul>
  {approval.open_items>0&&<p className="approval-open"><TriangleAlert size={14}/> {approval.scope.open_findings} open {approval.scope.open_findings===1?'question':'questions'} and {approval.scope.candidate_dialogues} {approval.scope.candidate_dialogues===1?'line':'lines'} still need review. You can approve with them open; they stay visible.</p>}
  {approval.blockers.map(code=><p key={code} className="approval-blocker">{label(code)}</p>)}
  {approval.status==='approved'&&approval.latest&&<p className="muted"><CheckCircle2 size={14}/> Approved {new Date(approval.latest.created_at).toLocaleString()}{approval.latest.note?` — ${approval.latest.note}`:''}. Reference images and location builds can now be planned for these identities.</p>}
  {approval.status==='stale'&&<p className="muted">The Bible changed after the last approval. Review the changes, then approve again to unlock generation for the new revisions.</p>}
  {ready&&!confirm&&<button className="primary" disabled={busy||readOnly} onClick={()=>setConfirm(true)}>Approve the Bible</button>}
  {ready&&confirm&&<div className="approval-confirm">
   <p>Approving freezes this exact scope. Later edits will show as “changed since approval” and need a new approval before they reach generation.</p>
   <label>Note <span className="muted">(optional)</span><input value={note} maxLength={4000} onChange={e=>setNote(e.target.value)} placeholder="What you checked before approving"/></label>
   <div className="analysis-actions"><button className="primary" disabled={busy} onClick={()=>void onApprove(note).then(()=>{setConfirm(false);setNote('');})}>Confirm approval{approval.open_items>0?` · ${approval.open_items} open items acknowledged`:''}</button><button className="secondary" type="button" disabled={busy} onClick={()=>setConfirm(false)}>Not yet</button></div>
  </div>}
 </section>;
}
