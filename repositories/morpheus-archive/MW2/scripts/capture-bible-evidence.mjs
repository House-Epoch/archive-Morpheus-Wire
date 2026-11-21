import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {createHash} from 'node:crypto';
import {createClient} from '@supabase/supabase-js';
import postgres from 'postgres';
const [projectId,label]=process.argv.slice(2);
if(!/^[0-9a-f-]{36}$/.test(projectId??'')||! /^[a-z0-9-]+$/.test(label??''))throw new Error('Project UUID and safe evidence label required');
const env=parseEnv(await readFile(new URL('../.env',import.meta.url),'utf8'));
const db=postgres(env.DATABASE_URL,{max:1});
try{
 const [project]=await db`select * from projects where id=${projectId}`;
 if(!project)throw new Error('Project not found');
 const evidence={captured_at:new Date().toISOString(),project};
 for(const table of ['sources','source_uploads','entities','events','event_participants','claims','relationships','conflicts','dialogues','knowledge_runs','knowledge_checkpoints','knowledge_dialogue_coverage'])evidence[table]=await db`select * from ${db(table)} where account_id=${project.account_id} and project_id=${projectId} order by id`;
 evidence.operations=await db`select id,operation_type,status,request_id,error_code,result,case when operation_type='knowledge.analyze' then input_snapshot else null end as input_snapshot,created_at,updated_at from operations where account_id=${project.account_id} and project_id=${projectId} order by created_at`;
 evidence.canon_revisions=await db`select revision_id,record_type,record_id,content,created_at from mw2_private.canon_revisions where account_id=${project.account_id} and project_id=${projectId} order by created_at`;
 evidence.canon_reviews=await db`select * from canon_reviews where account_id=${project.account_id} and project_id=${projectId} order by created_at`;
 evidence.provider_calls=await db`select c.id,c.operation_id,c.stage,c.provider,c.model,c.status,c.provider_request_id,c.provider_response_id,c.usage,c.estimated_cost_usd,c.actual_cost_usd,c.pricing_evidence,c.response->>'text' as output_text,c.response->>'status' as output_status from mw2_private.provider_calls c join operations o on o.id=c.operation_id where o.account_id=${project.account_id} and o.project_id=${projectId}`;
 evidence.audit=await db`select request_id,operation_id,action,target_id,created_at from mw2_private.audit_events where account_id=${project.account_id} and (target_id=${projectId} or target_id in(select id from source_uploads where project_id=${projectId}) or operation_id in(select id from operations where project_id=${projectId})) order by created_at`;
 evidence.original_integrity=[];
 const storage=createClient(env.SUPABASE_URL,env.SUPABASE_SECRET_KEY??env.SUPABASE_SERVICE_ROLE_KEY,{auth:{persistSession:false,autoRefreshToken:false}}).storage;
 for(const upload of evidence.source_uploads){
  const [artifact]=await db`select id,revision_id,storage_bucket,storage_path,content_hash,byte_length,media_type from media_artifacts where id=${upload.artifact_id} and account_id=${project.account_id}`;
  const downloaded=await storage.from(artifact.storage_bucket).download(artifact.storage_path);if(downloaded.error)throw new Error('Original download failed');
  const bytes=Buffer.from(await downloaded.data.arrayBuffer()),hash=createHash('sha256').update(bytes).digest('hex');
  if(hash!==artifact.content_hash||bytes.length!==Number(artifact.byte_length))throw new Error('Original integrity mismatch');
  evidence.original_integrity.push({upload_id:upload.id,artifact_id:artifact.id,sha256:hash,bytes:bytes.length,media_type:artifact.media_type,verified:true});
 }
 const prefix=(await readFile(new URL('../.verification-log-prefix',import.meta.url),'utf8')).trim();
 const path=`${prefix}_${label}-bible-evidence.json`;await writeFile(path,JSON.stringify(evidence,null,2));
 const root=new URL('../verification/creative-proof/',import.meta.url);await mkdir(root,{recursive:true});
 await writeFile(new URL(`${label}-bible-evidence.json`,root),JSON.stringify(evidence,null,2));
 console.log(JSON.stringify({path,project_id:projectId,counts:Object.fromEntries(['sources','source_uploads','entities','events','relationships','claims','conflicts','dialogues','knowledge_checkpoints','knowledge_dialogue_coverage'].map(t=>[t,evidence[t].length])),original_integrity:evidence.original_integrity,operations:evidence.operations.map(({id,operation_type,status,request_id,error_code})=>({id,operation_type,status,request_id,error_code}))}));
}finally{await db.end();}
