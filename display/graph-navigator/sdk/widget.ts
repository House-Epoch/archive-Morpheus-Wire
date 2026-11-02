import {hydrateFrameReview,hideFrameReview} from './frame-review';
import {hydrateApproval,hideApproval} from './approval';
import { GraphNavigator } from '../src/index';
import type { Graph, GNode, GEdge, TimePoint, NavigatorViewState } from '../src/types';
type Stream={url:string;token:string;project_id:string;expires_at:number};
type PickerProject={project_id:string;name:string;updated_at?:string};
type PickerData={project_id:null;selection_required:true;projects:PickerProject[];recommendations?:{project_id:string;name:string;reason:string}[];source_name?:string;query?:string};
type Metadata={graph?:Graph;stream?:Stream;project_picker?:PickerData;'story_atom/view_id'?:string;'story_atom/approval'?:unknown;'story_atom/frame_review'?:unknown;'story_atom/press_ticket'?:string};
type Change<T>={upsert:T[];remove:string[]};
type Patch={base:string;revision:string;project:Graph['project'];nodes:Change<GNode>;timepoints:Change<TimePoint>;edges:Change<GEdge>};
declare global { interface Window { openai?: {
  toolResponseMetadata?:Metadata; toolOutput?:unknown; widgetState?:unknown; callTool?:(name:string,args:Record<string,unknown>)=>Promise<unknown>;
  setWidgetState?:(s:unknown)=>void; notifyIntrinsicHeight?:(h:number)=>void;
  sendFollowUpMessage?:(message:{prompt:string;scrollToBottom?:boolean})=>Promise<unknown>;
}; } }
const root=document.getElementById('graph')!,status=document.getElementById('status')!;
status.setAttribute('role','status');
let nav:GraphNavigator|undefined,current:Graph|undefined,revision:string|undefined,spec:Stream|undefined;
let lastGraph:Graph|undefined,renderedGraph:Graph|undefined,renderedProject:string|undefined,chain=Promise.resolve();
let controller:AbortController|undefined,retry:ReturnType<typeof setTimeout>|undefined,paint:ReturnType<typeof setTimeout>|undefined;
let epoch=0,backoff=1000,closed=false,renewing=false,displayingDialog=false;
let saving:ReturnType<typeof setTimeout>|undefined,applyingGraph=false;
const views=new Map<string,NavigatorViewState>();
function viewFor(project:string){
  // Globals may be delivered after module startup. Read state only for the
  // project that graph metadata or the picker explicitly opened.
  if(!views.has(project)){
    const restored=window.openai?.widgetState as {project_id?:unknown;navigator_view?:NavigatorViewState}|undefined;
    if(restored?.project_id===project&&restored.navigator_view?.version===1)views.set(project,restored.navigator_view);
  }
  return views.get(project);
}
function saveView(){
  clearTimeout(saving);
  const project=current?.project?.id;
  if(!nav||applyingGraph||displayingDialog||!project||renderedProject!==project)return;
  const view=nav.captureView();views.set(project,view);
  window.openai?.setWidgetState?.({project_id:project,selected_node:view.selected,navigator_view:view});
}
function queueSaveView(){clearTimeout(saving);saving=setTimeout(saveView,80);}
function notice(text:string) {
  status.textContent=text;status.hidden=false;
  if(nav)Object.assign(status.style,{position:'absolute',bottom:'0',left:'0',zIndex:'2',padding:'6px 10px',background:'#171a22',color:'#fff'});
}

