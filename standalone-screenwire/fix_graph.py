# fix_graph.py — Fix continuity issues
# graph, api, schema, and all types/functions are pre-loaded

from datetime import datetime, timezone

prov = Provenance(
    source_prose_chunk="Graph continuity fix",
    generated_by="morpheus",
    confidence=1.0,
    created_at=datetime.now(timezone.utc).isoformat(),
)

# ══════════════════════════════════════════════════════════════════════════════
# 1. Fix sequence_index for all frames — make them monotonic across all scenes
# ══════════════════════════════════════════════════════════════════════════════

for i, fid in enumerate(graph.frame_order):
    if fid in graph.frames:
        graph.frames[fid].sequence_index = i + 1

print(f"Fixed sequence_index for {len(graph.frame_order)} frames")

# ══════════════════════════════════════════════════════════════════════════════
# 2. Create FOLLOWS edges between all consecutive frames
# ══════════════════════════════════════════════════════════════════════════════

edges_created = 0
for i in range(len(graph.frame_order) - 1):
    src = graph.frame_order[i]
    tgt = graph.frame_order[i + 1]

    # Check if edge already exists
    edge_exists = any(
        e.source_id == src and e.target_id == tgt and e.edge_type == EdgeType.FOLLOWS
        for e in graph.edges
    )
    if not edge_exists:
        edge = GraphEdge(
            source_id=src,
            target_id=tgt,
            edge_type=EdgeType.FOLLOWS,
            provenance=prov,
        )
        graph.edges.append(edge)
        edges_created += 1

print(f"Created {edges_created} FOLLOWS edges")

# ══════════════════════════════════════════════════════════════════════════════
# 3. Fix dialogue_speaker_absent — add minimal cast states for dialogue speakers
#    who are referenced in dialogue but missing from the frame's cast_frame_states
# ══════════════════════════════════════════════════════════════════════════════

fixes = 0
for did, dial in graph.dialogue.items():
    pvf = dial.primary_visual_frame
    cast_id = dial.cast_id
    state_key = f"{cast_id}@{pvf}"

    if state_key not in graph.cast_frame_states:
        # Create a minimal state — character is present, speaking
        cs = CastFrameState(
            cast_id=cast_id,
            frame_id=pvf,
            frame_role="subject",
            action="speaking",
            posture="standing",
            emotion="neutral",
            emotion_intensity=0.5,
            screen_position="frame_center",
            looking_at="distance",
            provenance=prov,
        )
        graph.cast_frame_states[state_key] = cs
        fixes += 1

print(f"Added {fixes} missing cast_frame_states for dialogue speakers")

# ══════════════════════════════════════════════════════════════════════════════
# 4. Fix prop_possession — f_031 bouquet transfer
# ══════════════════════════════════════════════════════════════════════════════

drew_f030 = graph.cast_frame_states.get("cast_001_drew@f_030")
if drew_f030 and "prop_004_bouquet" in drew_f030.props_held:
    drew_f030.props_interacted.append("prop_004_bouquet")

drew_f031 = graph.cast_frame_states.get("cast_001_drew@f_031")
if drew_f031 and "prop_004_bouquet" in drew_f031.props_held:
    drew_f031.props_held.remove("prop_004_bouquet")
    drew_f031.props_interacted.append("prop_004_bouquet")
    drew_f031.delta_fields.append("props_held")

print("Fixed bouquet prop transfer in f_030/f_031")

print(f"\nGraph stats after fix:")
print(f"  Frames: {len(graph.frames)}")
print(f"  Edges: {len(graph.edges)}")
print(f"  Cast frame states: {len(graph.cast_frame_states)}")
print(f"  Dialogue: {len(graph.dialogue)}")
