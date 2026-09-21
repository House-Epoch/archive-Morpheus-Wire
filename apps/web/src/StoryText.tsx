import {useMemo,type ReactNode} from 'react';
import type {EntityRow} from './bible-model';

type Props={text:string|undefined|null;entities:EntityRow[];onOpen:(entityId:string)=>void;excludeId?:string;className?:string};
/** Every identity name inside story text behaves like a deep link. Longest names match first so "Mara Quill" wins over "Mara". */
export function StoryText({text,entities,onOpen,excludeId,className}:Props){
 const matcher=useMemo(()=>{
  const names:{name:string;id:string}[]=[];
  for(const entity of entities){if(entity.id===excludeId)continue;for(const name of [entity.display_name,...(entity.aliases??[])])if(name&&name.trim().length>1)names.push({name:name.trim(),id:entity.id});}
  names.sort((a,b)=>b.name.length-a.name.length);
  if(!names.length)return null;
  const escaped=names.map(n=>n.name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'));
  return {regex:new RegExp(`(?<![\\p{L}\\p{N}])(${escaped.join('|')})(?![\\p{L}\\p{N}])`,'gu'),ids:new Map(names.map(n=>[n.name.toLocaleLowerCase(),n.id]))};
 },[entities,excludeId]);
 if(!text)return null;
 if(!matcher)return <span className={className}>{text}</span>;
 const parts:ReactNode[]=[];let last=0;
 for(const match of text.matchAll(matcher.regex)){
  const index=match.index??0;if(index>last)parts.push(text.slice(last,index));
  const id=matcher.ids.get(match[0].toLocaleLowerCase())!;
  parts.push(<button key={`${index}-${id}`} type="button" className="entity-link" onClick={event=>{event.stopPropagation();onOpen(id);}}>{match[0]}</button>);
  last=index+match[0].length;
 }
 if(last<text.length)parts.push(text.slice(last));
 return <span className={className}>{parts}</span>;
}
