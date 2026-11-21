import { createClient } from '@supabase/supabase-js';

/** RFC 4122 v4 ids that still work when randomUUID is missing or throws in a non-secure HTTP context. */
export function newClientId(): string {
  try {
    if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  } catch { /* insecure context: fall through */ }
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6]! & 0x0f) | 0x40;
  bytes[8] = (bytes[8]! & 0x3f) | 0x80;
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

const configResponse = await fetch('/config');
if (!configResponse.ok) throw new Error('The studio could not load its connection settings. Reload to try again.');
const config = await configResponse.json();
export const supabase = createClient(config.supabase_url, config.publishable_key);

export class ApiError extends Error {
  constructor(public code: string, public status: number, public requestId?: string, public issues?: {path: string[]; message: string}[]) {
    const messages: Record<string, string> = {
      revision_conflict_or_unavailable: 'This changed in another session. Reload the latest version before saving.',
      revision_conflict: 'This changed in another session. Reload the latest version before saving.',
      authentication_required: 'Please sign in to continue.', invalid_session: 'Your session has expired. Please sign in again.',
      validation_failed: 'Check the highlighted fields and try again.', internal_error: 'The request could not be completed. Please try again.',
      project_not_found: 'This story is unavailable or you no longer have access.',
      account_unavailable: 'Your account is unavailable. Please contact support.',
    };
    super(messages[code] ?? code.replaceAll('_', ' '));
  }
}
export async function api(path: string, method = 'GET', body?: unknown, idempotencyKey = newClientId()) {
  const {data} = await supabase.auth.getSession();
  const response = await fetch('/api' + path, {
    method,
    headers: {Authorization: `Bearer ${data.session?.access_token ?? ''}`, 'Content-Type': 'application/json', 'Idempotency-Key': idempotencyKey},
    ...(body !== undefined ? {body: JSON.stringify(body)} : {}),
  });
  const result = await response.json().catch(() => ({error: 'internal_error'}));
  if (!response.ok) throw new ApiError(result.error ?? 'internal_error', response.status, result.request_id ?? response.headers.get('x-request-id'), result.issues);
  return result;
}
export async function uploadMedia(productionId:string,file:File){
  const {data}=await supabase.auth.getSession();
  const types:Record<string,string>={mp3:'audio/mpeg',wav:'audio/wav',mp4:'video/mp4',webm:'video/webm',png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp',flac:'audio/flac',m4a:'audio/mp4'};
  const response=await fetch(`/api/productions/${productionId}/media`,{method:'POST',headers:{Authorization:`Bearer ${data.session?.access_token??''}`,'Idempotency-Key':newClientId(),'Content-Type':'application/octet-stream','x-file-name':encodeURIComponent(file.name),'x-media-type':file.type||types[file.name.split('.').at(-1)?.toLowerCase()??'']||'application/octet-stream'},body:file});
  const result=await response.json();if(!response.ok)throw new ApiError(result.error,response.status,result.request_id);return result;
}
export async function uploadCover(projectId:string,file:File){
 const {data}=await supabase.auth.getSession();const types:Record<string,string>={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp'};
 const response=await fetch(`/api/projects/${projectId}/cover/upload`,{method:'POST',headers:{Authorization:`Bearer ${data.session?.access_token??''}`,'Idempotency-Key':newClientId(),'Content-Type':'application/octet-stream','x-media-type':types[file.name.split('.').at(-1)?.toLowerCase()??'']??file.type},body:file});
 const result=await response.json();if(!response.ok)throw new ApiError(result.error,response.status,result.request_id);return result;
}
export async function uploadReference(projectId:string,file:File,input:{entity_id:string;entity_revision_id:string;kind:'root'|'age'|'state';branch_label:string;parent_reference_id:string|null}){
 const {data}=await supabase.auth.getSession();const types:Record<string,string>={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp'};
 const headers:Record<string,string>={Authorization:`Bearer ${data.session?.access_token??''}`,'Idempotency-Key':newClientId(),'Content-Type':'application/octet-stream','x-media-type':types[file.name.split('.').at(-1)?.toLowerCase()??'']??file.type,'x-entity-id':input.entity_id,'x-entity-revision-id':input.entity_revision_id,'x-kind':input.kind,'x-branch-label':encodeURIComponent(input.branch_label)};
 if(input.parent_reference_id)headers['x-parent-reference-id']=input.parent_reference_id;
 const response=await fetch(`/api/projects/${projectId}/references/upload`,{method:'POST',headers,body:file});
 const result=await response.json();if(!response.ok)throw new ApiError(result.error,response.status,result.request_id);return result;
}
export async function uploadSource(projectId:string,file:File){
 const {data}=await supabase.auth.getSession();const types:Record<string,string>={txt:'text/plain',md:'text/markdown',docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',pdf:'application/pdf',png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp'};
 const response=await fetch(`/api/projects/${projectId}/source-uploads`,{method:'POST',headers:{Authorization:`Bearer ${data.session?.access_token??''}`,'Idempotency-Key':newClientId(),'Content-Type':'application/octet-stream','x-file-name':encodeURIComponent(file.name),'x-media-type':types[file.name.split('.').at(-1)?.toLowerCase()??'']??file.type},body:file});
 const result=await response.json();if(!response.ok)throw new ApiError(result.error,response.status,result.request_id);return result;
}

