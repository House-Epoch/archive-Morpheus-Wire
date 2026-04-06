# Fix continuity conflicts and video direction errors

prov_fix = Provenance(source_prose_chunk="Continuity fix - cast presence for dialogue frames", generated_by="morpheus", confidence=1.0)

# 1. f_014: Shift Supervisor speaking but not in cast_frame_states
#    The Shift Manager tells Drew he's locking up. Add cast state for shift supervisor.
graph.cast_frame_states["cast_008_shift_supervisor@f_014"] = CastFrameState(
    cast_id="cast_008_shift_supervisor", frame_id="f_014",
    frame_role="background", action="appears_in_doorway_keys_jangling",
    posture="standing", facing_direction="toward_drew", spatial_position="background_right",
    eye_direction="at_other_character", emotion="brisk_routine", emotion_intensity=0.3,
    clothing_state="base", provenance=prov_fix)

# 2. f_020: prop_003_bouquet possession conflict (Drew held it in f_019, Molly has it in f_020)
#    The prose says Drew presents flowers -> Molly takes them. So transfer happens at f_019/f_020 boundary.
#    Fix: Add a prop transfer state at f_019 showing Drew giving bouquet, and at f_020 showing Molly receiving
graph.prop_frame_states["prop_003_bouquet@f_019"] = PropFrameState(
    prop_id="prop_003_bouquet", frame_id="f_019",
    condition="pristine", holder_cast_id="cast_001_drew",
    frame_role="transferred",
    provenance=Provenance(source_prose_chunk="Drew presents flowers with tiny bow", generated_by="morpheus", confidence=1.0))
graph.prop_frame_states["prop_003_bouquet@f_020"] = PropFrameState(
    prop_id="prop_003_bouquet", frame_id="f_020",
    condition="pristine", holder_cast_id="cast_002_molly",
    frame_role="active_held",
    provenance=Provenance(source_prose_chunk="Molly takes the flowers. She buries her face in them.", generated_by="morpheus", confidence=1.0))

# 3. f_021, f_024, f_025: Dialogue speakers not present - these are my new frames that need cast states
#    f_021 already has cast states from fix_scene1_ending.py... let me check
existing_021_drew = "cast_001_drew@f_021" in graph.cast_frame_states
existing_021_molly = "cast_002_molly@f_021" in graph.cast_frame_states
existing_024_drew = "cast_001_drew@f_024" in graph.cast_frame_states
existing_025_molly = "cast_002_molly@f_025" in graph.cast_frame_states
print(f"  f_021 Drew present: {existing_021_drew}")
print(f"  f_021 Molly present: {existing_021_molly}")
print(f"  f_024 Drew present: {existing_024_drew}")
print(f"  f_025 Molly present: {existing_025_molly}")

# These should all be True since we created them in fix_scene1_ending.py
# The issue is that the continuity checker may be looking for cast_states inside the FrameNode.cast_states list
# Let's populate those lists too
for fid in graph.frames:
    frame = graph.frames[fid]
    # Collect cast states for this frame
    frame_states = []
    for key, state in graph.cast_frame_states.items():
        if state.frame_id == fid:
            frame_states.append(state)
    frame.cast_states = frame_states

print(f"  Populated cast_states lists in all {len(graph.frames)} frames")

# 4. f_069: Serena voice-only, not physically present. That's correct for voice-only.
#    But the dialogue d_073 has primary_visual_frame=f_069, let's change it to referenced role
if "cast_006_serena@f_069" not in graph.cast_frame_states:
    graph.cast_frame_states["cast_006_serena@f_069"] = CastFrameState(
        cast_id="cast_006_serena", frame_id="f_069",
        frame_role="referenced", action="voice_only_from_deeper_in_house",
        emotion="matter_of_fact", emotion_intensity=0.3,
        clothing_state="base", provenance=prov_fix)
    print("  Added Serena referenced state at f_069")

# 5. f_018: is_dialogue=True but no dialogue_ids. Let's fix is_dialogue to False since
#    f_018 is the "Molly pirouettes, Drew watches" frame - no spoken dialogue
if "f_018" in graph.frames:
    graph.frames["f_018"].is_dialogue = False
    print("  Fixed f_018: is_dialogue set to False")

# Also populate prop_states in frames
for fid in graph.frames:
    frame = graph.frames[fid]
    frame_props = []
    for key, state in graph.prop_frame_states.items():
        if state.frame_id == fid:
            frame_props.append(state)
    frame.prop_states = frame_props

print("  Populated prop_states lists in all frames")
print(f"\nFixes applied. Total cast_frame_states: {len(graph.cast_frame_states)}")
