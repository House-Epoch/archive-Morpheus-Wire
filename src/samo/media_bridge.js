import {canonicalId} from './media_storage.js';

const fail=(code,status=502)=>Object.assign(new Error(code),{code,status});
const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const exact=(value,names)=>object(value)&&Object.keys(value).length===names.length&&names.every(name=>Object.hasOwn(value,name));
const freeze=value=>{if(value&&typeof value==='object'){Object.values(value).forEach(freeze);Object.freeze(value);}return value;};
const scope=value=>({owner_user_id:canonicalId(value.owner_user_id,'user'),project_id:canonicalId(value.project_id,'project')});

// Protocol adapter only. These four ports must be supplied by authenticated private
// service transport; this module does not invent HTTP endpoints or accept model identity.
export function createStoryAtomMediaBridge({verifyProject,workspaceContext,deliverMedia,deliverFlag}){
 for(const port of [verifyProject,workspaceContext,deliverMedia,deliverFlag])if(typeof port!=='function')throw fail('STORY_ATOM_PRIVATE_PORT_REQUIRED',503);
 const verifyScope=async value=>{
  const expected=scope(value),result=await verifyProject(expected);
  if(result?.owner_user_id!==expected.owner_user_id||result?.project_id!==expected.project_id)throw fail('STORY_ATOM_SCOPE_MISMATCH',403);
  return freeze(expected);
 };
 const readWorkspaceMediaContext=async value=>{
  const expected={...await verifyScope(value),workspace_id:canonicalId(value.workspace_id,'workspace')};
  const result=await workspaceContext(expected);
  if(!exact(result,['project_id','workspace_id','time_points','genre'])||result.project_id!==expected.project_id||result.workspace_id!==expected.workspace_id||
   !Array.isArray(result.time_points)||!exact(result.genre,['name','description'])||typeof result.genre.name!=='string'||!result.genre.name.trim()||
   typeof result.genre.description!=='string'||!result.genre.description.trim())throw fail('INVALID_STORY_ATOM_MEDIA_CONTEXT');
  const seen=new Set();
  for(const point of result.time_points){
   if(!exact(point,['id','source_text'])||!/^time_point_[0-9]{4,}$/.test(point.id)||typeof point.source_text!=='string'||!point.source_text.trim()||seen.has(point.id))throw fail('INVALID_STORY_ATOM_TIME_POINT');
   seen.add(point.id);
  }
  // The source strings are copied verbatim; no trim, paraphrase or fallback to a legacy vault.
  return freeze(structuredClone(result));
 };
 const deliver=async(value,kind)=>{
  const expected=await verifyScope(value);
  canonicalId(value.delivery_id,'delivery');canonicalId(value.run_id,'run');
  if(value.job_id!==null)canonicalId(value.job_id,'job');
  if(kind==='link_media'){
   const payload=value.payload;
   if(!exact(payload,['node','media_id','role','workspace_id','time_point','rebase'])||typeof payload.rebase!=='boolean'||
    !/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(payload.role)||!/^time_point_[0-9]{4,}$/.test(payload.time_point)||
    !Number.isSafeInteger(value.request_order)||value.request_order<1||value.origin_request_version!==1||typeof value.stale!=='boolean'||
    !Array.isArray(value.base_versions)||!value.base_versions.length)throw fail('INVALID_MEDIA_DELIVERY');
   canonicalId(payload.node);canonicalId(payload.media_id,'media');canonicalId(payload.workspace_id,'workspace');
   for(const base of value.base_versions){if(!exact(base,['node','version'])||!Number.isInteger(base.version)||base.version<1)throw fail('INVALID_MEDIA_BASE');canonicalId(base.node);}
  }else{
   const payload=value.payload;
   if(!exact(payload,['project_id','source','kind','node','message'])||payload.project_id!==expected.project_id||payload.source!=='system'||
    !/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(payload.kind)||typeof payload.message!=='string'||!payload.message.trim())throw fail('INVALID_FLAG_DELIVERY');
   canonicalId(value.flag_id,'flag');canonicalId(payload.node);
  }
  const envelope=freeze({...structuredClone(value),...expected});
  const receipt=await(kind==='link_media'?deliverMedia(envelope):deliverFlag(envelope));
  if(receipt?.delivery_id!==value.delivery_id||receipt?.accepted!==true)throw fail('INVALID_STORY_ATOM_DELIVERY_RECEIPT');
  return freeze({delivery_id:receipt.delivery_id,accepted:true});
 };
 return Object.freeze({
  verifyScope,readWorkspaceMediaContext,
  linkMedia:value=>deliver(value,'link_media'),
  raiseFlag:value=>deliver(value,'raise_flag'),
  bindWorkspaceReader(identity){
   const owner=canonicalId(identity?.owner_user_id,'user'),project=identity.project_id;
   return Object.freeze({readWorkspaceMediaContext(value){
    if(Object.keys(value).some(key=>!['project_id','workspace_id'].includes(key))||project&&value.project_id!==project)throw fail('PROJECT_CONTEXT_MISMATCH',403);
    return readWorkspaceMediaContext({...value,owner_user_id:owner});
   }});
  }
 });
}
