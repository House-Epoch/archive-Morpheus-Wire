import {useState} from 'react';
import {ArrowLeft,History,PenLine,Sparkles} from 'lucide-react';
import {StoryText} from './StoryText';
import {ChronologyTimeline} from './ChronologyTimeline';
import {hasContent,kindLabel,label,type Bible,type Dossier,type EntityRow,type Evidence} from './bible-model';

type Props={entity:EntityRow;bible:Bible;entities:EntityRow[];onOpenEntity:(id:string)=>void;onOpenEvent:(id:string)=>void;onOpenRecord:(category:string,id:string)=>void;onBack?:()=>void;onReview:()=>void;onAskAstra:()=>void;onHistory:()=>void;evidence:(rows?:Evidence[])=>React.ReactNode;readOnly:boolean;peek?:boolean;stage?:React.ReactNode};
/** Encyclopedia dossier: what something is, separated from how it looks over time and what happens to it. */
export function EntityDossier({entity,bible,entities,onOpenEntity,onOpenEvent,onOpenRecord,onBack,onReview,onAskAstra,onHistory,evidence,readOnly,peek,stage}:Props){
 const d:Dossier=entity.dossier??{};
 const claims=(bible.claims??[]).filter(c=>(c as any).entity_id===entity.id),relationships=(bible.relationships??[]).filter(r=>(r as any).from_entity_id===entity.id||(r as any).to_entity_id===entity.id),dialogues=(bible.dialogues??[]).filter(l=>(l as any).speaker_entity_id===entity.id),findings=(bible.conflicts??[]).filter(f=>((f as any).related_entities??[]).some((r:any)=>r.entity_id===entity.id));
 const [tab,setTab]=useState<'profile'|'timeline'|'words'|'evidence'|'stage'>('profile');
 const name=(id:string)=>entities.find(e=>e.id===id)?.display_name??'Unresolved identity';
 const Field=({title,value}:{title:string;value:unknown})=>hasContent(value)?<div className="dossier-field"><dt>{title}</dt><dd>{Array.isArray(value)?value.join(', '):<StoryText text={String(value)} entities={entities} onOpen={onOpenEntity} excludeId={entity.id}/>}</dd></div>:null;
 const Section=({title,children,note}:{title:string;children:React.ReactNode;note?:string})=>{const nodes=Array.isArray(children)?children.filter(Boolean):children;if(!nodes||(Array.isArray(nodes)&&!nodes.length))return null;return <section className="dossier-section"><h3>{title}</h3>{note&&<p className="muted">{note}</p>}<dl>{nodes}</dl></section>;};
 const States=({title,items,note}:{title:string;items:any[]|undefined;note?:string})=>items?.length?<section className="dossier-section"><h3>{title}</h3>{note&&<p className="muted">{note}</p>}<div className="state-grid">{items.map(item=><article key={item.key} className="state-card"><header><strong>{item.label}</strong>{item.life_stage&&<small>{label(item.life_stage)}{item.approximate_age?` · ${item.approximate_age}`:''}</small>}{item.age_branch_key&&<small>During {d.age_branches?.find((b:any)=>b.key===item.age_branch_key)?.label??item.age_branch_key}</small>}</header>{(item.appearance||item.description)&&<p><StoryText text={item.appearance||item.description} entities={entities} onOpen={onOpenEntity} excludeId={entity.id}/></p>}{item.trigger&&<p className="muted">Begins when: {item.trigger}</p>}{evidence(item.evidence)}</article>)}</div></section>:null;
 return <article className={`dossier ${peek?'dossier-peek':''}`} aria-label={`${entity.display_name} dossier`}>
  <header className="dossier-header">
   {onBack&&<button className="back" onClick={onBack}><ArrowLeft size={16}/> Back</button>}
   <p className="eyebrow">{kindLabel(entity.entity_kind)} · {label(entity.identity_status)}{entity.canon_origin&&entity.canon_origin!=='analysis'?` · ${label(entity.canon_origin)}`:''}</p>
   <h2>{entity.display_name}</h2>
   {!!entity.aliases?.length&&<p className="muted">Also known as {entity.aliases.join(', ')}</p>}
   {entity.summary&&<p className="dossier-summary"><StoryText text={entity.summary} entities={entities} onOpen={onOpenEntity} excludeId={entity.id}/></p>}
   <div className="dossier-actions">
    <button className="secondary" disabled={readOnly} onClick={onReview}><PenLine size={15}/> Review & correct</button>
    <button className="secondary" disabled={readOnly} onClick={onAskAstra}><Sparkles size={15}/> Ask Astra to change</button>
    <button className="secondary" onClick={onHistory}><History size={15}/> History</button>
    {peek&&<button className="secondary" onClick={()=>onOpenRecord('entities',entity.id)}>Open full dossier</button>}
   </div>
  </header>
  <div className="segmented" role="tablist" aria-label="Dossier sections">{([['profile','Profile'],...(stage?[['stage','Stage & hero image']] as const:[]),['timeline',`Timeline · ${(bible.events??[]).filter(e=>(e as any).location_entity_id===entity.id||(bible.event_participants??[]).some(p=>(p as any).event_id===e.id&&(p as any).entity_id===entity.id)).length}`],['words',`Words · ${dialogues.length}`],['evidence',`Source evidence · ${entity.evidence?.length??0}`]] as const).map(([key,text])=><button key={key} role="tab" aria-selected={tab===key} onClick={()=>setTab(key as typeof tab)}>{text}</button>)}</div>
  {tab==='stage'&&stage}
  {tab==='profile'&&<div className="dossier-body">
   {d.kind==='cast'&&<>
    <Section title="Core identity" note="Who this person is. Stable across the whole story.">
     <Field title="Species" value={d.core_identity?.species}/><Field title="Race or ethnicity" value={d.core_identity?.race_ethnicity}/><Field title="Gender" value={d.core_identity?.gender}/><Field title="Physical baseline" value={d.core_identity?.physical_baseline}/><Field title="Role in the story" value={d.core_identity?.role_in_story}/>
    </Section>
    <States title="Life stages" items={d.age_branches} note="The same person at different ages. Each stage gets its own reference image."/>
    <States title="Appearance states" items={d.appearance_states} note="How they look during part of the story, without rewriting who they are."/>
    <Section title="Psychology"><Field title="Temperament" value={d.psychology?.temperament}/><Field title="Core traits" value={d.psychology?.core_traits}/><Field title="Motivations" value={d.psychology?.motivations}/><Field title="Fears" value={d.psychology?.fears}/><Field title="Emotional tendencies" value={d.psychology?.emotional_tendencies}/><Field title="Notes" value={d.psychology?.notes}/></Section>
    <Section title="Voice"><Field title="Pitch" value={d.voice?.pitch}/><Field title="Timbre" value={d.voice?.timbre}/><Field title="Pace" value={d.voice?.pace}/><Field title="Rhythm" value={d.voice?.rhythm}/><Field title="Cadence" value={d.voice?.cadence}/><Field title="Mannerisms" value={d.voice?.mannerisms}/><Field title="Notes" value={d.voice?.notes}/></Section>
   </>}
   {d.kind==='location'&&<>
    <Section title="Identity"><Field title="Setting" value={d.identity?.setting_kind&&d.identity.setting_kind!=='unknown'?label(d.identity.setting_kind):''}/><Field title="Where" value={d.identity?.setting}/><Field title="Era or period" value={d.identity?.era_or_period}/><Field title="Significance" value={d.identity?.significance}/></Section>
    <Section title="Spatial structure" note="What the stage needs to build this place: areas, openings and how they connect."><Field title="Layout" value={d.spatial_structure?.layout}/><Field title="Scale" value={d.spatial_structure?.scale_notes}/></Section>
    {!!d.spatial_structure?.areas?.length&&<section className="dossier-section"><h3>Areas</h3><div className="state-grid">{d.spatial_structure.areas.map((area:any)=><article key={area.key} className="state-card"><strong>{area.label}</strong>{area.description&&<p>{area.description}</p>}{(d.spatial_structure.connections??[]).filter((c:any)=>c.from_key===area.key).map((c:any,i:number)=><p key={i} className="muted">{label(c.kind)} → {d.spatial_structure.areas.find((a:any)=>a.key===c.to_key)?.label??c.to_key}{c.description?` · ${c.description}`:''}</p>)}</article>)}</div></section>}
    <Section title="Appearance"><Field title="Look" value={d.appearance?.description}/><Field title="Lighting" value={d.appearance?.lighting}/><Field title="Atmosphere" value={d.appearance?.atmosphere}/><Field title="Materials" value={d.appearance?.materials}/></Section>
    <States title="States" items={d.states} note="How this place changes during the story."/>
   </>}
   {(d.kind==='prop'||d.kind==='other')&&<>
    <Section title="Identity"><Field title="Category" value={d.identity?.category}/><Field title="Significance" value={d.identity?.significance}/></Section>
    <Section title="Physical"><Field title="Description" value={d.physical?.description}/><Field title="Size" value={d.physical?.size}/><Field title="Materials" value={d.physical?.materials}/><Field title="Distinguishing marks" value={d.physical?.distinguishing_marks}/></Section>
    <Section title="Behavior"><Field title="Handling" value={d.behavior?.capability_class&&d.behavior.capability_class!=='unknown'?label(d.behavior.capability_class):''}/><Field title="Moving parts" value={d.behavior?.articulation}/><Field title="How it is used" value={d.behavior?.how_it_is_used}/><Field title="Description" value={d.behavior?.description}/></Section>
    <States title="States" items={d.states}/>
   </>}
   {!d.kind&&<Section title="Description" note="This identity was read before typed dossiers existed. Reading a new source or asking Astra will dissect it."><Field title="Appearance" value={entity.appearance}/><Field title="Psychology" value={entity.psychology}/><Field title="Voice" value={entity.voice}/></Section>}
   {d.kind&&<Section title="Additional notes"><Field title="Appearance" value={entity.appearance}/><Field title="Psychology" value={entity.psychology}/><Field title="Voice" value={entity.voice}/></Section>}
   {relationships.length>0&&<section className="dossier-section"><h3>Relationships</h3><ul className="dossier-list">{relationships.map(r=>{const other=(r as any).from_entity_id===entity.id?(r as any).to_entity_id:(r as any).from_entity_id;return <li key={r.id}><button className="entity-link" onClick={()=>onOpenEntity(other)}>{name(other)}</button> · {(r as any).relationship_type}{r.description&&<span className="muted"> — <StoryText text={r.description} entities={entities} onOpen={onOpenEntity}/></span>}<button className="link-button" onClick={()=>onOpenRecord('relationships',r.id)}>details</button></li>;})}</ul></section>}
   {claims.length>0&&<section className="dossier-section"><h3>What the sources say</h3><ul className="dossier-list">{claims.map(c=><li key={c.id}><strong>{(c as any).predicate}</strong>: <StoryText text={(c as any).value} entities={entities} onOpen={onOpenEntity} excludeId={entity.id}/> <small className="muted">{(c as any).certainty}</small><button className="link-button" onClick={()=>onOpenRecord('claims',c.id)}>details</button></li>)}</ul></section>}
   {findings.length>0&&<section className="dossier-section"><h3>Open items</h3><ul className="dossier-list">{findings.map(f=><li key={f.id}><strong>{label((f as any).kind)}</strong> · {f.description}<button className="link-button" onClick={()=>onOpenRecord('conflicts',f.id)}>review</button></li>)}</ul></section>}
  </div>}
  {tab==='timeline'&&<ChronologyTimeline bible={bible} entities={entities} focusEntityId={entity.id} onOpenEntity={onOpenEntity} onOpenEvent={onOpenEvent} compact/>}
  {tab==='words'&&(dialogues.length?<ul className="dossier-list dialogue-list">{dialogues.map(line=><li key={line.id}><p className="dialogue-text">“{line.text}”</p><small className="muted">{(line as any).event_id?bible.events?.find(e=>e.id===(line as any).event_id)?.title:'Event unresolved'} · {line.candidate?'needs review':'bound'}</small><button className="link-button" onClick={()=>onOpenRecord('dialogues',line.id)}>open</button></li>)}</ul>:<p className="muted">No spoken lines are bound to this identity.</p>)}
  {tab==='evidence'&&<div className="dossier-body">{evidence(entity.evidence)||<p className="muted">No source evidence recorded.</p>}</div>}
  <small className="muted">Identity record in this story</small>
 </article>;
}
