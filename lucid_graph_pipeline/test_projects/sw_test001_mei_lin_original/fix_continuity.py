# fix_continuity.py — Fix cast_present and stale references
# graph, api, schema, all types and functions are pre-loaded

# Fix scene_03 cast_present — ensure cast_002_lin is listed
scene_03 = graph.scenes["scene_03"]
print(f"  Scene 03 cast_present before: {scene_03.cast_present}")
if "cast_002_lin" not in scene_03.cast_present:
    scene_03.cast_present.append("cast_002_lin")
print(f"  Scene 03 cast_present after: {scene_03.cast_present}")

# Check all scenes
for sid, scene in graph.scenes.items():
    print(f"  {sid} cast_present: {scene.cast_present}")

# Check for stale cast_003_lin references in cast_frame_states
stale_keys = [k for k in graph.cast_frame_states if "cast_003_lin" in k]
if stale_keys:
    print(f"  Found stale cast_003_lin states: {stale_keys}")
    for k in stale_keys:
        del graph.cast_frame_states[k]
        print(f"    Removed: {k}")

# Check for stale cast_003_lin in prop_frame_states
for key, ps in graph.prop_frame_states.items():
    if ps.holder_cast_id == "cast_003_lin":
        print(f"  Fixing stale holder in {key}: cast_003_lin -> cast_002_lin")
        ps.holder_cast_id = "cast_002_lin"

# Also remove any stale cast entries
if "cast_003_lin" in graph.cast:
    print(f"  Removing stale cast_003_lin node")
    del graph.cast["cast_003_lin"]

print(f"\n  Final cast: {list(graph.cast.keys())}")
print(f"  Final cast states count: {len(graph.cast_frame_states)}")
