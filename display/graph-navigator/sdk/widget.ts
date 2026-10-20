import {hydrateFrameReview,hideFrameReview} from './frame-review';
import {hydrateApproval,hideApproval} from './approval';
import { GraphNavigator } from '../src/index';
import type { Graph, GNode, GEdge, TimePoint } from '../src/types';
type Stream={url:string;token:string;project_id:string;expires_at:number};
type Metadata={graph?:Graph;stream?:Stream;'story_atom/approval'?:unknown;'story_atom/frame_review'?:unknown;'story_atom/press_ticket'?:string};
type Change<T>={upsert:T[];remove:string[]};
type Patch={base:string;revision:string;project:Graph['project'];nodes:Change<GNode>;timepoints:Change<TimePoint>;edges:Change<GEdge>};
declare global { interface Window { openai?: {
  toolResponseMetadata?:Metadata; toolOutput?:unknown; callTool?:(name:string,args:Record<string,unknown>)=>Promise<unknown>;
  setWidgetState?:(s:unknown)=>void; notifyIntrinsicHeight?:(h:number)=>void;
  sendFollowUpMessage?:(message:{prompt:string;scrollToBottom?:boolean})=>Promise<unknown>;
}; } }
const root=document.getElementById('graph')!,status=document.getElementById('status')!;
status.setAttribute('role','status');
let nav:GraphNavigator|undefined,current:Graph|undefined,revision:string|undefined,spec:Stream|undefined;
let lastGraph:Graph|undefined,renderedProject:string|undefined,chain=Promise.resolve();
let controller:AbortController|undefined,retry:ReturnType<typeof setTimeout>|undefined,paint:ReturnType<typeof setTimeout>|undefined;
let epoch=0,backoff=1000,closed=false,renewing=false,displayingDialog=false;
function notice(text:string) {
  status.textContent=text;status.hidden=false;
  if(nav)Object.assign(status.style,{position:'absolute',bottom:'0',left:'0',zIndex:'2',padding:'6px 10px',background:'#171a22',color:'#fff'});
}

type Workflow={done?:boolean;stage?:string;job?:string|null;blocked?:boolean;next_action?:{kind?:string}};
type SavedState={project_id?:string;workflow?:Workflow};
const recovery=document.getElementById('continuation')!,resumeButton=document.getElementById('resume-project') as HTMLButtonElement;
const resumeStatus=document.getElementById('resume-status')!,resumePrompt=document.getElementById('resume-prompt') as HTMLTextAreaElement;
let resuming=false,requestedJob:string|undefined,requestConfirmed=false;
const safeId=(value:unknown):value is string=>typeof value==='string'&&/^[a-zA-Z0-9_-]{1,200}$/.test(value);
function stateOf(value:unknown):SavedState|undefined {
  if(typeof value==='string'){try{return stateOf(JSON.parse(value));}catch{return;}}
  if(!value||typeof value!=='object')return;
  const v=value as SavedState&{isError?:boolean;structuredContent?:unknown;result?:unknown;content?:{type?:string;text?:string}[]};
  if(v.isError)throw new Error('state unavailable');
  if(v.structuredContent)return stateOf(v.structuredContent);
  if(v.result)return stateOf(v.result);
  if(v.workflow&&v.project_id)return v;
  const text=v.content?.find(c=>c.type==='text')?.text;
  return text?stateOf(text):undefined;
}
function hostRequest<T>(pending:Promise<T>):Promise<T>{
  let timeout:ReturnType<typeof setTimeout>;
  const deadline=new Promise<T>((_,reject)=>{timeout=setTimeout(()=>reject(new Error('host timeout')),10000);});
  return Promise.race([pending,deadline]).finally(()=>clearTimeout(timeout));
}
function resumeMessage(project_id:string,workflow?:Workflow){
  const stage=safeId(workflow?.stage)?workflow.stage:null,job=safeId(workflow?.job)?workflow.job:null;
  return 'Continue the saved Story Atom project '+project_id+'.'+
    (stage?' Saved stage: '+stage+'.':'')+(job?' Saved job: '+job+'.':'')+
    ' Read its current saved job and follow the returned next action until the canonical graph workflow reports done:true. Preserve this project and its source; do not re-ingest. Honor an explicit pause, required input or approval, and real execution blockers. Do not start paid media or video.';
}
function showFallback(message:string,prompt:string){
  resumeStatus.textContent=message+' Copy this message into chat to continue the same project.';
  resumePrompt.value=prompt;resumePrompt.hidden=false;
}
async function resumeProject(){
  const target=current?.project?.id;
  if(resuming||!safeId(target))return;
  resuming=true;resumeButton.disabled=true;resumePrompt.hidden=true;resumeStatus.textContent='Checking the saved project…';
  let prompt=resumeMessage(target);
  try{
    if(!window.openai?.callTool){showFallback('This host cannot read the saved job here.',prompt);return;}
    const saved=stateOf(await hostRequest(window.openai.callTool('get_project_state',{project_id:target})));
    if(current?.project?.id!==target)return;
    if(saved?.project_id!==target||!saved.workflow)throw new Error('state unavailable');
    const workflow=saved.workflow;
    prompt=resumeMessage(target,workflow);
    if(workflow.done===true){
      resumeStatus.textContent='Graph loop complete. Review findings and media readiness still need their own checks.';return;
    }
    if(workflow.stage==='paused'||workflow.next_action?.kind==='paused'){
      resumeStatus.textContent='This project is paused. Ask in chat to resume it when ready.';return;
    }
    if(workflow.blocked===true&&['await_approval','provide_source','recover_source','report_blocker'].includes(workflow.next_action?.kind||'')){
      showFallback('The saved project needs input or approval before it can continue.',prompt);return;
    }
    const key=target+'|'+(workflow.stage||'')+'|'+(workflow.job||'');
    if(requestedJob===key){
      if(requestConfirmed)resumeStatus.textContent='Continuation was already requested for this saved job.';
      else showFallback('The previous continuation request could not be confirmed.',prompt);
      return;
    }
    if(!window.openai.sendFollowUpMessage){showFallback('This host cannot request a continuation here.',prompt);return;}
    // A visible click may request one turn; stream updates never call this method.
    // Keep the key even if delivery is rejected/uncertain: no silent duplicate send.
    requestedJob=key;requestConfirmed=false;
    await hostRequest(window.openai.sendFollowUpMessage({prompt,scrollToBottom:false}));
    requestConfirmed=true;
    if(current?.project?.id===target)resumeStatus.textContent='Continuation requested for the saved project.';
  }catch{
    if(current?.project?.id===target)showFallback('The host could not complete this continuation action.',prompt);
  }finally{
    resuming=false;resumeButton.disabled=false;
  }
}
resumeButton.addEventListener('click',()=>void resumeProject());

