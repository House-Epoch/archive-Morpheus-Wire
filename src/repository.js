import {createClient} from '@supabase/supabase-js';
import {createHash,randomBytes} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {schemas} from './contracts.js';
export const hash=s=>createHash('sha256').update(s).digest('hex');
export const nonce=()=>randomBytes(32).toString('base64url');
export const challenge=s=>createHash('sha256').update(s).digest('base64url');
export function database(env){
 if(!env.SUPABASE_URL||!env.SUPABASE_SECRET_KEY)return null;
 return createClient(env.SUPABASE_URL,env.SUPABASE_SECRET_KEY,{auth:{persistSession:false,autoRefreshToken:false,detectSessionInUrl:false},
 global:{fetch:(url,options={})=>fetch(url,{...options,signal:AbortSignal.timeout(10000)})}});
}
export function repository(db){
 const rpc=async(name,args)=>{if(!db)throw Object.assign(Error('Database unavailable'),{status:503}); const {data,error}=await db.rpc(name,args);
 if(error){const message=String(error.message||'');const domain=error.code==='P0001'||['23505','23514','23503','23502','22P02'].includes(error.code);
 const status=error.code==='28000'?401:message==='not_found'?404:/revision_conflict|idempotency_conflict/.test(message)?409:domain?400:502;
 throw Object.assign(new Error(message,{cause:error}),{status,code:error.code,category:domain?'invalid_input':status===401?'authorization':'dependency'});}return data;};
 return {
  gateway:(token,action,p,resource)=>rpc('mwcp_gateway',{p_hash:hash(token),p_action:action,p,p_resource:resource}),
  owner:(token,scope,resource)=>rpc('mwcp_owner',{p_hash:hash(token),p_scope:scope,p_resource:resource}),
  oauth:(action,p)=>rpc('mwcp_oauth',{action,p}),
  ready:async()=>{if(!db)return false;const {error}=await db.from('mwcp_projects').select('id').limit(0);return !error;},
  identity:async(token,terms)=>{if(!db)throw Object.assign(Error('Unavailable'),{status:503});
   const {data,error}=await db.auth.getUser(token);
   if(error||!data?.user?.email_confirmed_at)throw Object.assign(Error('Sign in with a confirmed account'),{status:401});
   if(terms){const {data:rows,error:e}=await db.from('beta_terms_acceptances').select('id').eq('user_id',data.user.id).eq('terms_version',terms).limit(1);
    if(e)throw Object.assign(Error('Terms unavailable'),{status:503});if(!rows?.length)throw Object.assign(Error('Accept current beta terms on the homepage'),{status:403});}
   return data.user.id;},
  upload:async(path)=>{const {data,error}=await db.storage.from('mwcp-media').createSignedUploadUrl(path,{upsert:false});
   if(error)throw Object.assign(Error('Upload capability unavailable'),{status:502});return {path,token:data.token,signedUrl:data.signedUrl};},
  previews:async(paths)=>{const {data,error}=await db.storage.from('mwcp-media').createSignedUrls(paths,120);if(error)throw Error('Previews unavailable');return data;},
  preview:async(path)=>{const {data,error}=await db.storage.from('mwcp-media').createSignedUrl(path,120);
   if(error)throw Object.assign(Error('Preview unavailable'),{status:502});return data.signedUrl;}
 };
}
const reference=JSON.parse(await readFile(new URL('../build-data/reference.json',import.meta.url),'utf8'));
const onboarding=JSON.parse(await readFile(new URL('../build-data/onboarding.json',import.meta.url),'utf8'));
const adaptation='Reference transport adaptation: local CLI/morpheus-actions commands are reference only. Persist with cloud tools. This app cannot see complete ChatGPT history or invoke a local model subprocess. Role/emit/thinking and namespace ownership remain authoritative. Story Atom execution and media generation are subsequent milestones.';
export async function runTool(repo,token,name,input,resource){
 const p=schemas[name].parse(input);
 if(!resource)throw Object.assign(Error('unauthorized'),{status:401});
 if(name==='get_profile')return {data:{id:await repo.owner(token,null,resource)}};
 if(name.includes('workflow_instruction')){
  await repo.owner(token,'projects:read',resource);
  if(name==='list_workflow_instructions')return {data:{files:reference.files.filter(f=>f.path.startsWith(p.prefix)).slice(p.offset,p.offset+p.limit).map(({text,...f})=>f),adaptation}};
  const f=reference.files.find(f=>f.path===p.path);if(!f)throw Object.assign(Error('Instruction not found'),{status:404});
  return {data:{path:f.path,sha256:f.sha256,source_encoding:f.source_encoding,text_sha256:f.text_sha256,offset:p.offset,total_characters:f.text.length,text:f.text.slice(p.offset,p.offset+p.length),adaptation}};
 }
 let payload=p;
 if(name==='create_project'){
  const tier=onboarding.contracts[p.creativeFreedom];
  const config={...onboarding.template,projectScope:p.scope,scope:p.scope,mediaStyle:p.mediaStyle,aspectRatio:p.aspectRatio,creativeFreedom:p.creativeFreedom,
   creativeFreedomPermission:tier.permission,creativeFreedomFailureModes:tier.failure_modes,dialoguePolicy:tier.dialogue_policy};
  payload={idempotency_key:p.idempotency_key,manifest:{name:p.name,scope:p.scope,mediaStyle:p.mediaStyle,aspectRatio:p.aspectRatio,creativeFreedom:p.creativeFreedom},onboarding:config};
 }
 const raw=await repo.gateway(token,name==='refresh_media_preview'?'media_capability':name,payload,resource);
 const {_view,...result}=raw;const viewMeta=_view?{view:{..._view,tool:name}}:{};
 if(name==='list_media'){
  const ready=result.media.filter(a=>a.status==='ready');let previews={},previewUnavailable=false;
  if(ready.length){try{const signed=await repo.previews(ready.map(a=>a.object_path));
   for(const row of signed){const asset=ready.find(a=>a.object_path===row.path);if(asset&&row.signedUrl)previews[asset.asset_id]=row.signedUrl;else previewUnavailable=true;}
  }catch{previewUnavailable=true;}}
  return {data:{...result,media:result.media.map(({object_path,...a})=>a)},meta:{...viewMeta,previews,previewUnavailable,expires_in:120}};
 }
 if(name==='reserve_media_upload')return {data:{asset_id:result.asset_id,project_id:result.project_id,status:result.status,mime_type:result.mime_type,size:result.size},meta:{...viewMeta,upload:await repo.upload(result.object_path)}};
 if(name==='refresh_media_preview'){
  if(result.status!=='ready')throw Error('Media not ready');
  return {data:{project_id:result.project_id,asset_id:result.asset_id,mime_type:result.mime_type,expires_in:120},meta:{...viewMeta,previewUrl:await repo.preview(result.object_path)}};
 }
 return {data:result,meta:viewMeta};
}
