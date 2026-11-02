
type Binding={project_id:string;workspace_id:string;wave_id?:string;job_id?:string;manifest_hash:string;expected_version:number};
type Saved={project_id:string;workspace_id:string;project_name?:string;workspace_name?:string;wave_id?:string;job_id?:string;manifest_hash:string;version:number;state:string;estimate_credits:number|null;title?:string;items?:{label:string;credits:number}[]};
type Preview=Binding&{ticket_expires_at?:string;canonical?:Saved};
type Active={binding:Preview;ticket:string;key:string;saved?:Saved;busy:boolean;continued:boolean;notYet:boolean};
const card=document.getElementById('approval')!;
const reportApprovalSize=()=>{
  if(card.hidden)return;
  const rect=card.getBoundingClientRect();
  const h=Math.max(180,Math.ceil(card.scrollHeight||rect.height||document.body.scrollHeight||0));
  const w=Math.ceil(rect.width||window.innerWidth||0);
  (window as unknown as {__morpheusNotifySize?:(h:number,w?:number)=>void}).__morpheusNotifySize?.(h,w);
  window.openai?.notifyIntrinsicHeight?.(h);
};
if(typeof ResizeObserver==='function')new ResizeObserver(()=>reportApprovalSize()).observe(card);
const title=document.getElementById('approval-title')!,context=document.getElementById('approval-context')!,estimate=document.getElementById('approval-estimate')!,items=document.getElementById('approval-items')!,status=document.getElementById('approval-status')!;
const approve=document.getElementById('approval-approve') as HTMLButtonElement,notYet=document.getElementById('approval-not-yet') as HTMLButtonElement;
const refresh=document.getElementById('approval-refresh') as HTMLButtonElement,preview=document.getElementById('approval-preview') as HTMLButtonElement,next=document.getElementById('approval-continue') as HTMLButtonElement;
const promptBox=document.getElementById('approval-prompt') as HTMLTextAreaElement;
let active:Active|undefined,expiry:ReturnType<typeof setTimeout>|undefined;
const submitted=new Set<string>();
const keyOf=(b:Binding)=>JSON.stringify([b.project_id,b.workspace_id,b.wave_id||b.job_id,b.manifest_hash,b.expected_version]);
const valid=(b:Preview)=>typeof b.project_id==='string'&&typeof b.workspace_id==='string'&&
  Boolean(b.wave_id)!==Boolean(b.job_id)&&/^[a-f0-9]{64}$/.test(b.manifest_hash)&&Number.isInteger(b.expected_version)&&b.expected_version>0;
function dataOf(value:unknown):Record<string,any>{
  if(typeof value==='string')return dataOf(JSON.parse(value));
  if(!value||typeof value!=='object')throw Error('INVALID_RESPONSE');
  const v=value as Record<string,any>;
  if(v.isError)throw Error(typeof v.structuredContent?.code==='string'?v.structuredContent.code:'READ_FAILED');
  if(v.structuredContent)return dataOf(v.structuredContent);
  if(v.result)return dataOf(v.result);
  if(v.content?.length){const t=v.content.find((x:any)=>x.type==='text')?.text;if(t)return dataOf(t);}
  return v;
}
function metadataOf(value:unknown):Record<string,any>|undefined{
  if(!value||typeof value!=='object')return;
  const v=value as Record<string,any>;
  if(v['story_atom/approval'])return v;
  for(const x of [v._meta,v.result,v.mcp_tool_result,v.call_tool_result]){const out=metadataOf(x);if(out)return out;}
}
function request<T>(pending:Promise<T>):Promise<T>{
  let timer:ReturnType<typeof setTimeout>;
  return Promise.race([pending,new Promise<T>((_,reject)=>{timer=setTimeout(()=>reject(Error('HOST_TIMEOUT')),10000);})]).finally(()=>clearTimeout(timer));
}
const approved=(s?:Saved)=>!!s&&['approved','claimed','dispatching','submitted','response_received','ingested'].includes(s.state);
const pending=(s?:Saved)=>s?.state==='pending_approval'||s?.state==='prepared';
const expired=(a:Active)=>!a.binding.ticket_expires_at||Date.parse(a.binding.ticket_expires_at)<=Date.now();
const sameBinding=(a:Active,s:Saved)=>s.project_id===a.binding.project_id&&s.workspace_id===a.binding.workspace_id&&
  (a.binding.wave_id?s.wave_id===a.binding.wave_id:s.job_id===a.binding.job_id)&&s.version===a.binding.expected_version&&s.manifest_hash===a.binding.manifest_hash;
