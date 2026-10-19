import {canonicalId} from './media_storage.js';

const fail=(code,status=400)=>Object.assign(new Error(code),{code,status});
const plain=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const word=value=>typeof value==='string'&&/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(value);
const keys=(value,allowed)=>plain(value)&&Object.keys(value).every(key=>allowed.includes(key));
const freeze=value=>{
 if(value&&typeof value==='object'){Object.values(value).forEach(freeze);Object.freeze(value);}return value;
};
// This accepts a server-compiled manifest, never an MCP/model approval or arbitrary tool arguments.
export function freezeMediaManifest(value){
 if(!keys(value,['estimate','items'])||!keys(value.estimate,['amount','unit','observed_at'])||
  !Number.isFinite(value.estimate.amount)||value.estimate.amount<0||value.estimate.unit!=='credits'||
  !Array.isArray(value.items)||!value.items.length)throw fail('INVALID_MEDIA_MANIFEST');
 const items=value.items.map((item,index)=>{
  if(!keys(item,['item_key','node','slot','role','kind','time_points','rebase','base_versions','depends_on','provider_request']))throw fail('INVALID_MEDIA_ITEM');
  canonicalId(item.node);canonicalId(item.item_key);
  if(!word(item.slot)||!word(item.role)||!['image','video','audio'].includes(item.kind)||typeof item.rebase!=='boolean'||
   !Array.isArray(item.time_points)||!item.time_points.length||new Set(item.time_points).size!==item.time_points.length||
   !Array.isArray(item.base_versions)||!item.base_versions.length||!Array.isArray(item.depends_on))throw fail('INVALID_MEDIA_ITEM');
  for(const point of item.time_points)if(!/^time_point_[0-9]{4,}$/.test(point))throw fail('INVALID_MEDIA_TIME_POINT');
  for(const base of item.base_versions){
   if(!keys(base,['node','version'])||!Number.isInteger(base.version)||base.version<1)throw fail('INVALID_MEDIA_BASE');
   canonicalId(base.node);
  }
  if(new Set(item.base_versions.map(base=>base.node)).size!==item.base_versions.length)throw fail('DUPLICATE_MEDIA_BASE');
  for(const dependency of item.depends_on)canonicalId(dependency);
  const request=item.provider_request;
  if(!keys(request,['provider','tool','arguments','contract_hash'])||!word(request.provider)||!word(request.tool)||
   !plain(request.arguments)||!/^[a-f0-9]{64}$/.test(request.contract_hash))throw fail('INVALID_PROVIDER_REQUEST');
  // IDs and references originate in the server compiler. No provider call happens during preparation.
  return structuredClone(item);
 });
 if(new Set(items.map(item=>item.item_key)).size!==items.length||new Set(items.map(item=>JSON.stringify([item.node,item.slot]))).size!==items.length)throw fail('DUPLICATE_MEDIA_OUTPUT');
 const byKey=new Map(items.map(item=>[item.item_key,item]));
 const visited=new Set(),active=new Set();
 const visit=key=>{
  if(active.has(key))throw fail('MEDIA_DEPENDENCY_CYCLE');
  if(visited.has(key))return;
  const item=byKey.get(key);if(!item)throw fail('INVALID_MEDIA_DEPENDENCY');
  active.add(key);item.depends_on.forEach(visit);active.delete(key);visited.add(key);
 };
 items.forEach(item=>visit(item.item_key));
 return freeze({estimate:structuredClone(value.estimate),items});
}
const trustedScope=value=>{
 const identity=value.identity;
 if(!identity||typeof identity!=='object')throw fail('AUTHENTICATED_IDENTITY_REQUIRED',401);
 const owner_user_id=canonicalId(identity.owner_user_id,'user');
 const project_id=canonicalId(value.project_id,'project');
 if(identity.project_id&&identity.project_id!==project_id)throw fail('PROJECT_CONTEXT_MISMATCH',403);
 return {owner_user_id,project_id,workspace_id:canonicalId(value.workspace_id,'workspace')};
};
const unavailable=error=>error?.status>=500||['STORY_ATOM_UNAVAILABLE','SERVICE_UNAVAILABLE','ECONNRESET','ECONNREFUSED','ETIMEDOUT'].includes(error?.code)||error?.name==='TimeoutError'||error?.name==='AbortError';
const safeCode=(error,fallback)=>/^[A-Z][A-Z0-9_]+$/.test(error?.code||'')?error.code:fallback;

