import specification from './specification.json' with { type: 'json' };
import { createHash } from 'node:crypto';

export const SPECIFICATION = Object.freeze(specification);
export const LEVELS = Object.freeze(['L1', 'L2', 'L3', 'L4', 'L5', 'L6']);
export const TYPES = Object.freeze(Object.fromEntries(specification.rows.map(r => [r.node_type, Object.freeze(r)])));
export const ALL_TYPES = Object.freeze(Object.keys(TYPES));
export const CONFIG = Object.freeze({
  version: 'storyatom-master-v2.0', coreTokens: 25, warmupTokens: 10, cooldownTokens: 10,
  horizontalCombinedTokens: 750, investigatorMinTokens: 100, investigatorMaxTokens: 250,
  dialogueWindowTokens: 500, macroSourceTokens: 1000, semanticDigestTokens: 1000,
  weights: Object.freeze({ L6: .40, L5: .22, L4: .20, L3: .10, L2: .05, L1: .03 }),
  beatThreshold: .70, motifBeatMinimum: 3,
});
export const SPATIAL_PRIMITIVES = Object.freeze([
  'ENTER', 'EXIT', 'AT_ANCHOR', 'MOVE_TOWARD', 'MOVE_AWAY', 'ON_SURFACE', 'INSIDE_CONTAINER', 'ADJACENT_TO',
]);
export const A1_TYPES = Object.freeze(['characters', 'locations', 'props', 'dialogue', 'movement']);
export const A2_TYPES = Object.freeze(['sound', 'wardrobe', 'color', 'ambience', 'camera', 'factions', 'story_time']);
export const MACRO_ENUMS = Object.freeze({
  genre: ['noir','sci_fi','thriller','comedy','drama','fantasy','horror','action','mystery','western'],
  space: ['contained','local','regional','global','cosmic'],
  era: ['ancient','medieval','industrial','mid_20th','contemporary','near_future','far_future','timeless'],
  tone: ['gritty','satirical','suspenseful','melancholic','mythic','naturalistic','surreal'],
  narrator: ['first_person','third_limited','third_omniscient','objective_cinematic'],
  perspective: ['background','unknowing','knowing','subjective'],
  media_style: ['live_action_cinema','3d_animation','2d_anime','comic_graphic','stage_blocking'],
});

export class ContractError extends Error {
  constructor(code, details = {}) { super(code); this.name = 'ContractError'; this.code = code; this.details = details; }
}
export function requireThat(condition, code, details) { if (!condition) throw new ContractError(code, details); }
export function canonicalJSON(value) {
  if (value === null || typeof value !== 'object') {
    requireThat(value !== undefined && !(typeof value === 'number' && !Number.isFinite(value)), 'NON_JSON_VALUE');
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) return '[' + value.map(canonicalJSON).join(',') + ']';
  return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + canonicalJSON(value[k])).join(',') + '}';
}
export function digest(value) { return createHash('sha256').update(typeof value === 'string' ? value : canonicalJSON(value)).digest('hex'); }
export function clone(value) { return structuredClone(value); }
export function freezeDeep(value) {
  if (value && typeof value === 'object' && !Object.isFrozen(value)) {
    for (const child of Object.values(value)) freezeDeep(child);
    Object.freeze(value);
  }
  return value;
}

