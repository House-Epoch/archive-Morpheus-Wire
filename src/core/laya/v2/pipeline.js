import { CONFIG,A1_TYPES,A2_TYPES,ALL_TYPES,requireThat,freezeDeep,digest } from './schema.js';
import {createExposure,scheduleCheckpoints,microContext,sourceWindow,verifyObservation} from './exposure.js';
import {microQuestions,macroQuestions,validateAnswers,interpretNoul} from './decisions.js';
import {coalesceBeats,progressionMetrics,recurringMotifCandidates,spatialTimeline} from './dynamics.js';

async function mapBounded(items,limit,fn){let cursor=0;const results=new Array(items.length);
 await Promise.all(Array.from({length:Math.min(limit,items.length)},async()=>{for(;;){const i=cursor++;if(i>=items.length)return;results[i]=await fn(items[i],i);}}));return results;}

export async function runPregraph({source,index,decide,recognizer,getGraph,investigate,
  compareNeighbors,semanticRefine=null,spatialEvents=[],zones=[],laneByPoint={},journal=null,adapterRevisions=null,concurrency=4,onProgress=()=>{},signal}={}){
 requireThat([decide,recognizer,getGraph,investigate,compareNeighbors].every(f=>typeof f==='function'),'V2_ADAPTER_REQUIRED');
 requireThat(typeof source.project_id==='string'&&source.project_id,'PROJECT_ID_REQUIRED');
 requireThat(Number.isSafeInteger(concurrency)&&concurrency>0&&concurrency<=16,'INVALID_CONCURRENCY');
 if(journal)requireThat(adapterRevisions&&['recognizer','investigator','beat','semantic'].every(k=>typeof adapterRevisions[k]==='string'&&adapterRevisions[k]),'ADAPTER_REVISIONS_REQUIRED');
 const producerFingerprint=digest({runtime:'master-v2-research-1',adapters:adapterRevisions??{},micro:microQuestions(),macro:macroQuestions()});
 const exposure=createExposure(source,index),schedule=scheduleCheckpoints(exposure,index),
  observations=[],flags=[],investigations=[],macros=[],pairs=[],graphReads=[];
 const eventsByPoint=new Map();for(const event of schedule){if(!eventsByPoint.has(event.through_point))eventsByPoint.set(event.through_point,[]);eventsByPoint.get(event.through_point).push(event);}
 const checkedGraph=async reason=>{const graph=await getGraph({reason});requireThat(graph.project_id===source.project_id&&Number.isSafeInteger(graph.revision),'GRAPH_SCOPE_OR_REVISION_INVALID');graphReads.push({reason,revision:graph.revision});return graph;};
 let graph=await checkedGraph('initial'),pending=[],batch=[];const review=new Map();
 const flush=async()=>{
  const output=await mapBounded(batch,concurrency,async slice=>{
    if(signal?.aborted)throw signal.reason??new Error('aborted');
    const input={exposure:exposure.fingerprint,point_id:slice.id,graph_revision:graph.revision,producer_fingerprint:producerFingerprint};
    const operation=async()=>{
      const context=microContext(source,index,slice),questions=microQuestions();
      const answers=validateAnswers(await decide({state:{instruction:'Classify TARGET only; BEFORE and AFTER are context, not observed facts.',...context},questions,max_len:1024,signal}),questions);
      const candidates=await recognizer({source,index,slice,context,graph,answers});requireThat(Array.isArray(candidates),'INVALID_RECOGNIZER_OUTPUT');
      const emitted=candidates.map(c=>{requireThat(ALL_TYPES.includes(c.node_type),'UNKNOWN_OBSERVATION_TYPE');
        const observed=verifyObservation(c,source,index,exposure);return {...observed,decision:answers[c.node_type]??null,status:'unreviewed_candidate'};});
      return {point_id:slice.id,answers,observations:emitted};
    };
    return journal?journal.once('micro:'+slice.id,input,operation):operation();
  });
  for(const result of output){flags.push({point_id:result.point_id,answers:result.answers});observations.push(...result.observations);pending.push(...result.observations);}
  const through=batch.at(-1);onProgress({stage:'A',points:flags.length,total:exposure.slices.length});
  for(const event of eventsByPoint.get(through.id)??[]){
    if(event.tier==='B'){
      graph=await checkedGraph(event.id);
      // Every pending observation gets its own source window. Do NOT keep only
      // the last 250 tokens of a 750-combined-token checkpoint and lose the rest.
      const evidence=pending.map(o=>({observation:o,window:sourceWindow(source,index,o.token_start,o.token_end,CONFIG.investigatorMaxTokens)}));
      const input={event,graph_revision:graph.revision,pending_ids:pending.map(o=>o.id),source:exposure.fingerprint,producer_fingerprint:producerFingerprint};
      const operation=()=>investigate({event,evidence,open_review:[...review.values()],graph,source,index,decide,signal});
      const result=journal?await journal.once('investigate:'+event.id,input,operation):await operation();
      requireThat(Array.isArray(result?.proposals)&&Array.isArray(result?.unresolved_ids),'INVESTIGATOR_RECEIPT_INVALID');
      investigations.push({event,graph_revision:graph.revision,evidence_count:evidence.length,...result});
      // Only explicitly acknowledged observations leave the queue. Unknown IDs
      // and failed model decisions remain available to the host semantic pass.
      const acknowledged=new Set(result.acknowledged_ids??[]);const ids=new Set(pending.map(o=>o.id));
      for(const id of acknowledged)requireThat(ids.has(id),'INVESTIGATOR_ACK_UNKNOWN');
      for(const id of result.unresolved_ids){const o=pending.find(o=>o.id===id)??review.get(id);requireThat(o,'INVESTIGATOR_UNRESOLVED_UNKNOWN');review.set(id,o);}
      for(const id of result.resolved_ids??[])review.delete(id);
      pending=pending.filter(o=>!acknowledged.has(o.id));
    }else{
      const window=sourceWindow(source,index,event.macro_start??Math.max(0,event.through_token-1000),event.through_token,1000),questions=macroQuestions();
      const answers=validateAnswers(await decide({state:{source:window.text},questions,max_len:2048,signal}),questions);
      macros.push({event,window:{token_start:window.token_start,token_end:window.token_end},answers,status:'enum_proposals'});
    }
  }
  batch=[];
 };
 for(const slice of exposure.slices){batch.push(slice);if(eventsByPoint.has(slice.id))await flush();}
 if(batch.length)await flush();
 // Beat scoring is a distinct operation over neighboring graph snapshots.
 for(let i=1;i<exposure.slices.length;i++){
  const from=exposure.slices[i-1],to=exposure.slices[i];
  const result=await compareNeighbors({from,to,observations,graph,decide,signal});
  pairs.push({from:from.id,to:to.id,scores:result.scores??{},hardBoundary:result.hardBoundary??false});
 }
 const beatResult=coalesceBeats(exposure.slices,pairs,{laneByPoint});
 const beatByPoint=Object.fromEntries(beatResult.beats.flatMap(b=>b.time_points.map(t=>[t,b.id])));
 const spatial=spatialTimeline(exposure.slices,spatialEvents,{zones,laneByPoint,beatByPoint});
 const metrics=progressionMetrics(exposure.slices,beatResult.beats,observations),motifs=recurringMotifCandidates(observations,beatResult.beats);
 const skeleton={version:CONFIG.version,producer_fingerprint:producerFingerprint,adapter_revisions:adapterRevisions??{},project_id:source.project_id,source_id:source.id,source_revision:source.revision,
   source_sha256:exposure.source_sha256,exposure,schedule,flags,observations,investigations,macro_classifications:macros,
   beats:beatResult,spatial,metrics,motif_candidates:motifs,unresolved_observations:[...new Map([...review.values(),...pending].map(o=>[o.id,o])).values()],graph_reads:graphReads,
   status:'pregraph_proposals',canonical_writes:0};
 let semantic={status:'awaiting_host_llm',required_role:'Tier D scoped semantic refinement',source_graph_revision:graph.revision,
   unresolved_count:skeleton.unresolved_observations.length};
 if(semanticRefine){semantic=await semanticRefine({skeleton,graph,scope:{max_digest_tokens:1000},signal});
   requireThat(semantic?.status==='semantic_proposals'&&Array.isArray(semantic.nodes),'INVALID_SEMANTIC_OUTPUT');}
 return freezeDeep({...skeleton,semantic});
}
