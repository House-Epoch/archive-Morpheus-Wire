import {spawn} from 'node:child_process';
import {createHash,randomBytes,randomUUID} from 'node:crypto';
import {readFile,writeFile,mkdtemp} from 'node:fs/promises';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {createInterface} from 'node:readline';
import {createRequire} from 'node:module';
import path from 'node:path';
import os from 'node:os';
import net from 'node:net';
import {exerciseColdOperator} from './cold-story-operator.mjs';
import {toDeterministicUuid} from '../studio/v2-adapters.mjs';
import {createStoryV2Store} from '@storyatom/story-atom/v2-store';
import {setLocalStoryPolicy} from './local-story-policy.mjs';

const [sourcePath,receiptPath]=process.argv.slice(2);
const dbPort=Number(process.env.MORPHEUS_CANARY_PG_PORT);
const live=process.env.MORPHEUS_LIVE_STORY_CANARY==='true';
if (!sourcePath || !receiptPath || !Number.isInteger(dbPort) || dbPort<1 || dbPort>65535) throw new Error('Provide a short source, a new receipt and an isolated local database port');
const source=await readFile(sourcePath,'utf8');
if (source.length>2300 || !source.trim()) throw new Error('A short fixture of at most 2300 characters is required');
const record={startedAt:new Date().toISOString(),transport:'stdio MCP to Studio HTTP',live,
  model:'gpt-6-luna',effort:'high',agentTurns:[],toolCalls:[],result:'running'};
record.releaseSha256=createHash('sha256').update(await readFile('vendor/morpheus/release.json')).digest('hex');
record.sourceSha256=createHash('sha256').update(source).digest('hex');
await writeFile(receiptPath,JSON.stringify(record,null,2),{flag:'wx'});
const ownerAuthId=toDeterministicUuid('dev-no-auth');
const dbUrl='postgresql://postgres:postgres@127.0.0.1:'+dbPort+'/postgres';
const inspector=createStoryV2Store({dbConfig:{host:'127.0.0.1',port:dbPort,database:'postgres'}});
const probe=net.createServer();probe.listen(0,'127.0.0.1');await once(probe,'listening');
const port=probe.address().port;await new Promise(resolve=>probe.close(resolve));
const base='http://127.0.0.1:'+port;
const cleanEnv={SystemRoot:process.env.SystemRoot,PATH:process.env.PATH,TEMP:os.tmpdir(),TMP:os.tmpdir()};
const env={...cleanEnv,NODE_ENV:'test',STUDIO_COLD_LOCAL:'1',STUDIO_DEV_NO_AUTH:'1',STUDIO_PORT:String(port),
  FILE_DIR:await mkdtemp(path.join(os.tmpdir(),'mw-cold-installed-')),MORPHEUS_LOCAL_PG_URL:dbUrl,
  MORPHEUS_STUDIO_DB_URL:dbUrl,MORPHEUS_STORY_DB_URL:dbUrl,MORPHEUS_RUNTIME_DB_URL:dbUrl,
  MORPHEUS_VAULT_MASTER_KEY:randomBytes(32).toString('hex')};
