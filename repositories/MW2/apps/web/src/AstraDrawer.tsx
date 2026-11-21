import {useState} from 'react';
import {LoaderCircle,Sparkles} from 'lucide-react';
import {label,type EntityRow,type Proposal} from './bible-model';

type Props={entity:EntityRow|null;proposals:Proposal[];busy:boolean;readOnly:boolean;available:boolean;allowance:number;onPropose:(entity:EntityRow,instruction:string,maxCost:number)=>Promise<void>;onDecide:(proposal:Proposal,decision:'apply'|'reject',reason:string)=>Promise<void>};
/** Astra as an editor: describe the change, see the drafted revision and its impact, then decide. Nothing changes until you apply it. */
export function AstraDrawer({entity,proposals,busy,readOnly,available,allowance,onPropose,onDecide}:Props){
 const [instruction,setInstruction]=useState(''),[cap,setCap]=useState('0.50'),[reason,setReason]=useState('');
 const related=entity?proposals.filter(p=>p.entity_id===entity.id):proposals.filter(p=>['drafting','proposed'].includes(p.status));
 const pending=related.some(p=>['drafting','proposed'].includes(p.status));
 const canAsk=!!entity&&available&&!readOnly&&!busy&&!pending&&instruction.trim().length>=3&&Number(cap)>0&&Number(cap)<=allowance;
 return <section className="astra-drawer" aria-label="Astra">
  <header><Sparkles size={18}/><div><p className="eyebrow">Astra</p><strong>{entity?`Change ${entity.display_name}`:'Edits with Astra'}</strong></div></header>
  {entity?<>
   <p className="muted">Describe the change in plain words. Astra drafts the revised dossier, lists what changes, and shows where this identity is already used. You decide whether to apply it.</p>
   <textarea rows={3} maxLength={4000} value={instruction} disabled={!available||readOnly||pending} onChange={e=>setInstruction(e.target.value)} placeholder={`e.g. Give ${entity.display_name} red hair instead of blonde, from the start of the story.`}/>
   <div className="analysis-actions"><label>Limit (USD)<input type="number" min="0.10" max="5" step="0.10" value={cap} onChange={e=>setCap(e.target.value)}/></label><button className="primary" disabled={!canAsk} onClick={()=>void onPropose(entity,instruction.trim(),Number(cap)).then(()=>setInstruction(''))}>{busy?<LoaderCircle size={15} className="spin"/>:<Sparkles size={15}/>} Draft the change</button></div>
   {!available&&<p className="muted">Astra editing needs the text provider configured and an available allowance.</p>}
   {pending&&<p className="muted">A draft for this identity is already open below. Decide on it before asking for another.</p>}
  </>:<p className="muted">Open a cast member, location or prop and ask Astra to change it. Open drafts across the Bible appear below.</p>}
  <div className="proposal-list">{related.map(p=><article key={p.id} className={`proposal proposal-${p.status}`}>
   <p className="eyebrow">{label(p.status)}{p.operation_status&&p.status==='drafting'?` · ${p.operation_status.replaceAll('_',' ')}`:''}{p.estimated_cost_usd?` · about $${Number(p.estimated_cost_usd).toFixed(3)}`:''}</p>
   <p className="proposal-instruction">“{p.instruction}”</p>
   {p.status==='blocked'&&<p className="error-text">{p.error_code?.replaceAll('_',' ')??'Astra could not draft this change.'}</p>}
   {p.proposal&&<>
    <p>{p.proposal.rationale}</p>
    {p.proposal.unchanged&&<p className="muted">Astra found nothing it could change without inventing story facts.</p>}
    {p.changes.length>0&&<details open={p.status==='proposed'}><summary>What changes · {p.changes.length}</summary><ul className="dossier-list">{p.changes.map((c,i)=><li key={i}>{c}</li>)}</ul></details>}
    {p.proposal.caution&&<p className="approval-open">{p.proposal.caution}</p>}
    <details><summary>Where this identity is used</summary><ul className="dossier-list"><li>{p.impact.reference_images??0} reference images{Array.isArray(p.impact.reference_branches)&&p.impact.reference_branches.length?` (${p.impact.reference_branches.join(', ')})`:''}</li><li>{p.impact.models??0} 3D models</li><li>{p.impact.dialogue_lines??0} spoken lines</li><li>{p.impact.events??0} events</li>{p.impact.bible_approval_becomes_stale&&<li>The Bible approval will need renewing.</li>}</ul>{p.impact.note&&<p className="muted">{p.impact.note}</p>}</details>
   </>}
   {p.status==='proposed'&&!readOnly&&<div className="proposal-decision">
    <input value={reason} maxLength={4000} onChange={e=>setReason(e.target.value)} placeholder="Why you are applying or declining"/>
    <div className="analysis-actions"><button className="primary" disabled={busy||!reason.trim()||p.proposal?.unchanged} onClick={()=>void onDecide(p,'apply',reason.trim()).then(()=>setReason(''))}>Apply change</button><button className="secondary" disabled={busy||!reason.trim()} onClick={()=>void onDecide(p,'reject',reason.trim()).then(()=>setReason(''))}>Decline</button></div>
   </div>}
   {p.decided_at&&<small className="muted">{label(p.status)} {new Date(p.decided_at).toLocaleString()}{p.decision_reason?` — ${p.decision_reason}`:''}</small>}
  </article>)}</div>
 </section>;
}
