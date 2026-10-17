import { TYPES, ALL_TYPES, requireThat, validateNode, clone, digest, freezeDeep } from './schema.js';

export function graphIndex(graph) {
  requireThat(graph && typeof graph.project_id==='string' && graph.project_id && Number.isSafeInteger(graph.revision) && graph.revision>=0 && Array.isArray(graph.nodes),'INVALID_GRAPH');
  const index=new Map();
  for(const node of graph.nodes){requireThat(!index.has(node.id),'DUPLICATE_NODE_ID',{id:node.id});index.set(node.id,node);}
  return index;
}
export function validateGraph(graph,{skeleton=true,sparseBridges=[],dependencyPolicy='strict_lower'}={}) {
  const index=graphIndex(graph),time=new Set(),beats=new Set();
  for(const n of graph.nodes){validateNode(n,{skeleton});if(n.node_type==='time'){
    for(const s of n.payload.slices??[]){requireThat(!time.has(s.id),'DUPLICATE_TIME_POINT');time.add(s.id);}
    for(const b of n.payload.beats??[]){requireThat(!beats.has(b.id),'DUPLICATE_BEAT');beats.add(b.id);}
  }}
  for(const n of graph.nodes){
    for(const t of n.time_points)requireThat(time.has(t),'DANGLING_TIME_POINT',{node:n.id,t});
    for(const b of n.beats)requireThat(beats.has(b),'DANGLING_BEAT',{node:n.id,b});
    if(n.level!=='L1')requireThat(n.time_points.length>0,'NODE_REQUIRES_TIME',{id:n.id});
    if(!skeleton && n.level!=='L1') requireThat(n.beats.length>0,'NODE_REQUIRES_BEAT',{id:n.id});
    if(n.level!=='L1')requireThat(n.depends_on.length>0,'ORPHAN_NODE',{id:n.id});
    for(const dep of n.depends_on){
      const parent=index.get(dep);requireThat(parent,'DANGLING_DEPENDENCY',{node:n.id,dep});
      const lower=Number(parent.level.slice(1))<Number(n.level.slice(1));
      requireThat(lower || dependencyPolicy==='declared_table' && TYPES[n.node_type].depends_on_types.includes(parent.node_type),'DEPENDENCY_NOT_LOWER',{node:n.id,dep});
      const declared=TYPES[n.node_type].depends_on_types.includes(parent.node_type);
      requireThat(declared || sparseBridges.some(b=>b.child_id===n.id&&b.parent_id===dep&&b.omitted_types?.length),'UNDECLARED_INHERITANCE',{node:n.id,dep});
    }
    if(n.node_type==='dialogue'&&n.payload.ladder_stage==='dialogue')requireThat(index.get(n.payload.speaker_character_id)?.node_type==='characters','SPEAKER_NOT_CANONICAL_CHARACTER');
  }
  const seen=new Set(),stack=new Set();
  const visit=id=>{requireThat(!stack.has(id),'GRAPH_DEPENDENCY_CYCLE',{id});if(seen.has(id))return;stack.add(id);
    index.get(id).depends_on.forEach(visit);stack.delete(id);seen.add(id);};
  index.forEach((_,id)=>visit(id));
  for(const root of graph.nodes.filter(n=>n.node_type==='time'))for(const b of root.payload.beats??[])for(const t of b.time_points)requireThat(time.has(t),'BEAT_DANGLING_POINT');
  return freezeDeep(clone(graph));
}
export function ripple(graph,changedIds) {
  const index=graphIndex(graph),affected=new Set(),queue=[...changedIds];
  queue.forEach(id=>requireThat(index.has(id),'RIPPLE_OWNER_MISSING'));
  while(queue.length){const id=queue.shift();for(const n of graph.nodes)if(n.depends_on.includes(id)&&!affected.has(n.id)&&!changedIds.includes(n.id)){
    affected.add(n.id);queue.push(n.id);
  }}
  return [...affected].sort();
}
export function proposeEdit(graph,{project_id,expected_revision,changes,principleCheck}) {
  requireThat(project_id===graph.project_id,'PROJECT_SCOPE_MISMATCH');
  requireThat(expected_revision===graph.revision,'REVISION_CONFLICT');
  requireThat(Array.isArray(changes),'CHANGES_REQUIRED');
  const before=graphIndex(graph),after=clone(graph),changed=[];
  for(const next of changes){
    const prev=before.get(next.id);requireThat(prev,'EDIT_OWNER_NOT_FOUND');
    requireThat(next.node_type===prev.node_type&&next.level===prev.level,'BREAKING_TYPE_CHANGE_REQUIRES_MIGRATION');
    requireThat(next.meta.revision===prev.meta.revision+1,'NODE_REVISION_CONFLICT');
    validateNode(next,{skeleton:true});after.nodes[after.nodes.findIndex(n=>n.id===next.id)]=clone(next);changed.push(next.id);
  }
  const rules=graph.nodes.filter(n=>n.node_type==='principles');
  requireThat(typeof principleCheck==='function' && principleCheck({before:graph,after,rules})===true,'PRINCIPLES_NOT_VERIFIED');
  const dirty=ripple(after,changed);for(const id of dirty)after.nodes.find(n=>n.id===id).meta.ripple_dirty=true;
  after.revision++;
  return freezeDeep({status:'proposal',expected_revision,graph:after,changed_ids:changed,dirty_ids:dirty,digest:digest(after)});
}

