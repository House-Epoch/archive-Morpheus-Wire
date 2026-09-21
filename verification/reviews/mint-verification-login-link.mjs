// Mint a one-time sign-in link for the authorized verification user so the native browser can be inspected
// without typing or exposing the stored password. The link is written to a local temp file, never printed.
import {readFile,writeFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {fileURLToPath} from 'node:url';
import {createClient} from '@supabase/supabase-js';
const root=fileURLToPath(new URL('../../',import.meta.url));
const env=parseEnv(await readFile(root+'.env','utf8'));
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co'||!env.MW2_TEST_EMAIL)throw new Error('Authorized verification user missing');
const admin=createClient(env.SUPABASE_URL,env.SUPABASE_SECRET_KEY??env.SUPABASE_SERVICE_ROLE_KEY,{auth:{persistSession:false,autoRefreshToken:false}});
const redirect=process.argv[2]??'http://127.0.0.1:3000/';
const {data,error}=await admin.auth.admin.generateLink({type:'magiclink',email:env.MW2_TEST_EMAIL,options:{redirectTo:redirect}});
if(error||!data.properties?.action_link)throw new Error('Link generation failed: '+(error?.status??'unknown'));
const out=process.argv[3]??(process.env.TEMP??'.')+'/mw2-verification-login-link.txt';
await writeFile(out,data.properties.action_link,'utf8');
console.log(JSON.stringify({status:'one_time_login_link_written',path:out,user:'authorized_verification_user',expires:'single use, short-lived'}));
