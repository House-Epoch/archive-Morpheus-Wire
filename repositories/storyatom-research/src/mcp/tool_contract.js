/**
 * Story Atom Stage 3: Canonical 4-Tool MCP Server Implementation
 * 
 * Tool 1: storyatom_contract
 * Bootstraps the agent into the story graph:
 * - Returns warm L1-L3 World Trunk (Time anchor, Genre, Theme, Invariant Principles)
 * - Returns active alignment status ('unaligned' | 'aligned')
 * - Returns compact provisional L4 Signposts (~300 tokens)
 * - If unaligned, instructs the agent on the 2-call airlock pattern.
 */
export function toolStoryAtomContract(graphContext) {
  const isAligned = graphContext.alignment_status === 'aligned';
  const trunk = graphContext.canonical_graph || graphContext;
  
  const l1 = trunk.l1_trunk || {
    time: { anchor: 'TP_0001', cursor: 'TP_0001' },
    genre: 'Neo-Noir Psychological Thriller',
    theme: 'Control vs. Manufactured Reality'
  };

  const l2 = trunk.l2_foundations || {
    setting: 'Suburban Precinct & Sprawl',
    era: 'Contemporary 2026',
    principles: [
      'All anomalies have a physical human paper trail',
      'No supernatural elements allowed'
    ]
  };

  const l3 = trunk.l3_environment || {
    ambience: 'Fluorescent hum overhead, heavy desert rain',
    events: []
  };

  // Compact L4 Signposts (Names, categories, ranks, and akas)
  const entities = (trunk.l4_entities || graphContext.provisional_entities || []).map(e => ({
    canonical_id: e.canonical_id,
    display_name: e.display_name,
    category: e.category,
    specificity_rank: e.specificity_rank,
    akas: e.akas || [e.display_name],
    active_tps: e.active_tps
  }));

  const railroadSummary = (trunk.temporal_railroad || graphContext.temporal_railroad || []).map(tp => ({
    tp_id: tp.tp_id,
    scene_slugline: tp.scene_slugline,
    active_entities_count: tp.active_entities?.length || 0,
    has_cold_pointer: !!tp.cold_source_pointer
  }));

  return {
    contract_version: '1.0.0',
    alignment_status: graphContext.alignment_status,
    protocol_directive: isAligned
      ? 'GRAPH ALIGNED: Operate via storyatom_pack and commit creative beats via storyatom_unpack_commit.'
      : 'GRAPH UNALIGNED: Execute Call 1 airlock. Touch target temporal point with storyatom_pack to inspect verbatim source context, reconcile entities, and commit alignment.',
    l1_trunk: l1,
    l2_foundations: l2,
    l3_environment: l3,
    l4_signposts: entities,
    temporal_railroad_summary: railroadSummary,
    estimated_context_tokens: Math.round(JSON.stringify(entities).length / 4) + 180
  };
}
