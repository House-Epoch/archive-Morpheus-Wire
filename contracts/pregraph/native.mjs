// Translate validated temporal evidence into native tables in an in-memory
// transaction. The Python coordinator alone imports the resulting snapshot.
import {readFileSync} from 'node:fs';
import {createMemoryStore} from '../story_atom_core/service/sa/store/memory.mjs';
import {TABLES} from '../story_atom_core/service/sa/store/tables.mjs';
import {addSource,segmentSource} from '../story_atom_core/service/sa/sources.mjs';
import {nodeId} from '../story_atom_core/service/sa/ids.mjs';
import {createNode} from '../story_atom_core/service/sa/nodes.mjs';
import {loadGraph,validateNode} from '../story_atom_core/service/sa/validator.mjs';
import {semanticProblems} from '../story_atom_core/service/sa/semantics.mjs';
const q=JSON.parse(readFileSync(0,'utf8'));
try {
  const store=createMemoryStore(),project_id=q.projectId;
  await store.insert('sa_projects',{id:project_id,owner_id:'local-project-owner',name:q.name,living_stage_completed_at:null,current_workspace_id:null,
    graph_pass:{extract_through:q.points.length,cleanup_through:q.points.length,l5_through:0,rehydrate:false},pregraph:{runId:q.runId,status:'SATISFIED'}});
  const source=await addSource(store,{project_id,text:q.text,file_name:q.name,created_by:'pregraph'});
  const tps=await segmentSource(store,project_id,source.id);
  if(tps.length!==q.points.length)throw new Error('native segmentation mismatch');
  const map=new Map(q.points.map((p,i)=>[p.id,tps[i]]));
  const kinds={character:'characters',location:'locations',prop:'props',action:'action',dialogue:'dialogue'};
  const nodes=q.graph.nodes.filter(n=>n.type!=='time_point'),taken=new Set();
  for(const n of nodes){const id=nodeId(kinds[n.type],n.label,x=>taken.has(x));map.set(n.id,id);taken.add(id);}
  await store.update('sa_projects',{id:project_id},{pregraph:{runId:q.runId,status:'SATISFIED',models:q.models,
    sourceSha256:q.sourceSha256,idMap:Object.fromEntries(map),pointResultHashes:q.pointResultHashes}});
  for(const n of nodes) {
    const relations=q.graph.edges.filter(e=>e.from===n.id&&!['inside','present_at'].includes(e.relation)).map(e=>({relation:e.relation,target:map.get(e.to),time_points:e.evidence.map(t=>map.get(t)),...(e.position?{position:e.position}:{})}));
    const parent=q.graph.edges.find(e=>e.from===n.id&&e.relation==='inside');
    await createNode(store,{project_id,id:map.get(n.id),kind:kinds[n.type],name:n.label,description:n.label,
      fields:{_pregraph:n.fields,_semantic_relations:relations,...(parent?{parent:map.get(parent.to)}:{})},
      time_points:n.fields.at.map(t=>map.get(t)),written_by:'pregraph-coordinator'});
  }
  for(const p of q.points) {
    const present=nodes.filter(n=>n.fields.at.includes(p.id));
    await store.update('sa_time_points',{project_id,id:map.get(p.id)},{location:map.get(present.find(n=>n.type==='location')?.id),
      cast:present.filter(n=>n.type==='character').map(n=>map.get(n.id)),props:present.filter(n=>n.type==='prop').map(n=>map.get(n.id)),
      action:present.filter(n=>n.type==='action').map(n=>n.label).join('; '),dialogue:present.filter(n=>n.type==='dialogue').map(n=>n.label)});
  }
  const graph=await loadGraph(store,project_id);
  for(const n of graph.nodes.values()) {
    const v=validateNode({id:n.id,kind:n.kind,born_from:[],time_points:n.time_points},graph,{pendingAllowed:true});
    if(v.problems.length)throw new Error(JSON.stringify(v.problems));
    for(const r of n.fields._semantic_relations){const p=semanticProblems(n,r,graph);if(p.length)throw new Error(JSON.stringify(p));}
  }
  const tables={};for(const table of Object.keys(TABLES)){const rows=await store.list(table);if(rows.length)tables[table]=rows;}
  process.stdout.write(JSON.stringify({tables,idMap:Object.fromEntries(map)}));
} catch(e) {process.stderr.write(e.message);process.exitCode=1;}
