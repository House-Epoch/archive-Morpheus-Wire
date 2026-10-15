import React,{useState,useEffect,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {App} from '@modelcontextprotocol/ext-apps';
import logo from './brand/morpheus-mark.svg';
import {initialView,navigateView,viewTicket,acceptsTicket,applyToolResult,grantedDisplayMode} from './view-state.js';
const bridge=new App({name:'Morpheus Wire',version:'0.2.0'});
const css = ' :root{color-scheme:dark;font-family:Manrope,system-ui;background:#060b12;color:#eaf5fc}*{box-sizing:border-box}body{margin:0}main{padding:18px;max-width:1100px;margin:auto}header,nav,.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}header{justify-content:space-between}h1{font-family:"Space Grotesk",system-ui;font-size:21px;letter-spacing:2px}h1 em{color:#65d3ff;font-style:normal}h2{font-size:18px}button,input,select,textarea{font:inherit;color:inherit;background:#101c2a;border:1px solid #294258;border-radius:9px;min-height:44px;padding:10px;max-width:100%}button{cursor:pointer}button:hover,button[aria-selected=true]{border-color:#65d3ff}button:disabled{opacity:.5;cursor:wait}button:focus-visible{outline:2px solid #f3bf74;outline-offset:3px}input{flex:1;min-width:100px}section{margin-top:16px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:10px}.card{padding:14px;text-align:left;overflow-wrap:anywhere}small,.hint{color:#9bb5c9}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0d1722;border-radius:10px;padding:14px;font:12px "IBM Plex Mono",monospace;max-height:420px;overflow:auto}img,video{max-width:100%;max-height:460px;object-fit:contain;border-radius:10px}audio{width:100%}[role=alert]{color:#f3bf74}nav{margin:15px 0}.full{min-height:95vh}@media(max-width:440px){main{padding:12px}h1{font-size:18px}.cards{grid-template-columns:1fr 1fr}button{font-size:13px}}';
function Workspace(){
 const [connected,setConnected]=useState(false),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false),[error,setError]=useState(''),
 [name,setName]=useState(''),[full,setFull]=useState(false),[state,setState]=useState(initialView);
 const stateRef=useRef(state),busyRef=useRef(false);
 const commit=next=>{stateRef.current=next;setState(next);};
 const navigate=(project,tab='Documents')=>commit(navigateView(stateRef.current,project,tab));
 const {projects,project,tab,docs,text,media,previews,selection,preview}=state;
 const mediaName=a=>typeof a.metadata?.name==='string'?a.metadata.name:a.mime_type;
 const call=async(name,args={},ticket=viewTicket(stateRef.current))=>{
  const r=await bridge.callServerTool({name,arguments:args});
  if(r.isError)throw Error(r.content?.[0]?.text||'Operation failed');
  commit(applyToolResult(stateRef.current,r,{tool:name,ticket}));return r;
 };
 const run=async(fn)=>{if(busyRef.current)return;busyRef.current=true;setBusy(true);setError('');
  const ticket=viewTicket(stateRef.current);
  try{await fn();}catch(e){if(acceptsTicket(stateRef.current,ticket))setError(e.message);}finally{busyRef.current=false;setBusy(false);}};
 const library=()=>call('list_projects');
 const open=id=>call('open_project',{project_id:id});
 const load=async(ticket=viewTicket(stateRef.current))=>{
  const current=stateRef.current;if(!current.project)return;
  const tool=current.tab==='Documents'?'list_documents':current.tab==='Graph'?'query_graph':'list_media';
  await call(tool,{project_id:current.project.id,...(tool==='list_media'?{session_id:current.sessionId}:{})},ticket);
 };
 useEffect(()=>{
  bridge.ontoolresult=r=>commit(applyToolResult(stateRef.current,r,{source:'host'}));
  bridge.connect().then(()=>{setConnected(true);if(!stateRef.current.project)return library();}).catch(e=>setError(e.message));
  return()=>{void bridge.close();};
 },[]);
 useEffect(()=>{
  if(!connected||!project)return;
  const ticket=viewTicket(stateRef.current);let active=true;setLoading(true);setError('');
  void load(ticket).catch(e=>{if(active&&acceptsTicket(stateRef.current,ticket))setError(e.message);})
   .finally(()=>{if(active)setLoading(false);});
  return()=>{active=false;};
 },[project?.id,project?.revision,state.sessionId,tab,connected]);
 const refresh=asset=>call('refresh_media_preview',{project_id:stateRef.current.project.id,asset_id:asset.asset_id});
 const view=async(asset)=>{
  const current=stateRef.current,ticket=viewTicket(current);
  // Already-selected media is a preview read, never a redundant persisted selection write.
  if(current.selection!==asset.asset_id){
   await call('select_media',{project_id:current.project.id,asset_id:asset.asset_id,session_id:current.sessionId,
    expected_selection_revision:current.selectionRevision,idempotency_key:crypto.randomUUID()},ticket);
  }
  if(acceptsTicket(stateRef.current,ticket))await refresh(asset);
 };
 const upload=async(file)=>{
  if(!file)return;if(file.size>52428800)throw Error('Maximum upload is 50 MiB.');
  const current=stateRef.current,ticket=viewTicket(current),projectId=current.project.id;
  const r=await call('reserve_media_upload',{project_id:projectId,filename:file.name,mime_type:file.type,size:file.size,idempotency_key:crypto.randomUUID()},ticket);
  const response=await fetch(r._meta.upload.signedUrl,{method:'PUT',headers:{'content-type':file.type,'x-upsert':'false'},body:await file.arrayBuffer()});
  if(!response.ok)throw Error('Upload failed. Reserved asset remains pending.');
  await call('finalize_media_upload',{project_id:projectId,asset_id:r.structuredContent.asset_id,idempotency_key:crypto.randomUUID()},ticket);
  if(acceptsTicket(stateRef.current,ticket))await load(ticket);
 };

 return <main className={full?'full':''}><style>{css}</style><header><h1><img src={logo} width="36" height="36" alt="" style={{verticalAlign:'middle',marginRight:10}}/>MORPHEUS <em>WIRE</em></h1>
 <button disabled={!connected||busy} onClick={()=>run(async()=>{try{const r=await bridge.requestDisplayMode({mode:full?'inline':'fullscreen'});setFull(grantedDisplayMode(full,r));}catch{setError('Fullscreen was not granted by this host.');}})}>{full?'Compact':'Fullscreen'}</button></header>
 <p className="hint">Your project workspace</p>{error&&<p role="alert">{error}</p>}{(busy||loading)&&<p role="status">Loading…</p>}
 <nav><button disabled={busy||loading} onClick={()=>run(async()=>{navigate(null);await library();})}>Library</button>{project&&<span>{project.manifest.name} · revision {project.revision}</span>}</nav>
 {!project?<><form className="row" onSubmit={e=>{e.preventDefault();void run(async()=>{const r=await call('create_project',{name,idempotency_key:crypto.randomUUID()});setName('');});}}>
 <input aria-label="New project name" value={name} onChange={e=>setName(e.target.value)} maxLength={120} placeholder="Project name" required/><button disabled={busy||loading||!connected||!name.trim()}>Create project</button></form>
 <section className="cards" aria-label="Project library">{projects.map(p=><button className="card" disabled={busy||loading} key={p.id} onClick={()=>run(()=>open(p.id))}>{p.name}<br/><small>Revision {p.revision}</small></button>)}</section>
 {connected&&!projects.length&&<p className="hint">No projects yet. Create your first project above.</p>}</>:<>
 <nav role="tablist">{['Documents','Graph','Media'].map(t=><button role="tab" aria-selected={tab===t} key={t} disabled={busy||loading} onClick={()=>navigate(stateRef.current.project,t)}>{t}</button>)}</nav>
 {tab==='Documents'&&<section><div className="cards">{[{path:'project.json',revision:project.revision},...docs].map(d=><button className="card" key={d.path} disabled={busy||loading} onClick={()=>run(async()=>{const r=await call('read_document',{project_id:project.id,path:d.path,limit:64});})}>{d.path}<br/><small>Revision {d.revision}</small></button>)}</div>{text&&<pre>{text}</pre>}</section>}
 {tab==='Graph'&&<section><p className="hint">Bounded cid query · first 30 nodes</p><pre>{text}</pre></section>}
 {tab==='Media'&&<section><label className="row">Upload private media <input aria-label="Upload media" type="file" accept="image/png,image/jpeg,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,audio/ogg" disabled={busy||loading} onChange={e=>{const f=e.target.files?.[0];void run(()=>upload(f));e.target.value='';}}/></label>
 <div className="cards">{media.map(a=><button className="card" key={a.asset_id} aria-pressed={selection===a.asset_id} disabled={busy||loading||a.status!=='ready'} onClick={()=>run(()=>view(a))}>{previews[a.asset_id]&&a.mime_type.startsWith('image/')&&<img loading="lazy" src={previews[a.asset_id]} alt={mediaName(a)} style={{width:'100%',height:110,display:'block'}}/>}{mediaName(a)}<br/><small>{a.status} · {Math.ceil(a.size/1024)} KiB</small></button>)}</div>
 {!media.length&&<p className="hint">No media in this project.</p>}
 {preview&&<section aria-label="Selected media">{preview.mime.startsWith('image/')?<img src={preview.url} alt={mediaName(preview.asset)}/>:preview.mime.startsWith('video/')?<video controls src={preview.url}/>:<audio controls src={preview.url}/>}
 <button disabled={busy||loading} onClick={()=>run(()=>refresh(preview.asset))}>Refresh preview</button></section>}</section>}</>}
 </main>;
}
createRoot(document.getElementById('root')).render(<Workspace/>);
