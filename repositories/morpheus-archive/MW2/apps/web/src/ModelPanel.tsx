import {useEffect,useRef,useState} from 'react';
import './references.css';
import {RiggingPanel} from './RiggingPanel';
type Reference={id:string;revision_id:string;entity_id:string;branch_label:string;kind:string;selected:boolean;url:string|null};
type Plan={id:string;revision_id:string;status:string;input:{height_meters:number;reference_branch_label:string;estimated_credits:number;max_native_credits:number;entity_kind:string}};
type Representation={id:string;revision_id:string;entity_id:string;reference_id:string;artifact_id:string;url:string|null;bounds:{min:number[];max:number[]};readiness:{static_inspection:boolean;pose_ready:boolean;motion_ready:boolean;rig_status:string};validation:{triangles:number;texture_count:number}};
type State={representations:Representation[];plans:Plan[];operations:{id:string;status:string;error_code:string|null}[];capability:{configured:boolean;model:string;estimated_credits:number;budget:{authorized_credits:number;spent_credits:number;held_credits:number}|null}};
type Props={projectId:string;api:(path:string,method?:string,body?:unknown)=>Promise<any>};
export function ModelPanel({projectId,api}:Props){
 const [state,setState]=useState<State|null>(null),[references,setReferences]=useState<Reference[]>([]),[names,setNames]=useState<Record<string,string>>({});
 const [referenceId,setReferenceId]=useState(''),[height,setHeight]=useState('1'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const apiRef=useRef(api);apiRef.current=api;
 async function load(){
  const [models,refs,bible]=await Promise.all([apiRef.current(`/projects/${projectId}/representations`),apiRef.current(`/projects/${projectId}/references`),apiRef.current(`/projects/${projectId}/bible`)]);
  setState(models);setReferences(refs.references);setNames(Object.fromEntries(bible.entities.map((entity:{id:string;display_name:string})=>[entity.id,entity.display_name])));
 }
 useEffect(()=>{let live=true;const refresh=()=>{if(live)void load().catch(e=>{if(live)setError(e.message);});};refresh();const timer=setInterval(refresh,6000);return()=>{live=false;clearInterval(timer);};},[projectId]);
 async function action(path:string,body:object,message:string){
  if(busy)return;setBusy(true);setError('');setNotice('');
  try{await apiRef.current(path,'POST',body);setNotice(message);await load();}catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 const reference=references.find(row=>row.id===referenceId),budget=state?.capability.budget;
 const allowance=budget?budget.authorized_credits-budget.spent_credits-budget.held_credits:0;
 return <section className="reference-panel" aria-label="3D models">
  <h3>Bring an identity into the scene</h3>
  <p className="muted">Build a textured model from one selected reference, then place its validated revision in a production. Set its real-world height before generation.</p>
  {error&&<p className="feedback error" role="alert">{error}</p>}{notice&&<p className="feedback" role="status">{notice}</p>}
  <form className="reference-plan-form" onSubmit={event=>{event.preventDefault();if(!reference)return;void action(`/projects/${projectId}/models/plans`,{reference_id:reference.id,expected_reference_revision_id:reference.revision_id,height_meters:Number(height),max_native_credits:30},'Model plan prepared. Review the source image, scale, and cost before approving.');}}>
   <fieldset disabled={busy}>
    <label>Selected source image<select required value={referenceId} onChange={event=>setReferenceId(event.target.value)}><option value="">Choose one selected reference</option>{references.filter(row=>row.selected).map(row=><option key={row.id} value={row.id}>{names[row.entity_id]} · {row.branch_label} · {row.kind}</option>)}</select></label>
    {reference?.url&&<img src={reference.url} alt={`Model source: ${reference.branch_label}`} style={{maxWidth:160,maxHeight:220,objectFit:'contain'}}/>}
    <label>Model height (meters)<input type="number" min="0.001" max="10000" step="any" required value={height} onChange={event=>setHeight(event.target.value)}/></label>
   </fieldset>
   <button className="secondary" disabled={busy||!reference}>Prepare model plan</button>
  </form>
  {!state?<p>Loading models…</p>:<>
   <p className="muted">{state.capability.model} · textured model: {state.capability.estimated_credits} Meshy credits · authorized allowance available: {allowance} Meshy credits.</p>
   <p className="muted">Meshy 7 is documented as deprecated. A rejected request stays blocked; another model version is never substituted. Provider credits are tracked separately from dollars.</p>
   {!state.capability.configured&&<p className="feedback">The Meshy provider is not configured.</p>}
   {state.capability.configured&&!budget&&<p className="feedback">Generation needs a recorded Meshy spending allowance for this account.</p>}
   {state.plans.filter(plan=>plan.status==='proposed').map(plan=><article className="reference-plan" key={plan.id}>
    <h4>{plan.input.reference_branch_label} · textured 3D model</h4>
    <p>One selected image · {plan.input.height_meters} m tall · approximately 30,000 triangles · {plan.input.estimated_credits} Meshy credits.</p>
    <p className="muted">The original model and textures are retained. The scene copy is grounded, centered, and measured in meters.{plan.input.entity_kind==='cast'?' Character rigging and pose compatibility need further work before motion.':''}</p>
    <button className="primary" disabled={busy||!state.capability.configured||allowance<plan.input.estimated_credits} onClick={()=>void action(`/projects/${projectId}/models/plans/${plan.id}/approve`,{expected_revision_id:plan.revision_id},'Model generation queued. Progress continues while you work elsewhere.')}>Approve generation · {plan.input.estimated_credits} Meshy credits</button>
   </article>)}
   {state.operations.slice(0,8).map(operation=><p className="reference-operation" key={operation.id}><strong>{operation.status.replaceAll('_',' ')}</strong>{operation.error_code&&<span className="error-text"> · {operation.error_code.replaceAll('_',' ')}</span>}</p>)}
   {!state.representations.length&&<p className="muted">Validated 3D models will appear here after generation.</p>}
   <div className="canon-grid">{state.representations.map(model=><article className="canon-card" key={model.id}>
    <h4>{names[model.entity_id]} · {references.find(row=>row.id===model.reference_id)?.branch_label}</h4>
    <p>{model.validation.triangles.toLocaleString()} triangles · {model.validation.texture_count} textures · {((model.bounds.max[1]??0)-(model.bounds.min[1]??0)).toFixed(3)} m tall</p>
    <p>{model.readiness.static_inspection?'Ready for static staging':'Static validation incomplete'} · {model.readiness.pose_ready?'Pose ready':'Pose unavailable'} · {model.readiness.motion_ready?'Motion ready':'Motion unavailable'}</p>
    {model.url&&<a className="secondary" href={model.url} target="_blank" rel="noreferrer">Download validated GLB</a>}
   </article>)}</div>
  </>}
  {state&&<RiggingPanel projectId={projectId} api={api} representations={state.representations} names={names}/>}
 </section>;
}