const server=spawn(process.execPath,['studio/server.mjs'],{env,windowsHide:true,stdio:['ignore','pipe','pipe']});
let ready=false;server.stdout.on('data',b=>{if(String(b).includes('"studio":"listening"')) ready=true;});server.stderr.resume();
let projectId, sourceId, cli, enrolled=false, insertedCredential=false;
async function http(method,route,body) {
  const r=await fetch(base+route,{method,headers:{'content-type':'application/json'},
    ...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(10000)});
  const data=await r.json();
  if (!r.ok) throw new Error(method+' '+route+' HTTP '+r.status+' '+(data.error?.code ?? (typeof data.error==='string'?data.error:'unknown')));
  return data;
}
try {
  for(let i=0;i<130 && !ready;++i) {if(server.exitCode!==null)throw new Error('Studio exited before listening');await delay(90);}
  if(!ready) throw new Error('Studio did not start');
  ({project_id:projectId}=await http('POST','/studio-api/projects',{name:'Outside-agent canary '+randomUUID()}));
  record.projectId=projectId;
  ({sourceId}=await http('POST','/studio-api/v2/projects/'+projectId+'/story/intake',{text:source,fileName:'short-scene.txt'}));
  if (!sourceId) throw new Error('Intake did not return the admitted source');
  const proposalId='draft_'+randomUUID();record.proposalId=proposalId;
  const operations=['story.comprehend','story.readComprehension','story.adoptComprehension'];
  const runtime=path.dirname(createRequire(import.meta.url).resolve('@morpheus/runtime/package.json'));
  cli=spawn(process.execPath,[path.join(runtime,'src/hosts/stdio.mjs')],{windowsHide:true,
    env:{...cleanEnv,MORPHEUS_PROJECT_ID:projectId,MORPHEUS_RUNTIME_URL:base,MORPHEUS_SCOPED_TOOLS:operations.join(',')},
    stdio:['pipe','pipe','pipe']});
  cli.stderr.resume();
  const lines=createInterface({input:cli.stdout})[Symbol.asyncIterator]();
  const host={async handleRpcMessage(msg) {
    cli.stdin.write(JSON.stringify(msg)+'\n');
    const {value,done}=await lines.next();
    if(done)throw new Error('External MCP process exited');
    const r=JSON.parse(value);
    if(r.id!==msg.id || r.error) throw new Error('MCP request failed '+(r.error?.message ?? 'out of order'));
    return r;
  }};
  const dark=await host.handleRpcMessage({jsonrpc:'2.0',id:0,method:'tools/call',
    params:{name:'story.comprehend',arguments:{projectId,payload:{sourceId,proposalId}}}});
  record.darkRefusal=dark.result.structuredContent.error?.code;
  if(record.darkRefusal!=='story_two_step_disabled')throw new Error('Unenrolled project did not hold its Story operation');
  if(live) {
    const current=await http('GET','/studio-api/v2/connections');
    if(current.connections.some(c=>c.provider==='anthropic_api_key' && (c.connected || c.status==='connected'))) {
      throw new Error('Disposable account already has a provider connection; existing credentials preserved');
    }
    await http('PUT','/studio-api/v2/connections',{provider:'anthropic_api_key',secret:process.env.ANTHROPIC_API_KEY,label:'Isolated canary'});
    insertedCredential=true;
    await setLocalStoryPolicy(dbUrl,{projectId,ownerAuthId,enabled:true});enrolled=true;
    await exerciseColdOperator({host,scope:{projectId,sourceId},proposalId,record,receiptPath,
      openai:process.env.OPENAI_API_KEY || process.env.OPENAI_API});
    const draft=await inspector.getComprehensionProposal({projectId,ownerAuthId,proposalId});
    const pts=draft?.result?.timePoints ?? [];
    record.observed={status:draft?.status,coverage:draft?.result?.coverage,points:pts.length,storyCostEstimateUsd:draft?.result?.totalCostUsd};
    const attempts=await inspector.sql`SELECT request->>'stage' AS stage,result->'receipt' AS receipt
      FROM story_private.comprehension_attempts WHERE proposal_id=${proposalId} ORDER BY attempt_number`;
    const [count]=await inspector.sql`SELECT count(*)::int AS points FROM story_private.time_points WHERE project_id=${projectId}`;
    record.observed.persistedTimePoints=count.points;
    record.storyCalls=attempts.map(({stage,receipt:r})=>({stage,model:r?.actualModel,permitId:r?.admissionReceiptId,
      requestId:r?.providerRequestId,status:r?.http_status,usage:r?.usage}));
    record.result=draft?.status==='adopted' && pts.length===draft.result.coverage.expected &&
      operations.every(op=>record.toolCalls.some(c=>c.tool===op && ['prepared','applied','unchanged'].includes(c.outcome))) &&
      attempts.length>=3 && record.storyCalls.every(c=>c.permitId && c.model==='claude-opus-5-5' && c.status===200)
      ? 'passed':'failed';
    if (record.reviewDelivered?.points!==pts.length || !pts.length || count.points!==pts.length) record.result='failed';
  } else {
    await setLocalStoryPolicy(dbUrl,{projectId,ownerAuthId,enabled:true});enrolled=true;
    record.result='offline_preflight_passed';
  }
} catch(e) {record.result='failed';record.failure=e.message.slice(0,240);}
finally {
  try {if(enrolled) await setLocalStoryPolicy(dbUrl,{projectId,ownerAuthId,enabled:false});record.closed=true;}
  catch {record.closed=false;record.result='failed';}
  try {if(insertedCredential) await http('DELETE','/studio-api/v2/connections/anthropic_api_key');record.temporaryCredentialRemoved=insertedCredential;}
  catch {record.temporaryCredentialRemoved=false;record.result='failed';}
  if(cli)cli.stdin.end();server.kill();await inspector.close();
  record.finishedAt=new Date().toISOString();
  await writeFile(receiptPath,JSON.stringify(record,null,2));
  console.log(JSON.stringify({result:record.result,failure:record.failure,observed:record.observed,closed:record.closed}));
  if(record.result==='failed')process.exitCode=1;
}
