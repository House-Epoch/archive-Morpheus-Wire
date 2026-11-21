import {useEffect,useState} from 'react';
import {LoaderCircle,Sparkles} from 'lucide-react';

type Api=(path:string,method?:string,body?:unknown)=>Promise<any>;
type Packet={readiness:{location:string;subjects:{key:string;display_name:string;kind:string;status:string}[];blocked:boolean};anchors:{key:string;kind:string;label:string}[];dialogues:{speaker:string;text:string}[]};
type Plan={id:string;status:string;error_code:string|null;result:any;created_at:string;event_id:string;estimated_cost_usd:string|null;observation_url:string|null;final_frame_url:string|null};
type Observation={status:'pending'|'unavailable'|'failed'|'reviewed';reason?:string;verdict?:'accept'|'adjust';findings?:string[];adjusted?:boolean;adjustment_rejected?:string[];final_frame?:'failed';final_frame_reason?:string};

/** The frame that stands, what Astra saw when it checked its own staging, and what it did about it. */
function ObservationNote({observation,url,finalUrl}:{observation:Observation;url:string|null;finalUrl:string|null}){
 if(observation.status==='unavailable')return <small className="spatial-muted">Frame check skipped: the render service was offline, so this staging was not reviewed.</small>;
 if(observation.status==='failed')return <small className="spatial-muted">Frame check could not run ({observation.reason?.replaceAll('_',' ')}); the staging stands as placed.</small>;
 if(observation.status!=='reviewed')return null;
 const standing=finalUrl??(observation.adjusted?null:url);
 return <div className="stage-observation">
  {standing&&<img src={standing} alt="Production camera frame of the staging that stands" loading="lazy"/>}
  {observation.adjusted&&!standing&&<small className="spatial-muted">{observation.final_frame==='failed'?`The adjusted frame could not be rendered (${observation.final_frame_reason?.replaceAll('_',' ')}); the adjusted staging stands.`:'Rendering the adjusted frame…'}</small>}
  <details open={observation.adjusted}>
   <summary>{observation.adjusted?'Astra checked the first frame and adjusted the staging':observation.verdict==='adjust'?'Astra checked the frame; its adjustment was not applied':'Astra checked the frame and kept the staging'}</summary>
   {observation.adjusted&&url&&<img src={url} alt="First frame Astra reviewed before adjusting" loading="lazy"/>}
   {!!observation.findings?.length&&<ul>{observation.findings.map((f,i)=><li key={i}>{f}</li>)}</ul>}
   {!!observation.adjustment_rejected?.length&&<small className="spatial-muted">Adjustment rejected: {observation.adjustment_rejected.map(r=>r.replaceAll('_',' ')).join(', ')}</small>}
  </details>
 </div>;
}
type Props={productionId:string;events:{id:string;title:string}[];sceneRevisionId:string|null;dirty:boolean;readOnly:boolean;api:Api;onStaged:()=>Promise<void>};

