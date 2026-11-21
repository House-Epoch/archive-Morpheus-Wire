import {useEffect,useRef,useState} from 'react';
import {ImagePlus,LoaderCircle,Sparkles,X} from 'lucide-react';
import {uploadCover} from './client';
import {label} from './bible-model';

type Api=(path:string,method?:string,body?:unknown)=>Promise<any>;
type CoverState={cover:{id:string;source:'generated'|'uploaded';url:string|null;created_at:string}|null;operations:{id:string;status:string;error_code:string|null;estimated_cost_usd:string|null}[];plan:{blocker:string|null;prompt?:string;estimate?:{reserve_recommended_usd:number;image_output_estimate_usd:number};approval_id?:string};capability:{configured:boolean}};
type Props={projectId:string;projectName:string;readOnly:boolean;api:Api;onChanged:()=>void};

/** The cover on the shelf: upload your own, or have one drawn from the approved Bible. Spend is shown before it happens. */
export function StoryCoverMenu({projectId,projectName,readOnly,api,onChanged}:Props){
 const [open,setOpen]=useState(false),[state,setState]=useState<CoverState|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const fileInput=useRef<HTMLInputElement>(null);
 const load=async()=>{try{setState(await api(`/projects/${projectId}/cover`));}catch(e){setError(friendly((e as Error).message));}};
 useEffect(()=>{if(open)void load();},[open,projectId]);
 const running=state?.operations.find(o=>['queued','running'].includes(o.status));
 useEffect(()=>{if(!open||!running)return;const timer=setInterval(async()=>{const next:CoverState=await api(`/projects/${projectId}/cover`).catch(()=>null);if(!next)return;setState(next);if(!next.operations.some(o=>['queued','running'].includes(o.status)))onChanged();},4000);return()=>clearInterval(timer);},[open,running?.id,projectId]);
 async function generate(){
  if(!state?.plan.estimate||!state.plan.approval_id)return;setBusy(true);setError('');
  try{await api(`/projects/${projectId}/cover/generate`,'POST',{quality:'medium',max_cost_usd:Math.min(5,Math.ceil(state.plan.estimate.reserve_recommended_usd*100)/100),expected_approval_id:state.plan.approval_id});await load();}
  catch(e){setError(friendly((e as Error).message));}finally{setBusy(false);}
 }
 async function upload(file:File){
  setBusy(true);setError('');
  try{await uploadCover(projectId,file);await load();onChanged();}
  catch(e){setError(friendly((e as Error).message));}finally{setBusy(false);}
 }
 return <div className="story-cover-menu">
  <button type="button" className="story-cover-trigger" aria-label={`Cover options for ${projectName}`} aria-expanded={open} onClick={e=>{e.stopPropagation();setOpen(v=>!v);}}><ImagePlus size={15}/></button>
  {open&&<div className="story-cover-popover" role="dialog" aria-label={`Cover for ${projectName}`} onClick={e=>e.stopPropagation()}>
   <header><strong>Cover</strong><button type="button" className="text-button" aria-label="Close" onClick={()=>setOpen(false)}><X size={14}/></button></header>
   {!state?<p className="muted"><LoaderCircle size={12} className="spin"/> Loading</p>:<>
    {state.cover&&state.cover.url&&<img src={state.cover.url} alt={`Current cover of ${projectName}`}/>}
    <p className="muted">{state.cover?`${state.cover.source==='generated'?'Drawn from the Bible':'Uploaded'} · ${new Date(state.cover.created_at).toLocaleDateString()}`:'No cover yet. The shelf shows a placeholder.'}</p>
    <input ref={fileInput} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f);e.target.value='';}}/>
    <div className="story-cover-actions">
     <button type="button" className="secondary" disabled={busy||readOnly} onClick={()=>fileInput.current?.click()}><ImagePlus size={14}/> Upload image</button>
     {state.plan.blocker
      ?<small className="muted">{state.plan.blocker==='bible_approval_required'?'Approve the Bible to draw a cover from it.':state.plan.blocker==='bible_approval_stale'?'The Bible changed since its approval. Approve it again to draw a cover.':state.plan.blocker==='project_style_required'?'Set the visual direction in the Bible first.':label(state.plan.blocker)}</small>
      :<button type="button" className="primary" disabled={busy||readOnly||!!running||!state.capability.configured} onClick={()=>void generate()}>{running?<LoaderCircle size={14} className="spin"/>:<Sparkles size={14}/>} {state.cover?.source==='generated'?'Draw again':'Draw from the Bible'} · about ${state.plan.estimate!.reserve_recommended_usd.toFixed(2)}</button>}
    </div>
    {running&&<p className="muted"><LoaderCircle size={12} className="spin"/> Drawing the cover…</p>}
    {!running&&state.operations[0]?.status==='blocked'&&<p className="error">Cover could not be drawn: {label(state.operations[0].error_code??'unknown')}</p>}
   </>}
   {error&&<p role="alert" className="error">{error}</p>}
  </div>}
 </div>;
}
function friendly(code:string){
 const known:Record<string,string>={provider_spend_authorization_required:'Spending is not authorized for this account yet.',bible_approval_changed:'The Bible approval changed. Open the menu again.',cover_generation_already_running:'A cover is already being drawn.',cover_too_small:'Use an image at least 512 pixels on each side.',cover_mime_mismatch:'That file does not match its image type.',openai_not_configured:'Image generation is not configured on this server.'};
 return known[code]??label(code);
}
