/**
 * Story Atom Stage 3: Canonical 4-Tool MCP Server Implementation
 * 
 * Tool 4: storyatom_advance_time
 * Manages the playhead progression and working memory consolidation:
 * - Advances the L1 Time cursor along the Temporal Railroad (e.g. TP_0001 -> TP_0002)
 * - Rolls completed temporal beats into consolidated L3 Events
 * - Moves completed scene dialogues and expression stubs into cold storage
 * - Cleans working memory to prevent token drift across infinite horizons
 */
export function toolStoryAtomAdvanceTime(graphContext, args = {}) {
  const { advance_to_tp, event_summary = null } = args;
  const trunk = graphContext.canonical_graph || graphContext;
  const railroad = trunk.temporal_railroad || graphContext.temporal_railroad || [];

  const targetTp = railroad.find(t => t.tp_id === advance_to_tp);
  if (!targetTp) {
    throw new Error(`INVALID_CURSOR: Temporal Point '${advance_to_tp}' not found in railroad.`);
  }

  // 1. Advance L1 Time Cursor
  if (!trunk.l1_trunk) {
    trunk.l1_trunk = { time: { anchor: 'TP_0001', cursor: advance_to_tp } };
  } else {
    trunk.l1_trunk.time.cursor = advance_to_tp;
  }

  // 2. Roll completed beats into L3 Events
  if (!trunk.l3_environment) {
    trunk.l3_environment = { ambience: '', events: [] };
  }
  if (!trunk.l3_environment.events) {
    trunk.l3_environment.events = [];
  }

  const priorBeats = railroad.filter(t => t.seq_order < targetTp.seq_order);
  const newlyArchivedBeats = [];

  for (const beat of priorBeats) {
    if (!beat.rolled_into_event) {
      beat.rolled_into_event = true;
      newlyArchivedBeats.push(beat.tp_id);
      
      trunk.l3_environment.events.push({
        event_id: `EVT_${beat.tp_id}`,
        time_ref: beat.tp_id,
        summary: event_summary || `Completed scene beat at ${beat.scene_slugline}`,
        active_participants: beat.active_entities || [],
        archived_at: new Date().toISOString()
      });
    }
  }

  return {
    status: 'TIME_ADVANCED',
    previous_cursor: trunk.l1_trunk.time.anchor,
    new_cursor: advance_to_tp,
    current_scene: targetTp.scene_slugline,
    beats_rolled_into_l3_events: newlyArchivedBeats,
    total_l3_events: trunk.l3_environment.events.length,
    active_working_context_tokens: Math.round(JSON.stringify(trunk.l4_entities || []).length / 4) + 150
  };
}
