// Optional real PostgreSQL test transport. Uses only an already-local image,
// private Unix socket, disposable container storage, and docker exec connections.
import {spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {setTimeout as delay} from 'node:timers/promises';

const image='public.ecr.aws/supabase/postgres:17.6.1.155';
function processResult(args,input='') {
  return new Promise((resolve,reject)=>{
    const child=spawn('docker',args,{stdio:['pipe','pipe','pipe'],windowsHide:true});
    let stdout='',stderr='';child.stdout.on('data',v=>stdout+=v);child.stderr.on('data',v=>stderr+=v);
    child.on('error',reject);child.on('close',code=>code===0?resolve(stdout):reject(new Error(stderr||stdout||`docker exit ${code}`)));
    child.stdin.end(input);
  });
}
function literal(value) {
  if(value===null||value===undefined)return 'NULL';
  if(typeof value==='number')return String(value);
  if(typeof value==='boolean')return value?'true':'false';
  return "'"+(typeof value==='string'?value:JSON.stringify(value)).replaceAll("'","''")+"'";
}
export class DockerPostgres {
  mode='docker';role='';
  static async create(){
    const db=new DockerPostgres();db.container='mw-repair-test-'+randomUUID();
    await processResult(['image','inspect',image]);
    await processResult(['run','--pull=never','--rm','-d','--name',db.container,'--user','postgres','--entrypoint','sh',image,'-c',
      'initdb -D /tmp/mw-test-db -A trust >/dev/null && exec postgres -D /tmp/mw-test-db -c listen_addresses= -c unix_socket_directories=/tmp']);
    try {
      for(let i=0;i<80;i++){
        try{await db.sql('select 1;');return db;}catch{await delay(250);}
      }
      throw new Error('Isolated PostgreSQL did not become ready');
    } catch(error){await db.close();throw error;}
  }
  args(){return ['exec','-i',this.container,'psql','-h','/tmp','-U','postgres','-d','postgres','-X','-qAt','-v','ON_ERROR_STOP=1'];}
  async sql(sql){return processResult(this.args(),sql);}
  async exec(sql){
    if(/^\s*set role service_role\s*;?\s*$/i.test(sql)){this.role='set role service_role;';return;}
    if(/^\s*reset role\s*;?\s*$/i.test(sql)){this.role='';return;}
    await this.sql(this.role+'\n'+sql);
  }
  async query(sql,args=[]){
    const statement=sql.replace(/\$(\d+)/g,(_,n)=>literal(args[Number(n)-1])).replace(/;\s*$/,'');
    if(/^\s*select\b/i.test(statement)){
      const output=await this.sql(this.role+'\nselect row_to_json(mw_result) from ('+statement+') mw_result;');
      return {rows:output.trim()?output.trim().split('\n').map(line=>JSON.parse(line)):[]};
    }
    await this.sql(this.role+'\n'+statement+';');return {rows:[]};
  }
  async lockBudget(run){
    const child=spawn('docker',this.args(),{stdio:['pipe','pipe','pipe'],windowsHide:true});
    let stderr='';child.stderr.on('data',v=>stderr+=v);
    const locked=new Promise((resolve,reject)=>{
      child.once('error',reject);child.once('exit',code=>reject(new Error(stderr||`locker exited ${code}`)));
      let output='';child.stdout.on('data',data=>{output+=data;if(output.includes('MW_LOCKED'))resolve();});
    });
    child.stdin.write(`begin; select id from morpheuswire_production_budgets where id=${literal(run)} for update; select 'MW_LOCKED';\n`);
    await Promise.race([locked,delay(10000).then(()=>{throw new Error('Budget lock barrier timed out');})]);
    return async()=>{
      const closed=new Promise((resolve,reject)=>child.once('close',code=>code===0?resolve():reject(new Error(stderr))));
      child.stdin.end('commit;\n');await closed;
    };
  }
  async waitForBlockedAdmissions(count=2){
    for(let i=0;i<100;i++){
      const result=await this.sql("select count(*) from pg_stat_activity where wait_event_type='Lock' and query like '%morpheuswire_bind_%';");
      if(Number(result.trim())>=count)return;
      await delay(50);
    }
    throw new Error(`Did not observe ${count} separate PostgreSQL connections blocked on admission`);
  }
  async close(){
    if(!this.container?.startsWith('mw-repair-test-'))throw new Error('Refusing to remove an unowned container');
    await processResult(['rm','-f','-v',this.container]);
  }
}