const priced=(s?:Saved)=>typeof s?.estimate_credits==='number'&&Number.isFinite(s.estimate_credits)&&s.estimate_credits>=0;
function controls(a:Active){
  const can=!!a.saved&&pending(a.saved)&&sameBinding(a,a.saved)&&priced(a.saved)&&!expired(a)&&!submitted.has(a.key)&&!a.notYet;
  approve.disabled=a.busy||!can;notYet.disabled=a.busy||approved(a.saved);
  refresh.disabled=a.busy;preview.disabled=a.busy||submitted.has(a.key);next.hidden=!approved(a.saved);next.disabled=a.busy||a.continued;
}
function paint(a:Active,message?:string){
  if(active!==a)return;
  title.textContent=(a.saved?.title||'Media')+' approval';
  context.textContent=(a.saved?.project_name||'Selected project')+' · '+(a.saved?.workspace_name||'Selected workspace');
  const rows=a.saved?.items||[];
  estimate.textContent=priced(a.saved)?String(a.saved!.estimate_credits)+' credits · '+rows.length+' item'+(rows.length===1?'':'s'):(a.binding.job_id?'Canonical cost is unavailable for single-job previews. Request a saved wave approval instead.':'Canonical cost estimate unavailable. Approval is disabled.');
  items.replaceChildren(...rows.map(row=>{const li=document.createElement('li');li.textContent=row.label+(Number.isFinite(row.credits)?' · '+row.credits+' credits':'');return li;}));
  if(message)status.textContent=message;
  else if(approved(a.saved))status.textContent='Approved in saved state. No provider dispatch was started by this view.';
  else if(submitted.has(a.key))status.textContent='Approval outcome is not confirmed. Refresh status; do not repeat the approval.';
  else if(expired(a))status.textContent='This preview has expired. Use Refresh preview before approving.';
  else if(a.saved&&!sameBinding(a,a.saved))status.textContent='This preview is stale. Use Refresh preview to review the current manifest.';
  else if(a.saved&&!pending(a.saved))status.textContent='Saved state: '+a.saved.state.replaceAll('_',' ')+'. This preview cannot approve it.';
  else if(a.notYet)status.textContent='Not yet. Nothing was approved. Refresh status when ready to review it again.';
  else status.textContent=a.saved?'Review the saved items and estimate. Only the Approve button grants approval.':'Checking the saved approval…';
  controls(a);reportApprovalSize();
}
async function read(a:Active):Promise<Saved>{
  if(!window.openai?.callTool)throw Error('HOST_UNAVAILABLE');
  const b=a.binding,s=dataOf(await request(window.openai.callTool('get_approval_state',{project_id:b.project_id,workspace_id:b.workspace_id,...(b.wave_id?{wave_id:b.wave_id}:{job_id:b.job_id})}))) as Saved;
  if(s.project_id!==b.project_id||s.workspace_id!==b.workspace_id||(b.wave_id?s.wave_id!==b.wave_id:s.job_id!==b.job_id))throw Error('APPROVAL_CONTEXT_MISMATCH');
  if(active===a)a.saved=s;
  return s;
}
async function refreshStatus(){
  const a=active;if(!a||a.busy)return;
  a.busy=true;a.notYet=false;paint(a,'Checking the saved approval…');
  try{await read(a);paint(a);}catch{paint(a,'The saved approval could not be read. Nothing was approved by this view. Refresh status to retry.');}
  finally{a.busy=false;if(active===a)controls(a);}
}
export function hydrateApproval(value:unknown):boolean{
  const meta=metadataOf(value),b=meta?.['story_atom/approval'] as Preview|undefined,ticket=meta?.['story_atom/press_ticket'];
  if(!b||!valid(b)||typeof ticket!=='string')return false;
  const key=keyOf(b);
  card.hidden=false;
  reportApprovalSize();
  clearTimeout(expiry);
  const remaining=Date.parse(b.ticket_expires_at||'')-Date.now();
  if(remaining>0&&remaining<2147483647)expiry=setTimeout(()=>{if(active?.key===key)paint(active);},remaining+1);
  if(active?.key===key){
    active.ticket=ticket;active.binding=b;paint(active);return true;
  }
  const a:Active={binding:b,ticket,key,saved:undefined,busy:false,continued:false,notYet:false};
  active=a;promptBox.hidden=true;
  paint(a);void refreshStatus();return true;
}
export function hideApproval(){active=undefined;card.hidden=true;clearTimeout(expiry);}
approve.addEventListener('click',()=>void (async()=>{
  const a=active;if(!a||a.busy||approve.disabled)return;
  a.busy=true;paint(a,'Verifying the saved manifest…');
  try{
    const saved=await read(a);
    if(active!==a)return;
    if(!pending(saved)||!sameBinding(a,saved)||!priced(saved)||expired(a)||submitted.has(a.key)){paint(a);return;}
    submitted.add(a.key);paint(a,'Sending your approval…');
    const b=a.binding;
    dataOf(await request(window.openai!.callTool!('story_atom_press',{ticket:a.ticket,payload:{...(b.wave_id?{wave_id:b.wave_id}:{job_id:b.job_id}),manifest_hash:b.manifest_hash,expected_version:b.expected_version}})));
    if(active!==a)return;
    await read(a);paint(a);
  }catch(error){
    if(active!==a)return;
    if(error instanceof Error&&error.message==='PRESS_NOT_FROM_WIDGET'){
      submitted.delete(a.key);a.binding={...a.binding,ticket_expires_at:new Date(0).toISOString()};
      paint(a,'The preview ticket expired or was refused. Use Refresh preview; nothing was approved by this attempt.');
    }else{
      try{await read(a);paint(a);}catch{paint(a,'Approval delivery could not be confirmed. Refresh status before continuing; do not repeat the approval.');}
    }
  }finally{a.busy=false;if(active===a)controls(a);}
})());
notYet.addEventListener('click',()=>{const a=active;if(!a||a.busy)return;a.notYet=true;paint(a);});
refresh.addEventListener('click',()=>void refreshStatus());
preview.addEventListener('click',()=>void (async()=>{
  const a=active;if(!a||a.busy||submitted.has(a.key))return;
  a.busy=true;paint(a,'Refreshing the preview…');
  try{
    const saved=await read(a);if(active!==a)return;
    if(!pending(saved)){paint(a);return;}
    const b=a.binding;
    const out=await request(window.openai!.callTool!('story_atom_approve',{project_id:b.project_id,workspace_id:b.workspace_id,
      ...(b.wave_id?{wave_id:b.wave_id}:{job_id:b.job_id}),manifest_hash:saved.manifest_hash,expected_version:saved.version,
      ...(priced(saved)?{estimate_credits:saved.estimate_credits}:{})}));
    dataOf(out);if(active!==a)return;
    if(!hydrateApproval(out))throw Error('MISSING_PREVIEW');
    if(active){active.notYet=false;paint(active);}
  }catch{paint(a,'A fresh preview could not be opened here. Ask in chat to show the saved approval again.');}
  finally{a.busy=false;if(active===a)controls(a);}
})());
next.addEventListener('click',()=>void (async()=>{
  const a=active;if(!a||a.busy||a.continued||!approved(a.saved))return;
  a.busy=true;controls(a);
  const b=a.binding;
  const prompt='Continue Story Atom project '+b.project_id+' in workspace '+b.workspace_id+'. Read saved '+(b.wave_id?'wave '+b.wave_id:'job '+b.job_id)+' to verify its approval, then continue only its frozen approved manifest within the person’s current requested scope. Honor any explicit instruction to stop before video output, any pause and all required decisions. A reference or frame approval grants no video or output approval outside that manifest. Additional paid waves still require their own approval. Preserve the saved graph, source and existing jobs; do not redispatch uncertain jobs or bypass any approval.';
  try{
    const saved=await read(a);if(active!==a||!approved(saved))return;
    a.continued=true;
    if(!window.openai?.sendFollowUpMessage)throw Error('HOST_UNAVAILABLE');
    await request(window.openai.sendFollowUpMessage({prompt,scrollToBottom:false}));
    paint(a,'Continuation requested. The agent will verify the saved approval before proceeding.');
  }catch{
    if(active===a){a.continued=true;promptBox.value=prompt;promptBox.hidden=false;paint(a,'Copy this message into chat to continue from the saved approval. Delivery was unavailable or unconfirmed.');}
  }finally{a.busy=false;if(active===a)controls(a);}
})());
