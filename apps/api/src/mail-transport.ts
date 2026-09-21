import {Resend} from 'resend';
import {emailCopyAllowed,type NotificationPrefs} from '@morpheus-wire/contracts';

export type MailEnv = Record<string,string|undefined>;
export type MailSendInput = {
  from: string;
  to: string;
  subject: string;
  html: string;
  text: string;
  idempotencyKey: string;
};
export type MailSendResult =
  | {ok:true;id:string}
  | {ok:false;class:string;message:string};

export function resendApiKey(env:MailEnv=process.env){
  return String(env.RESEND_API_KEY||env.RESEND_API||'').trim();
}

export function mailTransportAvailable(env:MailEnv=process.env){
  return Boolean(resendApiKey(env));
}

export function resolveFromAddress(env:MailEnv=process.env){
  const from=String(env.RESEND_FROM||env.RESEND_FROM_EMAIL||'').trim();
  return from||null;
}

export function mailTransportStatus(env:MailEnv=process.env){
  if(!mailTransportAvailable(env)){
    return {status:'unavailable' as const,reason:'No mail provider is configured. Email copies are not offered.',from_configured:false};
  }
  return {status:'resend' as const,from_configured:Boolean(resolveFromAddress(env))};
}

export function classifyResendFailure(status?:number|null,name?:string,message?:string){
  const text=`${name||''} ${message||''}`.toLowerCase();
  if(status===401||text.includes('restricted_api_key')) return 'auth';
  if(status===403||text.includes('not verified')||text.includes('domain')) return 'domain_unverified';
  if(status===409) return 'conflict';
  if(status===429) return 'rate_limited';
  if(status===400||status===422) return 'validation';
  if(status&&status>=500) return 'server_error';
  return 'provider_error';
}

export function escapeMailText(value:string){
  return value.replace(/[&<>"']/g,ch=>({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }[ch]!));
}

export function notificationMailBody(title:string,detail:string|null){
  const heading=title.trim()||'Morpheus Wire notice';
  const body=(detail||'').trim();
  const text=body?`${heading}\n\n${body}`:heading;
  const html=`<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><title>${escapeMailText(heading)}</title></head><body style="margin:0;background:#111;color:#f4f1ea;font-family:Georgia,serif;"><main style="max-width:36rem;margin:0 auto;padding:2rem;"><h1 style="font-size:1.35rem;">${escapeMailText(heading)}</h1>${body?`<p style="line-height:1.5;">${escapeMailText(body).replace(/\n/g,'<br/>')}</p>`:''}<p style="color:#b9b3a6;font-size:0.9rem;">This is a transactional copy of a notice already in your Morpheus Wire workspace.</p></main></body></html>`;
  return {subject:heading,text,html};
}

type ResendError={name?:string;message?:string;statusCode?:number};
type ResendMailClient={emails:{send:(payload:object,options?:object)=>Promise<{data:{id:string}|null;error:ResendError|null}>}};

export async function sendWithResend(input:MailSendInput,env:MailEnv=process.env,client?:ResendMailClient):Promise<MailSendResult>{
  const key=resendApiKey(env);
  if(!key) return {ok:false,class:'transport_unconfigured',message:'Resend key is not configured.'};
  const resend=client??new Resend(key);
  const {data,error}=await resend.emails.send({
    from:input.from,
    to:[input.to],
    subject:input.subject,
    html:input.html,
    text:input.text,
  },{idempotencyKey:input.idempotencyKey});
  if(error) return {ok:false,class:classifyResendFailure(error.statusCode,error.name,error.message),message:error.message||error.name||'resend_error'};
  if(!data?.id) return {ok:false,class:'provider_error',message:'Resend returned no message id.'};
  return {ok:true,id:data.id};
}

export type QueuedMailCopy = {
  id:string;
  kind:string;
  title:string;
  detail:string|null;
  recipient:string|null;
  prefs:NotificationPrefs;
  timeZone:string;
};

export type MailCopyOutcome = {
  id:string;
  email_status:'sent'|'failed'|'not_applicable'|'unavailable'|'queued';
  email_error:string|null;
  email_provider_id:string|null;
};

export async function processQueuedMailCopy(
  row:QueuedMailCopy,
  now:Date,
  env:MailEnv,
  send:(input:MailSendInput)=>Promise<MailSendResult>=input=>sendWithResend(input,env),
):Promise<MailCopyOutcome>{
  if(!row.prefs.email_enabled) return {id:row.id,email_status:'not_applicable',email_error:null,email_provider_id:null};
  if(!emailCopyAllowed(row.prefs,now,row.timeZone)) return {id:row.id,email_status:'queued',email_error:null,email_provider_id:null};
  if(!mailTransportAvailable(env)) return {id:row.id,email_status:'unavailable',email_error:'transport_unconfigured',email_provider_id:null};
  const from=resolveFromAddress(env);
  if(!from) return {id:row.id,email_status:'failed',email_error:'from_unconfigured',email_provider_id:null};
  if(!row.recipient) return {id:row.id,email_status:'failed',email_error:'recipient_unavailable',email_provider_id:null};
  const body=notificationMailBody(row.title,row.detail);
  const result=await send({
    from,
    to:row.recipient,
    subject:body.subject,
    html:body.html,
    text:body.text,
    idempotencyKey:`notification-email/${row.id}`,
  });
  if(result.ok) return {id:row.id,email_status:'sent',email_error:null,email_provider_id:result.id};
  return {id:row.id,email_status:'failed',email_error:`${result.class}:${result.message}`.slice(0,500),email_provider_id:null};
}
