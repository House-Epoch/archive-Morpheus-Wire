import { CONFIG, SPATIAL_PRIMITIVES, requireThat, clone, freezeDeep } from './schema.js';

export function continuityScore(scores,{hardBoundary=false}={}) {
  if(hardBoundary)return freezeDeep({decision:'split',score:0,known_weight:1,missing_levels:[],hard_boundary:true});
  let weighted=0,known=0;const missing=[];
  for(const [level,weight] of Object.entries(CONFIG.weights)){
    const p=scores[level];if(p===null||p===undefined){missing.push(level);continue;}
    requireThat(typeof p==='number'&&Number.isFinite(p)&&p>=0&&p<=1,'INVALID_CONTINUITY_SCORE',{level});weighted+=p*weight;known+=weight;
  }
  weighted=+weighted.toFixed(12);known=+known.toFixed(12);
  const upper=Math.min(1,weighted+1-known),decision=weighted>=CONFIG.beatThreshold?'merge':upper<CONFIG.beatThreshold?'split':'unresolved';
  return freezeDeep({decision,score:+weighted.toFixed(8),possible_upper:+upper.toFixed(8),known_weight:+known.toFixed(8),missing_levels:missing});
}
export function coalesceBeats(slices,pairs,{laneByPoint={}}={}) {
  const byPair=new Map(pairs.map(p=>[p.from+'|'+p.to,p]));let current=null;const beats=[],decisions=[];
  for(let i=0;i<slices.length;i++){
    const s=slices[i],lane=laneByPoint[s.id]??'main_present';
    let result=null;
    if(i){const p=byPair.get(slices[i-1].id+'|'+s.id);result=continuityScore(p?.scores??{},
      {hardBoundary:!!p?.hardBoundary || lane !== (laneByPoint[slices[i-1].id]??'main_present')});decisions.push({from:slices[i-1].id,to:s.id,...result});}
    if(!current||result?.decision!=='merge'){
      current={id:'B'+(beats.length+1),time_points:[],continuity_score:result?.score??1,story_time_id:lane};beats.push(current);
    }
    current.time_points.push(s.id);
  }
  return freezeDeep({beats,decisions,unresolved_boundaries:decisions.filter(x=>x.decision==='unresolved')});
}
export function progressionMetrics(slices,beats,observations) {
  const dialogue=new Set(),action=new Set();
  for(const o of observations){const set=o.node_type==='dialogue'?dialogue:o.node_type==='movement'?action:null;
    if(set)for(let i=o.token_start;i<o.token_end;i++)set.add(i);}
  return freezeDeep({avg_tokens_per_beat:beats.length?slices.reduce((n,s)=>n+s.token_end-s.token_start,0)/beats.length:0,
    action_to_dialogue_ratio:dialogue.size?action.size/dialogue.size:null,
    dialogue_token_count:dialogue.size,action_token_count:action.size,
    pending:dialogue.size?[]:['ACTION_DIALOGUE_RATIO_UNDEFINED_WITH_ZERO_DIALOGUE'],
    pacing_enum:null}); // Classification of pacing remains a typed Tier C decision.
}
export function recurringMotifCandidates(observations,beats) {
  const pointToBeat=new Map(beats.flatMap(b=>b.time_points.map(t=>[t,b.id]))),hits=new Map();
  for(const o of observations){if(!['props','color','sound'].includes(o.node_type))continue;
    const key=o.entity_id??o.text,beat=pointToBeat.get(o.point_id);if(!beat)continue;
    if(!hits.has(key))hits.set(key,new Set());hits.get(key).add(beat);
  }
  return [...hits].filter(([,bs])=>bs.size>=CONFIG.motifBeatMinimum).map(([element,bs])=>({element,appearance_beats:[...bs],status:'motif_candidate',symbolic_meaning:null}));
}