const picker=document.getElementById('project-picker')!,projectList=document.getElementById('project-list')!;
const pickerSearch=document.getElementById('project-search') as HTMLInputElement,pickerStatus=document.getElementById('picker-status')!;
const pickerSuggestion=document.getElementById('picker-suggestion')!,pickerPrompt=document.getElementById('picker-prompt') as HTMLTextAreaElement;
const pickerRefresh=document.getElementById('picker-refresh') as HTMLButtonElement,projectSwitcher=document.getElementById('project-switcher') as HTMLButtonElement;
function reportHostSize(el:HTMLElement,isCanvas=false){
  if(el.hidden)return;
  const hostMax=Number((window.openai as unknown as {maxHeight?:number}|undefined)?.maxHeight||(window as unknown as {__morpheusHostMaxHeight?:number}).__morpheusHostMaxHeight||0);
  const vh=window.innerHeight>220?window.innerHeight:0;
  const rect=el.getBoundingClientRect();
  const h=isCanvas
    ?Math.max(420,Math.ceil(hostMax||vh||rect.height||document.documentElement.clientHeight||560))
    :Math.max(180,Math.ceil(el.scrollHeight||rect.height||document.body.scrollHeight||0));
  if(isCanvas)el.style.height=h+'px';
  const w=Math.ceil(rect.width||window.innerWidth||0);
  (window as unknown as {__morpheusNotifySize?:(h:number,w?:number)=>void}).__morpheusNotifySize?.(h,w);
  window.openai?.notifyIntrinsicHeight?.(h);
}
if(typeof ResizeObserver==='function'){
  new ResizeObserver(()=>{
    if(!picker.hidden)reportHostSize(picker,false);
    else if(!root.hidden)reportHostSize(root,true);
  }).observe(document.body);
}
window.addEventListener('resize',()=>{
  if(!picker.hidden)reportHostSize(picker,false);
  else if(!root.hidden)reportHostSize(root,true);
});
let pickerData:PickerData={project_id:null,selection_required:true,projects:[]},navigationRequest=0,pickerBusy=false;
const consumedViews=new Set<string>();let lastLegacyHostSnapshot:string|undefined;
const safeId=(value:unknown):value is string=>typeof value==='string'&&/^[a-zA-Z0-9_-]{1,200}$/.test(value);
const searchKey=(value:string)=>value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,'');
function hostRequest<T>(pending:Promise<T>):Promise<T>{
  let timeout:ReturnType<typeof setTimeout>;
  const deadline=new Promise<T>((_,reject)=>{timeout=setTimeout(()=>reject(new Error('host timeout')),10000);});
  return Promise.race([pending,deadline]).finally(()=>clearTimeout(timeout));
}
function renderProjects(){
  const recommended=new Set((pickerData.recommendations||[]).map(p=>p.project_id)),query=searchKey(pickerSearch.value);
  const projects=pickerData.projects.filter(p=>!query||searchKey(p.name).includes(query))
    .sort((a,b)=>Number(recommended.has(b.project_id))-Number(recommended.has(a.project_id)));
  projectList.replaceChildren();
  for(const p of projects){
    if(!safeId(p.project_id))continue;
    const button=document.createElement('button');button.type='button';button.dataset.projectId=p.project_id;
    button.disabled=pickerBusy;button.setAttribute('aria-label','Open '+p.name);
    const name=document.createElement('span');name.textContent=p.name;button.append(name);
    if(recommended.has(p.project_id)){const badge=document.createElement('small');badge.textContent='Suggested match';button.append(badge);}
    button.addEventListener('click',()=>void openProject(p.project_id));projectList.append(button);
  }
  if(!projects.length){const empty=document.createElement('p');empty.textContent=pickerData.projects.length?'No projects match this search.':'No saved projects yet. Tell me about your story or attach a source to begin.';projectList.append(empty);}
}
function showPicker(data:PickerData){
  saveView();clearTimeout(saving);
  navigationRequest++;pickerBusy=false;pickerRefresh.disabled=false;stop();clearTimeout(paint);
  displayingDialog=false;hideApproval();hideFrameReview();root.hidden=true;projectSwitcher.hidden=true;status.hidden=true;
  current=undefined;lastGraph=undefined;revision=undefined;spec=undefined;renderedProject=undefined;renderedGraph=undefined;
  pickerData=data;picker.hidden=false;pickerSearch.value='';pickerStatus.textContent='No project selected.';pickerPrompt.hidden=true;
  const matches=data.recommendations||[];
  pickerSuggestion.textContent=matches.length===1?'This source or title matches “'+matches[0].name+'”. Choose it below to open the saved project.':matches.length>1?'Several saved projects match this source or title. Choose the one you want.':'';
  pickerSuggestion.hidden=!matches.length;renderProjects();window.openai?.setWidgetState?.({project_id:null,selected_node:null});
  reportHostSize(picker,false);
}
async function openProject(project_id:string){
  if(pickerBusy||!safeId(project_id)||!pickerData.projects.some(p=>p.project_id===project_id))return;
  if(!window.openai?.callTool){pickerStatus.textContent='Name this project in chat to open it.';pickerPrompt.value='Open the saved Story Atom project '+project_id+'.';pickerPrompt.hidden=false;return;}
  const request=++navigationRequest;pickerBusy=true;pickerRefresh.disabled=true;pickerStatus.textContent='Opening project…';pickerPrompt.hidden=true;renderProjects();
  try{
    const out=await hostRequest(window.openai.callTool('open_workspace',{project_id}));
    if(request!==navigationRequest)return;
    const meta=metadataOf(out);
    if(meta?.graph?.project?.id!==project_id)throw new Error('project unavailable');
    hydrate(meta);
  }catch{if(request===navigationRequest)pickerStatus.textContent='This project could not be opened. Try again or name it in chat.';}
  finally{if(request===navigationRequest){pickerBusy=false;pickerRefresh.disabled=false;renderProjects();}}
}
async function refreshPicker(){
  if(pickerBusy)return;
  if(!window.openai?.callTool){pickerStatus.textContent='Ask in chat to show your saved projects.';return;}
  const context={...(pickerData.source_name?{source_name:pickerData.source_name}:{}),...(pickerData.query?{query:pickerData.query}:{})};
  showPicker({...pickerData});const request=++navigationRequest;pickerBusy=true;pickerRefresh.disabled=true;pickerStatus.textContent='Loading projects…';renderProjects();
  try{
    const out=await hostRequest(window.openai.callTool('open_workspace',context));
    if(request!==navigationRequest)return;
    const meta=metadataOf(out);if(!meta?.project_picker)throw new Error('picker unavailable');hydrate(meta);
  }catch{if(request===navigationRequest)pickerStatus.textContent='The project list could not be refreshed. Ask in chat or try again.';}
  finally{if(request===navigationRequest){pickerBusy=false;pickerRefresh.disabled=false;renderProjects();}}
}
pickerSearch.addEventListener('input',renderProjects);
pickerRefresh.addEventListener('click',()=>void refreshPicker());
projectSwitcher.addEventListener('click',()=>void refreshPicker());

