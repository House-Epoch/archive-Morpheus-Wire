import {lazy,Suspense,useCallback,useEffect,useState} from 'react';
import {newClientId} from './client';
import {Camera,Check,Image,LoaderCircle,Plus,Save,Sparkles,Video} from 'lucide-react';
import {emptyScene,type SceneDraft,type SceneNode,type SpatialCamera} from '@morpheus-wire/spatial';
import type {EntityRow} from './bible-model';
const Viewport=lazy(()=>import('./SpatialPanel').then(m=>({default:m.Viewport})));

type Api=(path:string,method?:string,body?:unknown)=>Promise<any>;
type Stage={entity:{id:string;revision_id:string;display_name:string};blockout:null|{id:string;revision_id:string;entity_revision_id:string;state:SceneDraft;recipe:any;origin:string};heroes:any[];plans:any[];operations:any[];readiness:{bible_approved_for_this_revision:boolean;style_set:boolean;storage:boolean;text_provider:boolean;hero_size:string}};
type Props={projectId:string;entity:EntityRow;api:Api;readOnly:boolean;allowance:number};
const HERO_ASPECT=1536/1024;

/** Locations are spatial-first: block out the place, fly the hero camera, then derive the hero image from that exact view. */
export function LocationStage({projectId,entity,api,readOnly,allowance}:Props){
 const [stage,setStage]=useState<Stage|null>(null),[draft,setDraft]=useState<SceneDraft>(()=>({...emptyScene(),camera:{...emptyScene().camera,aspect:HERO_ASPECT}})),[dirty,setDirty]=useState(false);
 const [selected,setSelected]=useState(''),[pilot,setPilot]=useState(false),[tool,setTool]=useState<'translate'|'rotate'|'scale'>('translate');
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [guidance,setGuidance]=useState(''),[draftCap,setDraftCap]=useState('0.60'),[heroBrief,setHeroBrief]=useState(''),[heroQuality,setHeroQuality]=useState<'low'|'medium'|'high'>('medium'),[heroCap,setHeroCap]=useState('1.00');
 const base=`/projects/${projectId}/locations/${entity.id}`;
 const resolveModel=useCallback(async()=>{throw new Error('Blockouts use primitives only.');},[]);
 const resolveRig=useCallback(async()=>{throw new Error('Blockouts have no rigs.');},[]);
 async function refresh(){const next:Stage=await api(`${base}/stage`);setStage(next);if(next.blockout&&!dirty){setDraft(next.blockout.state);}return next;}
 useEffect(()=>{setDirty(false);void refresh().catch(e=>setError((e as Error).message));},[entity.id,entity.revision_id]);
 useEffect(()=>{const running=stage?.operations.some(o=>['queued','running'].includes(o.status));if(!running)return;const timer=setInterval(()=>void refresh().catch(()=>{}),4000);return()=>clearInterval(timer);},[stage?.operations.map(o=>`${o.id}:${o.status}`).join(',')]);
 async function run(work:()=>Promise<void>,done?:string){if(busy)return;setBusy(true);setError('');setNotice('');try{await work();if(done)setNotice(done);await refresh();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 const edit=(change:(prior:SceneDraft)=>SceneDraft)=>{setDraft(change);setDirty(true);};
 function add(kind:'room'|'box'|'cylinder'){
  const id=newClientId();const geometry=kind==='room'?{kind,width:6,depth:5,height:3,wall_thickness:0.2,floor:true,ceiling:false,openings:[]}:kind==='box'?{kind,width:1,height:1,depth:1}:{kind,radius:0.4,height:1.5};
  edit(prior=>({...prior,nodes:[...prior.nodes,{id,name:kind==='room'?'Room':kind==='box'?'Block':'Column',entity_id:entity.id,entity_revision_id:entity.revision_id,parent_id:null,geometry,transform:{position:[0,kind==='room'?0:kind==='box'?0.5:0.75,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:kind==='room'?'#8995a4':'#a08d6a',visible:true,semantic_role:kind==='room'?'structure':'landmark'} as SceneNode]}));setSelected(id);
 }
 const save=()=>run(async()=>{const result=await api(`${base}/blockout`,'PUT',{expected_revision_id:stage?.blockout?.revision_id??null,expected_entity_revision_id:entity.revision_id,scene:draft});setDraft(result.blockout.state);setDirty(false);},'Blockout saved as the spatial truth for this location.');
 const askAstra=()=>run(async()=>{await api(`${base}/blockout/draft`,'POST',{expected_entity_revision_id:entity.revision_id,expected_blockout_revision_id:stage?.blockout?.revision_id??null,guidance:guidance.trim(),max_cost_usd:Number(draftCap)});setDirty(false);},'Astra is drafting the blockout from the dossier.');
 const captureHero=()=>run(async()=>{
  if(dirty||!stage?.blockout)throw new Error('Save the blockout before capturing the hero view.');
  const {captureFrozen}=await import('./SpatialPanel');
  const frozen=structuredClone(stage.blockout.state);frozen.camera={...frozen.camera,aspect:HERO_ASPECT};
  const png=await captureFrozen(frozen,resolveModel,resolveRig);
  const result=await api(`${base}/hero`,'POST',{expected_blockout_revision_id:stage.blockout.revision_id,capture_png:png,description:heroBrief.trim(),quality:heroQuality,max_cost_usd:Number(heroCap)});
  await api(`/projects/${projectId}/references/plans/${result.plan.id}/approve`,'POST',{expected_revision_id:result.plan.revision_id});
 },'Hero view captured. The finished hero image is being generated from this exact camera.');
 const selectHero=(hero:any)=>run(()=>api(`/projects/${projectId}/references/${hero.id}/select`,'POST',{expected_revision_id:hero.revision_id}),'Hero image selected as the visual anchor for this location.');
 const node=draft.nodes.find(n=>n.id===selected);
 const running=stage?.operations.filter(o=>['queued','running'].includes(o.status))??[];
 const readyForHero=!!stage?.blockout&&!dirty&&stage.readiness.bible_approved_for_this_revision&&stage.readiness.style_set&&stage.readiness.storage;
 return <section className="location-stage" aria-label="Location stage">
  {error&&<p className="feedback error" role="alert">{error}</p>}{notice&&<p className="feedback" role="status"><Check size={14}/> {notice}</p>}
  <div className="stage-toolbar">
   <div className="stage-tools">
    <button className="secondary" disabled={readOnly||busy} onClick={()=>add('room')}><Plus size={14}/> Room</button>
    <button className="secondary" disabled={readOnly||busy} onClick={()=>add('box')}><Plus size={14}/> Block</button>
    <button className="secondary" disabled={readOnly||busy} onClick={()=>add('cylinder')}><Plus size={14}/> Column</button>
    <div className="segmented">{(['translate','rotate','scale'] as const).map(t=><button key={t} role="tab" aria-selected={tool===t} onClick={()=>setTool(t)}>{t==='translate'?'Move':t==='rotate'?'Rotate':'Scale'}</button>)}</div>
    <button className={pilot?'primary':'secondary'} onClick={()=>setPilot(p=>!p)}><Video size={14}/> {pilot?'Unpilot hero camera':'Pilot hero camera'}</button>
   </div>
   <button className="primary" disabled={readOnly||busy||!dirty} onClick={()=>void save()}><Save size={14}/> Save blockout</button>
  </div>
  <div className="stage-layout">
   <div className="stage-viewport" style={{aspectRatio:String(HERO_ASPECT)}}>
    <Suspense fallback={<div className="loading">Opening the stage…</div>}>
     <Viewport draft={draft} selected={selected} pilot={pilot} grid tool={tool} onSelect={setSelected} onTransform={(id,transform)=>edit(prior=>({...prior,nodes:prior.nodes.map(n=>n.id===id?{...n,transform}:n)}))} onCamera={camera=>edit(prior=>({...prior,camera:{...camera,name:'Hero camera',aspect:HERO_ASPECT} as SpatialCamera}))} onError={setError} resolveModel={resolveModel} resolveRig={resolveRig}/>
    </Suspense>
   </div>
   <aside className="stage-side">
    <section className="stage-card"><p className="eyebrow"><Sparkles size={12}/> Draft with Astra</p><p className="muted">Astra turns this location's dossier (areas, openings, scale) into an editable blockout with a suggested hero camera. It never invents architecture the source contradicts; assumptions are listed.</p><textarea rows={2} maxLength={2000} value={guidance} onChange={e=>setGuidance(e.target.value)} placeholder="Optional guidance, e.g. keep the north door on the left of the hero view." disabled={readOnly||busy}/><div className="analysis-actions"><label>Limit (USD)<input type="number" min="0.10" max="5" step="0.10" value={draftCap} onChange={e=>setDraftCap(e.target.value)}/></label><button className="secondary" disabled={readOnly||busy||!stage?.readiness.text_provider||Number(draftCap)>allowance||running.length>0} onClick={()=>void askAstra()}>{running.some(o=>o.operation_type==='location.recipe')?<LoaderCircle size={14} className="spin"/>:<Sparkles size={14}/>} Draft blockout</button></div>{stage?.blockout?.recipe&&<details><summary>Astra's assumptions · {stage.blockout.recipe.open_questions?.length??0}</summary><p>{stage.blockout.recipe.summary}</p><ul className="dossier-list">{(stage.blockout.recipe.open_questions??[]).map((q:string,i:number)=><li key={i}>{q}</li>)}</ul></details>}</section>
    {node&&<section className="stage-card"><p className="eyebrow">Selected · {node.name}</p><label>Name<input value={node.name} maxLength={120} disabled={readOnly} onChange={e=>edit(prior=>({...prior,nodes:prior.nodes.map(n=>n.id===node.id?{...n,name:e.target.value}:n)}))}/></label>{node.geometry.kind==='room'&&<div className="form-grid">{(['width','depth','height'] as const).map(field=><label key={field}>{field[0]!.toUpperCase()+field.slice(1)} (m)<input type="number" min={0.5} step={0.1} value={(node.geometry as any)[field]} disabled={readOnly} onChange={e=>{const value=e.target.valueAsNumber;if(Number.isFinite(value)&&value>=0.5)edit(prior=>({...prior,nodes:prior.nodes.map(n=>n.id===node.id&&n.geometry.kind==='room'?{...n,geometry:{...n.geometry,[field]:value}}:n)}));}}/></label>)}<label>Ceiling<select value={String(node.geometry.ceiling)} disabled={readOnly} onChange={e=>edit(prior=>({...prior,nodes:prior.nodes.map(n=>n.id===node.id&&n.geometry.kind==='room'?{...n,geometry:{...n.geometry,ceiling:e.target.value==='true'}}:n)}))}><option value="false">Open</option><option value="true">Closed</option></select></label><button className="secondary" disabled={readOnly} onClick={()=>edit(prior=>({...prior,nodes:prior.nodes.map(n=>n.id===node.id&&n.geometry.kind==='room'?{...n,geometry:{...n.geometry,openings:[...n.geometry.openings,{id:newClientId(),wall:'north' as const,offset:Math.max(0,n.geometry.width/2-0.45),bottom:0,width:0.9,height:2.1}]}}:n)}))}>+ Doorway (north wall)</button></div>}<button className="secondary" disabled={readOnly} onClick={()=>{edit(prior=>({...prior,nodes:prior.nodes.filter(n=>n.id!==node.id&&n.parent_id!==node.id)}));setSelected('');}}>Remove</button></section>}
    <section className="stage-card"><p className="eyebrow"><Camera size={12}/> Hero image</p>
     <p className="muted">Fly the hero camera, save, then capture. The finished image is generated from this exact view ({stage?.readiness.hero_size.replace('x',' × ')}) and becomes the visual anchor for the location; the blockout stays the spatial truth.</p>
     {!stage?.readiness.bible_approved_for_this_revision&&<p className="approval-blocker">Approve the Bible for this location revision before generating a hero image.</p>}
     {!stage?.readiness.style_set&&<p className="approval-blocker">Set the visual direction in Style first.</p>}
     <textarea rows={3} maxLength={8000} value={heroBrief} onChange={e=>setHeroBrief(e.target.value)} placeholder="Creative brief for the finished view: time of day, weather, wear, what should read first." disabled={readOnly||busy}/>
     <div className="analysis-actions"><label>Quality<select value={heroQuality} onChange={e=>setHeroQuality(e.target.value as any)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label><label>Limit (USD)<input type="number" min="0.50" max="10" step="0.10" value={heroCap} onChange={e=>setHeroCap(e.target.value)}/></label><button className="primary" disabled={readOnly||busy||!readyForHero||heroBrief.trim().length<3||Number(heroCap)>allowance} onClick={()=>void captureHero()}>{running.some(o=>o.operation_type==='reference.image')?<LoaderCircle size={14} className="spin"/>:<Image size={14}/>} Capture & generate hero</button></div>
     {running.map(o=><p key={o.id} className="muted"><LoaderCircle size={12} className="spin"/> {o.operation_type==='location.recipe'?'Astra is drafting the blockout':'Generating the hero image'} · {o.status.replaceAll('_',' ')}</p>)}
     {stage?.operations.filter(o=>o.status==='blocked').slice(0,2).map(o=><p key={o.id} className="error-text">{o.operation_type==='location.recipe'?'Blockout draft':'Hero image'} stopped: {o.error_code?.replaceAll('_',' ')}</p>)}
     {!!stage?.heroes.length&&<div className="hero-grid">{stage.heroes.map(hero=><figure key={hero.id} className={hero.selected?'hero selected':'hero'}>{hero.url?<img src={hero.url} alt={`Hero view of ${entity.display_name}`}/>:<div className="hero-missing">Image unavailable</div>}<figcaption>{hero.selected?<><Check size={12}/> Selected hero</>:<button className="secondary" disabled={readOnly||busy} onClick={()=>void selectHero(hero)}>Use as hero</button>}<small className="muted">{new Date(hero.created_at).toLocaleString()}</small></figcaption></figure>)}</div>}
    </section>
   </aside>
  </div>
 </section>;
}