// Field names and enums mirror the supplied document. No older singular-name
// taxonomy is accepted by this version. Skeletons may omit payload fields; a
// complete node may not. Unknown fields are rejected rather than adapted.
const str = 'string', num = 'number', ratio = { number: [0, 1] }, strings = [str];
const union = (...types) => ({ union: types });
const en = (...values) => ({ enum: values });
export const PAYLOADS = freezeDeep({
  time: { slices: [{id:str,token_start:'integer',token_end:'integer',warmup_start:'integer',cooldown_end:'integer',raw_text:str}],
    beats: [{id:str,time_points:strings,continuity_score:ratio,story_time_id:union(str,null)}] },
  space: { scale_enum:en(...MACRO_ENUMS.space), ground_plane_rule:{road_flush_px:{literal:1},water_flush_px:{literal:0},road_geometry:{literal:'right_angle_or_wide_spline'}},
    topology_graph:{zones:['object'],portals:['object']}, spatial_timeline:['object'] },
  genre:{primary_genre:en(...MACRO_ENUMS.genre),sub_genres:strings,conventions:strings},
  theme:{central_thesis:str,core_tension:{pole_a:str,pole_b:str},thematic_question:str},
  setting:{macro_region:str,geography_climate:str,architectural_vernacular:str},
  era:{period_enum:en(...MACRO_ENUMS.era),year_or_epoch:str,tech_ceiling:str},
  principles:{immutable_laws:strings,forbidden_contradictions:strings,world_logic_rules:str},
  tone:{register_enum:en(...MACRO_ENUMS.tone),humor_gravity_ratio:ratio},
  story_time:{lane_type:en('main_present','flashback','flashforward','parallel_timeline','trailer_cut'),chronological_rank:num,beat_ids:strings},
  progression:{pacing_enum:en('kinetic','measured','slow_burn','montage'),avg_tokens_per_beat:num,action_to_dialogue_ratio:num},
  world:{world_name:str,geopolitical_state:str,resource_economy:str},
  culture:{norms_customs:strings,social_hierarchy:str,idioms_slang:str},
  existence:{category_enum:en('human','species','creature','flora','supernatural_being'),biology_traits:str,capabilities_limits:str},
  advancements:{category_enum:en('infrastructure','weaponry','transport','communication','everyday_tech'),mechanism:str,visual_form:str},
  events:{scope_enum:en('historical_backstory','inciting_world_event','ongoing_crisis'),impact_summary:str,affected_factions:strings},
  characters:{role_enum:en('protagonist','antagonist','deuteragonist','supporting','background'),faction_ids:strings,base_visual_traits:str,voice_profile:str},
  locations:{venue_type:en('interior','exterior','transit'),sub_zones:strings,base_visual_prompt:str},
  props:{prop_class:en('key_plot_item','inventory_gear','set_dressing'),custody_timeline:[{beat_id:str,holder_id:union(str,null),zone_id:union(str,null),state_tag:str}],base_visual_prompt:str},
  factions:{ideology:str,member_character_ids:strings,visual_insignia_wardrobe:str},
  narratives:{lane_priority:en('A_plot','B_plot','C_plot','character_thread'),primary_character_ids:strings,beat_ids:strings},
  information:{secret_or_fact:str,origin_beat_id:str,holder_ledger:[{beat_id:str,known_by_character_ids:strings,viewer_knows:'boolean'}]},
  goals:{owner_id:str,objective_type:en('external_want','internal_need'),target_state:str,active_beat_span:strings},
  conflicts:{conflict_type:en('person_vs_person','person_vs_world','person_vs_self'),opposing_force_id:str,friction_weight:ratio,stakes:str},
  arcs:{arc_direction:en('positive_growth','tragic_fall','flat_testing','corruption'),start_state:str,midpoint_shift_beat:str,end_state:str},
  plot:{causal_chain:[{beat_id:str,causal_connector:en('therefore','but','meanwhile'),beat_summary:str}]},
  perspective:{pov_character_id:union(str,null),viewer_mode_enum:en(...MACRO_ENUMS.perspective),dramatic_irony_note:str},
  narrator:{pov_grammar:en(...MACRO_ENUMS.narrator),reliability:en('reliable','unreliable','biased'),persona_character_id:union(str,null)},
  relationships:{entity_a_id:str,entity_b_id:str,relation_type:str,state_by_beat:[{beat_id:str,affinity_score:num,proxemic_default:en('contact_0m','intimate_0_5m','personal_1_5m','social_3_5m','public_8m_plus')}]},
  motifs:{recurring_element_ids:strings,symbolic_meaning:str,appearance_beats:strings},
  character_interior:{character_id:str,emotional_state:str,unspoken_subtext:str,cognitive_belief:str},
  color:{palette_hex_or_names:strings,contrast_lighting_ratio:str,chromatic_cue:str},
  media_style:{medium_enum:en(...MACRO_ENUMS.media_style),lens_stock_render_spec:str},
  sound:{sound_class:en('sfx','score_music','diegetic_audio'),cue_description:str,sync_time_point:str},
  ambience:{time_of_day:str,weather_atmosphere:str,lighting_mood:str,background_activity:str},
  wardrobe:{character_id:str,state_tag:str,garment_details:str,condition_wear:str},
  camera:{shot_size:en('ECU','CU','MCU','MS','WS','EWS'),angle:en('eye_level','low_angle','high_angle','dutch','pov'),camera_motion:en('static','pan','tilt','dolly_in','tracking'),focal_subject_ids:strings},
  movement:{actor_ids:strings,action_verb_phrase:str,spatial_vector:{from_zone:str,to_zone:str},duration_beats:num},
  dialogue:{ladder_stage:en('utterance','line','dialogue'),speaker_character_id:union(str,null),listener_character_ids:strings,verbatim_text:str,delivery_direction:str},
  narrative_voice:{diction_cadence:str,sentence_rhythm:str,stylistic_rules:strings},
});

