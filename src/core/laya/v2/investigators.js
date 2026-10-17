import {CONFIG,requireThat,freezeDeep,digest} from './schema.js';
import {sourceWindow} from './exposure.js';
import {validateAnswers,interpretNoul} from './decisions.js';

const IDENTITY_TYPES=new Set(['characters','locations','props','factions']);
// Every decision is a provisional edge. This module cannot commit or repoint canon.
export async function investigateIdentity({observation,candidates,source,index,graph,decide,signal}={}){
 requireThat(IDENTITY_TYPES.has(observation?.node_type)&&Array.isArray(candidates)&&typeof decide==='function','IDENTITY_INPUT_INVALID');
 requireThat(graph?.project_id===source.project_id&&Number.isSafeInteger(graph.revision),'IDENTITY_GRAPH_SCOPE_INVALID');
 const eligible=candidates.filter(n=>n.node_type===observation.node_type);
 requireThat(observation.source_id===source.id&&observation.source_revision===source.revision,'IDENTITY_SOURCE_MISMATCH');
 const context=sourceWindow(source,index,observation.token_start,observation.token_end,CONFIG.investigatorMaxTokens);
 requireThat(observation.text===context.evidence.text,'IDENTITY_TEXT_MISMATCH');
 const proposals=[];
 for(const candidate of eligible){
  const canonical=graph.nodes.find(n=>n.id===candidate.id&&n.meta?.revision===candidate.meta?.revision);
  requireThat(canonical&&digest(canonical)===digest(candidate),'IDENTITY_CANDIDATE_NOT_IN_SNAPSHOT');
  const questions={same_identity:{type:'noul',instructions:'Does this exact source occurrence denote this candidate entity, rather than another entity with the same name?',criteria:{true:'Source evidence links the occurrence to the candidate identity.',false:'The occurrence is a different entity, or evidence does not establish identity.'}}};
  const state={source:context.text,occurrence:{text:observation.text,span:[observation.token_start,observation.token_end]},candidate:{id:candidate.id,name:candidate.canonical_name,aliases:candidate.aliases,summary:candidate.summary},instruction:'The same words are not sufficient evidence. A father and son can share a surname.'};
  const answer=validateAnswers(await decide({state,questions,max_len:2048,signal}),questions);
  const decision=interpretNoul(answer.same_identity.noul);
  proposals.push({id:'identity_'+digest([observation.id,candidate.id,graph.revision]).slice(0,20),operation:'identity_comparison',observation_id:observation.id,candidate_id:candidate.id,
   graph_revision:graph.revision,candidate_revision:candidate.meta.revision,source_id:source.id,source_revision:source.revision,source_window:[context.token_start,context.token_end],
   evidence_span:[observation.token_start,observation.token_end],decision,canonical_write_eligible:false});
 }
 const yes=proposals.filter(p=>p.decision.proposed==='yes'),unknown=proposals.some(p=>p.decision.proposed==='null');
 return freezeDeep({proposals,status:'identity_proposals_only',unresolved:yes.length!==1||unknown});
}

export async function investigateSpeechJoin({from,to,source,index,decide,signal}={}){
 requireThat(typeof decide==='function'&&from?.node_type==='dialogue'&&to?.node_type==='dialogue','SPEECH_JOIN_INPUT_INVALID');
 requireThat(from.source_id===source.id&&to.source_id===source.id&&from.source_revision===source.revision&&to.source_revision===source.revision,'SPEECH_JOIN_SCOPE_INVALID');
 // Evidence is always source-relative; offsets/words from another revision are invalid.
 for(const fragment of [from,to]){const exact=source.text.slice(index.tokens[fragment.token_start]?.start,index.tokens[fragment.token_end-1]?.end);requireThat(exact===fragment.text,'SPEECH_JOIN_TEXT_MISMATCH');}
 const a=Math.min(from.token_start,to.token_start),b=Math.max(from.token_end,to.token_end);
 if(b-a>CONFIG.dialogueWindowTokens)return freezeDeep({same_utterance:null,status:'needs_larger_source_review',canonical_write_eligible:false});
 const context=sourceWindow(source,index,a,b,CONFIG.dialogueWindowTokens);
 const questions={same_line:{type:'noul',instructions:'Are A and B parts of one uninterrupted spoken line at this exact source occurrence, with no intervening speaker change or action break?',criteria:{true:'A and B continue one speech. Formatting wrap alone does not break it.',false:'Distinct speech occurrences, speaker change, action interruption, or insufficient evidence.'}}};
 const answers=validateAnswers(await decide({state:{source:context.text,A:{text:from.text,span:[from.token_start,from.token_end]},B:{text:to.text,span:[to.token_start,to.token_end]}},questions,max_len:2048,signal}),questions);
 const decision=interpretNoul(answers.same_line.noul);
 return freezeDeep({same_utterance:decision.proposed==='yes'?true:decision.proposed==='no'?false:null,decision,source_window:[context.token_start,context.token_end],evidence_spans:[[from.token_start,from.token_end],[to.token_start,to.token_end]],canonical_write_eligible:false});
}

export async function scoreBeatLevel({level,before,after,decide,signal}={}){
 requireThat(Object.hasOwn(CONFIG.weights,level)&&typeof decide==='function','BEAT_LEVEL_INPUT_INVALID');
 if(before==null||after==null)return freezeDeep({level,score:null,status:'insufficient_evidence'});
 const questions={continuity:{type:'score',instructions:'How continuously do these neighboring source-grounded observations continue the same beat at the specified level?',criteria:['A definite break into different content or action.','Mostly different, with only weak continuity.','Ambiguous or mixed continuity.','Mostly the same ongoing content or action.','Clearly the same ongoing content or action.']}};
 const a=validateAnswers(await decide({state:{level,before,after},questions,max_len:2048,signal}),questions);
 return freezeDeep({level,score:a.continuity.score/4,raw_ordinal:a.continuity.score,calibrated:false,status:'score_proposal',canonical_write_eligible:false});
}
