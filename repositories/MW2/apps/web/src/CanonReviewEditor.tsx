import {useState} from 'react';
export type Evidence={source_id:string;source_revision_id:string;quote:string;source_start?:number;source_end?:number;quote_occurrences?:number[]};
export type CanonRow={id:string;revision_id:string;display_name?:string;entity_kind?:string;identity_status?:string;aliases?:string[];summary?:string;appearance?:string;psychology?:string;voice?:string;dossier?:Record<string,any>;title?:string;description?:string;time_description?:string;time_certainty?:string;text?:string;language?:string;delivery_intent?:string;speaker_entity_id?:string;speaker_kind?:string;event_id?:string;candidate?:boolean;status?:string;kind?:string;resolution?:string;notes?:string;evidence?:Evidence[];entity_id?:string;predicate?:string;value?:string;certainty?:string;from_entity_id?:string;to_entity_id?:string;relationship_type?:string;origin?:string};
type Props={row:CanonRow;category:string;entities:CanonRow[];events:CanonRow[];busy:boolean;save:(input:object)=>Promise<void>;cancel:()=>void};
type DossierField={path:string;title:string;long?:boolean;list?:boolean;options?:string[]};
/** Scalar dossier fields editable by hand. Structured lists (states, stages, areas) are edited with Astra so evidence stays attached. */
function dossierFields(kind:string):DossierField[]{
 if(kind==='cast')return [{path:'core_identity.species',title:'Species'},{path:'core_identity.race_ethnicity',title:'Race or ethnicity'},{path:'core_identity.gender',title:'Gender'},{path:'core_identity.physical_baseline',title:'Physical baseline',long:true},{path:'core_identity.role_in_story',title:'Role in the story',long:true},{path:'psychology.temperament',title:'Temperament'},{path:'psychology.core_traits',title:'Core traits',list:true},{path:'psychology.motivations',title:'Motivations',list:true},{path:'psychology.fears',title:'Fears',list:true},{path:'psychology.emotional_tendencies',title:'Emotional tendencies',long:true},{path:'psychology.notes',title:'Psychology notes',long:true},{path:'voice.pitch',title:'Voice pitch'},{path:'voice.timbre',title:'Timbre'},{path:'voice.pace',title:'Pace'},{path:'voice.rhythm',title:'Rhythm'},{path:'voice.cadence',title:'Cadence'},{path:'voice.mannerisms',title:'Mannerisms',list:true},{path:'voice.notes',title:'Voice notes',long:true}];
 if(kind==='location')return [{path:'identity.setting_kind',title:'Setting',options:['interior','exterior','mixed','vehicle_interior','abstract','unknown']},{path:'identity.setting',title:'Where',long:true},{path:'identity.era_or_period',title:'Era or period'},{path:'identity.significance',title:'Significance',long:true},{path:'spatial_structure.layout',title:'Layout',long:true},{path:'spatial_structure.scale_notes',title:'Scale'},{path:'appearance.description',title:'Look',long:true},{path:'appearance.lighting',title:'Lighting'},{path:'appearance.atmosphere',title:'Atmosphere'},{path:'appearance.materials',title:'Materials',list:true}];
 if(kind==='prop')return [{path:'identity.category',title:'Category'},{path:'identity.significance',title:'Significance',long:true},{path:'physical.description',title:'Description',long:true},{path:'physical.size',title:'Size'},{path:'physical.materials',title:'Materials',list:true},{path:'physical.distinguishing_marks',title:'Distinguishing marks'},{path:'behavior.capability_class',title:'Handling',options:['static','movable','attachable','articulated','stateful','unknown']},{path:'behavior.articulation',title:'Moving parts'},{path:'behavior.how_it_is_used',title:'How it is used',long:true}];
 return [{path:'identity.category',title:'Category'},{path:'identity.significance',title:'Significance',long:true},{path:'physical.description',title:'Description',long:true},{path:'physical.size',title:'Size'},{path:'physical.distinguishing_marks',title:'Distinguishing marks'},{path:'behavior.description',title:'Behavior',long:true},{path:'behavior.capability_class',title:'Handling',options:['static','movable','attachable','articulated','stateful','living','unknown']}];
}

