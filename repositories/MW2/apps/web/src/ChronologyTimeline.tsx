import {useState} from 'react';
import {ArrowRight,Clock3} from 'lucide-react';
import {StoryText} from './StoryText';
import {label,stateName,type Bible,type EntityRow,type EventRow} from './bible-model';

type Props={bible:Bible;entities:EntityRow[];focusEntityId?:string;onOpenEntity:(id:string)=>void;onOpenEvent:(id:string)=>void;compact?:boolean};
/** The Chrono lens: what happens, to whom, where, and what changed. One underlying timeline; the dossier shows a filtered slice. */
export function ChronologyTimeline({bible,entities,focusEntityId,onOpenEntity,onOpenEvent,compact}:Props){
 const [zoom,setZoom]=useState<'story'|'detail'>(compact?'story':'detail');
 const participants=(event:EventRow)=>(bible.event_participants??[]).filter(p=>(p as any).event_id===event.id).map(p=>(p as any).entity_id as string);
 const events=((bible.events??[]) as EventRow[]).filter(event=>!focusEntityId||event.location_entity_id===focusEntityId||participants(event).includes(focusEntityId)||(event.state_changes??[]).some(c=>c.entity_id===focusEntityId)).sort((a,b)=>(a.sequence_index??0)-(b.sequence_index??0));
 const byId=(id:string|null|undefined)=>entities.find(e=>e.id===id);
 const lines=(event:EventRow)=>(bible.dialogues??[]).filter(d=>(d as any).event_id===event.id);
 if(!events.length)return <div className="empty bible-empty"><Clock3 size={26}/><h3>{focusEntityId?'No events yet for this identity':'No chronology yet'}</h3><p>{focusEntityId?'Events that include this identity will appear here after a reading.':'Read your sources to build the story chronology.'}</p></div>;
 return <section className={`chronology ${compact?'chronology-compact':''}`} aria-label="Story chronology">
  {!compact&&<div className="chronology-header"><p className="muted">{events.length} events in story order. Reading order can differ from chronology; uncertain timing is kept uncertain.</p><div className="segmented" role="tablist" aria-label="Detail level">{(['story','detail'] as const).map(level=><button key={level} role="tab" aria-selected={zoom===level} onClick={()=>setZoom(level)}>{level==='story'?'Story beats':'Full detail'}</button>)}</div></div>}
  <ol className="timeline">{events.map(event=>{
   const location=byId(event.location_entity_id),who=participants(event).map(byId).filter(Boolean) as EntityRow[],dialogue=lines(event),changes=event.state_changes??[];
   return <li key={event.id} className="timeline-item">
    <span className={`timeline-dot ${event.time_certainty==='established'?'sure':event.time_certainty==='inferred'?'inferred':'unknown'}`} aria-hidden/>
    <article className="timeline-card">
     <header><button className="timeline-title" onClick={()=>onOpenEvent(event.id)}>{event.title}</button><small className="muted">{event.time_description||'Time not established'} · {event.time_certainty==='established'?'timing established':event.time_certainty==='inferred'?'timing inferred':'timing unknown'}</small></header>
     {zoom==='detail'&&event.description&&<p className="timeline-description"><StoryText text={event.description} entities={entities} onOpen={onOpenEntity}/></p>}
     <div className="timeline-meta">
      {location&&<span>At <button className="entity-link" onClick={()=>onOpenEntity(location.id)}>{location.display_name}</button></span>}
      {who.length>0&&<span>With {who.map((entity,index)=><span key={entity.id}>{index>0&&', '}<button className="entity-link" onClick={()=>onOpenEntity(entity.id)}>{entity.display_name}</button></span>)}</span>}
      {dialogue.length>0&&<span>{dialogue.length} spoken {dialogue.length===1?'line':'lines'}</span>}
     </div>
     {changes.length>0&&<ul className="state-changes">{changes.map((change,index)=>{const entity=byId(change.entity_id);return <li key={index}><strong>{label(change.aspect)}</strong>{entity&&<> · <button className="entity-link" onClick={()=>onOpenEntity(entity.id)}>{entity.display_name}</button></>}{(change.from_state_key||change.to_state_key)&&<span className="state-arrow">{stateName(entity,change.from_state_key)??'—'} <ArrowRight size={12}/> {stateName(entity,change.to_state_key)??'—'}</span>}{zoom==='detail'&&<span className="muted"> {change.description}</span>}</li>;})}</ul>}
    </article>
   </li>;
  })}</ol>
 </section>;
}
