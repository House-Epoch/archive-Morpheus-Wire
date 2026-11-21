// Explicit user authorization: one confirmed verification user; no auth bypass.
import {readFile,writeFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {randomBytes} from 'node:crypto';
import {createClient} from '@supabase/supabase-js';
const path=new URL('../.env',import.meta.url);
const original=await readFile(path,'utf8'),env=parseEnv(original);
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co')throw new Error('MW2 project mismatch');
if(env.MW2_TEST_USER_ID){console.log('Verification account is already configured; no changes made.');process.exit(0);}
if(env.MW2_TEST_EMAIL||env.MW2_TEST_PASSWORD)throw new Error('Partial verification credentials require reconciliation');
const client=createClient(env.SUPABASE_URL,env.SUPABASE_SECRET_KEY,{auth:{persistSession:false,autoRefreshToken:false}});
const email='mw2-verification@mw2.invalid',password=randomBytes(32).toString('base64url');
const {data,error}=await client.auth.admin.createUser({email,password,email_confirm:true,user_metadata:{display_name:'MW2 Verification'}});
if(error||!data.user){console.error('Verification account creation failed; HTTP status:',error?.status??'unknown');process.exit(1);}
await writeFile(path,original.trimEnd()+`\n\n# Authorized local verification login. Never expose or deploy these keys.\nMW2_TEST_EMAIL=${email}\nMW2_TEST_PASSWORD=${password}\nMW2_TEST_USER_ID=${data.user.id}\n`,'utf8');
console.log(JSON.stringify({status:'confirmed_verification_user_created',user_id:data.user.id,credentials:'saved_to_ignored_local_env'}));
