#!/usr/bin/env node
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {mkdirSync,existsSync,lstatSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {verifyPinnedCallMeshVendor} from './callmesh-adapter.mjs';

const guard=fileURLToPath(new URL('./callmesh-loopback-only.cjs',import.meta.url));
const fail=(message)=>Object.assign(new Error(message),{code:'invalid_callmesh_operator_input'});
const help='morpheus-callmesh --state-dir <absolute-folder> serve --port <1..65535> | room <create|list|show|read|verify> [flags]';

// Deliberately bounded local operations. Creation has no members, credentials,
// prompts or deliveries. The vendor daemon exposes its normal loopback surface.
export function operatorArguments(args){
 if(!Array.isArray(args)||args.some(value=>typeof value!=='string')) throw fail(help);
 if(args[0]==='serve'){
  if(args.length!==3||args[1]!=='--port'||!/^[1-9]\d*$/.test(args[2])) throw fail(help);
  const port=Number(args[2]);
  if(!Number.isSafeInteger(port)||port>65535)throw fail('Invalid loopback port');
  return ['serve','--host','127.0.0.1','--port',String(port)];
 }
 if(args[0]!=='room'||!['create','list','show','read','verify'].includes(args[1])) throw fail(help);
 const sub=args[1];
 const allowed={create:{name:'text',topic:'text',json:'switch'},list:{all:'switch',json:'switch'},
  show:{room:'text',json:'switch'},read:{room:'text',since:'integer',limit:'integer',json:'switch'},verify:{room:'text',json:'switch'}}[sub];
 const seen=new Set();
 for(let i=2;i<args.length;i++){
  const flag=args[i].startsWith('--')?args[i].slice(2):'';
  const kind=Object.hasOwn(allowed,flag)?allowed[flag]:null;
  if(!kind||seen.has(flag))throw fail('Unsupported or repeated operator flag: '+args[i]);
  seen.add(flag);
  if(kind==='switch')continue;
  const value=args[++i];
  if(!value||value.startsWith('--')||(kind==='integer'&&!/^\d+$/.test(value)))throw fail('Invalid --'+flag);
 }
 if(sub==='create'&&!seen.has('name'))throw fail('Room creation needs --name');
 if(['show','read','verify'].includes(sub)&&!seen.has('room'))throw fail('Room operation needs --room');
 return args;
}

/** Produces an isolated, verified local CLI launch; never inherits provider secrets or normal user home. */
export function createCallMeshOperatorLaunch({stateDir,args,execPath=process.execPath,inheritedEnv=process.env}={}){
 const argv=operatorArguments(args);
 if(typeof stateDir!=='string'||!path.isAbsolute(stateDir)||path.resolve(stateDir)===path.parse(stateDir).root)throw fail('An explicit absolute non-root state directory is required');
 const root=path.resolve(stateDir);
 if(existsSync(root)&&lstatSync(root).isSymbolicLink())throw fail('Operator state directory must not be a symlink');
 const vendor=verifyPinnedCallMeshVendor();
 const nodePath=path.join(vendor.vendorDir,'vendor_deps');
 if(!existsSync(path.join(nodePath,'smol-toml','package.json')))throw fail('Verified bundled smol-toml dependency is unavailable');
 const home=path.join(root,'operator-home'),tmp=path.join(root,'operator-tmp');
 for(const folder of [root,home,tmp])mkdirSync(folder,{recursive:true});
 const env={
  PATH:path.dirname(execPath),
  HOME:home,USERPROFILE:home,APPDATA:path.join(home,'AppData','Roaming'),LOCALAPPDATA:path.join(home,'AppData','Local'),
  XDG_CONFIG_HOME:path.join(home,'config'),XDG_DATA_HOME:path.join(home,'data'),XDG_CACHE_HOME:path.join(home,'cache'),
  TEMP:tmp,TMP:tmp,NODE_ENV:'production',NODE_PATH:nodePath,CALLMESH_STATE_DIR:root,CALLMESH_FORBID_DEFAULT_STATE:'1',
 };
 // These operating-system paths are needed by Windows itself. No other parent
 // environment entry, NODE_OPTIONS, provider key, proxy or CallMesh setting crosses.
 for(const key of ['SystemRoot','WINDIR'])if(typeof inheritedEnv[key]==='string')env[key]=inheritedEnv[key];
 return {executable:execPath,args:['--require',guard,path.join(vendor.vendorDir,'dist','cli','index.js'),...argv],
  options:{cwd:root,env,windowsHide:true,stdio:'inherit'},
  provenance:{vendorDir:vendor.vendorDir,artifactSha256:vendor.artifactSha256,sourceRevision:vendor.sourceRevision,loopbackOnly:true,stateDir:root}};
}

export function startCallMeshOperator(options){
 const launch=createCallMeshOperatorLaunch(options);
 const child=spawn(launch.executable,launch.args,launch.options);
 return {child,provenance:launch.provenance};
}

export async function runCallMeshOperator(argv=process.argv.slice(2)){
 if(argv[0]!=='--state-dir'||!argv[1])throw fail(help);
 const {child}=startCallMeshOperator({stateDir:argv[1],args:argv.slice(2)});
 const forward=signal=>{if(child.exitCode===null)child.kill(signal);};
 const stopInt=()=>forward('SIGINT'),stopTerm=()=>forward('SIGTERM');
 process.on('SIGINT',stopInt);process.on('SIGTERM',stopTerm);
 try{const [code,signal]=await once(child,'exit');return code??(signal?1:0);}
 finally{process.off('SIGINT',stopInt);process.off('SIGTERM',stopTerm);}
}

if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 try{process.exitCode=await runCallMeshOperator();}
 catch(error){console.error(error.code??'callmesh_operator_failed',error.message);process.exitCode=1;}
}