// Request/return/poll port of test/cloud-pregraph-loop: persist run first, setImmediate
// background work, read_wave polls durable progress. Provider network work never delays APPROVE's response.
export function createMediaQueue({storage,storyAtom,provider,objects,schedule=setImmediate,intervalMilliseconds=1000}){
 for(const [name,port]of Object.entries({storage,storyAtom,provider,objects}))if(!port)throw fail(name.toUpperCase()+'_PORT_REQUIRED',503);
 for(const [port,name]of [[storyAtom,'verifyScope'],[storyAtom,'readWorkspaceMediaContext'],[storyAtom,'linkMedia'],[storyAtom,'raiseFlag'],[provider,'request'],[provider,'poll'],[objects,'persist']])
  if(typeof port[name]!=='function')throw fail('MEDIA_PORT_INCOMPLETE',503);
 let ticking=null,timer=null;
 const verify=async scope=>{
  const result=await storyAtom.verifyScope(scope);
  if(result?.owner_user_id!==scope.owner_user_id||result?.project_id!==scope.project_id)throw fail('STORY_ATOM_SCOPE_MISMATCH',403);
 };
 const flag=async(job,code)=>storage.flag({...job,kind:'media_failure',node:job.node,message:code,failure_key:code.toLowerCase()});
 const processJob=async job=>{
  const context={owner_user_id:job.owner_user_id,project_id:job.project_id,job_id:job.job_id};
  if(job.state==='dispatching'){
   // A process may have died after sending the paid request. Never guess that it is safe to resend.
   if(Date.parse(job.started_at)+120000<Date.now())await storage.fail({...context,code:'PROVIDER_DISPATCH_RECONCILIATION_REQUIRED',uncertain:true});
   return;
  }
  if(job.state==='running'){
   let result;
   try{result=await provider.poll({...context,receipt:structuredClone(job.provider_receipt),request:structuredClone(job.request.provider_request)});}
   catch(error){await flag(job,safeCode(error,'PROVIDER_STATUS_UNAVAILABLE'));return;}
   if(result?.status==='running')return;
   if(result?.status==='failed'){await storage.fail({...context,code:'PROVIDER_GENERATION_FAILED'});return;}
   if(result?.status!=='completed'||!plain(result.output)){await flag(job,'INVALID_PROVIDER_STATUS');return;}
   job={...job,...await storage.result({...context,output:result.output})};
  }
  if(job.state==='ingesting'){
   try{
    const object=await objects.persist({...context,storage_key:'object_'+job.project_id+'_'+job.job_id,output:structuredClone(job.provider_output),kind:job.request.kind});
    if(object?.storage_key!=='object_'+job.project_id+'_'+job.job_id)throw fail('STORAGE_KEY_MISMATCH');
    await storage.complete({...context,object});
   }catch(error){await flag(job,safeCode(error,'MEDIA_STORAGE_UNAVAILABLE'));}
  }
 };
 const deliver=async()=>{
  let reachable=true;
  for(const delivery of await storage.claimDeliveries()){
   const context={owner_user_id:delivery.owner_user_id,project_id:delivery.project_id};
   try{
    if(!reachable)throw fail('STORY_ATOM_UNAVAILABLE',503);
    await verify(context);
    const envelope={...context,delivery_id:delivery.delivery_id,run_id:delivery.run_id,job_id:delivery.job_id,
     request_order:delivery.request_order,origin_request_version:delivery.origin_request_version,
     ...(delivery.kind==='link_media'?{base_versions:structuredClone(delivery.base_versions),stale:delivery.stale}:{flag_id:delivery.flag_id}),payload:structuredClone(delivery.payload)};
    const receipt=delivery.kind==='link_media'?await storyAtom.linkMedia(envelope):await storyAtom.raiseFlag(envelope);
    if(receipt?.delivery_id!==delivery.delivery_id||receipt?.accepted!==true)throw fail('INVALID_STORY_ATOM_DELIVERY_RECEIPT',502);
    await storage.finishDelivery({...context,...delivery,delivered:true});
    await storage.availability(true);
   }catch(error){
    await storage.finishDelivery({...context,...delivery,delivered:false});
    if(unavailable(error)){reachable=false;await storage.availability(false);}
    else if(delivery.kind==='link_media')await storage.flag({...context,run_id:delivery.run_id,job_id:delivery.job_id,kind:'media_link_failure',node:delivery.payload.node,message:safeCode(error,'MEDIA_LINK_REFUSED'),failure_key:safeCode(error,'MEDIA_LINK_REFUSED').toLowerCase()});
    // A persisted link stays held on every failure; the same delivery ID is retried.
   }
  }
  return reachable;
 };
 const work=async()=>{
  const pending=await storage.pending();
  let reachable=true;
  if(pending.length){
   try{await verify(pending[0]);await storage.availability(true);}
   catch(error){if(unavailable(error)){reachable=false;await storage.availability(false);}}
  }
  // Poll and store already-running jobs even when Story Atom is unreachable.
  for(const job of pending.filter(job=>job.state!=='queued'))await processJob(job);
  let verified=false;
  for(const job of pending.filter(job=>job.state==='queued')){
   if(!reachable)break;
   const context={owner_user_id:job.owner_user_id,project_id:job.project_id,workspace_id:job.workspace_id};
   try{await verify(context);verified=true;}
   catch(error){
    if(unavailable(error)){reachable=false;await storage.availability(false);break;}
    await storage.fail({...context,job_id:job.job_id,code:safeCode(error,'STORY_ATOM_SCOPE_REFUSED')});continue;
   }
   let claimed;
   try{claimed=await storage.claim({...context,job_id:job.job_id});}
   catch(error){await storage.fail({...context,job_id:job.job_id,code:safeCode(error,'MEDIA_CLAIM_REFUSED')});continue;}
   if(!claimed)continue;
   let receipt;
   try{
    receipt=await provider.request({...context,job_id:job.job_id,request:structuredClone(claimed.request.provider_request)});
    if(!plain(receipt))throw fail('INVALID_PROVIDER_RECEIPT');
    await storage.dispatched({...context,job_id:job.job_id,receipt});
   }catch(error){
    await storage.fail({...context,job_id:job.job_id,code:safeCode(error,'PROVIDER_DISPATCH_RECONCILIATION_REQUIRED'),uncertain:true});
   }
  }
  if(reachable){const delivered=await deliver();if(delivered&&verified)await storage.availability(true);}
  else await storage.availability(false);
 };
 const tick=()=>{
  if(ticking)return ticking;
  ticking=work().finally(()=>{ticking=null;});return ticking;
 };
 const kick=()=>schedule(()=>{void tick().catch(()=>{});});
 return Object.freeze({
  async prepare(value){
   const scope=trustedScope(value);await verify(scope);
   const context=await storyAtom.readWorkspaceMediaContext(scope);
   if(context?.project_id!==scope.project_id||context?.workspace_id!==scope.workspace_id)throw fail('STORY_ATOM_CONTEXT_MISMATCH',403);
   const manifest=freezeMediaManifest(value.manifest),points=new Set(context.time_points.map(point=>point.id));
   if(manifest.items.some(item=>item.time_points.some(point=>!points.has(point))))throw fail('MEDIA_TIME_POINT_NOT_IN_WORKSPACE');
   return storage.prepare({...scope,manifest});
  },
  // PRIVATE: only Story Atom's authenticated APPROVE/regenerate widget handler may call this.
  // No MCP tool is registered for approve; an approval_id is not accepted from model arguments.
  async approve(value){
   const scope=trustedScope(value);await verify(scope);
   const result=await storage.approve({...scope,run_id:value.run_id,manifest_hash:value.manifest_hash,manifest_version:value.manifest_version,approval_id:value.approval_id});
   kick();return result;
  },
  readRun:value=>storage.readRun({...trustedScope(value),run_id:value.run_id}),
  tick,
  start(){if(!timer){timer=setInterval(kick,intervalMilliseconds);timer.unref?.();kick();}},
  async stop(){if(timer){clearInterval(timer);timer=null;}if(ticking)await ticking;}
 });
}
