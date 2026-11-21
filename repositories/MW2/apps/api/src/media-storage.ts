import {createHash} from 'node:crypto';
import {createClient} from '@supabase/supabase-js';
import sharp from 'sharp';
import {DomainError} from './core.js';
export const ARTIFACT_BUCKET='mw2-artifacts';
export function mediaStorage(){
 const key=process.env.SUPABASE_SECRET_KEY??process.env.SUPABASE_SERVICE_ROLE_KEY;
 if(!process.env.SUPABASE_URL||!key)throw new DomainError(409,'artifact_storage_not_configured');
 return createClient(process.env.SUPABASE_URL,key,{auth:{persistSession:false,autoRefreshToken:false}}).storage;
}
export async function ensureArtifactBucket(){
 const storage=mediaStorage(),existing=await storage.getBucket(ARTIFACT_BUCKET);
 if(existing.error){
  const created=await storage.createBucket(ARTIFACT_BUCKET,{public:false,fileSizeLimit:50_000_000});
  if(created.error){const retry=await storage.getBucket(ARTIFACT_BUCKET);if(retry.error||retry.data.public)throw new DomainError(503,'artifact_storage_unavailable');}
 }else if(existing.data.public)throw new DomainError(503,'artifact_bucket_must_be_private');
}
export async function inspectStillImage(bytes:Buffer){
 if(bytes.length===0||bytes.length>20_000_000)throw new DomainError(422,'image_size_limit');
 try{
  const image=sharp(bytes,{limitInputPixels:16_777_216,failOn:'warning'}),info=await image.metadata();
  if(!['png','jpeg','webp'].includes(info.format)||!info.width||!info.height||(info.pages??1)>1)throw new Error('Unsupported still image');
  // Metadata alone is not validation: decode all pixels to reject truncated streams.
  await image.raw().toBuffer();
  return {width:info.width,height:info.height,media_type:`image/${info.format}`,extension:info.format==='jpeg'?'jpg':info.format,byte_length:bytes.length,content_hash:createHash('sha256').update(bytes).digest('hex')};
 }catch(error){if(error instanceof DomainError)throw error;throw new DomainError(422,'image_decode_failed');}
}
export async function uploadArtifactBytes(accountId:string,artifactId:string,revisionId:string,role:string,bytes:Buffer,mimeType:string,extension:string){
 for(const id of [accountId,artifactId,revisionId])if(!/^[0-9a-f-]{36}$/.test(id))throw new DomainError(400,'artifact_identity_invalid');
 if(!/^[a-z][a-z0-9_]{0,39}$/.test(role)||!/^[a-z0-9]{1,8}$/.test(extension))throw new DomainError(400,'artifact_role_invalid');
 if(!bytes.length||bytes.length>50_000_000)throw new DomainError(422,'artifact_size_limit');
 const content_hash=createHash('sha256').update(bytes).digest('hex');
 const storage_path=`accounts/${accountId}/artifacts/${artifactId}/revisions/${revisionId}/${role}/${content_hash}.${extension}`;
 const storage=mediaStorage(),result=await storage.from(ARTIFACT_BUCKET).upload(storage_path,bytes,{contentType:mimeType,upsert:false});
 if(result.error){
  // Recovery may find bytes already uploaded before SQL publication. Verify them; never overwrite.
  const existing=await storage.from(ARTIFACT_BUCKET).download(storage_path);
  if(existing.error||createHash('sha256').update(Buffer.from(await existing.data.arrayBuffer())).digest('hex')!==content_hash)throw new DomainError(503,'artifact_upload_failed');
 }
 return {storage_path,content_hash,byte_length:bytes.length,media_type:mimeType};
}
export async function downloadArtifactBytes(path:string){
 const result=await mediaStorage().from(ARTIFACT_BUCKET).download(path);
 if(result.error)throw new DomainError(503,'artifact_download_failed');
 return Buffer.from(await result.data.arrayBuffer());
}
export async function signedArtifactUrl(path:string){
 const result=await mediaStorage().from(ARTIFACT_BUCKET).createSignedUrl(path,600);
 if(result.error)throw new DomainError(503,'artifact_access_unavailable');
 return result.data.signedUrl;
}
