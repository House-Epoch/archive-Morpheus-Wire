type Decision={time_point:string;value:'keep'|'edit'|'regenerate'};
type Frame={time_point:string;media_id:string|null;caption?:string;title?:string;stale?:boolean;ready:boolean;url?:string};
type View={project_id:string;workspace_id:string;project_name?:string;workspace_name?:string;review_id:string;frames:Frame[];snapshot_matches:boolean;all_ready:boolean;submission_state:'confirmed'|'unknown'|'not_submitted';decisions:Decision[];ticket_expires_at:string};
type Active={view:View;ticket:string;choices:Map<string,Decision['value']>;loaded:Set<string>;busy:boolean;continued:boolean;renderEpoch:number};
const card=document.getElementById('frame-review')!,context=document.getElementById('frame-context')!,list=document.getElementById('frame-list')!,status=document.getElementById('frame-status')!;
const reportReviewSize=()=>{
  if(card.hidden)return;
  const rect=card.getBoundingClientRect();
  const h=Math.max(200,Math.ceil(card.scrollHeight||rect.height||document.body.scrollHeight||0));
  const w=Math.ceil(rect.width||window.innerWidth||0);
  (window as unknown as {__morpheusNotifySize?:(h:number,w?:number)=>void}).__morpheusNotifySize?.(h,w);
  window.openai?.notifyIntrinsicHeight?.(h);
};
if(typeof ResizeObserver==='function')new ResizeObserver(()=>reportReviewSize()).observe(card);
const confirm=document.getElementById('frame-confirm') as HTMLButtonElement,refresh=document.getElementById('frame-refresh') as HTMLButtonElement,preview=document.getElementById('frame-preview') as HTMLButtonElement,next=document.getElementById('frame-continue') as HTMLButtonElement,promptBox=document.getElementById('frame-prompt') as HTMLTextAreaElement;
let active:Active|undefined,expiry:ReturnType<typeof setTimeout>|undefined;
const submitted=new Set<string>();
function data(value:any):any{
  if(typeof value==='string')return data(JSON.parse(value));
  if(!value||typeof value!=='object')throw Error('INVALID_RESPONSE');
  if(value.isError)throw Error(value.structuredContent?.code||'READ_FAILED');
  if(value.structuredContent)return data(value.structuredContent);
  if(value.result)return data(value.result);
  if(value.content?.length){const text=value.content.find((c:any)=>c.type==='text')?.text;if(text)return data(text);}
  return value;
}
function metadata(value:any):any{
  if(!value||typeof value!=='object')return;
  if(value['story_atom/frame_review'])return value;
  for(const nested of [value._meta,value.result,value.mcp_tool_result,value.call_tool_result]){const found=metadata(nested);if(found)return found;}
}
function request<T>(pending:Promise<T>):Promise<T>{
  let timer:ReturnType<typeof setTimeout>;
  return Promise.race([pending,new Promise<T>((_,reject)=>{timer=setTimeout(()=>reject(Error('HOST_TIMEOUT')),10000);})]).finally(()=>clearTimeout(timer));
}
const expired=(a:Active)=>!Number.isFinite(Date.parse(a.view.ticket_expires_at))||Date.parse(a.view.ticket_expires_at)<=Date.now();
const uncertain=(a:Active)=>a.view.submission_state==='unknown'||(submitted.has(a.view.review_id)&&a.view.submission_state!=='confirmed');
const confirmed=(a:Active)=>a.view.all_ready&&a.view.snapshot_matches&&a.view.submission_state==='confirmed'&&a.view.decisions.length===a.view.frames.length;
function controls(a:Active){
  const complete=a.view.frames.every(f=>a.choices.has(f.time_point)&&a.loaded.has(f.time_point));
  confirm.disabled=a.busy||expired(a)||!a.view.snapshot_matches||!a.view.all_ready||!complete||submitted.has(a.view.review_id)||a.view.submission_state!=='not_submitted';
  refresh.disabled=a.busy;preview.disabled=a.busy||uncertain(a);next.hidden=!confirmed(a);next.disabled=a.busy||a.continued;
  list.querySelectorAll('input').forEach(input=>{(input as HTMLInputElement).disabled=a.busy||expired(a)||a.view.submission_state!=='not_submitted'||submitted.has(a.view.review_id);});
}
function paint(a:Active,message?:string){
  if(active!==a)return;
  context.textContent=(a.view.project_name||'Selected project')+' · '+(a.view.workspace_name||'Selected workspace');
  status.textContent=message||(confirmed(a)?'Your decisions are confirmed for these saved frames. No generation was started.':uncertain(a)?'Delivery is unconfirmed. Refresh status; do not submit another review.':expired(a)?'This review has expired. Refresh preview to review the current frames.':!a.view.snapshot_matches?'The frames have changed. Refresh preview and choose again.':!a.view.all_ready?'Some clean frames are missing, stale or not ready. Refresh status after they are repaired.':'Choose an answer for every frame, then confirm your decisions.');
  controls(a);reportReviewSize();
}
function images(a:Active){
  const epoch=++a.renderEpoch;
  a.loaded.clear();
  list.replaceChildren(...a.view.frames.map((f,index)=>{
    const article=document.createElement('article'),heading=document.createElement('h3'),caption=document.createElement('p'),group=document.createElement('fieldset'),legend=document.createElement('legend');
    heading.textContent='Frame '+(index+1);caption.textContent=f.caption||'Review this frame.';legend.textContent='Decision for frame '+(index+1);group.append(legend);
    article.append(heading,caption);
    if(f.ready&&f.url){
      const image=document.createElement('img');image.alt='Clean frame '+(index+1);image.src=f.url;
      image.addEventListener('load',()=>{if(active===a&&a.renderEpoch===epoch&&image.isConnected){a.loaded.add(f.time_point);paint(a);}});
      image.addEventListener('error',()=>{if(active===a&&a.renderEpoch===epoch&&image.isConnected){a.loaded.delete(f.time_point);f.ready=false;a.view.all_ready=false;paint(a,'A frame image could not be loaded. Refresh status to request a fresh preview.');}});
      article.append(image);
    }else{const missing=document.createElement('p');missing.textContent='Clean frame unavailable.';article.append(missing);}
    for(const [value,label] of [['keep','Keep'],['edit','Request edit'],['regenerate','Request regeneration']] as const){
      const wrapper=document.createElement('label'),input=document.createElement('input');input.type='radio';input.name='frame-'+index;input.value=value;
      input.checked=a.choices.get(f.time_point)===value;
      input.addEventListener('change',()=>{if(active===a&&input.checked){a.choices.set(f.time_point,value);paint(a);}});
      wrapper.append(input,document.createTextNode(label));group.append(wrapper);
    }
    article.append(group);return article;
  }));
  paint(a);
}
async function read(a:Active){
  if(!window.openai?.callTool)throw Error('HOST_UNAVAILABLE');
  const out=await request(window.openai.callTool('get_frame_review_state',{ticket:a.ticket}));data(out);
  const view=metadata(out)?.['story_atom/frame_review'] as View|undefined;
  if(!view||view.review_id!==a.view.review_id||view.project_id!==a.view.project_id||view.workspace_id!==a.view.workspace_id)throw Error('REVIEW_CONTEXT_MISMATCH');
  if(active===a)a.view=view;
  return view;
}
async function refreshStatus(){
  const a=active;if(!a||a.busy)return;a.busy=true;paint(a,'Checking the saved review…');
  try{await read(a);if(active===a)images(a);}
  catch(error){if(active===a){if(error instanceof Error&&error.message==='PRESS_NOT_FROM_WIDGET')a.view.ticket_expires_at=new Date(0).toISOString();paint(a,expired(a)?'This review has expired. Refresh preview to review the current frames.':'The saved review could not be read. Refresh status before continuing.');}}
  finally{a.busy=false;if(active===a)controls(a);}
}
function valid(view:View){return view&&typeof view.project_id==='string'&&typeof view.workspace_id==='string'&&/^[a-f0-9]{32}$/.test(view.review_id)&&Array.isArray(view.frames)&&view.frames.length>0&&view.frames.length<=4&&new Set(view.frames.map(f=>f.time_point)).size===view.frames.length;}
export function hydrateFrameReview(value:unknown):boolean{
  const meta=metadata(value),view=meta?.['story_atom/frame_review'] as View|undefined,ticket=meta?.['story_atom/press_ticket'];
  if(!view||!valid(view)||typeof ticket!=='string')return false;
  card.hidden=false;reportReviewSize();clearTimeout(expiry);
  const remaining=Date.parse(view.ticket_expires_at)-Date.now();
  if(remaining>0&&remaining<2147483647)expiry=setTimeout(()=>{if(active?.view.review_id===view.review_id)paint(active);},remaining+1);
  if(active?.view.review_id===view.review_id){active.ticket=ticket;active.view=view;paint(active);return true;}
  const a:Active={view,ticket,choices:new Map(),loaded:new Set(),busy:false,continued:false,renderEpoch:0};active=a;promptBox.hidden=true;images(a);void refreshStatus();return true;
}
export function hideFrameReview(){active=undefined;card.hidden=true;clearTimeout(expiry);}
refresh.addEventListener('click',()=>void refreshStatus());
confirm.addEventListener('click',()=>void (async()=>{
  const a=active;if(!a||a.busy||confirm.disabled)return;
  a.busy=true;paint(a,'Checking the displayed frames…');
  try{
    await read(a);if(active!==a)return;
    if(expired(a)||!a.view.snapshot_matches||!a.view.all_ready||a.view.submission_state!=='not_submitted'||submitted.has(a.view.review_id)){paint(a);return;}
    const decisions=a.view.frames.map(f=>({time_point:f.time_point,value:a.choices.get(f.time_point)!}));
    if(decisions.some(d=>!['keep','edit','regenerate'].includes(d.value)))throw Error('MISSING_DECISION');
    submitted.add(a.view.review_id);paint(a,'Sending your decisions…');
    data(await request(window.openai!.callTool!('story_atom_press',{ticket:a.ticket,payload:{decisions}})));
    if(active===a){await read(a);paint(a);}
  }catch(error){
    if(active!==a)return;
    const code=error instanceof Error?error.message:'';
    if(['PRESS_NOT_FROM_WIDGET','FRAME_REVIEW_STALE','FRAME_REVIEW_NOT_READY','INVALID_FRAME_REVIEW'].includes(code)){
      submitted.delete(a.view.review_id);
      if(code==='PRESS_NOT_FROM_WIDGET')a.view.ticket_expires_at=new Date(0).toISOString();else a.view.snapshot_matches=false;
      paint(a,'This review can no longer be confirmed. Refresh preview and review the current frames.');
    }else{try{await read(a);paint(a);}catch{paint(a,'Decision delivery is unconfirmed. Refresh status; do not submit another review.');}}
  }finally{a.busy=false;if(active===a)controls(a);}
})());
preview.addEventListener('click',()=>void (async()=>{
  const a=active;if(!a||a.busy||uncertain(a))return;a.busy=true;paint(a,'Opening a fresh frame review…');
  try{
    const out=await request(window.openai!.callTool!('story_atom_frame_review',{project_id:a.view.project_id,workspace_id:a.view.workspace_id,time_points:a.view.frames.map(f=>f.time_point)}));data(out);
    if(active===a&&!hydrateFrameReview(out))throw Error('MISSING_PREVIEW');
  }catch{paint(a,'A fresh review could not be opened here. Ask in chat to show the current frame review.');}
  finally{a.busy=false;if(active===a)controls(a);}
})());
next.addEventListener('click',()=>void (async()=>{
  const a=active;if(!a||a.busy||a.continued||!confirmed(a))return;a.busy=true;controls(a);
  let prompt='';
  try{
    await read(a);if(active!==a||!confirmed(a))return;
    prompt='Continue Story Atom project '+a.view.project_id+' in workspace '+a.view.workspace_id+'. Read the saved current frames and verify this confirmed review before proceeding. Person decisions: '+a.view.decisions.map(d=>d.time_point+'='+d.value).join(', ')+'. Edit and regeneration are requests only; no generation was approved or charged by this review. Prepare any requested replacement job, show its canonical estimate and obtain its own actual person approval before paid execution. Continue within the person’s current requested scope. This frame review grants no video or output approval. Honor any explicit instruction to stop before video output and any pause. Preserve saved graph and jobs; never redispatch uncertain work.';
    a.continued=true;
    if(!window.openai?.sendFollowUpMessage)throw Error('HOST_UNAVAILABLE');
    await request(window.openai.sendFollowUpMessage({prompt,scrollToBottom:false}));paint(a,'Continuation requested for your confirmed frame decisions.');
  }catch{if(active===a&&prompt){a.continued=true;promptBox.value=prompt;promptBox.hidden=false;paint(a,'Copy this message into chat to continue. Delivery was unavailable or unconfirmed.');}else paint(a,'The saved decisions could not be verified. Refresh status before continuing.');}
  finally{a.busy=false;if(active===a)controls(a);}
})());