export function spatialTimeline(slices,events,{zones=[],laneByPoint={},beatByPoint={}}={}) {
  const zoneSet=new Set(zones.map(z=>z.id)),pointOrder=new Map(slices.map((s,i)=>[s.id,i]));
  for(const e of events){requireThat(pointOrder.has(e.point_id),'SPATIAL_TIME_UNKNOWN');requireThat(SPATIAL_PRIMITIVES.includes(e.relation),'UNKNOWN_SPATIAL_PRIMITIVE');
    requireThat(typeof e.entity_id==='string'&&e.entity_id&&typeof e.id==='string','INVALID_SPATIAL_EVENT');
    if(e.zone_id!==null&&e.zone_id!==undefined)requireThat(zoneSet.has(e.zone_id),'SPATIAL_ZONE_UNKNOWN');
    requireThat(Array.isArray(e.evidence)&&e.evidence.length,'SPATIAL_EVIDENCE_REQUIRED');}
  requireThat(new Set(events.map(e=>e.id)).size===events.length,'SPATIAL_EVENT_DUPLICATE');
  const state=new Map(),snapshots=[],actions=[],issues=[];
  for(const s of slices){
    const lane=laneByPoint[s.id]??'main_present';
    const touched=new Set();
    for(const e of events.filter(e=>e.point_id===s.id)){
      const key=lane+'\0'+e.entity_id,prev=state.get(key);touched.add(key);
      if(['ENTER','AT_ANCHOR'].includes(e.relation)){
        requireThat(e.zone_id,'ANCHOR_REQUIRES_ZONE');
        state.set(key,{entityId:e.entity_id,entityType:e.entity_type??'character',currentZoneId:e.zone_id,
          relation:e.relation,targetId:e.target_id??null,proximity:e.proximity??null,orientation:e.orientation??null,origin:e.point_id});
      }else if(['EXIT','MOVE_TOWARD','MOVE_AWAY'].includes(e.relation)){
        state.delete(key); // A move stops prior inertia; a target is not arrival.
        actions.push({time_point:s.id,lane,entity_id:e.entity_id,relation:e.relation,from_zone:prev?.currentZoneId??null,to_zone:e.zone_id??null,evidence:e.evidence});
        if(e.relation!=='EXIT')issues.push({code:'IN_TRANSIT_UNTIL_OBSERVED_ARRIVAL',point_id:s.id,entity_id:e.entity_id});
      }else{
        actions.push({time_point:s.id,lane,entity_id:e.entity_id,relation:e.relation,target_id:e.target_id??e.zone_id??null,evidence:e.evidence});
      }
    }
    const current=[...state.entries()].filter(([k])=>k.startsWith(lane+'\0'));
    const locationIds=[...new Set(current.map(([,v])=>zones.find(z=>z.id===v.currentZoneId)?.location_id).filter(Boolean))];
    snapshots.push({timePointId:s.id,beatId:beatByPoint[s.id]??null,activeLocationId:locationIds.length===1?locationIds[0]:null,
      occupants:current.map(([k,v])=>({entityId:v.entityId,entityType:v.entityType,currentZoneId:v.currentZoneId,
        relation:v.relation,targetId:v.targetId,proximity:v.proximity,orientation:v.orientation,isInferredByInertia:!touched.has(k)}))});
    for(const [,v] of current)issues.push({code:'SPATIAL_EVIDENCE_POINTER',point_id:s.id,entity_id:v.entityId,evidence_point:v.origin,lane});
    if(locationIds.length!==1&&current.length)issues.push({code:'ACTIVE_LOCATION_UNRESOLVED',point_id:s.id});
  }
  return freezeDeep({snapshots,actions,issues});
}
export function applyCustodyTransfers(initial,transfers) {
  const state=new Map(Object.entries(initial)),history=[];
  for(const t of transfers){requireThat(typeof t.prop_id==='string'&&typeof t.beat_id==='string'&&(t.holder_id===null||typeof t.holder_id==='string'&&t.holder_id.length>0),'INVALID_CUSTODY_TRANSFER');
    requireThat((state.get(t.prop_id)??null)===t.expected_holder_id,'CUSTODY_CONFLICT',{prop_id:t.prop_id});
    state.set(t.prop_id,t.holder_id);history.push(clone(t));}
  return freezeDeep({owners:Object.fromEntries(state),history});
}
export function compileSpatialBridge({space,locations,props=[],timeline,beats}) {
  requireThat(space?.node_type==='space'&&Array.isArray(locations)&&Array.isArray(beats),'INVALID_SPATIAL_BRIDGE');
  const rule=space.payload.ground_plane_rule;
  requireThat(rule?.road_flush_px===1&&rule?.water_flush_px===0&&rule?.road_geometry==='right_angle_or_wide_spline','GROUND_RULE_CONFLICT');
  return freezeDeep({
    stage_input:{space_id:space.id,topology_graph:clone(space.payload.topology_graph??{zones:[],portals:[]}),ground_plane_rule:clone(rule),
      locations:locations.map(n=>({id:n.id,sub_zones:clone(n.payload.sub_zones??[])})),props:props.map(n=>({id:n.id,custody_timeline:clone(n.payload.custody_timeline??[])}))},
    act_input:{beats:clone(beats),spatial_timeline:clone(timeline.snapshots),movements:clone(timeline.actions)},
    status:'compiler_input_only',native_stage_dsl_verified:false,native_act_dsl_verified:false,
    unresolved:['WORLD_UNITS_PER_PIXEL','NATIVE_SPATIALLANG_COMPILER_CONTRACT'],
  });
}
