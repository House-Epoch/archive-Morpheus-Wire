// Real, explicitly authorized development spend allowance; NOT customer credits.
import {readFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import postgres from 'postgres';
const env=parseEnv(await readFile(new URL('../.env',import.meta.url),'utf8'));
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co'||!env.MW2_TEST_USER_ID)throw new Error('Authorized MW2 verification user missing');
const db=postgres(env.DATABASE_URL,{max:1});
try{
 const [account]=await db`select id from accounts where user_id=${env.MW2_TEST_USER_ID} and status='active'`;
 if(!account)throw new Error('Sign in through the application first');
 const rows=await db`insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note)
 values(${account.id},5,'User authorized reasonable real verification spending on 2026-09-19. Initial agent-selected $5 precautionary allowance, not a user-specified total limit; no customer credits granted.') on conflict(account_id) do nothing returning account_id`;
 console.log(JSON.stringify({account_id:account.id,allowance:rows.length?'initial_5_usd_recorded':'existing_allowance_unchanged'}));
}finally{await db.end();}
