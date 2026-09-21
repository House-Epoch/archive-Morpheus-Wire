import type postgres from 'postgres';
import {mailTransportAvailable,processQueuedMailCopy,type MailSendInput,type MailSendResult} from './mail-transport.js';

export {mailTransportAvailable,mailTransportStatus,resolveFromAddress} from './mail-transport.js';

export async function publishDueProductUpdates(db:postgres.Sql){
  const [row]=await db`select mw2_private.publish_due_product_updates() as n`;
  return Number(row?.n??0);
}

type PrefsRow={
  production_completed?:boolean;operation_failed?:boolean;product_updates?:boolean;
  approvals_requested?:boolean;change_propagation_done?:boolean;budget_thresholds?:boolean;
  email_enabled?:boolean;quiet_hours?:{enabled:boolean;start:string;end:string};batching?:'immediate'|'hourly'|'daily';
};

function notificationPrefs(raw:unknown){
  const n=(raw&&typeof raw==='object'?(raw as {notifications?:PrefsRow}).notifications:undefined)??{};
  return {
    production_completed:n.production_completed!==false,
    operation_failed:n.operation_failed!==false,
    product_updates:n.product_updates===true,
    approvals_requested:n.approvals_requested!==false,
    change_propagation_done:n.change_propagation_done!==false,
    budget_thresholds:n.budget_thresholds!==false,
    email_enabled:n.email_enabled===true,
    quiet_hours:n.quiet_hours??{enabled:false,start:'22:00',end:'08:00'},
    batching:n.batching??'immediate' as const,
  };
}

function accountTimeZone(raw:unknown){
  if(raw&&typeof raw==='object'&&'timezone' in raw&&typeof (raw as {timezone:unknown}).timezone==='string'){
    return (raw as {timezone:string}).timezone||'UTC';
  }
  return 'UTC';
}

export async function deliverDueNotificationEmails(
  db:postgres.Sql,
  log:(event:object)=>void=()=>{},
  send?:(input:MailSendInput)=>Promise<MailSendResult>,
  env:NodeJS.ProcessEnv=process.env,
  now=new Date(),
){
  return db.begin(async tx=>{
    const claimed=await tx<{id:string;kind:string;title:string;detail:string|null;account_id:string;preferences:unknown;user_id:string}[]>`
      select n.id,n.kind,n.title,n.detail,n.account_id,a.preferences,a.user_id
      from public.notifications n
      join public.accounts a on a.id=n.account_id
      where n.email_status='queued' and n.deliver_at<=now()
      order by n.deliver_at
      limit 20
      for update of n skip locked`;
    let sent=0,failed=0,skipped=0;
    for(const row of claimed){
      const recipient=await resolveRecipientEmail(tx,row.user_id);
      const outcome=await processQueuedMailCopy({
        id:row.id,kind:row.kind,title:row.title,detail:row.detail,recipient,
        prefs:notificationPrefs(row.preferences),timeZone:accountTimeZone(row.preferences),
      },now,env,send);
      if(outcome.email_status==='queued'){skipped+=1;continue;}
      await tx`update public.notifications set email_status=${outcome.email_status},email_error=${outcome.email_error},email_provider_id=${outcome.email_provider_id} where id=${row.id} and email_status='queued'`;
      if(outcome.email_status==='sent') sent+=1;
      else if(outcome.email_status==='failed'||outcome.email_status==='unavailable') failed+=1;
      else skipped+=1;
      log({event:'notification_email',notification_id:row.id,email_status:outcome.email_status,error_class:outcome.email_error?.split(':')[0]??null});
    }
    return {attempted:claimed.length,sent,failed,skipped};
  });
}

async function resolveRecipientEmail(db:postgres.Sql,userId:string){
  try{
    const [user]=await db`select email from auth.users where id=${userId}`;
    const email=typeof user?.email==='string'?user.email.trim():'';
    return email||null;
  }catch{
    return null;
  }
}
