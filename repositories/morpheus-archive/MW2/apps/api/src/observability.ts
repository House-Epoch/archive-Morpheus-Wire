/** Only known structural fields can cross the worker log boundary. Provider
 * response bodies, prompts, URLs, exception messages and credentials are dropped. */
const allowed=new Set(['event','service','time','worker_id','job_id','operation_id','project_id','account_id','request_id','artifact_id','upload_id','plan_id','model_id','error_code','error_type','status','status_code','method','route','duration_ms','count','attempt','attempts','max_attempts','frame','total_frames','completed','total','service_kind','schema_hash','release','capability']);
const code=/^[A-Za-z0-9_.:, /-]{1,200}$/;
export function safeLogEvent(value:object):Record<string,string|number|boolean|null> {
 const output:Record<string,string|number|boolean|null>={};
 for(const[key,entry]of Object.entries(value))if(allowed.has(key)) {
  if(typeof entry==='number'&&Number.isFinite(entry)||typeof entry==='boolean'||entry===null)output[key]=entry;
  else if(typeof entry==='string'&&code.test(entry)&&!/(bearer\s|sk-[A-Za-z0-9]|https?:|postgres(?:ql)?:)/i.test(entry))output[key]=entry;
 }
 return output;
}
export function serviceLogger(service:string){return(event:object)=>console.log(JSON.stringify({time:new Date().toISOString(),service,...safeLogEvent(event)}));}
export const safeLoggerOptions={redact:{paths:['req.headers.authorization','req.headers.cookie','res.headers.set-cookie','authorization','cookie','password','token','access_token','refresh_token','client_secret','api_key','prompt','input','output','body','response','signed_url'],censor:'[REDACTED]'},serializers:{err:(error:unknown)=>({type:error instanceof Error?error.name:'unknown',message:'redacted_error',stack:''})}};
