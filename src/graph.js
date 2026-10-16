export const LEVELS = Object.freeze({1:['time','genre','theme'],2:['setting','era','principles','tone'],3:['world','culture','existence','advancements','events','ambience'],4:['characters','locations','props','factions','narratives'],5:['goals','conflicts','arcs','plot','perspective','wardrobe','relationships'],6:['color','media_style','sound','progression','movement','dialogue']});
export const EDGE_TYPES = new Set(['requires','influences','participates_in','occurs_at','causes','knows_at','revealed_at','expresses']);
export function validateNode(node) {
  if (!node || typeof node !== 'object' || !node.id || !node.type || !node.project_id) return {ok:false,error:'INVALID_IDENTITY'};
  const level = Number(node.level);
  if (!LEVELS[level]?.includes(node.type)) return {ok:false,error:'INVALID_LEVEL_TYPE'};
  if (!['genre','theme'].includes(node.type) && !node.time_ref && node.time_status !== 'unresolved') return {ok:false,error:'TIME_REFERENCE_REQUIRED'};
  return {ok:true};
}
export function validateEdge(edge) {
  if (!edge || !EDGE_TYPES.has(edge.type) || !edge.source_id || !edge.target_id) return {ok:false,error:'INVALID_EDGE'};
  return {ok:true};
}
