// Publish a promoter-audience What’s New draft as the authorized admin and prove GET /updates returns it.
import {readFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {randomUUID} from 'node:crypto';
import {createClient} from '@supabase/supabase-js';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../../',import.meta.url));
const env=parseEnv(await readFile(root+'.env','utf8'));
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co'||!env.MW2_TEST_EMAIL||!env.MW2_TEST_PASSWORD)throw new Error('Authorized verification login missing');
const supabase=createClient(env.SUPABASE_URL,env.SUPABASE_PUBLISHABLE_KEY,{auth:{persistSession:false,autoRefreshToken:false}});
const signin=await supabase.auth.signInWithPassword({email:env.MW2_TEST_EMAIL,password:env.MW2_TEST_PASSWORD});
if(signin.error)throw new Error('Sign-in failed: '+signin.error.status);
const token=signin.data.session.access_token;
async function api(path,method='GET',body){
  const r=await fetch('http://127.0.0.1:3000/api'+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json','Idempotency-Key':randomUUID()},...(body!==undefined?{body:JSON.stringify(body)}:{})});
  const j=await r.json().catch(()=>({}));
  return {ok:r.ok,status:r.status,body:j};
}
const settings=await api('/account/settings');
if(!settings.body.permissions?.admin)throw new Error('admin required');
const title='Promoter route proof '+new Date().toISOString().slice(0,19)+'Z';
const created=await api('/admin/updates','POST',{title,body:'Verification-only promoter-audience announcement. Visible to promoters and admin.',audience:'promoters'});
if(!created.ok)throw new Error('create '+created.status+' '+JSON.stringify(created.body));
const id=created.body.update.id;
const published=await api(`/admin/updates/${id}/publish`,'POST',{review_basis:'Verification that promoter-audience posts are returned by GET /updates for an admin (promoters clause).',confirmation:'PUBLISH'});
if(!published.ok)throw new Error('publish '+published.status+' '+JSON.stringify(published.body));
const listed=await api('/updates');
const row=(listed.body.updates??[]).find(u=>u.id===id);
console.log(JSON.stringify({create_status:created.status,publish_status:published.status,list_status:listed.status,visible:!!row,audience:row?.audience,title:row?.title,roles:settings.body.roles},null,2));
if(!row)process.exit(1);
