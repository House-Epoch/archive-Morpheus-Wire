import { LEVELS, validateObservation, validateCandidate } from './contracts.js';
import { classifyKind } from './taxonomy.js';
import { exposureEvidence, investigatorWindows } from './context.js';

// Experimental incremental alternative to pipeline.js. It observes one point
// at a time and reconciles a bounded, source-backed window at each checkpoint.
// It NEVER writes canon. Graph snapshots come only from the authorized reader.
export async function planIncrementalIngestion(source, {
  extractCandidates, scoreCandidates, reconcile, getStandingGraph,
  width = 15, warmupTokens = 0, cooldownTokens = 0,
  checkpointTokens = 750, spanTokens = 250, signal,
} = {}) {
  if (![extractCandidates,scoreCandidates,reconcile,getStandingGraph]
      .every(f => typeof f === 'function')) throw Error('incremental_adapters_required');
  const enriched=exposureEvidence(source,{width,warmupTokens,cooldownTokens});
  const points=enriched.map(p=>p.point);
  const windows=investigatorWindows(points,{checkpointTokens,spanTokens});
  const observations=[],proposals=[],checkpoints=[];
  let latest=await getStandingGraph({source,reason:'initial',signal});
  if (!latest || typeof latest !== 'object') throw Error('standing_graph_invalid');
  let windowIndex=0;
  for(const exposed of enriched) {
    if(signal?.aborted) throw signal.reason||Error('aborted');
    const {point,context,evidence}=exposed;
    const perLevel=await Promise.all(LEVELS.map(async(level)=>{
      const raw=await extractCandidates({level,point,context,evidence,
        standingGraph:latest,signal});
      if(!Array.isArray(raw)) throw Error('incremental_extractor_invalid');
      const candidates=raw.map(value=>{
        if(value.level!==level)throw Error('incremental_level_invalid');
        return validateObservation(value,point);
      });
      const scores=await scoreCandidates({level,point,context,evidence,
        candidates,standingGraph:latest,signal});
      if(!Array.isArray(scores)||scores.length!==candidates.length)
        throw Error('incremental_scores_invalid');
      return candidates.map((c,i)=>{
        const probability=scores[i];
        if(typeof probability!=='number'||!Number.isFinite(probability)||
          probability<0||probability>1)throw Error('laya_probability_invalid');
        return Object.freeze({...c,classification:classifyKind(level,c.kind),
          decision_probability:probability,status:'unreviewed_candidate'});
      });
    }));
    for(const found of perLevel)observations.push(...found);
    while(windowIndex<windows.length &&
          windows[windowIndex].through_token<=point.token_end) {
      const window=windows[windowIndex++];
      // Agent corrections committed elsewhere between checkpoints become visible
      // here. The experiment has no write adapter and cannot override canon.
      latest=await getStandingGraph({
        source,reason:'before_reconciliation',window,signal});
      if(!latest||typeof latest!=='object')throw Error('standing_graph_invalid');
      const inWindow=observations.filter(o=>o.token_start<window.token_end&&
        o.token_end>window.token_start);
      const values=await reconcile({standingGraph:latest,window,
        observations:inWindow,signal});
      if(!Array.isArray(values))throw Error('incremental_reconcile_invalid');
      const accepted=values.map(validateCandidate);
      proposals.push(...accepted);
      checkpoints.push(Object.freeze({through_token:window.through_token,
        source_token_span:[window.token_start,window.token_end],
        standing_revision:latest.revision??null,
        observation_count:inWindow.length,proposal_count:accepted.length}));
    }
  }
  return Object.freeze({
    source:{id:source.sourceId,revision:source.revision},
    points,observations,proposals,checkpoints,status:'proposals_only',
    canonical_writes:0,
  });
}
