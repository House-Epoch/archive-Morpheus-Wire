/**
 * Story Atom Stage 3: Canonical 4-Tool MCP Server Implementation
 * 
 * Tool 2: storyatom_pack
 * Delivers focused context for a target temporal point:
 * - 1,000-Token Touch Diameter + natural ~200-token overlap if unaligned or requested
 * - Epistemic Viewport Delivery ('unknowing' vs 'knowing' vs 'subjective')
 * - Active entity nodes for the given scene
 * - Sub-graph custom annotations ('node-off' branches)
 */
export function toolStoryAtomPack(graphContext, args = {}) {
  const { time_ref, epistemic_mode = 'knowing', pov_character = null, include_cold_source = false } = args;
  const isAligned = graphContext.alignment_status === 'aligned';
  const trunk = graphContext.canonical_graph || graphContext;
  const railroad = trunk.temporal_railroad || graphContext.temporal_railroad || [];

  const targetTp = railroad.find(t => t.tp_id === time_ref);
  if (!targetTp) {
    throw new Error(`TEMPORAL_POINT_NOT_FOUND: Temporal point '${time_ref}' does not exist in railroad.`);
  }

  // 1. Resolve Active Entities for this beat
  const allEntities = trunk.l4_entities || graphContext.provisional_entities || [];
  let relevantEntities = allEntities.filter(e => targetTp.active_entities?.includes(e.canonical_id));

  // 2. Apply Epistemic Masking
  // unknowing: mask hidden backstories, secret aliases, future clue linkages
  if (epistemic_mode === 'unknowing') {
    relevantEntities = relevantEntities.map(e => ({
      canonical_id: e.canonical_id,
      display_name: e.display_name,
      category: e.category,
      specificity_rank: e.specificity_rank
    }));
  } else if (epistemic_mode === 'subjective' && pov_character) {
    relevantEntities = relevantEntities.filter(e => e.canonical_id === pov_character || targetTp.active_entities?.includes(e.canonical_id));
  }

  // 3. Assemble Source Window (Verbatim text if unaligned, or cold store lookup if explicitly requested)
  let deliveredSource = null;
  if (!isAligned && targetTp.source_slice) {
    deliveredSource = {
      status: 'VERBATIM_WARM',
      text: targetTp.source_slice.text,
      estimated_tokens: targetTp.source_slice.estimated_tokens,
      overlap_prev_tokens: targetTp.source_slice.overlap_prev_tokens,
      touch_diameter: '1,000-token window with natural ~200-token causal overlap'
    };
  } else if (isAligned && include_cold_source && targetTp.cold_source_pointer) {
    deliveredSource = {
      status: 'COLD_POINTER_INSPECTED',
      pointer: targetTp.cold_source_pointer,
      note: 'Source text was certified aligned and detached to cold storage.'
    };
  }

  return {
    time_ref: targetTp.tp_id,
    scene_slugline: targetTp.scene_slugline,
    alignment_status: targetTp.status || graphContext.alignment_status,
    epistemic_mode,
    active_entities: relevantEntities,
    source_window: deliveredSource,
    laya_decision_envelope: targetTp.laya_decision || null,
    working_context_tokens: deliveredSource 
      ? (deliveredSource.estimated_tokens + Math.round(JSON.stringify(relevantEntities).length / 4))
      : (Math.round(JSON.stringify(relevantEntities).length / 4) + 120)
  };
}
