# sync_cast_states.py — Sync flat cast_frame_states registry into FrameNode.cast_states
# graph, api, schema, and all types/functions are pre-loaded

synced = 0
for fid in graph.frame_order:
    frame = graph.frames.get(fid)
    if not frame:
        continue

    # Gather all cast_frame_states for this frame from the flat registry
    states_for_frame = {}
    for key, state in graph.cast_frame_states.items():
        if key.endswith(f"@{fid}"):
            states_for_frame[state.cast_id] = state

    # Build the inline cast_states list
    # Keep any existing inline states, add missing ones from registry
    existing_ids = {cs.cast_id for cs in frame.cast_states}
    for cast_id, state in states_for_frame.items():
        if cast_id not in existing_ids:
            frame.cast_states.append(state)
            synced += 1

print(f"Synced {synced} cast_frame_states into FrameNode.cast_states")

# Also verify all dialogue primary_visual_frames have their speakers
dial_fixes = 0
for did, dial in graph.dialogue.items():
    pvf = dial.primary_visual_frame
    cast_id = dial.cast_id
    frame = graph.frames.get(pvf)
    if not frame:
        continue

    # Check if speaker is in frame's cast_states
    speaker_in_frame = any(cs.cast_id == cast_id for cs in frame.cast_states)
    if not speaker_in_frame:
        # Check flat registry
        state_key = f"{cast_id}@{pvf}"
        if state_key in graph.cast_frame_states:
            frame.cast_states.append(graph.cast_frame_states[state_key])
            dial_fixes += 1
        else:
            print(f"  WARNING: {did} speaker {cast_id} missing from {pvf} entirely")

print(f"Fixed {dial_fixes} dialogue speaker absences")
print(f"Total frames: {len(graph.frames)}")
