// Project entry is read-only. A filename/title match is a suggestion, never a selection.
import { publicProjectId } from '../sa/projects.mjs';
const numbers={one:'1',two:'2',three:'3',four:'4',five:'5',six:'6',seven:'7',eight:'8',nine:'9',ten:'10'};
export function projectNameKey(value,{filename=false}={}){
  let text=String(value??'').trim();
  if(filename)text=text.split(/[\\/]/).at(-1).replace(/\.(?:pdf|docx?|txt|md|markdown|fountain|fdx)$/i,'').replace(/(?:\s*\(\d+\))+$/,'');
  return text.replace(/([a-z\d])([A-Z])/g,'$1 $2').normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu,' ').trim().replace(/\b(episode|chapter|part)\s+(one|two|three|four|five|six|seven|eight|nine|ten)\b/g,(_m,label,n)=>label+' '+numbers[n]).replace(/\s+/g,' ');
}
const sameName=(a,b)=>Boolean(a&&b)&&(a===b||a.replaceAll(' ','')===b.replaceAll(' ',''));
export async function projectPicker(store,user,{source_name,query}={}){
  const projects=(await store.list('sa_projects',{owner_id:user},{order:'created_at.asc'}))
    .map(p=>({project_id:publicProjectId(p),identity_id:p.identity_id??p.id,legacy_project_id:p.legacy_id??p.id,storage_id:p.id,name:p.name,updated_at:p.updated_at??p.created_at}));
  const source=typeof source_name==='string'?source_name.trim().slice(0,512):'';
  const title=typeof query==='string'?query.trim().slice(0,512):'';
  const keys=[source&&projectNameKey(source,{filename:true}),title&&projectNameKey(title)].filter(Boolean);
  const matches=new Map();
  if(keys.length){
    for(const p of projects)if(keys.some(k=>sameName(k,projectNameKey(p.name))))matches.set(p.project_id,{project_id:p.project_id,name:p.name,reason:'project_title_match'});
    // Scope every lookup to owned ids. Source bodies are never needed for recommendation.
    for(let offset=0;offset<projects.length;offset+=100){
      const ids=projects.slice(offset,offset+100).map(p=>p.storage_id);
      const sources=await store.list('sa_sources',{project_id:ids},{columns:['project_id','file_name']});
      for(const s of sources)if(s.file_name&&keys.some(k=>sameName(k,projectNameKey(s.file_name,{filename:true})))){
        const p=projects.find(p=>p.storage_id===s.project_id);
        if(p)matches.set(p.project_id,{project_id:p.project_id,name:p.name,reason:'source_filename_match'});
      }
    }
  }
  return {project_id:null,selection_required:true,projects:projects.map(({storage_id,...p})=>p),recommendations:[...matches.values()],
    ...(source?{source_name:source}:{}),...(title?{query:title}:{}),
    message:'No project is selected. Choose a saved project, or name it in chat. Recommendations do not open, create, or edit anything.'};
}