export function CanonReviewEditor({row,category,entities,events,busy,save,cancel}:Props){
 const [speaker,setSpeaker]=useState(row.speaker_kind==='cast'?row.speaker_entity_id??'unknown':row.speaker_kind??'unknown');
 const [status,setStatus]=useState(row.status??'unresolved');
 return <form className="canon-review-editor" aria-label="Canon correction" onSubmit={e=>{
  e.preventDefault();const form=new FormData(e.currentTarget),text=(key:string)=>String(form.get(key)??'');
  const input:Record<string,unknown>={expected_revision_id:row.revision_id,reason:text('reason')};
  if(category==='entities'){for(const key of ['display_name','identity_status','summary','appearance','psychology','voice'])input[key]=text(key);
   if(row.dossier?.kind){const dossier=JSON.parse(JSON.stringify(row.dossier));for(const field of dossierFields(row.dossier.kind)){const value=text(`dossier.${field.path}`);const [group,name]=field.path.split('.') as [string,string];dossier[group]??={};dossier[group][name]=field.list?value.split(',').map(v=>v.trim()).filter(Boolean):value;}input.dossier=dossier;}}
  if(category==='claims')for(const key of ['value','certainty'])input[key]=text(key);
  if(category==='conflicts')Object.assign(input,{kind:text('kind'),status,resolution:status==='resolved'?text('resolution'):''});
  if(category==='dialogues')Object.assign(input,{speaker_kind:['unknown','narrator'].includes(speaker)?speaker:'cast',speaker_entity_id:['unknown','narrator'].includes(speaker)?null:speaker,speaker_revision_id:entities.find(entity=>entity.id===speaker)?.revision_id??null,event_id:text('event_id')||null,event_revision_id:events.find(event=>event.id===text('event_id'))?.revision_id??null,text:text('text'),language:text('language'),delivery_intent:text('delivery_intent')});
  void save(input);
 }}>
  <h3>Review {row.display_name??row.predicate??(category==='dialogues'?'dialogue':'finding')}</h3>
  <p className="muted">Corrections create a new revision and keep the original source evidence. Explain what changed so the story remains traceable.</p>
  <fieldset disabled={busy}>
   {category==='entities'&&<>
    <label>Display name<input name="display_name" required maxLength={160} defaultValue={row.display_name}/></label>
    <label>Identity<select name="identity_status" defaultValue={row.identity_status==='established'?'established':'unresolved'}><option value="unresolved">Unresolved identity</option><option value="established">Established identity</option></select></label>
    {(['summary','appearance','psychology','voice'] as const).map(key=><label key={key}>{key[0]!.toUpperCase()+key.slice(1)}<textarea name={key} rows={3} maxLength={10000} defaultValue={row[key]}/></label>)}
    {row.dossier?.kind&&<details className="dossier-edit" open><summary>Dossier details</summary><p className="muted">Life stages, appearance states, areas and other structured lists stay as they are here; change those with Astra so evidence and downstream uses are tracked.</p><div className="form-grid">{dossierFields(row.dossier.kind).map(field=>{const [group,name]=field.path.split('.') as [string,string];const value=row.dossier?.[group]?.[name];return <label key={field.path}>{field.title}{field.options?<select name={`dossier.${field.path}`} defaultValue={value??'unknown'}>{field.options.map(o=><option key={o} value={o}>{o.replaceAll('_',' ')}</option>)}</select>:field.long?<textarea name={`dossier.${field.path}`} rows={2} maxLength={6000} defaultValue={Array.isArray(value)?value.join(', '):value??''}/>:<input name={`dossier.${field.path}`} maxLength={1000} defaultValue={Array.isArray(value)?value.join(', '):value??''}/>}{field.list&&<small className="muted">Comma-separated</small>}</label>;})}</div></details>}
    <p className="muted">Bound dialogue using this identity will return to review. Review each line against the corrected identity before using it in outputs.</p>
   </>}
   {category==='claims'&&<><label>Claim value<textarea name="value" required rows={3} maxLength={10000} defaultValue={row.value}/></label><label>Certainty<select name="certainty" defaultValue={row.certainty}>{['established','inferred','disputed','unknown'].map(value=><option key={value} value={value}>{value}</option>)}</select></label></>}
   {category==='conflicts'&&<>
    <label>Classification<select name="kind" required defaultValue={row.kind==='unreviewed'?'':row.kind??''}><option value="" disabled>Choose a classification</option><option value="uncertainty">Open question / uncertainty</option><option value="contradiction">Contradictory assertions</option></select></label>
    <p className="muted">An unanswered question is uncertainty. A contradiction requires incompatible claims about the same fact.</p>
    <label>Review state<select value={status} onChange={e=>setStatus(e.target.value)}><option value="unresolved">Keep open</option><option value="resolved">Resolved</option></select></label>
    {status==='resolved'&&<label>Resolution<textarea name="resolution" required rows={3} maxLength={10000} defaultValue={row.resolution}/></label>}
   </>}
   {category==='dialogues'&&<>
    <label>Speaker<select value={speaker} onChange={e=>setSpeaker(e.target.value)}><option value="unknown">Unknown speaker</option><option value="narrator">Explicit narrator</option>{entities.filter(e=>e.entity_kind==='cast').map(entity=><option key={entity.id} value={entity.id}>{entity.display_name}{entity.identity_status!=='established'?' · identity unresolved':''}</option>)}</select></label>
    <label>Event<select name="event_id" defaultValue={row.event_id??''}><option value="">Event unresolved</option>{events.map(event=><option key={event.id} value={event.id}>{event.title}</option>)}</select></label>
    <label>Dialogue text<textarea name="text" required rows={3} maxLength={10000} defaultValue={row.text}/></label>
    <label>Language<input name="language" minLength={2} maxLength={40} required defaultValue={row.language??'en'}/></label>
    <label>Delivery intent<textarea name="delivery_intent" rows={2} maxLength={2000} defaultValue={row.delivery_intent}/></label>
    <p className="muted">Unresolved speakers or events remain candidates. Changing words records authored dialogue; it does not rewrite the source quotation.</p>
   </>}
   <label>Reason for correction<textarea name="reason" required maxLength={10000} rows={3}/></label>
  </fieldset>
  <div className="analysis-actions"><button className="primary" disabled={busy}>Save canon correction</button><button className="secondary" type="button" disabled={busy} onClick={cancel}>Cancel correction</button></div>
 </form>;
}
