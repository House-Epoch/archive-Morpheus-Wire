import {useEffect,useRef,useState} from 'react';
import './references.css';
import {uploadReference} from './client';
type Entity={id:string;revision_id:string;display_name:string;entity_kind:string;identity_status:string;appearance?:string};
type Reference={id:string;revision_id:string;entity_id:string;kind:string;branch_label:string;selected:boolean;url:string|null;root_reference_id:string;parent_reference_id:string|null;width:number;height:number;origin?:'generated'|'uploaded'};
type Plan={id:string;revision_id:string;entity_id:string;status:string;prompt:string;input:{kind:string;branch_label:string;max_cost_usd:number;parent_reference_id:string|null;quality:string;size:string};pricing_evidence:{image_output_estimate_usd:number;reserve_recommended_usd:number;image_output_estimate_method:string}};
type State={references:Reference[];plans:Plan[];operations:{id:string;status:string;error_code:string|null;plan_id:string}[];capability:{configured:boolean;model:string}};
type Props={projectId:string;api:(path:string,method?:string,body?:unknown)=>Promise<any>};
export function ReferencePanel({projectId,api}:Props){
 const [state,setState]=useState<State|null>(null),[entities,setEntities]=useState<Entity[]>([]),[entityId,setEntityId]=useState('');
 const [kind,setKind]=useState('root'),[parent,setParent]=useState(''),[description,setDescription]=useState(''),[label,setLabel]=useState('Root identity'),[quality,setQuality]=useState('medium'),[budget,setBudget]=useState('1.00');
 const [presentation,setPresentation]=useState('object');
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const apiRef=useRef(api);apiRef.current=api;
 async function load(){
  const [references,bible]=await Promise.all([apiRef.current(`/projects/${projectId}/references`),apiRef.current(`/projects/${projectId}/bible`)]);
  setState(references);setEntities(bible.entities.filter((entity:Entity)=>['cast','prop','vehicle','animal'].includes(entity.entity_kind)));
 }
 useEffect(()=>{let live=true;const refresh=()=>{if(live)void load().catch(e=>{if(live)setError(e.message);});};refresh();const timer=setInterval(refresh,6000);return()=>{live=false;clearInterval(timer);};},[projectId]);
 const entity=entities.find(row=>row.id===entityId);
 const availableParents=state?.references.filter(row=>row.entity_id===entityId&&row.selected&&(kind==='age'?row.kind==='root':['root','age'].includes(row.kind)))??[];
 async function action(path:string,body:object,message:string){
  if(busy)return;setBusy(true);setError('');setNotice('');
  try{await apiRef.current(path,'POST',body);setNotice(message);await load();}catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 const fileInput=useRef<HTMLInputElement>(null);
 async function upload(file:File){
  if(busy||!entity)return;setBusy(true);setError('');setNotice('');
  try{const result=await uploadReference(projectId,file,{entity_id:entity.id,entity_revision_id:entity.revision_id,kind:kind as 'root'|'age'|'state',branch_label:label.trim(),parent_reference_id:kind==='root'?null:parent||null});setNotice(result.duplicate?'This image is already a reference for this identity.':'Your image was added as a reference. Select it below to use it.');await load();}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 return <section className="reference-panel" aria-label="Reference images">
  <h3>Build the visual identity</h3><p className="muted">Create a single facing reference from reviewed canon. Select a root before deriving ages or appearance states. Location images start from a spatial hero capture and are not available here.</p>
  {error&&<p className="feedback error" role="alert">{error}</p>}{notice&&<p className="feedback" role="status">{notice}</p>}
  <form className="reference-plan-form" onSubmit={e=>{e.preventDefault();if(!entity)return;void action(`/projects/${projectId}/references/plans`,{entity_id:entity.id,expected_entity_revision_id:entity.revision_id,kind,branch_label:label,parent_reference_id:kind==='root'?null:parent,description,quality,presentation,max_cost_usd:Number(budget)},'Reference plan prepared. Review the full prompt and allowance before approving generation.');}}>
   <fieldset disabled={busy}>
    <label>Subject<select value={entityId} required onChange={e=>{setEntityId(e.target.value);setParent('');}}><option value="">Choose an entity</option>{entities.map(row=><option key={row.id} value={row.id}>{row.display_name} · {row.entity_kind}{row.identity_status!=='established'?' · needs identity review':''}</option>)}</select></label>
    {entity&&entity.identity_status!=='established'&&<p className="muted">Review this identity in People & world before creating a reference.</p>}
    <label>Reference type<select value={kind} onChange={e=>{setKind(e.target.value);setParent('');setLabel(e.target.value==='root'?'Root identity':'');}}><option value="root">Root identity</option><option value="age" disabled={entity?.entity_kind!=='cast'}>Age branch from root</option><option value="state">Appearance state</option></select></label>
    {kind!=='root'&&<label>{kind==='age'?'Selected root image':'Selected root or age image'}<select value={parent} required onChange={e=>setParent(e.target.value)}><option value="">Choose one reference</option>{availableParents.map(row=><option key={row.id} value={row.id}>{row.branch_label}</option>)}</select></label>}
    <label>Branch label<input value={label} required maxLength={100} onChange={e=>setLabel(e.target.value)}/></label>
    <label>Presentation<select value={presentation} onChange={e=>setPresentation(e.target.value)}><option value="object">Object · square reference</option><option value="human" disabled={entity?.entity_kind!=='cast'}>Human · neutral full body, 9:16</option><option value="nonhuman">Nonhuman · full body, 9:16</option></select></label>
    <label>Creative brief<textarea value={description} required rows={4} maxLength={8000} placeholder="Describe the appearance to establish or the features to change and preserve." onChange={e=>setDescription(e.target.value)}/></label>
    <label>Image quality<select value={quality} onChange={e=>setQuality(e.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label>
    <label>Approved allowance (USD)<input type="number" min="0.5" max="10" step="0.25" required value={budget} onChange={e=>setBudget(e.target.value)}/></label>
   </fieldset>
   <div className="reference-form-actions">
    <button className="secondary" disabled={busy||!entity||entity.identity_status!=='established'}>Prepare reference plan</button>
    <input ref={fileInput} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(!file||!entity)return;void upload(file);}}/>
    <button type="button" className="secondary" disabled={busy||!entity||entity.identity_status!=='established'||!label.trim()||(kind!=='root'&&!parent)} onClick={()=>fileInput.current?.click()} title="Use your own image as this reference instead of generating one">Upload your own image</button>
   </div>
   <p className="muted">Your own image enters the same lineage as a generated plate: choose the subject, type and label above, then upload a PNG, JPEG or WebP of at least 512 pixels. It still needs to be selected before models or derived plates use it.</p>
  </form>
  {!state?<p>Loading references…</p>:<>
   {!state.capability.configured&&<p className="feedback">Reference generation requires the configured image provider and private storage.</p>}
   {state.plans.filter(plan=>plan.status==='proposed').map(plan=><article className="reference-plan" key={plan.id}>
    <h4>{entities.find(row=>row.id===plan.entity_id)?.display_name} · {plan.input.branch_label}</h4>
    <p>{state.capability.model} · {plan.input.quality} · {plan.input.size} · {plan.input.parent_reference_id?'1 input image':'Text only'}</p>
    <p>Image output estimate ${Number(plan.pricing_evidence.image_output_estimate_usd).toFixed(3)} plus input usage. Reserved allowance: ${Number(plan.input.max_cost_usd).toFixed(2)}. Reported usage is reconciled after generation; this is not a provider invoice.</p>
    {plan.pricing_evidence.image_output_estimate_method==='area_scaled_square_price_estimate'&&<p className="muted">Portrait estimate scales the documented square cost by area. Actual output token usage can differ.</p>}
    <details><summary>Review full generation prompt</summary><p className="working-notes">{plan.prompt}</p></details>
    <button className="primary" disabled={busy||!state.capability.configured} onClick={()=>void action(`/projects/${projectId}/references/plans/${plan.id}/approve`,{expected_revision_id:plan.revision_id},'Generation approved and queued. You can leave this view while it runs.')}>Approve generation · ${Number(plan.input.max_cost_usd).toFixed(2)} allowance</button>
   </article>)}
   {state.operations.slice(0,8).map(operation=><p className="reference-operation" key={operation.id}><strong>{operation.status.replaceAll('_',' ')}</strong>{operation.error_code&&<span className="error-text"> · {operation.error_code.replaceAll('_',' ')}</span>}</p>)}
   {!state.references.length&&<p className="muted">Generated images will appear here with their source lineage. No reference image has been generated yet.</p>}
   <div className="reference-gallery">{state.references.map(reference=><article className="reference-card" key={reference.id}>
    {reference.url?<img src={reference.url} alt={`${entities.find(row=>row.id===reference.entity_id)?.display_name??'Subject'}: ${reference.branch_label}`}/>:<p>Image preview unavailable.</p>}
    <h4>{reference.branch_label}</h4><p>{entities.find(row=>row.id===reference.entity_id)?.display_name} · {reference.kind} · {reference.width} × {reference.height}{reference.origin==='uploaded'?' · your image':''}</p>
    {reference.parent_reference_id&&<p className="muted">Derived from {state.references.find(row=>row.id===reference.parent_reference_id)?.branch_label??reference.parent_reference_id}</p>}
    <button className="secondary" disabled={busy||reference.selected} onClick={()=>void action(`/projects/${projectId}/references/${reference.id}/select`,{expected_revision_id:reference.revision_id},'Reference selected for this branch.')}>{reference.selected?'Selected reference':'Select this reference'}</button>
   </article>)}</div>
  </>}
 </section>;
}
