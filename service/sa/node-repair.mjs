// Public form repairs. Retirement preserves the full node/version history and refuses referenced or media-bearing nodes.
// This deliberately does not claim generic merge/split/retype or a cross-node transaction. One project writer remains required.
import {loadGraph} from './validator.mjs';
import {updateNode,createNode,updateNodeMerged} from './nodes.mjs';
import {raiseFlag} from './flags.mjs';
import {SEMANTIC_RULES,semanticKey,PERSONA_PHYSICAL} from './semantics.mjs';
import {KINDS,kindOf,kindFromId} from './level_dag.mjs';
import {nodeId} from './ids.mjs';
import {asList,asEntry,GENERIC_KIND,resolveRef} from './forms.mjs';
import {asText,noteLine,mergeNotes,humanize} from './notes.mjs';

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
const KNOWN_SEMANTIC_KEYS=['node','expected_version','operation','relation','target','time_points','position','physical','revealed_at','basis'];
const strings=v=>Array.isArray(v)?v:typeof v==='string'?[v]:null;
/**
 * Semantic facts never refuse. An entry that fits (a relation word and an active target) is stored structurally on the
 * source node; any part that does not fit (target that does not resolve, unknown time point, unknown field, odd
 * operation or position) is appended to the source node's notes as text. A source that does not exist is created as a
 * node (kind from its id prefix, else the generic free-text kind). The version is always the current one: a lost race
 * re-reads and applies again.
 */
