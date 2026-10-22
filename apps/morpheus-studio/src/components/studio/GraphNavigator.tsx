import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { layoutGraph, mediaUrl, type GraphNode, type NavigatorData, type Position } from './navigatorData';

export function GraphNavigator({ data, projectId }: { data: NavigatorData; projectId: string }) {
  const [zoom, setZoom] = useState(80), [scope, setScope] = useState(0), [query,setQuery]=useState('');
  const [history,setHistory]=useState<string[]>([]);
  const [width,setWidth]=useState(750);
  const viewport=useRef<HTMLDivElement>(null), previous=useRef(new Map<string,Position>());
  const all=useMemo(()=>[...data.nodes,...data.timePoints.map(p=>({...p,kind:'time_point',name:p.name ?? p.id}))], [data.nodes,data.timePoints]);
  const selected=all.find(n=>n.id===history.at(-1));
  const point=data.timePoints[scope-1];
  const nodes=all.filter(n=>(!point || n.id===point.id || n.time_points?.includes(point.id)) && (!query || `${n.name} ${n.kind} ${n.description}`.toLowerCase().includes(query.toLowerCase())));
  const mediaFor=(id:string)=>data.links.filter(l=>l.node===id && l.is_current).sort((a,b)=>['icon','frame','clip','state','board'].indexOf(a.role)-['icon','frame','clip','state','board'].indexOf(b.role)).map(l=>data.media.find(m=>m.media_id===l.media_id)).filter(m=>!!m && !m.mime_type.startsWith('audio/'));
  useEffect(()=>{const element=viewport.current;if(!element)return; const ro=new ResizeObserver(entries=>setWidth(Math.max(550,entries[0].contentRect.width)));ro.observe(element);return()=>ro.disconnect();},[]);
  const sizes=new Map(all.map(n=>{const m=mediaFor(n.id)[0];const ratio=m?.width&&m.height?m.width/m.height:16/9;const w=Math.min(200,140*ratio); return [n.id,n.kind==='time_point'&&m?{width:w,height:w/ratio}:{width:104,height:104}];}));
  // Layout all nodes so scope/search never moves the retained graph.
  const positions=layoutGraph(all,data.edges,previous.current,width,sizes);
  useEffect(()=>{previous.current=positions;});
  const height=Math.max(500,...[...positions.values()].map(p=>p.y+p.height/2+65));
  const open=(id:string)=>setHistory(h=>[...h,id]);
  const detailMedia=selected?data.links.filter(l=>l.node===selected.id || (selected.kind==='characters' && (selected.time_points?.includes(l.node) || (!!l.time_point && selected.time_points?.includes(l.time_point))))):[];
  const variants=selected?all.filter(n=>n.id!==selected.id && /state|variant/.test(n.kind) && (data.edges.some(e=>e.parent_id===selected.id&&e.child_id===n.id) || JSON.stringify(n.fields).includes(selected.id))):[];
  const stateMedia=selected?data.links.filter(l=>l.node===selected.id && l.role==='state'):[];
  const renderDetailNode=(n:GraphNode)=><button key={n.id} onClick={()=>open(n.id)}>{n.name??n.id}</button>;
  return <div className="navigator">
    <header className="nv-toolbar"><div><b>Story Atom</b><span>Graph Navigator · revision {data.revision}</span></div><input aria-label="Search graph" placeholder="Find a character, place or moment…" value={query} onChange={e=>setQuery(e.target.value)}/><button onClick={()=>{setZoom(80);setScope(0);setQuery('');viewport.current?.scrollTo({left:0,top:0,behavior:'smooth'});}}>Reset view</button></header>
    <div className="nv-body"><div className="nv-zoom"><button aria-label="Zoom in" onClick={()=>setZoom(v=>Math.min(160,v+10))}>+</button><input aria-label="Graph zoom" type="range" min="35" max="160" value={zoom} onChange={e=>setZoom(+e.target.value)}/><output>{zoom}%</output><button aria-label="Zoom out" onClick={()=>setZoom(v=>Math.max(35,v-10))}>−</button></div>
      <div className="nv-viewport" ref={viewport} aria-label="Graph plane"><div className="nv-scale" style={{width:width*zoom/100,height:height*zoom/100}}><div className="nv-plane" style={{width,height,transform:`scale(${zoom/100})`}}>
        <svg width={width} height={height} aria-hidden="true">{data.edges.map((e,i)=>{const a=positions.get(e.parent_id),b=positions.get(e.child_id);return a&&b&&nodes.some(n=>n.id===e.parent_id)&&nodes.some(n=>n.id===e.child_id)?<path key={i} d={`M${a.x},${a.y} Q${a.x},${b.y} ${b.x},${b.y}`}/>:null;})}</svg>
        {nodes.map(n=>{const p=positions.get(n.id)!;const m=mediaFor(n.id)[0];return <button key={n.id} className={`nv-node ${n.kind==='time_point'&&m?'is-frame':''} ${n.id===selected?.id?'is-selected':''}`} aria-label={`${n.kind}: ${n.name??n.id}`} onClick={()=>open(n.id)} style={{left:p.x-p.width/2,top:p.y-p.height/2,width:p.width,height:p.height,'--spawn-x':`${p.originX-p.x}px`,'--spawn-y':`${p.originY-p.y}px`} as CSSProperties}>
          {m?<img src={mediaUrl(projectId,m.display_path??m.clean_path)} alt=""/>:<span className="nv-kind">{n.kind==='characters'?'◉':n.kind==='time_point'?'▶':n.kind.slice(0,2).toUpperCase()}</span>}<span className="nv-label">{n.name??n.id}<small>{n.kind.replaceAll('_',' ')}{n.stale?' · needs review':''}</small></span></button>;})}
      </div></div>{!nodes.length&&<p className="nv-empty">No nodes in this scope. Reset view to see the full graph.</p>}</div>
      <aside className="nv-detail" aria-label="Node track and details">{selected?<>
        <button onClick={()=>setHistory(h=>h.slice(0,-1))}>← {history.length>1?'Previous node':'Node track'}</button><small>{selected.kind.replaceAll('_',' ')}</small><h2>{selected.name??selected.id}</h2><p>{selected.description??selected.text??'No description recorded.'}</p>
        {selected.stale&&<p className="nv-warning">This node needs review against its connected story.</p>}
        <h3>Source slices</h3>{(selected.kind==='time_point'?[selected]:data.timePoints.filter(p=>selected.time_points?.includes(p.id))).map(p=><blockquote key={p.id}><b>{p.id}</b><p>{p.text??p.description??String(p.fields?.text??'No source text recorded.')}</p></blockquote>)}
        {selected.kind==='characters'&&<><h3>State variants</h3>{variants.map(renderDetailNode)}{stateMedia.map(l=>{const m=data.media.find(a=>a.media_id===l.media_id);return m?<figure key={l.link_id}><img src={mediaUrl(projectId,m.display_path??m.clean_path)} alt={l.slot??'Character state'}/><figcaption>{l.slot??l.role} · {l.is_current?'current':'history'}</figcaption></figure>:null;})}{!variants.length&&!stateMedia.length&&<p>No separate state variants recorded.</p>}<h3>Appears in</h3>{data.timePoints.filter(p=>selected.time_points?.includes(p.id)).map(renderDetailNode)}</>}
        <h3>Connected media</h3>{detailMedia.length?detailMedia.map(l=>{const m=data.media.find(a=>a.media_id===l.media_id);return m?<figure key={l.link_id}>{m.mime_type.startsWith('video')?<video controls src={mediaUrl(projectId,m.clean_path)}/>:m.mime_type.startsWith('audio')?<audio controls src={mediaUrl(projectId,m.clean_path)}/>:<img src={mediaUrl(projectId,m.clean_path)} alt={m.details?.label??l.role}/>}<figcaption>{m.details?.label??l.role} · {l.is_current?'current':'history'}</figcaption></figure>:null;}):<p>No media linked yet.</p>}
        <h3>Connections</h3>{data.edges.filter(e=>e.parent_id===selected.id||e.child_id===selected.id).map(e=>all.find(n=>n.id===(e.parent_id===selected.id?e.child_id:e.parent_id))).filter((n):n is GraphNode=>!!n).map(renderDetailNode)}
      </>:<><h2>Node track</h2><p>Select a node to read its story and connected media.</p>{nodes.map(renderDetailNode)}</>}</aside>
    </div><footer className="nv-scope"><label htmlFor="story-scope">Story scope</label><input id="story-scope" aria-label="Story scope" type="range" min="0" max={data.timePoints.length} value={Math.min(scope,data.timePoints.length)} onChange={e=>setScope(+e.target.value)}/><output>{point?point.id:'Whole story'}</output><span>{nodes.length} nodes</span></footer>
  </div>;
}
