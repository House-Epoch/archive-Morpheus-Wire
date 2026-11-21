// Derived graph from a single sealed LAYA run. Never changes raw model results.
import {readFileSync,writeFileSync,existsSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {chunkIntoTemporalPoints} from '../pregraph/beat_chunker.js';
const sha=s=>createHash('sha256').update(s).digest('hex');
export function publishSealedStack({repo,project,manifest}){
  if(!manifest.valid||manifest.model!=='laya')throw Error('Cannot publish invalid/non-LAYA run');
  const folder=resolve(repo,'records/sealed',manifest.id);
  const output=JSON.parse(readFileSync(resolve(folder,'result.json'),'utf8'));
  const evidence=readFileSync(resolve(folder,'evidence.jsonl'),'utf8').trim().split('\n').filter(Boolean).map(JSON.parse);
  if(evidence.length!==manifest.model_calls||evidence.length!==output.summary.calls)throw Error('Evidence and call count differ');
  if(evidence.some(e=>e.status!==200))throw Error('At least one API call did not succeed');
  if(evidence.some(e=>e.url!=='https://api.inference.boundless.network/v1/systemone'))throw Error('Unexpected inference endpoint');
  if(output.model!=='convaiinnovations/laya')throw Error('Incorrect model response owner');
  const pdir=resolve(repo,'records/projects',project);
  const source=readFileSync(resolve(pdir,'source.txt'),'utf8');
  if(sha(source)!==manifest.source.sha256)throw Error('Source hash differs from sealed input');
  const points=chunkIntoTemporalPoints(source);
  if(points.length!==output.rows.length||points.length!==output.timepoints)throw Error('Timepoint count mismatched');
  const timepoints=points.map((t,i)=>({id:t.tp_id,index:i,label:t.scene_slugline,start:t.source_slice.byte_start,end:t.source_slice.byte_end}));
  const nodes=[],edges=[],mapping=new Map();
  const make=(name)=>{
    if(!mapping.has(name)){
      const id='cast_candidate_'+mapping.size;mapping.set(name,id);
      nodes.push({id,type:'L4.characters',label:name,props:{candidate:true,model:'LAYA',source_run:manifest.id,verified_by_ground_truth:false}});
    }
    return mapping.get(name);
  };
  for(let i=0;i<output.rows.length;i++){
    const row=output.rows[i],tp=points[i];
    if(row.tp!==tp.tp_id)throw Error('Timepoint identity/order mismatch');
    const available=tp.source_slice.text.split(/\s+/).filter(Boolean);
    for(const n of row.names){
      if(available[n.position]!==n.word)throw Error('Candidate span not present at recorded source index');
      edges.push({source:make(n.word),target:tp.tp_id,kind:'laya_candidate',p:n.validation_probability,props:{position:n.position,pick_probability:n.pick_probability}});
    }
  }
  const graph={project:{id:project,name:'LAYA · Clean cast multi-stack',note:'EXPERIMENTAL model decisions: not ground-truth verified'},source:{name:manifest.source.path,text:source},timepoints,nodes,edges};
  const sid=manifest.id+'_1_multistack';
  const path=resolve(pdir,'states',sid+'.json');
  if(existsSync(path))throw Error('Graph state already exists; refusing overwrite');
  writeFileSync(path,JSON.stringify({id:sid,label:'LAYA · detect → pick → validate → completeness',stage:'research',created:new Date().toISOString(),counts:{timepoints:timepoints.length,nodes:nodes.length,edges:edges.length},sealed_run:manifest.id,source_sha256:manifest.source.sha256,graph},null,2));
  return {graph_state:sid,node_count:nodes.length,edge_count:edges.length,manifest_path:resolve(folder,'manifest.json'),result_path:resolve(folder,'result.json'),evidence_path:resolve(folder,'evidence.jsonl'),summary:output.summary};
}