export async function submitSemanticForm(store,{project_id,entries,written_by='system'}) {
  const graph=await loadGraph(store,project_id),written=[],rejected=[],flags=[],groups=new Map(),created=new Map();
  const resolve=(value,kinds=KINDS)=>{
    if(typeof value!=='string'||!value.trim())return null;
    if(graph.nodes.has(value))return value;
    const r=resolveRef(value,kinds,graph);
    return r.resolved?r.id:null;
  };
  for(const [index,raw] of asList(entries).entries()) {
    const {entry:e,lines}=asEntry(raw);
    for(const [key,v] of Object.entries(e))if(!KNOWN_SEMANTIC_KEYS.includes(key))lines.push(noteLine(key,v));
    const op=e.operation==='remove'?'remove':'add';
    if(e.operation!==undefined&&!['add','remove'].includes(e.operation))lines.push(noteLine('operation',e.operation));
    const rel=typeof e.relation==='string'&&e.relation.trim()?e.relation.trim():null;
    if(e.relation!==undefined&&rel===null)lines.push(noteLine('relation',e.relation));
    const asked=strings(e.time_points)||[];
    if(e.time_points!==undefined&&!strings(e.time_points))lines.push(noteLine('time_points',e.time_points));
    const tps=[...new Set(asked.filter(t=>typeof t==='string'&&graph.timePoints.has(t)))],badTps=asked.filter(t=>!(typeof t==='string'&&graph.timePoints.has(t)));
    if(badTps.length&&rel)lines.push(noteLine('time_points',badTps));
    const position=typeof e.position==='string'?e.position:undefined;
    if(e.position!==undefined&&position===undefined)lines.push(noteLine('position',e.position));
    // relation attributes (WP1): persona_of physical + revealed_at, same_as basis. A value that does not fit is kept as text.
    const extra={};
    if(e.physical!==undefined){if(PERSONA_PHYSICAL.includes(e.physical))extra.physical=e.physical;else lines.push(noteLine('physical',e.physical));}
    if(e.revealed_at!==undefined){if(e.revealed_at===null)extra.revealed_at=null;else if(typeof e.revealed_at==='string'&&graph.timePoints.has(e.revealed_at))extra.revealed_at=e.revealed_at;else lines.push(noteLine('revealed_at',e.revealed_at));}
    if(e.basis!==undefined){if(typeof e.basis==='string'&&e.basis.trim())extra.basis=e.basis.trim();else lines.push(noteLine('basis',e.basis));}
    // source: an active node by id or exact name, else one created for it
    let sourceId=resolve(e.node)||(typeof e.node==='string'?created.get(e.node):null)||null,isNew=false;
    if(!sourceId) {
      const kind=(typeof e.node==='string'&&kindFromId(e.node))||GENERIC_KIND,named=typeof e.node==='string'&&e.node.trim()?humanize(e.node,kindOf(kind).id_prefix)||e.node.trim():`${rel||'relation'} note`;
      const id=nodeId(kind,named,x=>graph.nodes.has(x)||graph.reservedIds?.has(x));
      const node=await createNode(store,{project_id,id,kind,name:named,time_points:tps,written_by});
      graph.nodes.set(id,node);sourceId=id;isNew=true;
      if(typeof e.node==='string')created.set(e.node,id);
      if(e.node!==undefined)lines.push(noteLine('node',e.node));
    }
    const targetId=resolve(e.target);
    let relation=null;
    if(rel&&targetId)relation={relation:rel,target:targetId,time_points:tps,...(position!==undefined?{position}:{}),...extra};
    else if(rel||e.target!==undefined) {
      const shown=e.target===undefined?'':asText(e.target);
      lines.push(`${op==='remove'?'remove ':''}${rel||'relation'}: ${shown}${asked.length?` (time points ${asked.map(asText).join(', ')})`:''}`);
    }
    if(!groups.has(sourceId))groups.set(sourceId,[]);
    groups.get(sourceId).push({index,op,relation,lines,isNew,expected_version:e.expected_version});
  }
  for(const [id,group] of groups) {
    const noteLines=group.flatMap(g=>g.lines);
    const r=await updateNodeMerged(store,{project_id,id,written_by,reason:'semantic evidence changed',expected_version:group.find(g=>Number.isInteger(g.expected_version))?.expected_version,
      build:cur=>{
        const prior=Array.isArray(cur.fields?._semantic_relations)?cur.fields._semantic_relations:[];
        let relations=canonical(prior);
        const before=canonical(relations);
        for(const {op,relation} of group) {
          if(!relation)continue;
          const key=semanticKey(relation),hit=relations.find(r=>semanticKey(r)===key);
          if(op==='remove')relations=relations.map(r=>semanticKey(r)!==key?r:{...r,time_points:r.time_points.filter(t=>!relation.time_points.includes(t))}).filter(r=>r.time_points.length);
          else if(hit){hit.time_points=[...new Set([...hit.time_points,...relation.time_points])].sort();for(const k of ['physical','revealed_at','basis'])if(k in relation)hit[k]=relation[k];}
          else relations.push({...relation});
        }
        relations=canonical(relations);
        const notes=mergeNotes(cur.fields?.notes,noteLines);
        if(same(before,relations)&&!notes.added.length)return null;
        return {fields:{...cur.fields,...(relations.length||Array.isArray(cur.fields?._semantic_relations)?{_semantic_relations:relations}:{}),...(notes.text?{notes:notes.text}:{})}};
      }});
    if(r.missing)continue;
    for(const g of group)written.push({index:g.index,node:id,version:r.node.version,notes_added:g.lines,...(g.isNew?{created_source:true}:{}),...(r.unchanged?{unchanged:true}:{}),...(r.rebased?{rebased:r.rebased}:{})});
  }
  written.sort((a,b)=>a.index-b.index);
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
      const { story_map: _sm, graph_pass: _gp, ...projectRefs } = project || {};
      const refs=[
        ...edges.filter(x=>graph.nodes.has(x.child_id)).map(x=>'born_from:'+x.child_id),
        ...[...graph.nodes.values()].filter(n=>n.id!==node.id&&contains(n.fields,node.id)).map(n=>'node:'+n.id),
        ...tps.filter(t=>contains({location:t.location,cast:t.cast,props:t.props,media:t.media,frame_review:t.frame_review},node.id)).map(t=>'time_point:'+t.id),
        ...workspaces.filter(w=>contains(w,node.id)).map(w=>'workspace:'+w.id),
        ...(contains(projectRefs,node.id)?['project']:[]),
      ];
      if(refs.length)problems.push('Incoming references remain: '+refs.join(', '));
      if((node.media||[]).length)problems.push('Linked media remains; retirement cannot detach or orphan assets');
    }
    if(problems.length){const r=await reject(store,project_id,index,node?.id||null,problems);rejected.push(r.entry);flags.push(...r.flags);continue;}
    const retired={at:new Date().toISOString(),reason:e.reason.trim(),time_points:[...new Set(e.time_points)].sort(),written_by,...(e.replacement?{replacement:e.replacement}:{})};
    const r=await updateNode(store,{project_id,id:node.id,expected_version:e.expected_version,patch:{fields:{...node.fields,_retired:retired}},written_by,reason:'erroneous node retired'});
    if(r.conflict!==undefined){const x=await reject(store,project_id,index,node.id,['Node version changed; re-read before retiring.'],'write_conflict');rejected.push(x.entry);flags.push(...x.flags);continue;}
    if (node.kind === 'dialogue' && node.name) {
      const targetLine = node.name.trim();
      for (const tpId of node.time_points || []) {
        const tpRow = await store.get('sa_time_points', { project_id, id: tpId });
        if (!tpRow || !Array.isArray(tpRow.dialogue)) continue;
        const filtered = tpRow.dialogue.filter(item => {
          const line = typeof item === 'string' ? item.trim() : String(item?.line ?? item?.text ?? '').trim();
          return line !== targetLine;
        });
        if (filtered.length !== tpRow.dialogue.length) {
          await store.update('sa_time_points', { project_id, id: tpId }, { dialogue: filtered });
        }
      }
    }
    written.push({index,node:node.id,version:r.node.version,retired:true,history_preserved:true,notes_added:[]});
  }
  return {written,rejected,flags};
}
