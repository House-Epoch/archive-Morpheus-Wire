import { readFile } from 'node:fs/promises';
import { parseEnv } from 'node:util';
import { spawnSync } from 'node:child_process';
import postgres from 'postgres';
const env=parseEnv(await readFile('.env','utf8'));
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co')throw new Error('MW2 project mismatch');
const [mode,value]=process.argv.slice(2);
if(!value||!['file','query','record','advisors'].includes(mode))throw new Error('Use: node scripts/database.mjs file <sql-file> | query <SQL> | record <migration-version> | advisors <security|performance>');
if(mode==='file'){
 const db=postgres(env.DATABASE_URL,{max:1});
 try{await db.unsafe(await readFile(value,'utf8')).simple();console.log('SQL file applied successfully.');}
 catch(error){console.error('SQL file failed:',error.code??error.name);process.exitCode=1;}
 finally{await db.end();}
 process.exit(process.exitCode??0);
}
const args=mode==='record'?['migration','repair',value,'--status','applied','--db-url',env.DATABASE_URL]:['db','query','--db-url',env.DATABASE_URL,...(mode==='file'?['--file',value]:[value])];
const result=spawnSync('C:/Users/Nikoles/bin/supabase.exe',mode==='advisors'?['db','advisors','--db-url',env.DATABASE_URL,'--type',value,'--level','warn']:args,{encoding:'utf8',windowsHide:true});
let output=(result.stdout??'')+(result.stderr??'');
for(const secret of Object.values(env))if(secret.length>15)output=output.replaceAll(secret,'[REDACTED]');
const password=decodeURIComponent(new URL(env.DATABASE_URL).password);if(password)output=output.replaceAll(password,'[REDACTED]');
console.log(output);process.exitCode=result.status??1;
