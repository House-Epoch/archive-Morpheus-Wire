# fix_pouch.py — Fix coin pouch possession tracking
# The coin pouch changes hands: Mei places on table -> Min Zhu picks up -> puts back -> wagered

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()
def prov(text, conf=1.0):
    return {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf, "created_at": now}

# Fix 1: f_019 — Mei places pouch ON TABLE, not holding it anymore
state_key = "cast_001_mei@f_019"
if state_key in graph.cast_frame_states:
    state = graph.cast_frame_states[state_key]
    state.props_held = []  # She placed it on the table
    state.props_interacted = ["prop_001_coin_pouch"]
    print(f"  Fixed {state_key}: props_held cleared (pouch placed on table)")

# Fix 2: f_020 coin pouch prop_frame_state — mark as transferred
ps_key = "prop_001_coin_pouch@f_020"
if ps_key in graph.prop_frame_states:
    graph.prop_frame_states[ps_key].frame_role = "transferred"
    print(f"  Fixed {ps_key}: frame_role -> transferred")

# Fix 3: f_020-f_021 — Min Zhu holds pouch briefly then sets down
# After f_020, Min Zhu sets it down and they start playing
# f_021 onward: pouch is on table, nobody holding
state_key = "cast_003_min_zhu@f_021"
if state_key in graph.cast_frame_states:
    state = graph.cast_frame_states[state_key]
    state.props_held = []
    print(f"  Fixed {state_key}: props_held cleared (pouch set down, game starts)")

# Fix 4: Clear coin pouch from Mei's propagated states in mid-game
for fid in ["f_022", "f_023", "f_024", "f_025", "f_026", "f_027", "f_029", "f_031"]:
    key = f"cast_001_mei@{fid}"
    if key in graph.cast_frame_states:
        state = graph.cast_frame_states[key]
        if "prop_001_coin_pouch" in state.props_held:
            state.props_held.remove("prop_001_coin_pouch")
            print(f"  Fixed {key}: removed coin pouch from props_held")

# Re-wire cast states to frames
for fid in graph.frames:
    frame_obj = graph.frames[fid]
    frame_obj.cast_states = [cs for cs in graph.cast_frame_states.values() if cs.frame_id == fid]

print("  Done. Re-wired all frame cast states.")
