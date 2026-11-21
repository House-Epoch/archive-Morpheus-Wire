// Time-scoped semantic facts are separate from born_from: they never change the LEVEL DAG or stale traversal.
// characters joined in WP1: an identity fold is only ever a stored same_as (alias writes one), never a read-time guess.
const SAME_AS_KINDS=Object.freeze(['characters','locations','props','time_of_day','dialogue','action','wardrobe']);
// persona_of (WP1): this character is an identity the audience sees on screen; the target is the performer (the body behind it).
// physical: same_body (costume or disguise: same face, different look) | transformed (a different face and body on screen).
// revealed_at: the time point where the audience learns the link, or null. time_points: where the persona is on screen.
export const PERSONA_PHYSICAL=Object.freeze(['same_body','transformed']);
export const SAME_AS_BASIS=Object.freeze(['stated','agent','migrated_heuristic']);
export const SEMANTIC_RULES = Object.freeze({
  done_by: {from:['action'],to:['characters','props','locations']},
  spoken_by: {from:['dialogue'],to:['characters']},
  involves: {from:['action'],to:['characters','props','locations']},
  held_by: {from:['props'],to:['characters']},
  positioned_at: {from:['characters'],to:['locations']},
  same_as: {from:SAME_AS_KINDS,to:SAME_AS_KINDS},   // this node is the same identity as the canonical target; nothing is retired or changed
  refers_to: {from:['characters','locations'],to:['characters','locations']},   // a mention node (pronoun or vague description) refers to the target at the cited time points only; not an identity link
  persona_of: {from:['characters'],to:['characters']},   // this on-screen identity is played by the target performer; both nodes stay separate
});
export const semanticKey = r => [r.relation,r.target,r.position||''].join('|');
export function semanticProblems(node, relation, graph) {
  const problems=[],rule=SEMANTIC_RULES[relation?.relation],target=graph.nodes.get(relation?.target);
  if(!rule || !rule.from.includes(node.kind)) problems.push('relation is not supported for this source kind');
  if(!target || (rule && !rule.to.includes(target.kind))) problems.push('target must be an active same-project node of the relation target kind');
  if(!Array.isArray(relation?.time_points)||!relation.time_points.length||relation.time_points.some(t=>!graph.timePoints.has(t)||!(node.time_points||[]).includes(t)))
    problems.push('time_points must cite existing source-node time points');
  if(relation?.relation==='same_as' && target && (target.kind!==node.kind||target.id===node.id)) problems.push('same_as joins two nodes of the same kind');
  if(relation?.relation==='persona_of' && target && target.id===node.id) problems.push('persona_of links two different characters');
  if(relation?.physical!==undefined && (relation.relation!=='persona_of'||!PERSONA_PHYSICAL.includes(relation.physical))) problems.push('physical is same_body or transformed, for persona_of only');
  if(relation?.revealed_at!==undefined && relation.revealed_at!==null && (relation.relation!=='persona_of'||!graph.timePoints.has(relation.revealed_at))) problems.push('revealed_at is an existing time point (or null), for persona_of only');
  if(relation?.position!==undefined && (typeof relation.position!=='string'||relation.position.length>500||!['positioned_at','spoken_by'].includes(relation.relation)))
    problems.push('position is text of at most 500 characters for positioned_at or spoken_by only');
  return problems;
}
export function buildSemanticForm(graph) {
  const nodes=[...graph.nodes.values()],ids=nodes.map(n=>n.id).sort();
  return {form:'semantic_relation_form',fields:{
    node:{type:'ref',required:true,options:ids,description:'Source node: its code-assigned id (or exact name). Not found: a node is created for it.'},
    expected_version:{type:'integer',minimum:1,description:'Optional. The write is applied to the current source version.'},
    operation:{type:'enum',enum:['add','remove'],description:'Add evidence (default), or remove only the cited time-point evidence.'},
    relation:{type:'enum',enum:Object.keys(SEMANTIC_RULES),required:true,description:'Meaning of this source-to-target fact; distinct from born_from.'},
    target:{type:'ref',required:true,options:ids,description:'Target node id (or exact name). Not found: the fact is kept as text in the source notes.'},
    time_points:{type:'ref[]',required:true,options:[...graph.timePoints].sort(),description:'Source-supported moments where this fact is true. Unknown ones are kept as text.'},
    position:{type:'text',description:'Source wording for positioned_at, or off_screen for spoken_by; omit for every other relation.'},
    physical:{type:'enum',enum:[...PERSONA_PHYSICAL],description:'persona_of only: same_body (costume or disguise, same face) or transformed (a different face and body on screen).'},
    revealed_at:{type:'ref',options:[...graph.timePoints].sort(),description:'persona_of only: the time point where the audience learns who is behind the persona; omit or null when never revealed.'},
    basis:{type:'enum',enum:[...SAME_AS_BASIS],description:'same_as only: why the two are one identity (stated by the source, set by the agent, or migrated from an old read-time heuristic).'},
  },relation_rules:SEMANTIC_RULES,known_nodes:nodes.map(n=>({node:n.id,kind:n.kind,version:n.version})),
  how:'One flat entry per semantic fact. relation_rules are guidance: the usual relation words and kinds. Any relation word between any two nodes is stored. A fact that fits (relation + a target that resolves) is stored on the source node; anything that does not fit (target that does not resolve, unknown time point, extra field) is kept as text in the source notes, never refused. A source that does not exist yet is created. The write is applied to the source current version, so expected_version is optional. Adds are idempotent. No ids or born_from edges are created.'};
}
