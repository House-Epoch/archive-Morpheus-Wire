// Public form repairs. Retirement preserves the full node/version history and refuses referenced or media-bearing nodes.
// node_retire WITH `replacement` is the merge: incoming references are repointed to the replacement and the retired node's
// time points are added to it before the retire. No generic split/retype and no cross-node transaction (writes are ordered,
// not atomic). One project writer remains required.
import {loadGraph} from './validator.mjs';
import {updateNode} from './nodes.mjs';
import {raiseFlag} from './flags.mjs';
import {SEMANTIC_RULES,semanticProblems,semanticKey} from './semantics.mjs';

const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const contains=(v,id)=>v===id || (Array.isArray(v)?v.some(x=>contains(x,id)):object(v)?Object.entries(v).some(([key,x])=>key===id||key.startsWith(id+':')||contains(x,id)):false);
const swap=(v,id,rep)=>{
  if(v===id)return rep;
  if(Array.isArray(v)){const out=v.map(x=>swap(x,id,rep));return out.every(x=>x===null||typeof x!=='object')?[...new Set(out)]:out;}
  if(object(v))return Object.fromEntries(Object.entries(v).map(([k,x])=>[k===id?rep:k.startsWith(id+':')?rep+k.slice(id.length):k,swap(x,id,rep)]));
  return v;
};
const swapPatch=(row,keys,id,rep)=>Object.fromEntries(keys.filter(k=>row[k]!==undefined&&contains(row[k],id)).map(k=>[k,swap(row[k],id,rep)]));
const ancestors=(graph,start)=>{const seen=new Set(),stack=[start];while(stack.length){const x=stack.pop();if(seen.has(x))continue;seen.add(x);stack.push(...(graph.parents.get(x)||[]));}return seen;};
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
    replacement:{type:'ref',options:[...graph.nodes.keys()].sort(),description:'Merge: the fullest-named active node of the same kind. Every incoming reference of the retired node is repointed to it and the retired node time points are added to it. Without it the node is simply retired.'},
  },known_nodes:[...graph.nodes.values()].map(n=>({node:n.id,kind:n.kind,version:n.version})),
  how:'Without replacement: retire only an unreferenced node without media (correct references first). With replacement: merge the duplicate into that same-kind node. A node with linked media is refused. History remains readable by its original id. Generic split/retype is unsupported.'};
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
      // A merge (replacement given) cites evidence anywhere in the project: the duplicate's own time points are not required.
      if(!Array.isArray(e.time_points)||!e.time_points.length||e.time_points.some(t=>!graph.timePoints.has(t)||(e.replacement===undefined&&!(node?.time_points||[]).includes(t))))problems.push('time_points must cite existing source-node evidence');
      if(e.replacement!==undefined&&(!graph.nodes.has(e.replacement)||e.replacement===e.node))problems.push('replacement must be a different active same-project node');
      else if(e.replacement!==undefined&&node&&graph.nodes.get(e.replacement).kind!==node.kind)problems.push('replacement must be an active node of the same kind ('+node.kind+')');
    }
    if(node && Number.isInteger(e?.expected_version)&&node.version!==e.expected_version){
      const r=await reject(store,project_id,index,node.id,['Node version changed; re-read before retiring.'],'write_conflict');rejected.push(r.entry);flags.push(...r.flags);continue;
    }
    if(!problems.length){
      const refsOf=async()=>{
        const [edges,tps,workspaces,project]=await Promise.all([store.list('sa_edges',{project_id,parent_id:node.id}),store.list('sa_time_points',{project_id}),store.list('sa_workspaces',{project_id}),store.get('sa_projects',{id:project_id})]);
        return {edges,tps,workspaces,project,refs:[
          ...edges.filter(x=>graph.nodes.has(x.child_id)).map(x=>'born_from:'+x.child_id),
          ...[...graph.nodes.values()].filter(n=>n.id!==node.id&&contains(n.fields,node.id)).map(n=>'node:'+n.id),
          ...tps.filter(t=>contains({location:t.location,cast:t.cast,props:t.props,media:t.media,frame_review:t.frame_review},node.id)).map(t=>'time_point:'+t.id),
          ...workspaces.filter(w=>contains(w,node.id)).map(w=>'workspace:'+w.id),
          ...(contains(project,node.id)?['project']:[]),
        ]};
      };
      let found=await refsOf();
      if((node.media||[]).length)problems.push('Linked media remains; retirement cannot detach or orphan assets');
      else if(e.replacement!==undefined&&found.refs.length){
        // MERGE: repoint every incoming reference to the replacement, then fall through to the normal retire.
        const rep=graph.nodes.get(e.replacement),plan=new Map();
        const planOf=id=>{if(!plan.has(id))plan.set(id,{});return plan.get(id);};
        const childIds=[...new Set(found.edges.filter(x=>graph.nodes.has(x.child_id)).map(x=>x.child_id))];
        const upstream=ancestors(graph,rep.id);
        for(const c of childIds)if(c!==rep.id&&upstream.has(c))problems.push('Merging would close a born_from cycle through '+c);
        if(!problems.length){
          for(const c of childIds){
            const cur=await store.list('sa_edges',{project_id,child_id:c}),seen=new Set(),next=[];
            for(const x of cur){
              const pid=x.parent_id===node.id?rep.id:x.parent_id;
              if(pid===c||seen.has(pid))continue;seen.add(pid);
              next.push(x.parent_id===node.id?{parent_id:pid,parent_kind:rep.kind,status:'resolved'}:{parent_id:x.parent_id,parent_kind:x.parent_kind,status:x.status});
            }
            planOf(c).edges=next;
          }
          for(const n of graph.nodes.values())if(n.id!==node.id&&contains(n.fields,node.id))planOf(n.id).fields=swap(n.fields,node.id,rep.id);
          const mergedTps=[...new Set([...(rep.time_points||[]),...(node.time_points||[])])];
          if(mergedTps.length!==(rep.time_points||[]).length)planOf(rep.id).time_points=mergedTps;
          let conflict=false;
          for(const [id,change] of plan){
            const cur=graph.nodes.get(id),patch={};
            if(change.fields)patch.fields=change.fields;
            if(change.time_points)patch.time_points=change.time_points;
            const w=await updateNode(store,{project_id,id,expected_version:cur.version,patch,edges:change.edges,written_by,reason:'merged duplicate '+node.id+' into '+rep.id});
            if(w.conflict!==undefined){conflict=true;problems.push('Node '+id+' changed during the merge; re-read and resubmit');break;}
          }
          if(!conflict){
            for(const t of found.tps){const patch=swapPatch(t,['location','cast','props','media','frame_review'],node.id,rep.id);if(Object.keys(patch).length)await store.update('sa_time_points',{project_id,id:t.id},patch);}
            for(const w of found.workspaces){const patch=swapPatch(w,Object.keys(w).filter(k=>k!=='id'&&k!=='project_id'),node.id,rep.id);if(Object.keys(patch).length)await store.update('sa_workspaces',{project_id,id:w.id},patch);}
            const pp=swapPatch(found.project,Object.keys(found.project||{}).filter(k=>k!=='id'),node.id,rep.id);
            if(Object.keys(pp).length)await store.update('sa_projects',{id:project_id},pp);
            found=await refsOf();
          }
        }
      }
      if(!problems.length&&found.refs.length)problems.push('Incoming references remain: '+found.refs.join(', '));
    }
    if(problems.length){const r=await reject(store,project_id,index,node?.id||null,problems);rejected.push(r.entry);flags.push(...r.flags);continue;}
    const retired={at:new Date().toISOString(),reason:e.reason.trim(),time_points:[...new Set(e.time_points)].sort(),written_by,...(e.replacement?{replacement:e.replacement}:{})};
    const r=await updateNode(store,{project_id,id:node.id,expected_version:e.expected_version,patch:{fields:{...node.fields,_retired:retired}},written_by,reason:'erroneous node retired'});
    if(r.conflict!==undefined){const x=await reject(store,project_id,index,node.id,['Node version changed; re-read before retiring.'],'write_conflict');rejected.push(x.entry);flags.push(...x.flags);continue;}
    written.push({index,node:node.id,version:r.node.version,retired:true,history_preserved:true});
  }
  return {written,rejected,flags};
}
