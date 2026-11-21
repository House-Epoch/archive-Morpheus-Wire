import type postgres from 'postgres';
import {DomainError} from './core.js';
import {assertCreativeJobFence} from './creative-job-fence.js';
import {DOCX_MEDIA_TYPE} from '@morpheus-wire/contracts';
export type SourceJob={id:string;account_id:string;operation_id:string;lease_token:string;kind:string};
export type SourceSnapshot={upload_id:string;upload_revision_id:string;project_id:string;artifact_id:string;artifact_revision_id:string;storage_path:string;content_hash:string;filename:string;media_type?:string;max_cost_usd?:number;actor_user_id:string};
export async function assertSourceUploadFence(tx:postgres.TransactionSql,job:SourceJob,snapshot:SourceSnapshot){
 if(!['source.extract','source.image.interpret'].includes(job.kind))throw new DomainError(409,'source_job_kind_invalid');
 await assertCreativeJobFence(tx,job,job.kind);
 const [upload]=await tx`select u.* from source_uploads u join media_artifacts m on m.id=u.artifact_id and m.account_id=u.account_id and m.project_id=u.project_id where u.id=${snapshot.upload_id} and u.revision_id=${snapshot.upload_revision_id} and u.account_id=${job.account_id} and u.project_id=${snapshot.project_id} and m.id=${snapshot.artifact_id} and m.revision_id=${snapshot.artifact_revision_id} and m.content_hash=${snapshot.content_hash} and m.storage_path=${snapshot.storage_path} for update of u`;
 if(!upload||(snapshot.media_type&&upload.media_type!==snapshot.media_type)||(job.kind==='source.extract'&&(upload.source_id||!['application/pdf',DOCX_MEDIA_TYPE].includes(upload.media_type)))||(job.kind==='source.image.interpret'&&!upload.media_type.startsWith('image/')))throw new DomainError(409,'source_upload_revision_changed');
 return upload;
}
