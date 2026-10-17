import test from 'node:test';
import assert from 'node:assert/strict';
import {planIncrementalIngestion} from '../src/core/laya/incremental.js';

test('incremental 750-token investigators read latest graph and preserve every 15-token point',async()=>{
 const source={sourceId:'s',revision:'r1',
   text:Array.from({length:1601},(_,i)=>'word'+i).join(' ')};
 let revision=0;
 const reasons=[],revisions=[],contexts=[],windows=[]; let proposals=0;
 const result=await planIncrementalIngestion(source,{
   warmupTokens:10,cooldownTokens:10,checkpointTokens:750,spanTokens:250,
   getStandingGraph:async({reason})=>{
     reasons.push(reason);revision++;
     return Object.freeze({revision:'g'+revision});
   },
   extractCandidates:async({level,point,context,evidence,standingGraph})=>{
     if(level!==4)return [];
     if(point.ordinal===0||point.ordinal===51||point.ordinal===101){
       contexts.push({ordinal:point.ordinal,context:[context.token_start,context.token_end],
        evidence:[evidence.token_start,evidence.token_end],
        graph:standingGraph.revision});
       return [{level,kind:'character',label:'Ben',point_id:point.id,
         token_start:point.token_start,token_end:point.token_start+1}];
     }
     return [];
   },
   scoreCandidates:async({candidates})=>candidates.map(()=>0.51),
   reconcile:async({standingGraph,window,observations})=>{
     revisions.push(standingGraph.revision);
     windows.push([window.token_start,window.token_end,observations.length]);
     proposals++;
     return [{op:'needs_review',reason:'mock window review',
       evidence:[window.point_ids[0]]}];
   },
 });
 assert.deepEqual(reasons,['initial','before_reconciliation',
   'before_reconciliation','before_reconciliation']);
 assert.deepEqual(revisions,['g2','g3','g4']);
 assert.deepEqual(result.checkpoints.map(x=>x.through_token),[750,1500,1601]);
 assert.deepEqual(result.checkpoints.map(x=>x.standing_revision),revisions);
 assert.deepEqual(windows.map(x=>x.slice(0,2)),[[500,750],[1250,1500],[1351,1601]]);
 assert.equal(result.observations.length,3);
 assert.equal(result.points.length,107);
 assert.equal(result.proposals.length,3);
 assert.equal(result.canonical_writes,0);
 assert.equal(result.status,'proposals_only');
 assert.deepEqual(contexts[0].evidence,[0,15]);
 assert.deepEqual(contexts[0].context,[0,25]);
 assert.equal(contexts[1].graph,'g2');
 assert.equal(contexts[2].graph,'g3');
});

test('incremental pass blocks invalid model output before any graph write',async()=>{
 const source={sourceId:'s',revision:'1',text:'Ben arrived at the door'};
 await assert.rejects(planIncrementalIngestion(source,{
   getStandingGraph:async()=>({revision:'1'}),
   extractCandidates:async({level,point})=>level===4?
     [{level,kind:'character',label:'Ben',point_id:point.id,
       token_start:0,token_end:1}]:[],
   scoreCandidates:async({candidates})=>candidates.map(()=>2.0),
   reconcile:async()=>[],
 }),/laya_probability_invalid/);
});
