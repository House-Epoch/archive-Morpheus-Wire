import {mkdirSync,readFileSync,writeFileSync,openSync,writeSync,fsyncSync,closeSync,renameSync,unlinkSync,existsSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {randomUUID} from 'node:crypto';
import {requireThat,digest,clone,freezeDeep,canonicalJSON} from './schema.js';
import {validateGraph} from './graph.js';

function atomicJSON(path,value){
  const tmp=path+'.'+randomUUID()+'.tmp';const fd=openSync(tmp,'wx');
  try{writeSync(fd,canonicalJSON(value));fsyncSync(fd);}finally{closeSync(fd);}
  try{renameSync(tmp,path);}catch(e){try{unlinkSync(tmp);}catch{}throw e;}
}
// Isolated local research journal, not the Cloud canonical persistence owner.
// Every record is keyed by run+operation and includes an input hash. Replays
// return the previous result; reuse with different inputs fails explicitly.
export class ResearchJournal {
  constructor(directory,{run_id,project_id,source_sha256,config_sha256}){
    requireThat([run_id,project_id,source_sha256,config_sha256].every(s=>typeof s==='string'&&s),'JOURNAL_IDENTITY_REQUIRED');
    this.directory=resolve(directory);mkdirSync(this.directory,{recursive:true});
    this.identity={run_id,project_id,source_sha256,config_sha256};
    const p=join(this.directory,'identity.json');
    if(existsSync(p))requireThat(digest(JSON.parse(readFileSync(p,'utf8')))===digest(this.identity),'JOURNAL_SCOPE_CONFLICT');
    else atomicJSON(p,this.identity);
  }
  get(key,input){const path=join(this.directory,digest(key)+'.json');if(!existsSync(path))return null;
    const r=JSON.parse(readFileSync(path,'utf8'));requireThat(r.input_hash===digest(input)&&r.key===key,'IDEMPOTENCY_INPUT_CONFLICT',{key});
    requireThat(r.result_hash===digest(r.result),'JOURNAL_CORRUPT');return freezeDeep(clone(r.result));}
  put(key,input,result){const found=this.get(key,input);if(found!==null){requireThat(digest(found)===digest(result),'IDEMPOTENCY_RESULT_CONFLICT');return found;}
    const r={key,input_hash:digest(input),result_hash:digest(result),result:clone(result)};atomicJSON(join(this.directory,digest(key)+'.json'),r);return freezeDeep(clone(result));}
  async once(key,input,operation){const existing=this.get(key,input);if(existing!==null)return existing;const result=await operation();return this.put(key,input,result);}
}

export class ResearchGraphStore {
  constructor(directory,project_id){requireThat(typeof project_id==='string'&&project_id,'PROJECT_REQUIRED');
    this.directory=resolve(directory);this.project_id=project_id;mkdirSync(this.directory,{recursive:true});}
  read(){const p=join(this.directory,'head.json');if(!existsSync(p))return{project_id:this.project_id,revision:0,nodes:[]};
    const head=JSON.parse(readFileSync(p,'utf8'));requireThat(/^revision-\d+-[a-f0-9]{64}\.json$/.test(head.snapshot),'INVALID_SNAPSHOT_REFERENCE');const body=JSON.parse(readFileSync(join(this.directory,head.snapshot),'utf8'));
    requireThat(body.graph.project_id===this.project_id,'PROJECT_SCOPE_MISMATCH');requireThat(digest(body)===head.hash,'GRAPH_STORE_CORRUPT');return clone(body.graph);}
  commit({project_id,expected_revision,idempotency_key,graph,validation={}}){
    requireThat(project_id===this.project_id&&graph.project_id===this.project_id,'PROJECT_SCOPE_MISMATCH');
    requireThat(typeof idempotency_key==='string'&&idempotency_key,'IDEMPOTENCY_KEY_REQUIRED');
    const lock=join(this.directory,'write.lock');let fd;
    try{fd=openSync(lock,'wx');}catch(e){if(e.code==='EEXIST')requireThat(false,'STORE_LOCKED');throw e;}
    try{
      const ledger=join(this.directory,'request-'+digest(idempotency_key)+'.json'),input_hash=digest({expected_revision,graph,validation});
      if(existsSync(ledger)){const r=JSON.parse(readFileSync(ledger,'utf8'));requireThat(r.input_hash===input_hash,'IDEMPOTENCY_INPUT_CONFLICT');return r.receipt;}
      const current=this.read();
      // Recover a completed head publication if the process stopped before the
      // idempotency receipt was written. The snapshot already owns the request.
      const hp=join(this.directory,'head.json');
      if(existsSync(hp)){
        const h=JSON.parse(readFileSync(hp,'utf8'));
        const committed=JSON.parse(readFileSync(join(this.directory,h.snapshot),'utf8'));
        if(committed.idempotency_key===idempotency_key){
          requireThat(committed.input_hash===input_hash,'IDEMPOTENCY_INPUT_CONFLICT');
          const receipt={project_id,revision:committed.graph.revision,hash:h.hash,idempotency_key,persistence:'isolated_research_store'};
          atomicJSON(ledger,{input_hash,receipt});return freezeDeep(receipt);
        }
      }
      requireThat(current.revision===expected_revision,'REVISION_CONFLICT');
      requireThat(graph.revision===expected_revision+1,'INVALID_GRAPH_REVISION');validateGraph(graph,validation);
      const snapshot={graph:clone(graph),idempotency_key,input_hash};const hash=digest(snapshot),filename=`revision-${graph.revision}-${hash}.json`;
      atomicJSON(join(this.directory,filename),snapshot); // Durable before publishing the pointer.
      atomicJSON(join(this.directory,'head.json'),{snapshot:filename,hash});
      const receipt={project_id,revision:graph.revision,hash,idempotency_key,persistence:'isolated_research_store'};
      atomicJSON(ledger,{input_hash,receipt});return freezeDeep(receipt);
    }finally{if(fd!==undefined)closeSync(fd);try{unlinkSync(lock);}catch{}}
  }
}