/** Astra performs an event on the location blockout: places known cast and props, frames one camera. The scene stays fully editable afterwards. */
export function StageEventCard({productionId,events,sceneRevisionId,dirty,readOnly,api,onStaged}:Props){
 const [eventId,setEventId]=useState(''),[packet,setPacket]=useState<Packet|null>(null),[guidance,setGuidance]=useState(''),[cap,setCap]=useState('0.60');
 const [plans,setPlans]=useState<Plan[]>([]),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const loadPlans=async()=>{try{setPlans((await api(`/productions/${productionId}/staging/plans`)).plans);}catch{}};
 useEffect(()=>{void loadPlans();},[productionId]);
 useEffect(()=>{if(!eventId){setPacket(null);return;}let active=true;api(`/productions/${productionId}/staging/events/${eventId}/packet`).then(p=>active&&setPacket(p)).catch(e=>active&&setError((e as Error).message));return()=>{active=false;};},[eventId,productionId]);
 const active=(status:string)=>['queued','running','validating'].includes(status);
 const running=plans.filter(p=>active(p.status));
 useEffect(()=>{if(!running.length)return;const timer=setInterval(async()=>{const before=running.map(p=>p.id).join(',');await loadPlans();const after=(await api(`/productions/${productionId}/staging/plans`)).plans.filter((p:Plan)=>active(p.status)).map((p:Plan)=>p.id).join(',');if(after!==before)void onStaged();},4000);return()=>clearInterval(timer);},[running.map(p=>p.id).join(',')]);
 async function stage(){
  if(busy||!eventId||!packet||packet.readiness.blocked)return;setBusy(true);setError('');
  try{await api(`/productions/${productionId}/staging/propose`,'POST',{event_id:eventId,expected_scene_revision_id:sceneRevisionId,guidance:guidance.trim(),max_cost_usd:Number(cap)});await loadPlans();}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 const latest=plans[0];
 return <section className="stage-event-card" aria-label="Stage an event with Astra">
  <span className="eyebrow"><Sparkles size={12}/> STAGE AN EVENT</span>
  <p className="spatial-muted">Astra places the cast and props of one event on its location's blockout and frames a camera. It uses validated models where they exist and labeled blockouts otherwise; nothing is invented.</p>
  <select aria-label="Event to stage" value={eventId} disabled={readOnly||busy} onChange={e=>setEventId(e.target.value)}><option value="">Choose an event</option>{events.map(e=><option key={e.id} value={e.id}>{e.title}</option>)}</select>
  {packet&&<ul className="stage-readiness">{packet.readiness.location!=='blockout_ready'&&<li className="blocked">{packet.readiness.location==='no_location_bound'?'This event has no location bound in the Bible.':'Build the location blockout in the Bible first (Locations › Stage).'}</li>}{packet.readiness.subjects.map(s=><li key={s.key}>{s.display_name} · {s.status==='model'?'validated model':'blockout stand-in'}</li>)}{!packet.readiness.subjects.length&&<li className="blocked">No participants recorded for this event.</li>}{packet.anchors.length>0&&<li>{packet.anchors.length} anchors: {packet.anchors.map(a=>a.label).join(', ')}</li>}</ul>}
  <textarea rows={2} maxLength={2000} value={guidance} disabled={readOnly||busy} onChange={e=>setGuidance(e.target.value)} placeholder="Optional direction, e.g. keep them close, camera low from the door."/>
  <div className="stage-actions"><label>Limit (USD)<input type="number" min="0.10" max="5" step="0.10" value={cap} onChange={e=>setCap(e.target.value)}/></label><button className="primary" disabled={readOnly||busy||dirty||!packet||packet.readiness.blocked||running.length>0} onClick={()=>void stage()}>{running.length?<LoaderCircle size={14} className="spin"/>:<Sparkles size={14}/>} Stage with Astra</button></div>
  {dirty&&<small className="spatial-muted">Save or discard your scene edits first; staging replaces the current scene revision.</small>}
  {error&&<p role="alert" className="spatial-error">{error}</p>}
  {latest&&<div className="stage-result">{latest.status==='succeeded'&&latest.result?<><strong>{events.find(e=>e.id===latest.event_id)?.title}</strong><p>{latest.result.summary}</p><small className="spatial-muted">{latest.result.camera?.shot} shot · {latest.result.camera?.angle} angle · {latest.result.camera?.rationale}</small>{!!latest.result.open_questions?.length&&<details><summary>Astra's questions · {latest.result.open_questions.length}</summary><ul>{latest.result.open_questions.map((q:string,i:number)=><li key={i}>{q}</li>)}</ul></details>}{latest.result.observation&&<ObservationNote observation={latest.result.observation} url={latest.observation_url} finalUrl={latest.final_frame_url}/>}{latest.estimated_cost_usd&&<small className="spatial-muted">About ${Number(latest.estimated_cost_usd).toFixed(3)}</small>}</>:latest.status==='blocked'||latest.status==='failed'?<p className="spatial-error">Staging stopped: {latest.error_code?.replaceAll('_',' ')}</p>:<p className="spatial-muted"><LoaderCircle size={12} className="spin"/> {latest.status==='validating'?'Astra is checking the frame':'Astra is staging'}</p>}</div>}
 </section>;
}