function queueRender(){
  if(displayingDialog)return;
  clearTimeout(paint);
  paint=setTimeout(()=>{
    const graph=current;if(!graph||displayingDialog)return;
    chain=chain.then(async()=>{
      if(displayingDialog||current?.project?.id!==graph.project?.id)return;
      if(!nav)nav=new GraphNavigator(root,{onSelect:n=>window.openai?.setWidgetState?.({project_id:current?.project?.id,selected_node:n?.id??null})});
      if(renderedProject===graph.project?.id)await nav.sync(graph);else await nav.load(graph);
      if(displayingDialog)return;
      renderedProject=graph.project?.id;
      root.hidden=false;window.openai?.notifyIntrinsicHeight?.(640);
    }).catch(()=>{if(!displayingDialog)notice('The graph could not be displayed. Reopen the workspace to retry.');});
  },50);
}
const edgeKey=(e:GEdge)=>JSON.stringify([e.source,e.target,e.kind||'']);
function apply<T>(items:T[],change:Change<T>,key:(x:T)=>string):T[]{
  const result=new Map(items.map(x=>[key(x),x]));
  for(const id of change.remove)result.delete(id);
  for(const item of change.upsert)result.set(key(item),item);
  return [...result.values()];
}
function receive(event:string,data:unknown){
  if(event==='snapshot'){
    const d=data as {revision:string;graph:Graph};
    if(d.graph.project?.id!==current?.project?.id)throw new Error('project mismatch');
    current=d.graph;revision=d.revision;backoff=1000;status.hidden=true;queueRender();
  }else if(event==='patch'){
    const d=data as Patch;
    if(!current||d.project?.id!==current.project?.id||revision!==d.base)throw new Error('revision gap');
    current={...current,project:d.project,nodes:apply(current.nodes,d.nodes,x=>x.id),timepoints:apply(current.timepoints,d.timepoints,x=>x.id).sort((a,b)=>a.index-b.index),edges:apply(current.edges,d.edges,edgeKey)};
    revision=d.revision;backoff=1000;status.hidden=true;queueRender();
  }else if(event==='renew'){if(spec)spec={...spec,expires_at:0};throw new Error('renew');}
  else if(event==='unavailable')throw new Error('unavailable');
}
function stop(){epoch++;controller?.abort();controller=undefined;clearTimeout(retry);}
function metadataOf(value:unknown):Metadata|undefined {
  if(typeof value==='string'){try{return metadataOf(JSON.parse(value));}catch{return;}}
  if(!value||typeof value!=='object')return;
  const v=value as Metadata&{_meta?:unknown;result?:unknown;mcp_tool_result?:unknown;call_tool_result?:unknown};
  if(v.graph||v['story_atom/approval']||v['story_atom/frame_review'])return v;
  for(const nested of [v._meta,v.result,v.mcp_tool_result,v.call_tool_result]){
    const meta=metadataOf(nested);if(meta)return meta;
  }
}
async function renew(){
  if(displayingDialog||renewing||!current?.project?.id||!window.openai?.callTool)return;
  renewing=true;const target=current.project.id;
  try {
    const out=await window.openai.callTool('open_workspace',{project_id:target});
    if(displayingDialog||current?.project?.id!==target)return;
    const meta=metadataOf(out)??metadataOf(window.openai.toolResponseMetadata);
    if(meta?.stream?.project_id!==target||meta.stream.expires_at<=Date.now())throw new Error('missing ticket');
    hydrate(meta);
  }catch{if(!displayingDialog){notice('Live view disconnected. Retrying…');retry=setTimeout(connect,Math.min(backoff*=2,30000));}}
  finally{renewing=false;}
}
async function connect(){
  stop();
  if(displayingDialog||closed||document.hidden||!current)return;
  if(!spec||spec.expires_at<=Date.now()+1000){if(window.openai?.callTool)void renew();else notice('Live view unavailable in this host. Reopen the navigator to refresh.');return;}
  const id=epoch,active=new AbortController();controller=active;
  let watchdog=setTimeout(()=>active.abort(),30000);
  try{
    const response=await fetch(spec.url,{headers:{Authorization:'Bearer '+spec.token},signal:active.signal,credentials:'omit',cache:'no-store'});
    if(response.status===401){spec={...spec,expires_at:0};throw new Error('expired');}
    if(!response.ok||!response.body)throw new Error('stream failed');
    const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
    try{
      while(id===epoch){
        const {done,value}=await reader.read();if(id!==epoch)return;if(done)throw new Error('disconnected');
        clearTimeout(watchdog);watchdog=setTimeout(()=>active.abort(),30000);
        buffer+=decoder.decode(value,{stream:true});
        if(buffer.length>8*1024*1024)throw new Error('stream too large');
        let end;
        while((end=buffer.indexOf('\n\n'))>=0){
          const frame=buffer.slice(0,end);buffer=buffer.slice(end+2);
          const lines=frame.split('\n'),event=lines.find(l=>l.startsWith('event: '))?.slice(7),data=lines.filter(l=>l.startsWith('data: ')).map(l=>l.slice(6)).join('\n');
          if(event&&data)receive(event,JSON.parse(data));
        }
      }
    }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
  }catch{
    if(id!==epoch||closed||document.hidden)return;
    notice('Live view reconnecting; showing the last saved graph.');
    retry=setTimeout(connect,backoff+Math.random()*250);backoff=Math.min(backoff*2,30000);
  }finally{clearTimeout(watchdog);}
}
function hydrate(value:unknown=window.openai?.toolResponseMetadata){
  const meta=metadataOf(value);
  if(hydrateFrameReview(meta)){hideApproval();displayingDialog=true;stop();clearTimeout(paint);root.hidden=true;recovery.hidden=true;status.hidden=true;return;}
  if(hydrateApproval(meta)){hideFrameReview();displayingDialog=true;stop();clearTimeout(paint);root.hidden=true;recovery.hidden=true;status.hidden=true;return;}
  if(!meta?.graph)return;
  const wasApproval=displayingDialog;displayingDialog=false;hideApproval();hideFrameReview();
  const incoming=meta.graph;
  if(incoming!==lastGraph||wasApproval){
    const changed=current?.project?.id!==incoming.project?.id;
    lastGraph=incoming;current=incoming;revision=undefined;
    if(changed){stop();spec=undefined;requestedJob=undefined;requestConfirmed=false;resumeStatus.textContent='';resumePrompt.hidden=true;}
    recovery.hidden=false;
    queueRender();status.hidden=true;
  }
  if(meta.stream&&meta.stream.project_id===current?.project?.id&&meta.stream.token!==spec?.token){
    spec=meta.stream;void connect();
  }else if(wasApproval&&spec)void connect();
}
window.addEventListener('openai:set_globals',()=>hydrate());
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else void connect();});
window.addEventListener('pagehide',()=>{closed=true;stop();});
window.addEventListener('pageshow',()=>{closed=false;if(spec&&!controller)void connect();});
hydrate();
