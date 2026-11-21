import {useMemo,useState,type ReactNode} from 'react';
import {NotebookPen} from 'lucide-react';
import {label,type NotebookPage} from './bible-model';

type Props={pages:NotebookPage[]};
const order=['overview','chronology','cast','location','prop','other','theme','tone_and_style','open_questions'];
/** Astra's notebook: the working knowledge behind the Bible. Explorable like a wiki; never treated as canon. */
export function NotebookPanel({pages}:Props){
 const [current,setCurrent]=useState<string>('');
 const sorted=useMemo(()=>[...pages].sort((a,b)=>order.indexOf(a.kind)-order.indexOf(b.kind)||a.title.localeCompare(b.title)),[pages]);
 const page=sorted.find(p=>p.page_key===current)??sorted[0];
 if(!sorted.length)return <div className="empty bible-empty"><NotebookPen size={26}/><h3>No notebook yet</h3><p>Astra writes and revises a notebook while reading your sources. It appears here after the first reading.</p></div>;
 const groups=order.filter(kind=>sorted.some(p=>p.kind===kind));
 function body(text:string):ReactNode{
  const parts:ReactNode[]=[];let last=0;
  for(const match of text.matchAll(/\[\[([^\]]+)\]\]/g)){const index=match.index??0;if(index>last)parts.push(text.slice(last,index));const key=match[1]!.trim();const target=sorted.find(p=>p.page_key===key);parts.push(target?<button key={index} className="entity-link" onClick={()=>setCurrent(target.page_key)}>{target.title}</button>:<span key={index} className="muted">{key}</span>);last=index+match[0].length;}
  if(last<text.length)parts.push(text.slice(last));
  return parts;
 }
 return <section className="notebook" aria-label="Astra's notebook">
  <aside className="notebook-index">{groups.map(kind=><div key={kind}><h4>{label(kind)}</h4>{sorted.filter(p=>p.kind===kind).map(p=><button key={p.page_key} className={page?.page_key===p.page_key?'selected':''} onClick={()=>setCurrent(p.page_key)}>{p.title}</button>)}</div>)}</aside>
  {page&&<article className="notebook-page">
   <p className="eyebrow">{label(page.kind)} · notebook iteration {page.iteration} · working knowledge, not canon</p>
   <h2>{page.title}</h2>
   <div className="notebook-body">{page.body.split(/\n{2,}/).map((paragraph,index)=><p key={index}>{body(paragraph)}</p>)}</div>
   {page.links.length>0&&<p className="muted">Linked pages: {page.links.map((key,index)=>{const target=sorted.find(p=>p.page_key===key);return <span key={key}>{index>0&&', '}{target?<button className="entity-link" onClick={()=>setCurrent(key)}>{target.title}</button>:key}</span>;})}</p>}
   {page.anchor_ids.length>0&&<small className="muted">Read {page.anchor_ids.length} source section{page.anchor_ids.length===1?'':'s'}.</small>}
  </article>}
 </section>;
}
