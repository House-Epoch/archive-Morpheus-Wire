// Public form repairs. Retirement preserves the full node/version history and refuses referenced or media-bearing nodes.
// This deliberately does not claim generic merge/split/retype or a cross-node transaction. One project writer remains required.
import {loadGraph} from './validator.mjs';
import {updateNode} from './nodes.mjs';
import {raiseFlag} from './flags.mjs';
import {SEMANTIC_RULES,semanticProblems,semanticKey} from './semantics.mjs';

const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const contains=(v,id)=>v===id || (Array.isArray(v)?v.some(x=>contains(x,id)):object(v)?Object.entries(v).some(([key,x])=>key===id||key.startsWith(id+':')||contains(x,id)):false);
const canonical=relations=>relations.map(r=>({...r,time_points:[...new Set(r.time_points)].sort()})).sort((a,b)=>semanticKey(a).localeCompare(semanticKey(b)));
async function reject(store,project_id,index,node,messages,kind='invalid_form') {
  const problems=messages.map(message=>({kind,message}));
  const flags=[];
  for(const p of problems) flags.push((await raiseFlag(store,{project_id,kind,node,message:p.message})).id);
  return {entry:{index,node,problems},flags};
}
export function buildRetireForm(graph) {
  return {form:'node_retire_form',fields:{
    node:{type:'ref',required:true,options:[...graph.nodes.keys()].sort(),description:'Erroneous active node to retire after correcting all references.'},
    expected_version:{type:'integer',minimum:1,required:true,description:'Current node version; stale writes are refused.'},
    reason:{type:'text',required:true,description:'Why this node is erroneous. Retirement is audited, not physical deletion.'},
    time_points:{type:'ref[]',required:true,options:[...graph.timePoints].sort(),description:'Source evidence for the correction, selected from this node time points.'},
    replacement:{type:'ref',options:[...graph.nodes.keys()].sort(),description:'Correct existing node, if one was separately created; records provenance only and rewrites no references.'},
  },known_nodes:[...graph.nodes.values()].map(n=>({node:n.id,kind:n.kind,version:n.version})),
  how:'Retire only an unreferenced node without media. Correct time points and all incoming references first using their own forms. Refusal lists blockers. History remains readable by its original id. Generic merge/split/retype is unsupported.'};
}
export async function submitSemanticForm(store,{project_id,entries,written_by='system',deferredSources=new Set()}) {
  const graph=await loadGraph(store,project_id),written=[],rejected=[],flags=[],groups=new Map();
  for(const [index,e] of entries.entries()) {
    const node=graph.nodes.get(e?.node),problems=[];
    // Internal applyForms sequencing guard, never an expected-version adjustment or an automatic retry.
    if(node && deferredSources.has(node.id)) {
      const r=await reject(store,project_id,index,node.id,['This source also has a LEVEL update in this call. Preserve accepted writes, read the source with story_atom_node, and submit only its semantic facts in a separate story_atom_change call using the returned current version.']);
      r.entry.problems[0].code='semantic_source_update_requires_reread';
      r.entry.current_version=node.version;
      r.entry.recovery={tool:'story_atom_node',arguments:{project_id,node:node.id},then:{tool:'story_atom_change',requires:['semantic_relation entries for this source using the read result current version']}};
      rejected.push(r.entry);flags.push(...r.flags);continue;
    }
    if(!object(e)) problems.push('entry must be an object');
    else {
      for(const key of Object.keys(e))if(!['node','expected_version','operation','relation','target','time_points','position'].includes(key))problems.push('unknown field '+key);
      if(!node)problems.push('node must be an active same-project source');
      if(!Number.isInteger(e.expected_version)||e.expected_version<1)problems.push('expected_version is required');
      if(e.operation!==undefined&&!['add','remove'].includes(e.operation))problems.push('operation must be add or remove');
      if(node)problems.push(...semanticProblems(node,e,graph));
    }
    if(problems.length){const r=await reject(store,project_id,index,node?.id||null,problems);rejected.push(r.entry);flags.push(...r.flags);continue;}
    if(!groups.has(node.id))groups.set(node.id,[]);
    groups.get(node.id).push({index,e});
  }
  for(const [id,group] of groups) {
    const node=graph.nodes.get(id);
    if(group.some(({e})=>e.expected_version!==node.version)){
      for(const {index}of group){const r=await reject(store,project_id,index,id,['Source version changed; re-read node and resubmit the semantic batch.'],'write_conflict');rejected.push(r.entry);flags.push(...r.flags);}continue;
    }
    let relations=canonical(node.fields?._semantic_relations||[]);
    const before=canonical(relations);
    for(const {e}of group) {
      const item={relation:e.relation,target:e.target,time_points:[...new Set(e.time_points)].sort(),...(e.position!==undefined?{position:e.position}:{})};
      const key=semanticKey(item),prior=relations.find(r=>semanticKey(r)===key);
      if((e.operation||'add')==='remove')relations=relations.map(r=>semanticKey(r)!==key?r:{...r,time_points:r.time_points.filter(t=>!item.time_points.includes(t))}).filter(r=>r.time_points.length);
      else if(prior)prior.time_points=[...new Set([...prior.time_points,...item.time_points])].sort();
      else relations.push(item);
    }
    relations=canonical(relations);
    if(same(before,relations)){
      for(const {index}of group)written.push({index,node:id,version:node.version,unchanged:true});continue;
    }
    const r=await updateNode(store,{project_id,id,expected_version:node.version,patch:{fields:{...node.fields,_semantic_relations:relations}},written_by,reason:'semantic evidence changed'});
    if(r.conflict!==undefined){
      for(const {index}of group){const x=await reject(store,project_id,index,id,['Source version changed; re-read and resubmit.'],'write_conflict');rejected.push(x.entry);flags.push(...x.flags);}continue;
    }
    graph.nodes.set(id,r.node);
    for(const {index}of group)written.push({index,node:id,version:r.node.version});
  }
  return {written,rejected,flags};
}
export async function submitRetireForm(store,{project_id,entries,written_by='system'}) {
  const written=[],rejected=[],flags=[];
  for(const [index,e] of entries.entries()) {
    const graph=await loadGraph(store,project_id),node=graph.nodes.get(e?.node),problems=[];
    if(!object(e))problems.push('entry must be an object');
    else{
      for(const key of Object.keys(e))if(!['node','expected_version','reason','time_points','replacement'].includes(key))problems.push('unknown field '+key);
      if(!node)problems.push('node must be an active same-project node');
      if(!Number.isInteger(e.expected_version)||e.expected_version<1)problems.push('expected_version is required');
      if(typeof e.reason!=='string'||!e.reason.trim()||e.reason.length>1000)problems.push('reason must be nonempty text of at most 1000 characters');
      if(!Array.isArray(e.time_points)||!e.time_points.length||e.time_points.some(t=>!graph.timePoints.has(t)||!(node?.time_points||[]).includes(t)))problems.push('time_points must cite existing source-node evidence');
      if(e.replacement!==undefined&&(!graph.nodes.has(e.replacement)||e.replacement===e.node))problems.push('replacement must be a different active same-project node');
    }
    if(node && Number.isInteger(e?.expected_version)&&node.version!==e.expected_version){
      const r=await reject(store,project_id,index,node.id,['Node version changed; re-read before retiring.'],'write_conflict');rejected.push(r.entry);flags.push(...r.flags);continue;
    }
    if(!problems.length){
      const [edges,tps,workspaces,project]=await Promise.all([store.list('sa_edges',{project_id,parent_id:node.id}),store.list('sa_time_points',{project_id}),store.list('sa_workspaces',{project_id}),store.get('sa_projects',{id:project_id})]);
      const refs=[
        ...edges.filter(x=>graph.nodes.has(x.child_id)).map(x=>'born_from:'+x.child_id),
        ...[...graph.nodes.values()].filter(n=>n.id!==node.id&&contains(n.fields,node.id)).map(n=>'node:'+n.id),
        ...tps.filter(t=>contains({location:t.location,cast:t.cast,props:t.props,media:t.media,frame_review:t.frame_review},node.id)).map(t=>'time_point:'+t.id),
        ...workspaces.filter(w=>contains(w,node.id)).map(w=>'workspace:'+w.id),
        ...(contains(project,node.id)?['project']:[]),
      ];
      if(refs.length)problems.push('Incoming references remain: '+refs.join(', '));
      if((node.media||[]).length)problems.push('Linked media remains; retirement cannot detach or orphan assets');
    }
    if(problems.length){const r=await reject(store,project_id,index,node?.id||null,problems);rejected.push(r.entry);flags.push(...r.flags);continue;}
    const retired={at:new Date().toISOString(),reason:e.reason.trim(),time_points:[...new Set(e.time_points)].sort(),written_by,...(e.replacement?{replacement:e.replacement}:{})};
    const r=await updateNode(store,{project_id,id:node.id,expected_version:e.expected_version,patch:{fields:{...node.fields,_retired:retired}},written_by,reason:'erroneous node retired'});
    if(r.conflict!==undefined){const x=await reject(store,project_id,index,node.id,['Node version changed; re-read before retiring.'],'write_conflict');rejected.push(x.entry);flags.push(...x.flags);continue;}
    written.push({index,node:node.id,version:r.node.version,retired:true,history_preserved:true});
  }
  return {written,rejected,flags};
}