function queueRender(){
  if(displayingDialog)return;
  clearTimeout(paint);
  paint=setTimeout(()=>{
    chain=chain.then(async()=>{
      // Read at execution time: an async initial load must not replay queued old snapshots.
      let graph=current;if(!graph||displayingDialog)return;
      const project=graph.project?.id;if(!project)return;
      const loading=renderedProject!==project;
      // Layout must be measurable before Pixi initializes. Visibility hides only a new
      // project's initial settle; same-project updates keep the current canvas visible.
      root.hidden=false;if(loading)root.style.visibility='hidden';
      applyingGraph=true;
      try{
        if(!nav)nav=new GraphNavigator(root,{onSelect:saveView,onWindow:queueSaveView,onViewChange:queueSaveView});
        if(loading)await nav.load(graph,viewFor(project));
        else if(renderedGraph!==graph)await nav.sync(graph);
        renderedProject=project;renderedGraph=graph;
        if(displayingDialog||current?.project?.id!==project)return;
        // A host snapshot/patch may arrive while the renderer is initializing.
        if(current!==graph){graph=current;await nav.sync(graph);renderedGraph=graph;}
        if(displayingDialog||current?.project?.id!==project)return;
        root.style.visibility='';reportHostSize(root,true);
      }catch{
        if(!displayingDialog&&current?.project?.id===project){root.style.visibility='';notice('The graph could not be displayed. Reopen the workspace to retry.');}
      }finally{applyingGraph=false;saveView();}
    });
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
  if(v.project_picker||v.graph||v['story_atom/approval']||v['story_atom/frame_review'])return v;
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
  }catch{if(!displayingDialog&&current?.project?.id===target){notice('Live view disconnected. Retrying…');retry=setTimeout(connect,Math.min(backoff*=2,30000));}}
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
  if(typeof meta?.['story_atom/view_id']==='string')consumedViews.add(meta['story_atom/view_id']);
  if(hydrateFrameReview(meta)){saveView();hideApproval();displayingDialog=true;stop();clearTimeout(paint);root.hidden=true;picker.hidden=true;projectSwitcher.hidden=true;status.hidden=true;navigationRequest++;return;}
  if(hydrateApproval(meta)){saveView();hideFrameReview();displayingDialog=true;stop();clearTimeout(paint);root.hidden=true;picker.hidden=true;projectSwitcher.hidden=true;status.hidden=true;navigationRequest++;return;}
  if(meta?.project_picker){showPicker(meta.project_picker);return;}
  if(!meta?.graph)return;
  navigationRequest++;pickerBusy=false;pickerRefresh.disabled=false;picker.hidden=true;projectSwitcher.hidden=false;
  const wasApproval=displayingDialog;displayingDialog=false;hideApproval();hideFrameReview();
  const incoming=meta.graph;
  if(incoming!==lastGraph||wasApproval){
    const changed=current?.project?.id!==incoming.project?.id;
    // Tool metadata has no stream revision. Once SSE has supplied one, an
    // unversioned host copy is show intent, not a replacement for that graph/base.
    const authoritative=!changed&&spec?.project_id===incoming.project?.id&&revision!==undefined;
    if(changed){saveView();stop();spec=undefined;revision=undefined;}
    lastGraph=incoming;if(!authoritative){current=incoming;revision=undefined;}
    queueRender();status.hidden=true;
  }
  if(meta.stream&&meta.stream.project_id===current?.project?.id&&meta.stream.token!==spec?.token){
    spec=meta.stream;void connect();
  }else if(wasApproval&&spec)void connect();
}
function hydrateFromHost(event?:Event){
  const updates=(event as CustomEvent|undefined)?.detail?.globals;
  if(updates&&typeof updates==='object'&&!Object.hasOwn(updates,'toolResponseMetadata'))return;
  const meta=metadataOf(window.openai?.toolResponseMetadata);if(!meta)return;
  const view=meta['story_atom/view_id'];
  if(typeof view==='string'){
    // A copied or repeated host global is the same response, not a new project choice.
    // Fresh open_workspace calls have a new id, including explicit chat/voice reopens.
    if(consumedViews.has(view))return;
  }else{
    const snapshot=JSON.stringify(meta);if(snapshot===lastLegacyHostSnapshot)return;
    lastLegacyHostSnapshot=snapshot;
  }
  hydrate(meta);
}
window.addEventListener('openai:set_globals',hydrateFromHost);
window.addEventListener('morpheus:tool-result',event=>hydrate((event as CustomEvent).detail));
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else void connect();});
window.addEventListener('pagehide',()=>{saveView();closed=true;stop();});
window.addEventListener('pageshow',()=>{closed=false;if(spec&&!controller)void connect();});
hydrateFromHost();
hydrate((window as Window & {__morpheusToolResult?:unknown}).__morpheusToolResult);


