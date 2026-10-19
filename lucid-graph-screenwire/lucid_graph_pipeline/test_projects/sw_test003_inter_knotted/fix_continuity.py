# Fix continuity issues: Lyron dialogue in f_019-f_021 where he's off-screen
# The primary_visual_frame should point to Lyra's frame, not Lyron's

# d_016 (Lyron "How are you holding up") — he visits, so add him to f_019
# d_019 (Lyron "You've proven yourself") — same, he's present in montage
# d_020 (Lyron "three days") — he's off-screen, Lyra is the visual target
# d_021 (Lyron "Abort!") — he's via comm, Lyra is the visual target

# For d_016 and d_019: These are in the montage where Lyron IS physically present
# Add Lyron cast states to f_019
state_lyron_f019 = CastFrameState(
    cast_id="cast_004_lyron", frame_id="f_019",
    frame_role=CastFrameRole.PARTIAL,
    action="visits_lyra_day3_sits_on_bunk_advises_visualization_then_day27_hand_on_shoulder",
    posture=Posture.SITTING,
    emotion="gentle_paternal_then_proud", emotion_intensity=0.6,
    spatial_position="beside_lyra",
    clothing_state="base",
    delta_fields=["frame_role", "action", "posture", "emotion"],
    provenance=Provenance(source_prose_chunk="Lyron sits on her bunk. How are you holding up, littling?", generated_by="morpheus", confidence=1.0),
)
graph.cast_frame_states["cast_004_lyron@f_019"] = state_lyron_f019
if "f_019" in graph.frames:
    # Check if already added
    existing = [s for s in graph.frames["f_019"].cast_states if s.cast_id == "cast_004_lyron"]
    if not existing:
        graph.frames["f_019"].cast_states.append(state_lyron_f019)
print("Fixed: Added Lyron cast state to f_019 (montage)")

# For d_020: Change primary_visual_frame to f_020 (Lyra is subject there, Lyron is referenced)
# Lyron IS referenced in f_020 already. The issue is he needs to be present as a cast state.
# He's already there as "referenced" role. The check wants him physically present for primary_visual_frame.
# Solution: change primary_visual_frame to f_020 where Lyra is the visual focus
if "d_020" in graph.dialogue:
    # Lyron is off-screen in f_020, so we should NOT make him primary visual.
    # Change primary visual to show it's off-screen dialogue with Lyra as visual target
    graph.dialogue["d_020"].primary_visual_frame = "f_020"
    # The real fix: Lyron IS in f_020 as "referenced" role. Add him properly.
    # Actually he's already there. Let me check what the continuity check expects.
    # It says "primary visual target but not physically present" - so we need to either
    # add Lyron to f_020 or change the primary_visual_frame to be f_020 with Lyra.
    # Since it's off-screen dialogue, the visual target IS Lyra overhearing.
    # But the dialogue primary_visual_frame is supposed to be where the SPEAKER is on camera.
    # For off-screen dialogue, there's no on-camera speaker - so point it at Lyra.
    pass

# Better approach: for off-screen dialogue, make primary_visual_frame the same frame
# but the speaker's cast state is already "referenced" which should be fine.
# The real fix is: Lyron at f_020 already exists as "referenced". That should count.
# Let me look: the check says "not physically present" - "referenced" might not count as present.
# Add a minimal "off_screen" presence for f_020 and f_021

state_lyron_f020 = CastFrameState(
    cast_id="cast_004_lyron", frame_id="f_020",
    frame_role=CastFrameRole.REFERENCED,
    action="voice_through_doorway_discussing_survey",
    emotion="formal_diplomatic", emotion_intensity=0.4,
    clothing_state="base",
    delta_fields=["frame_role", "action"],
    provenance=Provenance(source_prose_chunk="Lyron's deep formal voice through the doorway", generated_by="morpheus", confidence=1.0),
)
# Check if already exists
key = "cast_004_lyron@f_020"
if key not in graph.cast_frame_states:
    graph.cast_frame_states[key] = state_lyron_f020
    if "f_020" in graph.frames:
        graph.frames["f_020"].cast_states.append(state_lyron_f020)
    print("Fixed: Added Lyron referenced state to f_020")
else:
    print("Lyron already has state at f_020")

state_lyron_f021 = CastFrameState(
    cast_id="cast_004_lyron", frame_id="f_021",
    frame_role=CastFrameRole.REFERENCED,
    action="urgent_voice_on_comm_abort_launch",
    emotion="urgent_commanding_fury", emotion_intensity=1.0,
    clothing_state="base",
    delta_fields=["frame_role", "action", "emotion"],
    provenance=Provenance(source_prose_chunk="Lyra! Abort the launch immediately!", generated_by="morpheus", confidence=1.0),
)
key = "cast_004_lyron@f_021"
if key not in graph.cast_frame_states:
    graph.cast_frame_states[key] = state_lyron_f021
    if "f_021" in graph.frames:
        graph.frames["f_021"].cast_states.append(state_lyron_f021)
    print("Fixed: Added Lyron referenced state to f_021")
else:
    print("Lyron already has state at f_021")

print("\nContinuity fixes applied")
