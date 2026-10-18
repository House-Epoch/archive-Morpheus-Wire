// Import existing live ENTRY_018 experimental assignments into the actual research Graph Navigator project store.
// No new model calls and no changes to production. Keep candidate identity status explicit.
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs';
import {resolve} from 'node:path';
import {chunkIntoTemporalPoints} from '../src/pregraph/beat_chunker.js';
const root=resolve('records/projects'), index=JSON.parse(readFileSync('records/.build/laya_known_index.json','utf8'));
const source=readFileSync('data/theres_something_about_julie.txt','utf8');
const tps=chunkIntoTemporalPoints(source);
if(tps.length!==245)throw Error('Unexpected slice count: '+tps.length);
const id='entry018_laya_known_cast_two_pass',dir=resolve(root,id),state='entry018_1_known_cast';
if(existsSync(resolve(dir,'project.json')))throw Error('Import already exists; refusing overwrite');
const timepoints=tps.map((tp,i)=>({id:tp.tp_id,index:i,label:tp.scene_slugline,start:tp.source_slice?.byte_start,end:tp.source_slice?.byte_end}));
const nodes=[],edges=[];
for(const [name,ids] of Object.entries(index.cast)){const nodeId='candidate_'+nodes.length;nodes.push({id:nodeId,type:'L4.characters',label:name,props:{candidate:true,source_run:'run_20261018053431',assigned_timepoints:ids.length,verified:false}});for(const tp of ids){if(!timepoints.some(t=>t.id===tp))throw Error('Unknown timepoint '+tp);edges.push({source:nodeId,target:tp,kind:'candidate_assignment'});}}
const graph={project:{id,name:'ENTRY_018 · LAYA known-cast two-pass',note:'EXPERIMENTAL candidate assignments, not validated identities'},source:{name:'data/theres_something_about_julie.txt',text:source},timepoints,nodes,edges};
mkdirSync(resolve(dir,'states'),{recursive:true});const created=new Date().toISOString();
writeFileSync(resolve(dir,'source.txt'),source);
writeFileSync(resolve(dir,'project.json'),JSON.stringify({id,name:'ENTRY_018 · LAYA known-cast two-pass',source:'data/theres_something_about_julie.txt',created,chars:source.length,pipeline:'imported-live-experiment',source_run:'run_20261018053431'},null,2));
writeFileSync(resolve(dir,'states',state+'.json'),JSON.stringify({id:state,label:'Known-cast candidates · live LAYA experiment',stage:'research-import',created,counts:{timepoints:timepoints.length,nodes:nodes.length,edges:edges.length},graph},null,2));
console.log(JSON.stringify({id,state,timepoints:timepoints.length,nodes:nodes.length,edges:edges.length,evan:index.cast.EVAN?.length}));
