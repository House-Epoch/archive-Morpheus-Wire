import {LEVELS} from './graph.js';
const slug=s=>String(s??'untitled').normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,64)||'untitled';
export function vaultManifest(graph){
 const nodes=Array.isArray(graph?.nodes)?graph.nodes:[];
 const edges=Array.isArray(graph?.edges)?graph.edges:[];
 const paths=new Map(nodes.map(n=>[n.id,`${String(n.level).padStart(2,'0')}-${['root','foundations','world','entities','development','expression'][n.level-1]??'unclassified'}/${slug(n.label)}--${n.id}.md`]));
 const backlinks=new Map(nodes.map(n=>[n.id,[]]));
 for(const e of edges){if(backlinks.has(e.target_id)&&paths.has(e.source_id))backlinks.get(e.target_id).push({from:e.source_id,type:e.type});}
 return {schema_version:'storyatom.vault-manifest/v1',project_id:graph.project_id,graph_revision:graph.graph_revision,canonical_source:'postgresql',export_is_projection:true,folders:Object.keys(LEVELS).map(level=>({level:Number(level),name:`${level.padStart(2,'0')}-${['root','foundations','world','entities','development','expression'][Number(level)-1]}`,types:LEVELS[level]})),notes:nodes.map(n=>({id:n.id,path:paths.get(n.id),level:n.level,type:n.type,time_ref:n.time_ref??null,backlinks:backlinks.get(n.id)}))};
}