function matches(value, descriptor, partial = false, path = '') {
  if (descriptor === null) return value === null;
  if (typeof descriptor === 'string') {
    if (descriptor === 'integer') return Number.isSafeInteger(value) && value >= 0;
    if (descriptor === 'number') return typeof value === 'number' && Number.isFinite(value);
    if (descriptor === 'object') return !!value && typeof value === 'object' && !Array.isArray(value);
    return typeof value === descriptor;
  }
  if (Array.isArray(descriptor)) return Array.isArray(value) && value.every(v => matches(v, descriptor[0], false, path));
  if ('union' in descriptor) return descriptor.union.some(t => matches(value,t,partial,path));
  if ('enum' in descriptor) return descriptor.enum.includes(value);
  if ('literal' in descriptor) return value === descriptor.literal;
  if ('number' in descriptor) return matches(value,num) && value >= descriptor.number[0] && value <= descriptor.number[1];
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  if (Object.keys(value).some(k => !(k in descriptor))) return false;
  return Object.entries(descriptor).every(([key,type]) => partial && !(key in value) || key in value && matches(value[key],type,false,path+'.'+key));
}
export function validateNode(node, { skeleton = false } = {}) {
  requireThat(node && TYPES[node.node_type], 'UNKNOWN_NODE_TYPE', {node_type:node?.node_type});
  const shape = {id:str,level:en(...LEVELS),node_type:en(...ALL_TYPES),canonical_name:str,aliases:strings,time_points:strings,beats:strings,
    depends_on:strings,summary:str,payload:'object',meta:{source:str,confidence:ratio,ripple_dirty:'boolean',revision:'integer'}};
  requireThat(matches(node,shape), 'INVALID_UNIVERSAL_ENVELOPE', {id:node.id});
  requireThat(node.id.length>0 && node.meta.revision>=1, 'INVALID_NODE_ID_OR_REVISION');
  requireThat(TYPES[node.node_type].level===node.level, 'NODE_LEVEL_MISMATCH', {id:node.id});
  requireThat(matches(node.payload,PAYLOADS[node.node_type],skeleton), 'INVALID_PAYLOAD', {id:node.id,node_type:node.node_type});
  for (const field of ['aliases','time_points','beats','depends_on']) requireThat(new Set(node[field]).size===node[field].length,'DUPLICATE_NODE_REFERENCE',{id:node.id,field});
  if(node.node_type==='dialogue' && node.payload.ladder_stage==='dialogue') requireThat(typeof node.payload.speaker_character_id==='string' && node.payload.speaker_character_id.length>0,'DIALOGUE_REQUIRES_SPEAKER');
  return freezeDeep(clone(node));
}
export function makeNode(node_type, id, options = {}) {
  return validateNode({id,level:TYPES[node_type]?.level,node_type,canonical_name:options.canonical_name??'',aliases:options.aliases??[],
    time_points:options.time_points??[],beats:options.beats??[],depends_on:options.depends_on??[],summary:options.summary??'',payload:options.payload??{},
    meta:{source:options.source??'laya_pregraph',confidence:options.confidence??0,ripple_dirty:false,revision:options.revision??1}}, {skeleton:true});
}

export function auditSpecification() {
  const issues = [{code:'DECLARED_COUNT_MISMATCH',declared:35,actual:ALL_TYPES.length,resolution:'Preserve every enumerated row; correct heading only with documented acceptance.'},
    {code:'A2_FLAG_COUNT_MISMATCH',declared:6,actual:A2_TYPES.length,resolution:'Execute all seven explicitly listed flags.'}];
  for (const row of Object.values(TYPES)) for(const target of row.depends_on_types) {
    if(!TYPES[target]) issues.push({code:'UNRESOLVED_DEPENDENCY_TYPE',from:row.node_type,to:target});
    else if (Number(TYPES[target].level.slice(1))>=Number(row.level.slice(1))) issues.push({code:'NOT_STRICTLY_DOWNWARD',from:row.node_type,to:target});
  }
  const seen = new Set(), active = new Set(), cycles=[];
  function visit(type,path) {
    if(active.has(type)){cycles.push([...path.slice(path.indexOf(type)),type]);return;}
    if(seen.has(type)) return;
    active.add(type);
    for(const to of TYPES[type].depends_on_types) if(TYPES[to]) visit(to,[...path,type]);
    active.delete(type);seen.add(type);
  }
  ALL_TYPES.forEach(t=>visit(t,[]));
  cycles.forEach(path=>issues.push({code:'DEPENDENCY_CYCLE',path}));
  issues.push({code:'SPARSE_INHERITANCE_EXCEPTION',description:'Six-node mode cannot satisfy every full-schema named dependency; record sparse bridges explicitly, never silently pretend full completeness.'});
  issues.push({code:'SPATIAL_UNITS_NOT_METRIC',description:'Road 1px and water 0px have no specified world-unit conversion or native StageDSL grammar.'});
  issues.push({code:'NO_DIALOGUE_RATIO_UNDEFINED',description:'Action/dialogue ratio with zero dialogue is undefined; pending metric must not become Infinity or fabricated zero.'});
  return freezeDeep({source_sha256:SPECIFICATION.source_sha256,declared_types:35,enumerated_types:ALL_TYPES.length,
    by_level:Object.fromEntries(LEVELS.map(l=>[l,ALL_TYPES.filter(t=>TYPES[t].level===l).length])),issues,
    fully_consistent:!issues.some(x=>['DEPENDENCY_CYCLE','NOT_STRICTLY_DOWNWARD','DECLARED_COUNT_MISMATCH'].includes(x.code))});
}
