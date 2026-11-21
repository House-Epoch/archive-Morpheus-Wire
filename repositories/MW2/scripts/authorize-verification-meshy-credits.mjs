// Real, explicitly authorized development allowance of Meshy native credits for the verification account.
// NOT customer credits. Idempotent: an existing row is left unchanged.
import {readFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import postgres from 'postgres';
const env=parseEnv(await readFile(new URL('../.env',import.meta.url),'utf8'));
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co'||!env.MW2_TEST_USER_ID)throw new Error('Authorized MW2 verification user missing');
const credits=Number(process.argv[2]??40);if(!Number.isInteger(credits)||credits<=0||credits>200)throw new Error('credits must be a small positive integer');
const db=postgres(env.DATABASE_URL,{max:1});
try{
 const [account]=await db`select id from accounts where user_id=${env.MW2_TEST_USER_ID} and status='active'`;
 if(!account)throw new Error('Verification account missing');
 const rows=await db`insert into mw2_private.native_provider_budgets(account_id,provider,authorized_credits,authorization_note) values(${account.id},'meshy',${credits},'User authorized reasonable real verification spending (2026-09-19). Small Meshy credit allowance to probe the requested meshy-7 image-to-3d path once; no customer credits granted.') on conflict(account_id,provider) do nothing returning account_id`;
 console.log(JSON.stringify({account_id:account.id,allowance:rows.length?`${credits}_meshy_credits_recorded`:'existing_allowance_unchanged'}));
}finally{await db.end();}