// Reversible alias union: no broad string replacement in prose; rewrite only
// typed ID-bearing fields and pointer arrays, retaining original records in the
// merge receipt. No merge is inferred from spelling alone.
const ID_FIELDS=new Set(['speaker_character_id','listener_character_ids','character_id','entity_a_id','entity_b_id','owner_id',
 'holder_id','zone_id','pov_character_id','persona_character_id','actor_ids','member_character_ids','primary_character_ids','faction_ids','focal_subject_ids',
 'time_points','beats','depends_on','recurring_element_ids','known_by_character_ids']);
function remap(value,from,to,key='') {
  if(typeof value==='string')return ID_FIELDS.has(key)&&value===from?to:value;
  if(Array.isArray(value)){const arr=value.map(x=>remap(x,from,to,key));return ID_FIELDS.has(key)?[...new Set(arr)]:arr;}
  if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,remap(v,from,to,k)]));
  return value;
}
export function proposeIdentityMerge(graph,{project_id,expected_revision,from_id,to_id,evidence,decision}) {
  requireThat(project_id===graph.project_id&&expected_revision===graph.revision,'MERGE_SCOPE_OR_REVISION_CONFLICT');
  requireThat(decision==='same_identity'&&Array.isArray(evidence)&&evidence.length,'MERGE_EVIDENCE_REQUIRED');
  const idx=graphIndex(graph),from=idx.get(from_id),to=idx.get(to_id);
  requireThat(from&&to&&from_id!==to_id&&from.node_type===to.node_type&&from.level===to.level,'INCOMPATIBLE_IDENTITY_MERGE');
  requireThat(['characters','locations','props','factions'].includes(from.node_type),'OCCURRENCES_ARE_NOT_IDENTITIES');
  const before=clone(graph),after=clone(graph);
  const target=after.nodes.find(n=>n.id===to_id);
  for(const f of ['aliases','time_points','beats','depends_on'])target[f]=[...new Set([...target[f],...from[f],...(f==='aliases'?[from.canonical_name]:[])])];
  target.meta.revision++;target.meta.source='laya_merge_proposal';
  after.nodes=after.nodes.filter(n=>n.id!==from_id).map(n=>remap(n,from_id,to_id));after.revision++;
  return freezeDeep({status:'merge_proposal',before,after,expected_revision,evidence:clone(evidence),from_id,to_id,
    payload_conflicts:Object.keys(from.payload).filter(k=>k in to.payload&&digest(from.payload[k])!==digest(to.payload[k])),
    undo:{expected_revision:after.revision,restore:before}});
}
export function resolveCueToGraph(graph,cue) {
  const normal=s=>s.normalize('NFKC').trim().toLowerCase().replace(/\s+/g,' ');
  const matching=graph.nodes.filter(n=>n.node_type==='characters'&&[n.canonical_name,...n.aliases].some(a=>normal(a)===normal(cue)));
  return matching.length===1?{status:'resolved',character_id:matching[0].id,graph_revision:graph.revision}:{status:matching.length?'ambiguous':'unresolved',character_id:null,alternatives:matching.map(n=>n.id),graph_revision:graph.revision};
}
