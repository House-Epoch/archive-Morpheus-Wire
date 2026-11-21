import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,readFileSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {createCallMeshOperatorLaunch,operatorArguments} from '../src/agent-host/callmesh-operator.mjs';

test('operator requires explicit private state and bounds commands and loopback binding',()=>{
 assert.throws(()=>createCallMeshOperatorLaunch({stateDir:'.',args:['serve','--port','4317']}),/absolute/);
 for(const args of [['serve','--port','0'],['serve','--port','65536'],['serve','--port','123','--host','0.0.0.0'],
  ['room','post','--room','r','--text','do work'],['room','create','--name','r','--member','agent=codex'],
  ['room','create','--name','r','--env','OPENAI_API_KEY=secret'],['doctor','--live']])assert.throws(()=>operatorArguments(args));
 assert.deepEqual(operatorArguments(['serve','--port','4317']),['serve','--host','127.0.0.1','--port','4317']);
});

test('launch verifies pinned vendor, supplies bundled dependency and removes inherited authority',()=>{
 const stateDir=mkdtempSync(path.join(os.tmpdir(),'callmesh-operator-env-'));
 const launch=createCallMeshOperatorLaunch({stateDir,args:['room','list','--json'],inheritedEnv:{
  SystemRoot:process.env.SystemRoot,WINDIR:process.env.WINDIR,OPENAI_API_KEY:'synthetic-secret',ANTHROPIC_API_KEY:'synthetic-secret',
  CALLMESH_TOKEN:'synthetic-token',CALLMESH_STATE_DIR:'elsewhere',NODE_OPTIONS:'--import outside',NODE_PATH:'outside',
  HOME:'real-home',PATH:'outside-provider-binaries',HTTPS_PROXY:'outside'}});
 assert.equal(launch.options.env.CALLMESH_STATE_DIR,stateDir);
 assert.equal(launch.options.env.CALLMESH_FORBID_DEFAULT_STATE,'1');
 assert.ok(launch.options.env.HOME.startsWith(stateDir+path.sep));
 assert.equal(launch.options.env.PATH,path.dirname(process.execPath));
 for(const key of ['OPENAI_API_KEY','ANTHROPIC_API_KEY','CALLMESH_TOKEN','NODE_OPTIONS','HTTPS_PROXY'])assert.equal(launch.options.env[key],undefined,key);
 assert.ok(launch.options.env.NODE_PATH.endsWith(path.join('vendor','callmesh','vendor_deps')));
 assert.match(launch.provenance.artifactSha256,/^[a-f0-9]{64}$/);
 const cli=spawnSync(launch.executable,launch.args,{...launch.options,stdio:'pipe',encoding:'utf8',timeout:10000});
 assert.equal(cli.status,0,cli.stderr);
 assert.deepEqual(JSON.parse(cli.stdout),[]);
});

test('preload refuses external outbound TCP and wildcard listen before connection or bind',()=>{
 const guard=path.resolve('src/agent-host/callmesh-loopback-only.cjs');
 for(const script of ["require('node:net').connect({host:'outside.invalid',port:443})", "require('node:net').createServer().listen(0,'0.0.0.0')"]){
  const child=spawnSync(process.execPath,['--require',guard,'-e',`try { ${script}; process.exitCode=1 } catch(error) {process.exitCode=error.code==='callmesh_loopback_only'?0:2}`],{windowsHide:true,encoding:'utf8',timeout:5000});
  assert.equal(child.status,0,child.stderr);
 }
});

test('operator bin and public export target files included by assembly src allowlist',()=>{
 const pkg=JSON.parse(readFileSync('package.json','utf8'));
 assert.equal(pkg.bin['morpheus-callmesh'],'./src/agent-host/callmesh-operator.mjs');
 assert.equal(pkg.exports['./agent-host/callmesh-operator'],'./src/agent-host/callmesh-operator.mjs');
 for(const file of [pkg.bin['morpheus-callmesh'],'./src/agent-host/callmesh-loopback-only.cjs'])assert.ok(readFileSync(file).length>0);
 assert.match(readFileSync('scripts/assemble_release.py','utf8'),/"morpheus-runtime": \("src",/);
});
