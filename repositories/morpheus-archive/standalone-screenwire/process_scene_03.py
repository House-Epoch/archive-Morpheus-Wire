# process_scene_03.py — Scene 3: The Great Escape
# All frames, cast states, dialogue, environments, compositions, edges
# graph, api, schema, and all types/functions are pre-loaded

from datetime import datetime, timezone

prov = lambda text, conf=1.0: Provenance(
    source_prose_chunk=text,
    generated_by="morpheus",
    confidence=conf,
    created_at=datetime.now(timezone.utc).isoformat(),
)

# ══════════════════════════════════════════════════════════════════════════════
# STEP 1 — Determine starting IDs dynamically
# ══════════════════════════════════════════════════════════════════════════════

existing_frame_count = len(graph.frame_order)
existing_dialogue_count = len(graph.dialogue_order)
print(f"Existing frames: {existing_frame_count} (last: {graph.frame_order[-1] if graph.frame_order else 'none'})")
print(f"Existing dialogue: {existing_dialogue_count}")

# Link to last frame of previous scene
last_prev_frame_id = graph.frame_order[-1] if graph.frame_order else None
print(f"Last frame from previous scene: {last_prev_frame_id}")

# Starting indices
frame_start = existing_frame_count + 1
dialogue_start = existing_dialogue_count + 1

def fid(n):
    """Generate frame ID from scene-local index (1-based)."""
    return f"f_{frame_start + n - 1:03d}"

def did(n):
    """Generate dialogue ID from scene-local index (1-based)."""
    return f"d_{dialogue_start + n - 1:03d}"

# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — Print existing location and prop IDs for verification
# ══════════════════════════════════════════════════════════════════════════════

print("\nLocation IDs in graph:")
for lid in sorted(graph.locations.keys()):
    print(f"  {lid}")

print("\nProp IDs in graph:")
for pid in sorted(graph.props.keys()):
    print(f"  {pid}")

# ══════════════════════════════════════════════════════════════════════════════
# SCENE 3 FRAMES — Kinetic parse of "The Great Escape"
# ══════════════════════════════════════════════════════════════════════════════

frames = [
    # ═══════════════════════════════════════════════════════════════════
    # BEAT 1: INT. DREW'S BEDROOM — MORNING (Workout / Failed calls)
    # ═══════════════════════════════════════════════════════════════════

    # f_s01: Establishing — grey morning light, bedroom geography
    {
        "frame_id": fid(1), "scene_id": "scene_03", "sequence_index": 1,
        "formula_tag": "F07", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Grey morning light seeps through blinds. Bedroom is part gym, part sanctuary — bench press in one corner, weights racked unevenly, Power Rangers poster taped above headboard.",
        "source_text": "Grey morning light seeps through the blinds. The bedroom is part gym, part sanctuary — a bench press dominates one corner, weights racked unevenly, a poster of Power Rangers taped to the wall above the headboard.",
        "suggested_duration": 6,
        "action_summary": "Slow pan across Drew's bedroom — blinds filtering grey light, bench press, uneven weight rack, Power Rangers poster above headboard",
        "emotional_arc": "static",
        "visual_flow_element": "establishment",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey", "motivated_source": "morning_light_through_blinds", "shadow_behavior": "soft_diffused_stripes"},
            "atmosphere": {"weather": "overcast", "ambient_motion": "dust_motes_in_light", "temperature_feel": "neutral"},
            "materials_present": ["metal weight rack", "vinyl bench", "drywall", "poster paper", "carpet"],
            "foreground_objects": ["bench press with barbell"],
            "midground_detail": "Weight rack with unevenly placed dumbbells",
            "background_depth": "Power Rangers poster on wall above headboard, window blinds",
        },
        "background": {
            "visible_description": "Drew's bedroom — bench press, weights, Power Rangers poster, grey morning light through blinds",
            "camera_facing": "north",
            "background_action": "Blinds filtering pale morning light, dust motes drifting",
            "background_sound": "Quiet morning — distant bird, house settling",
            "depth_layers": ["foreground: bench press", "midground: weight rack, nightstand", "far: poster above headboard, window blinds"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T5.6", "movement": "slow_pan", "focus": "environment"},
        "cast_present": [],
        "dialogue_ids": [],
    },

    # f_s02: Drew on bench — pushing up reps
    {
        "frame_id": fid(2), "scene_id": "scene_03", "sequence_index": 2,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Drew lies on the bench, gripping the bar. Pushes up — one rep, two, three — face tight with effort, veins standing in his forearms.",
        "source_text": "Drew lies on the bench, gripping the bar. He pushes up — one rep, two, three — his face tight with effort, veins standing in his forearms.",
        "suggested_duration": 6,
        "action_summary": "Drew bench presses — face tight, veins standing in forearms, three grinding reps",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey", "motivated_source": "morning_light_through_blinds"},
            "atmosphere": {"ambient_motion": "slight_strain_breathing"},
            "materials_present": ["barbell", "weight plates", "vinyl bench"],
        },
        "composition": {"shot": "medium_shot", "angle": "slight_low", "lens": "35mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "bench_presses_three_reps", "posture": "lying",
             "emotion": "focused_effort", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_ceiling", "screen_position": "frame_center",
             "looking_at": "barbell", "clothing_state": "base", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": [], "props_interacted": ["barbell"], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s03: CU — Drew racks bar, sits up breathing hard
    {
        "frame_id": fid(3), "scene_id": "scene_03", "sequence_index": 3,
        "formula_tag": "F11", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Drew racks the bar with a clang and sits up, breathing hard. Sweat on his forehead.",
        "source_text": "He racks the bar with a clang and sits up, breathing hard.",
        "suggested_duration": 4,
        "action_summary": "Drew racks barbell with a metallic clang, sits up on bench edge breathing hard",
        "emotional_arc": "static",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey", "motivated_source": "morning_light_through_blinds"},
            "atmosphere": {"ambient_motion": "heavy_breathing"},
            "materials_present": ["barbell", "weight rack", "vinyl bench"],
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "racks_bar_sits_up_breathing_hard", "posture": "sitting",
             "emotion": "exhausted_neutral", "emotion_intensity": 0.4, "spatial_position": "center_frame",
             "facing_direction": "three_quarter", "eye_direction": "forward", "screen_position": "frame_center",
             "looking_at": "floor", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": [], "props_interacted": ["barbell"], "delta_fields": ["action", "posture", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s04: Drew reaches for phone, types with both thumbs
    {
        "frame_id": fid(4), "scene_id": "scene_03", "sequence_index": 4,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Drew reaches for his phone on the nightstand. Types with both thumbs, fast and clumsy. Waits. Nothing.",
        "source_text": "He reaches for his phone on the nightstand. Types with both thumbs, fast and clumsy. Waits. Nothing.",
        "suggested_duration": 5,
        "action_summary": "Drew grabs phone from nightstand, types rapidly with both thumbs, stares at screen — no response",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey_plus_phone_glow", "motivated_source": "morning_light_and_phone_screen"},
            "atmosphere": {},
            "materials_present": ["phone", "nightstand"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "grabs_phone_types_waits", "posture": "sitting",
             "emotion": "hopeful_anxious", "emotion_intensity": 0.5, "spatial_position": "center_frame",
             "facing_direction": "three_quarter", "eye_direction": "at_phone", "screen_position": "frame_center",
             "looking_at": "phone", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": ["phone"], "props_interacted": [], "delta_fields": ["action", "emotion", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # f_s05: CU — FaceTime call spinning, ringing, drops
    {
        "frame_id": fid(5), "scene_id": "scene_03", "sequence_index": 5,
        "formula_tag": "F11", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Phone screen: FaceTime call spins. Rings. Rings. Drops. The silence of a phone that won't connect.",
        "source_text": "He opens FaceTime. The call spins. Rings. Rings. Drops. Drew stares at the screen. The silence of a phone that won't connect — that specific, awful silence.",
        "suggested_duration": 6,
        "action_summary": "Close on phone screen — FaceTime spinning circle, ringing pattern, then call dropped. Awful silence.",
        "emotional_arc": "falling",
        "visual_flow_element": "detail",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "cool_blue_phone_glow", "motivated_source": "phone_screen"},
            "atmosphere": {"ambient_motion": "silence"},
            "materials_present": ["phone screen", "Drew's hands"],
            "foreground_objects": ["phone screen with FaceTime UI"],
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "partial", "action": "stares_at_dropped_call", "posture": "sitting",
             "emotion": "confused_worry", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_phone", "screen_position": "frame_center",
             "looking_at": "phone", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": ["phone"], "delta_fields": ["emotion", "frame_role"]},
        ],
        "dialogue_ids": [],
    },

    # f_s06: Drew tries again — spinning circle, voicemail
    {
        "frame_id": fid(6), "scene_id": "scene_03", "sequence_index": 6,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "He tries again. Spinning circle. Ringtone cycling. Then: voicemail. His jaw clenches. Hand tightens around phone. Something is wrong.",
        "source_text": "He tries again. The spinning circle. The ringtone cycling through its pattern. Then: voicemail. His jaw clenches. His hand tightens around the phone. Something is wrong.",
        "suggested_duration": 6,
        "action_summary": "Drew redials — spinning circle, ringtone cycling, voicemail. Jaw clenches, hand tightens on phone",
        "emotional_arc": "falling",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey", "motivated_source": "morning_light_through_blinds"},
            "atmosphere": {"ambient_motion": "tense_silence"},
            "materials_present": ["phone"],
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "redials_gets_voicemail_jaw_clenches", "posture": "sitting",
             "emotion": "growing_dread", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "three_quarter", "eye_direction": "at_phone", "screen_position": "frame_center",
             "looking_at": "phone", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": ["phone"], "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s07: Drew throws phone at wall
    {
        "frame_id": fid(7), "scene_id": "scene_03", "sequence_index": 7,
        "formula_tag": "F03", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Drew hurls the phone at the wall. It hits with a crack and drops behind the bed, disappearing into the gap between mattress and drywall.",
        "source_text": "He throws the phone at the wall. It hits with a crack and drops behind the bed, disappearing into the gap between mattress and drywall.",
        "suggested_duration": 4,
        "action_summary": "Drew hurls phone at wall — CRACK — it drops behind bed into gap between mattress and drywall",
        "emotional_arc": "peak",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey", "motivated_source": "morning_light_through_blinds"},
            "atmosphere": {"ambient_motion": "impact_dust"},
            "materials_present": ["phone", "drywall", "mattress"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "whip_pan", "focus": "action"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "hurls_phone_at_wall", "posture": "sitting",
             "emotion": "frustration_erupting", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "profile_right", "eye_direction": "at_wall", "screen_position": "frame_left",
             "looking_at": "wall", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": [], "props_interacted": ["phone"], "delta_fields": ["action", "emotion", "props_held", "facing_direction"]},
        ],
        "dialogue_ids": [],
    },

    # f_s08: Drew sits still — hands on knees
    {
        "frame_id": fid(8), "scene_id": "scene_03", "sequence_index": 8,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Drew sits on the bench. Hands on his knees. Still. The stillness of a man whose world has gone quiet.",
        "source_text": "Drew sits on the bench. Hands on his knees. Still.",
        "suggested_duration": 5,
        "action_summary": "Drew sits motionless on bench, hands on knees, utterly still in the grey morning light",
        "emotional_arc": "falling",
        "visual_flow_element": "pause",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey", "motivated_source": "morning_light_through_blinds"},
            "atmosphere": {"ambient_motion": "dead_silence", "temperature_feel": "cold"},
            "materials_present": ["vinyl bench"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "sits_motionless_hands_on_knees", "posture": "sitting",
             "emotion": "devastated_stillness", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "three_quarter", "eye_direction": "at_floor", "screen_position": "frame_center",
             "looking_at": "floor", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": [], "delta_fields": ["action", "emotion", "eye_direction"]},
        ],
        "dialogue_ids": [],
    },

    # f_s09: Camera push-in — the idea forming
    {
        "frame_id": fid(9), "scene_id": "scene_03", "sequence_index": 9,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "Camera pushes in SLOW — past the weight rack, past the Power Rangers poster, into the geography of his face. Eyes working. Thought forming — not fast, not articulate, but absolute.",
        "source_text": "The camera pushes in — SLOW, deliberate — past the weight rack, past the Power Rangers poster, into the geography of his face. His eyes are working. You can see the thought forming — not fast, not articulate, but absolute.",
        "suggested_duration": 8,
        "action_summary": "Slow deliberate push-in past weight rack and poster into Drew's face — thought visibly forming behind his eyes",
        "emotional_arc": "rising",
        "visual_flow_element": "motion",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey", "motivated_source": "morning_light_through_blinds"},
            "atmosphere": {"ambient_motion": "profound_silence"},
            "materials_present": ["weight rack", "poster", "bench"],
            "foreground_objects": ["weight rack passing by"],
            "midground_detail": "Power Rangers poster sliding past",
            "background_depth": "Drew's face, resolving into sharp focus",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "slow_push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "sits_still_idea_forming_behind_eyes", "posture": "sitting",
             "emotion": "dawning_resolve", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "internal_focus", "screen_position": "frame_center",
             "looking_at": "internal", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": [], "delta_fields": ["emotion", "eye_direction", "looking_at"]},
        ],
        "dialogue_ids": [],
    },

    # f_s10: BOOM — chin lifts, eyes sharpen
    {
        "frame_id": fid(10), "scene_id": "scene_03", "sequence_index": 10,
        "formula_tag": "F03", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "narrative_beat": "BOOM. The idea hits. His chin lifts. His eyes sharpen. Pure determination crystallizes.",
        "source_text": "BOOM. The idea hits. His chin lifts. His eyes sharpen.",
        "suggested_duration": 3,
        "action_summary": "The idea hits — Drew's chin lifts, eyes sharpen with fierce determination",
        "emotional_arc": "peak",
        "visual_flow_element": "beat",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "cool_grey_warming", "motivated_source": "morning_light_through_blinds"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "extreme_close_up", "angle": "eye_level", "lens": "100mm T1.4", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "chin_lifts_eyes_sharpen_idea_hits", "posture": "sitting",
             "emotion": "fierce_determination", "emotion_intensity": 0.95, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_camera", "screen_position": "frame_center",
             "looking_at": "camera", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": [], "delta_fields": ["action", "emotion", "eye_direction"]},
        ],
        "dialogue_ids": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # BEAT 2: EXT. DREW'S HOUSE — DRIVEWAY — MOMENTS LATER (Tyler waxing, Drew departs)
    # ═══════════════════════════════════════════════════════════════════

    # f_s11: Establishing — Tyler shirtless waxing Charger
    {
        "frame_id": fid(11), "scene_id": "scene_03", "sequence_index": 11,
        "formula_tag": "F07", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Sunlight pours over driveway. Tyler stands shirtless, music blasting from portable speaker. Works microfiber cloth over Charger's hood — slow circular strokes, treating the paint like holy ground. Car gleams black and chrome.",
        "source_text": "Sunlight pours over the driveway. Tyler stands shirtless in the morning heat, music blasting from a portable speaker on the ground. He works a microfiber cloth over the hood of his Dodge Charger — slow, circular strokes, treating the paint like holy ground. The car gleams black and chrome in the sun.",
        "suggested_duration": 7,
        "action_summary": "Tyler waxes Charger's hood with loving circular strokes, shirtless in blazing sun, music blasting from speaker",
        "emotional_arc": "static",
        "visual_flow_element": "establishment",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun", "shadow_behavior": "short_hard_shadows"},
            "atmosphere": {"weather": "clear", "ambient_motion": "music_blasting_heat_shimmer", "temperature_feel": "hot"},
            "materials_present": ["asphalt driveway", "black car paint", "chrome", "microfiber cloth", "portable speaker"],
            "foreground_objects": ["portable speaker on ground"],
            "midground_detail": "Tyler working cloth over gleaming hood",
            "background_depth": "House siding, garage door, suburban street",
        },
        "background": {
            "visible_description": "Suburban driveway, Dodge Charger gleaming black and chrome, house behind",
            "camera_facing": "south",
            "background_action": "Music blasting, heat shimmer on asphalt",
            "background_sound": "Music from speaker, cloth on paint, distant neighborhood",
            "depth_layers": ["foreground: speaker on ground", "midground: Tyler at Charger hood", "far: house, garage, street"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T5.6", "movement": "static", "focus": "environment"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "waxes_charger_hood_loving_strokes", "posture": "standing",
             "emotion": "peaceful_pride", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "at_car", "screen_position": "frame_center",
             "looking_at": "prop_005_dodge_charger", "clothing_state": "base", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s12: Drew emerges, straddles bike, buckles helmet
    {
        "frame_id": fid(12), "scene_id": "scene_03", "sequence_index": 12,
        "formula_tag": "F01", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Drew emerges from side door. Straddles his bike, buckles helmet with a decisive snap, plants one foot on pedal.",
        "source_text": "Drew emerges from the side door. He straddles his bike, buckles his helmet with a decisive snap, and plants one foot on the pedal.",
        "suggested_duration": 5,
        "action_summary": "Drew strides out side door, straddles bike, snaps helmet buckle decisively, foot on pedal ready to launch",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {"weather": "clear", "temperature_feel": "hot"},
            "materials_present": ["bicycle", "helmet", "driveway asphalt"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "straddles_bike_buckles_helmet", "posture": "standing",
             "emotion": "determined_resolve", "emotion_intensity": 0.8, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "eye_direction": "forward", "screen_position": "frame_right",
             "looking_at": "street", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers", "helmet"],
             "props_held": [], "props_interacted": ["prop_003_drews_bike"], "delta_fields": ["all"]},
            {"cast_id": "cast_004_tyler", "frame_role": "background", "action": "continues_waxing", "posture": "standing",
             "emotion": "peaceful_pride", "emotion_intensity": 0.5, "spatial_position": "frame_left",
             "facing_direction": "away", "eye_direction": "at_car", "screen_position": "frame_left",
             "looking_at": "prop_005_dodge_charger", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "delta_fields": ["spatial_position", "frame_role"]},
        ],
        "dialogue_ids": [],
    },

    # f_s13: Tyler — "Where are you going?" (WIDE, static)
    {
        "frame_id": fid(13), "scene_id": "scene_03", "sequence_index": 13,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler raises voice over music, squinting at Drew on the bike.",
        "source_text": "TYLER (raising his voice over the music, squinting) Where are you going?",
        "suggested_duration": 4,
        "action_summary": "Tyler squints at Drew, raising voice over blasting music to ask where he's going",
        "emotional_arc": "static",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {"ambient_motion": "music_blasting"},
            "materials_present": ["asphalt", "car", "bicycle"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "squints_raises_voice_over_music", "posture": "standing",
             "emotion": "curious_amusement", "emotion_intensity": 0.5, "spatial_position": "frame_left",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_left",
             "looking_at": "cast_001_drew", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "delta_fields": ["action", "emotion", "facing_direction"]},
            {"cast_id": "cast_001_drew", "frame_role": "object", "action": "grips_handlebars_on_bike", "posture": "standing",
             "emotion": "determined_resolve", "emotion_intensity": 0.8, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "screen_position": "frame_right",
             "looking_at": "cast_004_tyler", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers", "helmet"],
             "delta_fields": ["looking_at"]},
        ],
        "dialogue_ids": [],
    },

    # f_s14: Drew — "I'm going to get my girl back!" (MS, static)
    {
        "frame_id": fid(14), "scene_id": "scene_03", "sequence_index": 14,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Drew shouts back, gripping handlebars, fire in his eyes.",
        "source_text": "DREW (shouting back, gripping handlebars) I'm going to get my girl back!",
        "suggested_duration": 4,
        "action_summary": "Drew shouts back at Tyler with fierce conviction, gripping handlebars tight",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {},
            "materials_present": ["bicycle", "helmet"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "shouts_declaration_gripping_handlebars", "posture": "standing",
             "emotion": "fierce_determination", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_004_tyler", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers", "helmet"],
             "props_held": [], "props_interacted": ["prop_003_drews_bike"], "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s15: Tyler — "What did you say?" (MS, static)
    {
        "frame_id": fid(15), "scene_id": "scene_03", "sequence_index": 15,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler cups his ear, can't hear over the music.",
        "source_text": "TYLER (cupping his ear) What did you say?",
        "suggested_duration": 3,
        "action_summary": "Tyler cups his ear, squinting, genuinely can't hear over blasting music",
        "emotional_arc": "static",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {"ambient_motion": "music_blasting"},
            "materials_present": [],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "cups_ear_squinting", "posture": "standing",
             "emotion": "amused_confusion", "emotion_intensity": 0.5, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "delta_fields": ["action"]},
        ],
        "dialogue_ids": [],
    },

    # f_s16: Drew — "I'M GOING TO GET MY GIRL BACK!" louder, standing on pedals (MS, push-in)
    {
        "frame_id": fid(16), "scene_id": "scene_03", "sequence_index": 16,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Drew louder now, standing on the pedals, full volume declaration.",
        "source_text": "DREW (louder, standing on the pedals) I'M GOING TO GET MY GIRL BACK!",
        "suggested_duration": 4,
        "action_summary": "Drew stands on pedals, screaming at full volume — I'M GOING TO GET MY GIRL BACK!",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {},
            "materials_present": ["bicycle"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "stands_on_pedals_screaming_declaration", "posture": "standing",
             "emotion": "explosive_determination", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_004_tyler", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers", "helmet"],
             "props_held": [], "props_interacted": ["prop_003_drews_bike"], "delta_fields": ["action", "posture", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s17: Tyler reaction — cloth drops, slow grin
    {
        "frame_id": fid(17), "scene_id": "scene_03", "sequence_index": 17,
        "formula_tag": "F02", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler straightens. The cloth drops to his hip. A slow grin spreads across his face.",
        "source_text": "Tyler straightens. The cloth drops to his hip. A slow grin spreads.",
        "suggested_duration": 4,
        "action_summary": "Tyler straightens up, cloth drops to his hip, slow grin spreading — genuinely touched",
        "emotional_arc": "rising",
        "visual_flow_element": "reaction",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {},
            "materials_present": ["microfiber cloth"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "straightens_cloth_drops_slow_grin", "posture": "standing",
             "emotion": "genuine_pride", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "delta_fields": ["action", "emotion", "posture"]},
        ],
        "dialogue_ids": [],
    },

    # f_s18: Tyler — "Alright! That's my boy..." (MS, static)
    {
        "frame_id": fid(18), "scene_id": "scene_03", "sequence_index": 18,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler nodding, genuine encouragement. 'That's my boy. It may take a miracle, but you got this!'",
        "source_text": "TYLER (nodding, genuine) Alright! That's my boy. It may take a miracle, but you got this!",
        "suggested_duration": 5,
        "action_summary": "Tyler nods with genuine brotherly pride, encouraging Drew with full-hearted belief",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "nods_genuine_encouragement", "posture": "standing",
             "emotion": "brotherly_pride", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s19: Drew — peace sign, "Peace out, baby bro!" (MS, tracking)
    {
        "frame_id": fid(19), "scene_id": "scene_03", "sequence_index": 19,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Drew throws up the peace sign — two fingers held high — grinning, launching forward on the bike.",
        "source_text": "DREW (grinning, launching forward) Peace out, baby bro!",
        "suggested_duration": 4,
        "action_summary": "Drew throws peace sign high, grins wide, and launches bike forward down driveway",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {},
            "materials_present": ["bicycle"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "tracking", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "peace_sign_launches_forward", "posture": "sitting",
             "emotion": "triumphant_joy", "emotion_intensity": 0.95, "spatial_position": "center_frame",
             "facing_direction": "profile_right", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_004_tyler", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers", "helmet"],
             "props_held": [], "props_interacted": ["prop_003_drews_bike"], "delta_fields": ["action", "posture", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s20: Tyler — salute with cloth, "Good luck, Romeo!" (MS, static)
    {
        "frame_id": fid(20), "scene_id": "scene_03", "sequence_index": 20,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler salutes with the microfiber cloth, grinning. 'Good luck, Romeo!'",
        "source_text": "TYLER (saluting with the microfiber cloth) Good luck, Romeo!",
        "suggested_duration": 4,
        "action_summary": "Tyler salutes Drew with the microfiber cloth, grinning with brotherly affection",
        "emotional_arc": "static",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {},
            "materials_present": ["microfiber cloth"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "salutes_with_cloth_grinning", "posture": "standing",
             "emotion": "amused_affection", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "delta_fields": ["action"]},
        ],
        "dialogue_ids": [],
    },

    # f_s21: Drew disappears down driveway — legs pumping, helmet bobbing
    {
        "frame_id": fid(21), "scene_id": "scene_03", "sequence_index": 21,
        "formula_tag": "F01", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Drew kicks off down the driveway, legs pumping, helmet bobbing. Disappears around the corner.",
        "source_text": "Drew kicks off down the driveway, legs pumping, helmet bobbing. He disappears around the corner.",
        "suggested_duration": 5,
        "action_summary": "Drew pedals furiously down driveway — legs pumping, helmet bobbing — and vanishes around the corner",
        "emotional_arc": "rising",
        "visual_flow_element": "motion",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {"weather": "clear"},
            "materials_present": ["bicycle", "asphalt"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "pedals_furiously_disappears_around_corner", "posture": "sitting",
             "emotion": "determined_excitement", "emotion_intensity": 0.9, "spatial_position": "frame_right_receding",
             "facing_direction": "away", "eye_direction": "forward", "screen_position": "frame_right",
             "looking_at": "road_ahead", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers", "helmet"],
             "props_held": [], "props_interacted": ["prop_003_drews_bike"], "delta_fields": ["action", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s22: Tyler shakes head, smirks, turns back to car
    {
        "frame_id": fid(22), "scene_id": "scene_03", "sequence_index": 22,
        "formula_tag": "F02", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler shakes his head. Smirks. Turns back to the car, runs cloth along fender with loving touch.",
        "source_text": "Tyler shakes his head. Smirks. Turns back to his car, runs the cloth along the fender with a loving touch.",
        "suggested_duration": 5,
        "action_summary": "Tyler smirks, shakes head at his crazy brother, turns back to lovingly polish fender",
        "emotional_arc": "falling",
        "visual_flow_element": "reaction",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "direct_morning_sun"},
            "atmosphere": {"ambient_motion": "music_continuing"},
            "materials_present": ["microfiber cloth", "black car paint", "chrome"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "shakes_head_smirks_returns_to_car", "posture": "standing",
             "emotion": "amused_affection", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "at_car", "screen_position": "frame_center",
             "looking_at": "prop_005_dodge_charger", "active_state_tag": "car_wax",
             "clothing_current": ["shirtless", "shorts", "sneakers"],
             "props_held": ["microfiber_cloth"], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "emotion", "facing_direction"]},
        ],
        "dialogue_ids": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # BEAT 3: INT. THE WHITE ROOM — DAY (Molly at work, hiding sadness)
    # ═══════════════════════════════════════════════════════════════════

    # f_s23: Establishing — bridal shop busy, soft music, dress racks
    {
        "frame_id": fid(23), "scene_id": "scene_03", "sequence_index": 23,
        "formula_tag": "F07", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Shop is bright and busy — soft music, dress bags swishing on racks, bell over door chiming occasionally.",
        "source_text": "The shop is bright and busy — soft music playing, dress bags swishing on racks, the bell over the door chiming occasionally.",
        "suggested_duration": 5,
        "action_summary": "Bright busy bridal shop — soft music, dress bags swishing on racks, door bell chiming",
        "emotional_arc": "static",
        "visual_flow_element": "establishment",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_shop_lighting", "shadow_behavior": "soft_even"},
            "atmosphere": {"ambient_motion": "customers_browsing_dresses_swishing", "temperature_feel": "comfortable"},
            "materials_present": ["white satin", "tulle", "lace", "dress bags", "display mirrors"],
            "foreground_objects": ["dress rack with hanging gowns"],
            "midground_detail": "Customers browsing, mirror reflections",
            "background_depth": "Shop entrance, bell above door, more racks",
        },
        "background": {
            "visible_description": "Bright bridal shop interior — racks of white dresses, mirrors, customers browsing",
            "camera_facing": "east",
            "background_action": "Dress bags swishing, customers touching fabric, door bell chiming",
            "background_sound": "Soft music, fabric rustling, door bell, quiet conversation",
            "depth_layers": ["foreground: dress rack", "midground: customers at mirror", "far: shop entrance, bell"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "slow_pan", "focus": "environment"},
        "cast_present": [],
        "dialogue_ids": [],
    },

    # f_s24: Molly carries wedding dress, navigating between customers
    {
        "frame_id": fid(24), "scene_id": "scene_03", "sequence_index": 24,
        "formula_tag": "F01", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly carries a wedding dress on its padded hanger, navigating between customers. Passes a bride-to-be posing in front of full-length mirror, surrounded by tearful friends.",
        "source_text": "Molly carries a wedding dress on its padded hanger, navigating between customers. She passes a BRIDE-TO-BE posing in front of a full-length mirror, surrounded by friends who are already tearing up.",
        "suggested_duration": 6,
        "action_summary": "Molly weaves through shop carrying a gown on hanger, passing bride posing in mirror with tearful friends",
        "emotional_arc": "static",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_shop_lighting"},
            "atmosphere": {"ambient_motion": "customers_emotional_moment"},
            "materials_present": ["wedding dress on hanger", "full-length mirror"],
            "foreground_objects": ["Molly with dress"],
            "midground_detail": "Bride-to-be in mirror, friends tearing up",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "tracking", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "carries_wedding_dress_navigating_shop", "posture": "walking",
             "emotion": "professional_warmth", "emotion_intensity": 0.5, "spatial_position": "center_frame",
             "facing_direction": "profile_right", "eye_direction": "forward", "screen_position": "frame_center",
             "looking_at": "path_ahead", "clothing_state": "base", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "props_held": ["prop_008_wedding_dress"], "props_interacted": [], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s25: Molly turns to bride — "I'd say yes to that dress!"
    {
        "frame_id": fid(25), "scene_id": "scene_03", "sequence_index": 25,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly pauses. Turns to bride with full, warm smile. Genuine, encouraging.",
        "source_text": "MOLLY (genuine, encouraging) I'd say yes to that dress! It's perfect on you.",
        "suggested_duration": 4,
        "action_summary": "Molly pauses, turns to bride-to-be with warm encouraging smile and professional compliment",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_shop_lighting"},
            "atmosphere": {},
            "materials_present": ["wedding dress", "mirror"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "turns_to_bride_warm_smile_encouragement", "posture": "standing",
             "emotion": "genuine_warmth", "emotion_intensity": 0.7, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "at_other_character", "screen_position": "frame_left",
             "looking_at": "bride_to_be", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "props_held": ["prop_008_wedding_dress"], "delta_fields": ["action", "emotion", "facing_direction"]},
        ],
        "dialogue_ids": [],
    },

    # f_s26: Bride reaction — "Ahh. Thank you!"
    {
        "frame_id": fid(26), "scene_id": "scene_03", "sequence_index": 26,
        "formula_tag": "F02", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Bride, hand to chest, beaming. 'Ahh. Thank you!'",
        "source_text": "BRIDE (hand to chest, beaming) Ahh. Thank you!",
        "suggested_duration": 3,
        "action_summary": "Bride places hand to chest, beaming with gratitude at Molly's kind words",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_shop_lighting"},
            "atmosphere": {},
            "materials_present": ["wedding dress", "mirror"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [],
        "dialogue_ids": [],
    },

    # f_s27: Molly's proud smile fades — sadness beneath
    {
        "frame_id": fid(27), "scene_id": "scene_03", "sequence_index": 27,
        "formula_tag": "F02", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly flashes big proud smile, winks with real warmth, then heads toward racks. Beneath the smile — sadness in the set of her mouth, weight in the way she moves.",
        "source_text": "Molly flashes a big, proud smile. She winks — a gesture that carries real warmth — and heads toward the clothing racks, the dress swaying in her hand. Beneath the smile, something sits. A sadness in the set of her mouth. A weight in the way she moves.",
        "suggested_duration": 6,
        "action_summary": "Molly winks warmly then turns away — smile fading to reveal sadness in her mouth, heaviness in her step",
        "emotional_arc": "falling",
        "visual_flow_element": "reaction",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_shop_lighting"},
            "atmosphere": {"ambient_motion": "dress_swaying_in_hand"},
            "materials_present": ["wedding dress on hanger", "clothing racks"],
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "tracking", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "winks_then_smile_fades_sadness_beneath", "posture": "walking",
             "emotion": "hidden_sadness", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "forward", "screen_position": "frame_center",
             "looking_at": "racks_ahead", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "props_held": ["prop_008_wedding_dress"], "delta_fields": ["action", "emotion", "facing_direction"]},
        ],
        "dialogue_ids": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # BEAT 4: INT. THE WHITE ROOM — CLOTHING RACKS (Drew finds Molly)
    # ═══════════════════════════════════════════════════════════════════

    # f_s28: Molly glides past dense dress rack — fabric brushing shoulders
    {
        "frame_id": fid(28), "scene_id": "scene_03", "sequence_index": 28,
        "formula_tag": "F01", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly glides past dense rack of dresses — white satin, tulle, lace — fabric brushing her shoulders.",
        "source_text": "Molly glides past a dense rack of dresses — white satin, tulle, lace — the fabric brushing her shoulders as she moves.",
        "suggested_duration": 4,
        "action_summary": "Molly moves through dense dress racks, white fabric brushing her shoulders",
        "emotional_arc": "static",
        "visual_flow_element": "motion",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_shop_lighting", "shadow_behavior": "dappled_through_dresses"},
            "atmosphere": {"ambient_motion": "fabric_brushing_rustling"},
            "materials_present": ["white satin", "tulle", "lace", "padded hangers"],
            "foreground_objects": ["dense dress racks"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "tracking", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "glides_past_dress_rack_fabric_brushing", "posture": "walking",
             "emotion": "quiet_melancholy", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "profile_right", "eye_direction": "forward", "screen_position": "frame_center",
             "looking_at": "path_ahead", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "props_held": [], "delta_fields": ["action", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # f_s29: Drew's whisper — "Pssst... Molly." Molly's head tilts.
    {
        "frame_id": fid(29), "scene_id": "scene_03", "sequence_index": 29,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "A faint voice from somewhere in the racks. Stage whisper: 'Pssst... Molly.' Molly stops. Her head tilts.",
        "source_text": "DREW (O.S.) (stage whisper, from somewhere in the racks) Pssst... Molly. Molly stops. Her head tilts.",
        "suggested_duration": 4,
        "action_summary": "Drew's stage whisper floats from between racks — Molly freezes, head tilting, confused",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_shop_lighting"},
            "atmosphere": {"ambient_motion": "fabric_rustling_faint_voice"},
            "materials_present": ["dress racks", "white fabric"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "handheld", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "stops_head_tilts_hearing_voice", "posture": "standing",
             "emotion": "confused_recognition", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "three_quarter", "eye_direction": "searching", "screen_position": "frame_center",
             "looking_at": "dress_racks", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "props_held": [], "delta_fields": ["action", "emotion", "posture"]},
        ],
        "dialogue_ids": [],
    },

    # f_s30: Molly — "Drew...?" parts the dresses (CU, handheld)
    {
        "frame_id": fid(30), "scene_id": "scene_03", "sequence_index": 30,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly parts the dresses, confused. 'Drew...?'",
        "source_text": "MOLLY (confused, parting the dresses) Drew...?",
        "suggested_duration": 3,
        "action_summary": "Molly parts hanging dresses with both hands, peering between gowns — 'Drew...?'",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white", "motivated_source": "soft_overhead_diffused_through_fabric"},
            "atmosphere": {"ambient_motion": "fabric_parting"},
            "materials_present": ["white dresses", "hangers"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "handheld", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "parts_dresses_peering_through", "posture": "standing",
             "emotion": "hopeful_confusion", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "searching", "screen_position": "frame_center",
             "looking_at": "between_racks", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "props_held": [], "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s31: Drew revealed — crouched between gowns, eyes bright, reaching for her hand
    {
        "frame_id": fid(31), "scene_id": "scene_03", "sequence_index": 31,
        "formula_tag": "F01", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Behind second row of hanging gowns — Drew. Crouched, eyes bright, reaching for her hand. He pulls her in gently. Dresses close behind them like a curtain.",
        "source_text": "Behind the second row, in a gap between hanging gowns — Drew. Crouched, eyes bright, reaching for her hand. He pulls her in gently. The dresses close behind them like a curtain.",
        "suggested_duration": 5,
        "action_summary": "Drew crouches between gowns, eyes bright, reaches for Molly's hand and pulls her into the hidden gap — dresses close like curtain",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_filtering_through_white_fabric"},
            "atmosphere": {"ambient_motion": "dresses_closing_behind"},
            "materials_present": ["white gowns", "fabric walls"],
            "foreground_objects": ["hanging dresses parted"],
            "midground_detail": "Drew crouched in gap between gown rows",
        },
        "composition": {"shot": "medium_shot", "angle": "slight_low", "lens": "35mm T2.0", "movement": "push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "crouches_between_gowns_reaches_for_hand", "posture": "crouching",
             "emotion": "urgent_tenderness", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "props_held": [], "delta_fields": ["all"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "pulled_in_gently", "posture": "standing",
             "emotion": "surprised_joy", "emotion_intensity": 0.8, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s32: Molly — "What are you doing here?!" (2-SHOT, tight, static)
    {
        "frame_id": fid(32), "scene_id": "scene_03", "sequence_index": 32,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly whisper-shouts, hands on his arms. 'What are you doing here?!'",
        "source_text": "MOLLY (CONT'D) (whisper-shouting, hands on his arms) What are you doing here?!",
        "suggested_duration": 4,
        "action_summary": "Molly whisper-shouts at Drew, hands gripping his arms, hidden between the dress racks",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {"ambient_motion": "whispered_urgency"},
            "materials_present": ["white gowns surrounding"],
        },
        "composition": {"shot": "two_shot_tight", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "whisper_shouts_hands_on_his_arms", "posture": "standing",
             "emotion": "shocked_joy", "emotion_intensity": 0.8, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "at_other_character", "screen_position": "frame_left",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
            {"cast_id": "cast_001_drew", "frame_role": "object", "action": "holding_her_looking_urgent", "posture": "crouching",
             "emotion": "urgent_love", "emotion_intensity": 0.8, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s33: Drew — "Why didn't you return my messages?" (2-SHOT, push-in)
    {
        "frame_id": fid(33), "scene_id": "scene_03", "sequence_index": 33,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew holds both her hands, urgent. 'Why didn't you return my messages?'",
        "source_text": "DREW (holding both her hands, urgent) Why didn't you return my messages?",
        "suggested_duration": 4,
        "action_summary": "Drew grips both Molly's hands, leaning in urgently — demanding to know why she didn't respond",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": ["white gowns"],
        },
        "composition": {"shot": "two_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "holds_both_hands_urgent_question", "posture": "crouching",
             "emotion": "desperate_urgency", "emotion_intensity": 0.8, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "brightness_draining_from_face", "posture": "standing",
             "emotion": "joy_fading_to_sadness", "emotion_intensity": 0.7, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "at_other_character", "screen_position": "frame_left",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s34: Molly — "My Papa took my phone away." (CU, static)
    {
        "frame_id": fid(34), "scene_id": "scene_03", "sequence_index": 34,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Brightness drains from Molly's face. She looks down at their joined hands. Quiet, sad. 'My Papa took my phone away.'",
        "source_text": "MOLLY (quiet, sad) My Papa took my phone away.",
        "suggested_duration": 4,
        "action_summary": "Molly looks down at their joined hands, face fallen, quietly reveals her father took her phone",
        "emotional_arc": "falling",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": ["white gowns"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "looks_down_at_joined_hands_sad", "posture": "standing",
             "emotion": "quiet_sadness", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_hands", "screen_position": "frame_center",
             "looking_at": "joined_hands", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion", "eye_direction"]},
        ],
        "dialogue_ids": [],
    },

    # f_s35: Drew — "He can't do that." (CU, static)
    {
        "frame_id": fid(35), "scene_id": "scene_03", "sequence_index": 35,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew's brow furrows, indignant. 'He can't do that.'",
        "source_text": "DREW (brow furrowing, indignant) He can't do that.",
        "suggested_duration": 3,
        "action_summary": "Drew's brow furrows with indignation — he can't believe Greg took her phone",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "brow_furrows_indignant", "posture": "crouching",
             "emotion": "righteous_indignation", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s36: Molly — not allowed to see Drew, babies revelation (CU, static)
    {
        "frame_id": fid(36), "scene_id": "scene_03", "sequence_index": 36,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly shrugs small, the weight visible. Tells Drew she's not allowed to see him anymore. Drew's grip tightens.",
        "source_text": "MOLLY (small shrug, the weight of it visible) Well... he did. And he said I'm not allowed to see you anymore. That's what I heard him say to Mommy...",
        "suggested_duration": 6,
        "action_summary": "Molly gives small defeated shrug, reveals she's forbidden from seeing Drew — the weight of it visible in every line of her body",
        "emotional_arc": "falling",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": ["white gowns"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "small_shrug_weight_visible_reveals_forbidden", "posture": "standing",
             "emotion": "heavy_resignation", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s37: Drew reaction — "That's no fair." (MS, static)
    {
        "frame_id": fid(37), "scene_id": "scene_03", "sequence_index": 37,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew's grip tightens on her hands. Eyes search her face. Shakes head slowly. 'That's no fair.'",
        "source_text": "DREW (shaking his head slowly) That's no fair.",
        "suggested_duration": 4,
        "action_summary": "Drew shakes head slowly, grip tightening, simple words carrying enormous weight",
        "emotional_arc": "falling",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "shakes_head_grip_tightens", "posture": "crouching",
             "emotion": "hurt_disbelief", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s38: Molly — babies revelation, didn't sign (CU, slow push-in)
    {
        "frame_id": fid(38), "scene_id": "scene_03", "sequence_index": 38,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly swallows. Chin drops. Voice barely above whisper. Eyes wet. 'They also said we shouldn't have babies.' Then steady, brave: 'I don't know, Drew. They wanted me to sign a paper... But I didn't sign it.'",
        "source_text": "MOLLY (looking up, eyes wet) They also said we shouldn't have babies. [...] MOLLY (steady, brave, holding his gaze) I don't know, Drew. They wanted me to sign a paper at the doctor's that says I don't want babies. But I didn't sign it.",
        "suggested_duration": 10,
        "action_summary": "Molly reveals the sterilization attempt — eyes wet, then steadying with quiet bravery as she declares she refused to sign",
        "emotional_arc": "falling",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {"ambient_motion": "profound_stillness"},
            "materials_present": ["white gowns"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "slow_push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "reveals_sterilization_refused_to_sign", "posture": "standing",
             "emotion": "vulnerable_bravery", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s39: Drew — "Oh man! Why not?!" eyes widening, rocked (CU, static)
    {
        "frame_id": fid(39), "scene_id": "scene_03", "sequence_index": 39,
        "formula_tag": "F02", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew's eyes widen. Rocked by the revelation. 'Oh man! Why not?!'",
        "source_text": "DREW (eyes widening, rocked) Oh man! Why not?!",
        "suggested_duration": 3,
        "action_summary": "Drew's eyes go wide — physically rocked by the revelation about babies",
        "emotional_arc": "falling",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "eyes_widen_rocked_by_revelation", "posture": "crouching",
             "emotion": "shocked_horror", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s40: Drew pulls her close — foreheads nearly touching — "This is our life" (ECU, slow push-in)
    {
        "frame_id": fid(40), "scene_id": "scene_03", "sequence_index": 40,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew pulls her closer, foreheads nearly touching, hands wrapped around hers completely. Intense, focused, every word deliberate: 'This is our life, Molly. And I am in love with you! IN LOVE!!!'",
        "source_text": "DREW (intense, focused, every word deliberate) Listen to me very carefully. This is our life, Molly. And I am in love with you! IN LOVE!!!",
        "suggested_duration": 8,
        "action_summary": "Drew pulls Molly close, foreheads nearly touching, delivers fierce declaration of love — every word deliberate and absolute",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {"ambient_motion": "white_dresses_framing_them"},
            "materials_present": ["white gowns"],
        },
        "composition": {"shot": "extreme_close_up", "angle": "eye_level", "lens": "100mm T1.4", "movement": "slow_push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "pulls_close_foreheads_touching_fierce_declaration", "posture": "crouching",
             "emotion": "fierce_passionate_love", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "locked_on_hers", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "held_close_foreheads_nearly_touching", "posture": "standing",
             "emotion": "tears_forming_love", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "locked_on_his", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s41: Molly — "I'm in love with you too, Drew." (ECU, static)
    {
        "frame_id": fid(41), "scene_id": "scene_03", "sequence_index": 41,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly, tears forming, smiling through them. 'I'm in love with you too, Drew.'",
        "source_text": "MOLLY (tears forming, smiling through them) I'm in love with you too, Drew.",
        "suggested_duration": 4,
        "action_summary": "Molly smiles through forming tears — returning Drew's declaration with equal conviction",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": ["white gowns"],
        },
        "composition": {"shot": "extreme_close_up", "angle": "eye_level", "lens": "100mm T1.4", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "smiles_through_tears_declares_love", "posture": "standing",
             "emotion": "tearful_radiant_love", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "locked_on_his", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s42: Drew thinking — "Think... Think... THINK!" (CU, handheld)
    {
        "frame_id": fid(42), "scene_id": "scene_03", "sequence_index": 42,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew's jaw works. Eyes dart — thinking, gears visible. Squeezes her hands. Muttering: 'Think... Think... THINK!'",
        "source_text": "DREW (muttering, intense) Think... Think... THINK!",
        "suggested_duration": 5,
        "action_summary": "Drew's eyes dart, jaw working, gears turning visibly — muttering Think Think THINK with increasing intensity",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "handheld", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "eyes_darting_jaw_working_muttering_think", "posture": "crouching",
             "emotion": "desperate_concentration", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "darting", "screen_position": "frame_center",
             "looking_at": "internal", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion", "eye_direction"]},
        ],
        "dialogue_ids": [],
    },

    # f_s43: Drew — "Ok. I got it!" face transforms (CU, static)
    {
        "frame_id": fid(43), "scene_id": "scene_03", "sequence_index": 43,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "A beat. Face transforms — cloud breaks, sun comes out. Eyes snap to hers. 'Ok. I got it!'",
        "source_text": "DREW (CONT'D) (eyes snapping to hers) Ok. I got it!",
        "suggested_duration": 3,
        "action_summary": "Drew's face transforms — the plan crystallizes, eyes snap to Molly's with breakthrough certainty",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "face_transforms_eureka_eyes_snap_to_hers", "posture": "crouching",
             "emotion": "triumphant_breakthrough", "emotion_intensity": 0.95, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion", "eye_direction"]},
        ],
        "dialogue_ids": [],
    },

    # f_s44: Molly — "What is it?!" leaning in hopeful (CU, push-in)
    {
        "frame_id": fid(44), "scene_id": "scene_03", "sequence_index": 44,
        "formula_tag": "F02", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly leans in, hopeful. 'What is it?!'",
        "source_text": "MOLLY (leaning in, hopeful) What is it?!",
        "suggested_duration": 3,
        "action_summary": "Molly leans in eagerly, hope igniting on her face",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "leans_in_hopeful_eager", "posture": "standing",
             "emotion": "eager_hope", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s45: Drew — the plan: run away, get married, Vegas (2-SHOT, slow push-in)
    {
        "frame_id": fid(45), "scene_id": "scene_03", "sequence_index": 45,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew whispers like it's the most important plan ever conceived: 'We run away together and get married. Just like in the movies. And we live happily ever after.'",
        "source_text": "DREW (whispering like it's the most important plan ever conceived) We run away together and get married. Just like in the movies. And we live happily ever after.",
        "suggested_duration": 8,
        "action_summary": "Drew whispers the great plan — run away, get married, happily ever after — with absolute conviction in every whispered word",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {"ambient_motion": "white_dresses_framing_intimate_moment"},
            "materials_present": ["white gowns surrounding"],
        },
        "composition": {"shot": "two_shot", "angle": "eye_level", "lens": "50mm T1.4", "movement": "slow_push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "whispers_the_plan_absolute_conviction", "posture": "crouching",
             "emotion": "fierce_hope", "emotion_intensity": 1.0, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "eye_direction": "locked_on_hers", "screen_position": "frame_right",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "listening_face_opening_with_wonder", "posture": "standing",
             "emotion": "blooming_faith", "emotion_intensity": 0.9, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "locked_on_his", "screen_position": "frame_left",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s46: Molly — "That's a wonderful idea!" starstruck, giggle (CU, static)
    {
        "frame_id": fid(46), "scene_id": "scene_03", "sequence_index": 46,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly's face opens — sadness dissolves into something bright and fierce. Starstruck, grabs his arm. 'That's a wonderful idea, Drew!' Giggles — first real one since the fallout.",
        "source_text": "MOLLY (starstruck, grabbing his arm) That's a wonderful idea, Drew! She giggles — the first real one since the fallout. Her hand goes to her mouth.",
        "suggested_duration": 5,
        "action_summary": "Molly's face transforms — grabs Drew's arm, starstruck, first real giggle since the fallout",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "starstruck_grabs_arm_giggles", "posture": "standing",
             "emotion": "radiant_starstruck_joy", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s47: Molly — Las Vegas movie idea (CU, push-in)
    {
        "frame_id": fid(47), "scene_id": "scene_03", "sequence_index": 47,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Molly's eyes sparkle, whispering: 'I just saw a movie about two lovers that got married in Las Vegas. It looked so magical!'",
        "source_text": "MOLLY (CONT'D) (eyes sparkling, whispering) I just saw a movie about two lovers that got married in Las Vegas. It looked so magical!",
        "suggested_duration": 5,
        "action_summary": "Molly whispers excitedly about the Vegas wedding movie — eyes sparkling with fairy-tale hope",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "push_in", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "whispers_about_vegas_movie_eyes_sparkling", "posture": "standing",
             "emotion": "dreamy_excitement", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s48: Drew — "I can drive us there!" snaps fingers (MS, static)
    {
        "frame_id": fid(48), "scene_id": "scene_03", "sequence_index": 48,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew snaps his fingers. 'Perfect! I can drive us there!'",
        "source_text": "DREW (snapping his fingers) Perfect! I can drive us there!",
        "suggested_duration": 3,
        "action_summary": "Drew snaps his fingers — plan locking together — 'I can drive us there!'",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "snaps_fingers_plan_forming", "posture": "crouching",
             "emotion": "excited_confidence", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s49: Drew — "No one is going to stop us" promise (ECU, static)
    {
        "frame_id": fid(49), "scene_id": "scene_03", "sequence_index": 49,
        "formula_tag": "F04", "location_id": "loc_005_white_room",
        "time_of_day": "midday",
        "narrative_beat": "Drew grabs both her hands, locks eyes. 'I'll be here tomorrow to pick you up. Look at me.' She looks. He holds her gaze — steady, absolute. 'No one is going to stop us from getting married. No one!'",
        "source_text": "DREW (CONT'D) (fierce, low, a promise) No one is going to stop us from getting married. No one!",
        "suggested_duration": 8,
        "action_summary": "Drew grabs her hands, locks eyes, delivers the unbreakable promise — no one will stop them",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_white_diffused", "motivated_source": "light_through_fabric"},
            "atmosphere": {"ambient_motion": "white_dresses_enclosing_them"},
            "materials_present": ["white gowns"],
        },
        "composition": {"shot": "extreme_close_up", "angle": "eye_level", "lens": "100mm T1.4", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "grabs_hands_locks_eyes_fierce_promise", "posture": "crouching",
             "emotion": "absolute_fierce_promise", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "locked_on_hers", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "base",
             "clothing_current": ["workout shirt", "shorts", "sneakers"],
             "delta_fields": ["action"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "held_gazing_back_with_total_faith", "posture": "standing",
             "emotion": "total_faith", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "locked_on_his", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "active_state_tag": "work",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # BEAT 5: INT. DREW'S BEDROOM — EARLY MORNING (Packing / Escape prep)
    # ═══════════════════════════════════════════════════════════════════

    # f_s50: First light — pale grey edging to gold, room still dark
    {
        "frame_id": fid(50), "scene_id": "scene_03", "sequence_index": 50,
        "formula_tag": "F07", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "dawn",
        "narrative_beat": "First light. Sky through window pale grey edging toward gold. Room still dark. Drew moves with purpose — quiet, focused, more deliberate than we've ever seen.",
        "source_text": "First light. The sky through the window is pale grey edging toward gold. The room is still dark. Drew moves with purpose — quiet, focused, more deliberate than we've ever seen him.",
        "suggested_duration": 5,
        "action_summary": "Pre-dawn light through window — Drew moves with quiet purpose, more deliberate than ever before",
        "emotional_arc": "rising",
        "visual_flow_element": "establishment",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "pre_dawn_blue_gold", "motivated_source": "first_light_through_window", "shadow_behavior": "deep_soft_shadows"},
            "atmosphere": {"weather": "clear", "ambient_motion": "first_light_creeping", "temperature_feel": "cool"},
            "materials_present": ["window glass", "carpet", "furniture silhouettes"],
            "foreground_objects": ["darkened furniture"],
            "background_depth": "Window with pale grey-gold sky",
        },
        "background": {
            "visible_description": "Drew's bedroom in near-darkness, pale pre-dawn light edging through window",
            "camera_facing": "west",
            "background_action": "First light slowly brightening",
            "background_sound": "Dead quiet — distant bird, house creaking",
            "depth_layers": ["foreground: dark furniture", "midground: Drew moving", "far: window, pre-dawn sky"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T2.8", "movement": "static", "focus": "environment"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "moves_with_quiet_purpose", "posture": "standing",
             "emotion": "focused_determination", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "at_bed", "screen_position": "frame_center",
             "looking_at": "under_bed", "active_state_tag": "base",
             "clothing_current": ["undershirt", "jeans", "sneakers"],
             "props_held": [], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s51: Drew pulls duffel from under bed, stuffs clothes
    {
        "frame_id": fid(51), "scene_id": "scene_03", "sequence_index": 51,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "dawn",
        "narrative_beat": "Drew pulls duffel bag from under bed. Stuffs it with clothes — balled t-shirts, jeans, socks shoved into corners. Zips with decisive tug.",
        "source_text": "He pulls a duffel bag from under his bed. Stuffs it with clothes — balled t-shirts, jeans, socks shoved into corners. Zips it with a decisive tug.",
        "suggested_duration": 6,
        "action_summary": "Drew pulls duffel from under bed, stuffs clothes in — balled shirts, jeans, socks — zips decisively",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "pre_dawn_blue_gold", "motivated_source": "first_light_through_window"},
            "atmosphere": {"ambient_motion": "quiet_rustling"},
            "materials_present": ["duffel bag", "clothing", "bed"],
            "foreground_objects": ["duffel bag"],
        },
        "composition": {"shot": "medium_shot", "angle": "slight_high", "lens": "35mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "pulls_duffel_stuffs_clothes_zips", "posture": "kneeling",
             "emotion": "quiet_determination", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "at_bag", "screen_position": "frame_center",
             "looking_at": "duffel_bag", "active_state_tag": "base",
             "clothing_current": ["undershirt", "jeans", "sneakers"],
             "props_held": ["duffel_bag"], "delta_fields": ["action", "posture", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # f_s52: Hawaiian shirt — holds it up, nods, throws it on
    {
        "frame_id": fid(52), "scene_id": "scene_03", "sequence_index": 52,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "dawn",
        "narrative_beat": "Drew pulls loud yellow Hawaiian shirt from closet. Holds it up. Nods. Throws it on over undershirt, unbuttoned.",
        "source_text": "He stands at his closet. Pulls out a loud yellow Hawaiian shirt covered in tropical flowers. Holds it up. Nods. Throws it on over his undershirt, leaving it unbuttoned.",
        "suggested_duration": 5,
        "action_summary": "Drew pulls yellow Hawaiian shirt from closet, holds it up approvingly, throws it on unbuttoned",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "pre_dawn_blue_gold", "motivated_source": "first_light_through_window"},
            "atmosphere": {},
            "materials_present": ["Hawaiian shirt", "closet"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "holds_up_hawaiian_shirt_nods_puts_on", "posture": "standing",
             "emotion": "building_excitement", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_shirt", "screen_position": "frame_center",
             "looking_at": "hawaiian_shirt", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "sneakers"],
             "props_held": [], "delta_fields": ["action", "active_state_tag", "clothing_current"]},
        ],
        "dialogue_ids": [],
    },

    # f_s53: Fanny pack strapped, aviators on, full escape outfit
    {
        "frame_id": fid(53), "scene_id": "scene_03", "sequence_index": 53,
        "formula_tag": "F11", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "dawn",
        "narrative_beat": "Fanny pack — strapped on. Aviator sunglasses — slid onto face, pushed up to forehead. The escape outfit assembles.",
        "source_text": "Fanny pack — strapped on. Aviator sunglasses — slid onto his face, then pushed up to his forehead.",
        "suggested_duration": 4,
        "action_summary": "Drew straps on fanny pack, slides aviator sunglasses on then pushes them up — escape outfit complete",
        "emotional_arc": "rising",
        "visual_flow_element": "detail",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "pre_dawn_blue_gold", "motivated_source": "first_light_through_window"},
            "atmosphere": {},
            "materials_present": ["fanny pack", "aviator sunglasses"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "push_into_detail", "focus": "prop"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "straps_fanny_pack_slides_aviators_on", "posture": "standing",
             "emotion": "quiet_confidence", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_mirror", "screen_position": "frame_center",
             "looking_at": "mirror", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": [], "props_interacted": ["prop_002_fanny_pack"], "delta_fields": ["action", "clothing_current"]},
        ],
        "dialogue_ids": [],
    },

    # f_s54: Envelope — WORK MONEY — tears open, counts cash, stuffs fanny pack
    {
        "frame_id": fid(54), "scene_id": "scene_03", "sequence_index": 54,
        "formula_tag": "F11", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "dawn",
        "narrative_beat": "Envelope propped against mirror: 'WORK MONEY' in Drew's handwriting. He picks it up, tears it open, pulls out fold of bills. Counts with lips moving. Stuffs cash into fanny pack.",
        "source_text": "He turns to the dresser. An ENVELOPE sits propped against the mirror, written in Drew's handwriting: 'WORK MONEY.' He picks it up, tears it open, and pulls out a fold of bills. He counts them quickly with his lips moving, then stuffs the cash into his fanny pack.",
        "suggested_duration": 7,
        "action_summary": "Drew grabs WORK MONEY envelope from dresser, tears it open, counts bills with lips moving, stuffs cash into fanny pack",
        "emotional_arc": "rising",
        "visual_flow_element": "detail",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "pre_dawn_blue_gold", "motivated_source": "first_light_through_window"},
            "atmosphere": {},
            "materials_present": ["envelope", "cash bills", "dresser mirror", "fanny pack"],
            "foreground_objects": ["envelope with WORK MONEY written on it"],
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "tears_envelope_counts_cash_stuffs_fanny_pack", "posture": "standing",
             "emotion": "focused_purpose", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "three_quarter", "eye_direction": "at_cash", "screen_position": "frame_center",
             "looking_at": "cash_bills", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": ["prop_009_work_money_envelope"], "props_interacted": ["prop_002_fanny_pack"], "delta_fields": ["action", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # f_s55: Drew's last look at the room — duffel over shoulder
    {
        "frame_id": fid(55), "scene_id": "scene_03", "sequence_index": 55,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "dawn",
        "narrative_beat": "Duffel slung over shoulder. One last look at the room — bench press, Power Rangers poster, phone somewhere behind the bed.",
        "source_text": "He slings the duffel over his shoulder. Takes one last look at the room — the bench press, the Power Rangers poster, the phone somewhere behind the bed.",
        "suggested_duration": 5,
        "action_summary": "Drew slings duffel over shoulder, takes one last sweeping look at his room — goodbye to everything familiar",
        "emotional_arc": "falling",
        "visual_flow_element": "pause",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "pre_dawn_blue_gold", "motivated_source": "first_light_through_window"},
            "atmosphere": {"ambient_motion": "stillness"},
            "materials_present": ["bench press", "poster", "duffel bag"],
            "foreground_objects": ["Drew with duffel"],
            "midground_detail": "Bench press, weight rack",
            "background_depth": "Power Rangers poster, window with brightening sky",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "last_look_at_room_duffel_over_shoulder", "posture": "standing",
             "emotion": "bittersweet_resolve", "emotion_intensity": 0.7, "spatial_position": "frame_right",
             "facing_direction": "away", "eye_direction": "scanning_room", "screen_position": "frame_right",
             "looking_at": "room", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": ["duffel_bag"], "delta_fields": ["action", "emotion", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s56: Tiptoes to door, opens slowly, closes without sound
    {
        "frame_id": fid(56), "scene_id": "scene_03", "sequence_index": 56,
        "formula_tag": "F01", "location_id": "loc_014_drew_bedroom",
        "time_of_day": "dawn",
        "narrative_beat": "He tiptoes to the door. Opens it slowly. Closes it behind him without a sound.",
        "source_text": "He tiptoes to the door. Opens it slowly. Closes it behind him without a sound.",
        "suggested_duration": 5,
        "action_summary": "Drew tiptoes to bedroom door, opens it with excruciating care, closes it silently behind him",
        "emotional_arc": "static",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "pre_dawn_blue", "motivated_source": "first_light_from_window"},
            "atmosphere": {"ambient_motion": "dead_silence"},
            "materials_present": ["door", "doorknob"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "tiptoes_opens_door_slowly_closes_silently", "posture": "walking",
             "emotion": "tense_stealth", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "at_door", "screen_position": "frame_center",
             "looking_at": "door", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": ["duffel_bag"], "delta_fields": ["action", "emotion", "posture"]},
        ],
        "dialogue_ids": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # BEAT 6: EXT. DREW'S DRIVEWAY — EARLY MORNING (Stealing the Charger)
    # ═══════════════════════════════════════════════════════════════════

    # f_s57: Pre-dawn — Charger under cover, sleeping animal
    {
        "frame_id": fid(57), "scene_id": "scene_03", "sequence_index": 57,
        "formula_tag": "F07", "location_id": "loc_015_drew_driveway",
        "time_of_day": "dawn",
        "narrative_beat": "Pre-dawn blue. Empty street. Bird calls somewhere distant. Charger sits under fitted cover — sleeping animal, chrome trim peeking out at edges.",
        "source_text": "Pre-dawn blue. The street is empty. A bird calls somewhere distant. Tyler's Dodge Charger sits in the driveway under its fitted cover — a sleeping animal, chrome trim peeking out at the edges.",
        "suggested_duration": 5,
        "action_summary": "Pre-dawn establishing shot — covered Charger in empty driveway like a sleeping animal, chrome peeking at edges",
        "emotional_arc": "static",
        "visual_flow_element": "establishment",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "pre_dawn_blue", "motivated_source": "pre_dawn_sky", "shadow_behavior": "deep_blue_shadows"},
            "atmosphere": {"weather": "clear", "ambient_motion": "distant_bird_call", "temperature_feel": "cool"},
            "materials_present": ["car cover", "chrome trim", "asphalt driveway"],
            "foreground_objects": ["covered Charger"],
            "background_depth": "Empty street, pre-dawn sky",
        },
        "background": {
            "visible_description": "Empty suburban street in pre-dawn blue, covered car in driveway",
            "camera_facing": "south",
            "background_action": "Stillness, distant bird",
            "background_sound": "Dead quiet, one bird calling, distant",
            "depth_layers": ["foreground: covered Charger", "midground: driveway", "far: empty street, pre-dawn sky"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T2.8", "movement": "static", "focus": "environment"},
        "cast_present": [],
        "dialogue_ids": [],
    },

    # f_s58: Drew peels back the car cover slowly
    {
        "frame_id": fid(58), "scene_id": "scene_03", "sequence_index": 58,
        "formula_tag": "F01", "location_id": "loc_015_drew_driveway",
        "time_of_day": "dawn",
        "narrative_beat": "Drew grips cover's edge, peels it back — carefully, slowly, like unwrapping something sacred. Black paint gleams in low light.",
        "source_text": "Drew approaches the car. He grips the cover's edge and peels it back — carefully, slowly, like unwrapping something sacred. The black paint gleams in the low light.",
        "suggested_duration": 6,
        "action_summary": "Drew peels car cover back slowly and reverently — black paint gleaming in pre-dawn light",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "pre_dawn_blue", "motivated_source": "pre_dawn_sky"},
            "atmosphere": {"ambient_motion": "cover_sliding_off"},
            "materials_present": ["car cover", "black car paint", "chrome"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "static", "focus": "action"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "peels_car_cover_back_reverently", "posture": "standing",
             "emotion": "nervous_excitement", "emotion_intensity": 0.7, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "at_car", "screen_position": "frame_left",
             "looking_at": "prop_005_dodge_charger", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": ["car_cover"], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "emotion", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # f_s59: Drew slides into driver's seat, grips wheel
    {
        "frame_id": fid(59), "scene_id": "scene_03", "sequence_index": 59,
        "formula_tag": "F01", "location_id": "loc_015_drew_driveway",
        "time_of_day": "dawn",
        "narrative_beat": "Drew folds cover, drops it on pavement. Opens driver's door. Slides in. Interior smells of pine and leather. Grips steering wheel with both hands. Adjusts mirror.",
        "source_text": "He folds the cover roughly and drops it on the pavement. Opens the driver's door. Slides in. The interior smells like Tyler's pine air freshener and leather conditioner. Drew grips the steering wheel with both hands. Adjusts the mirror. Finds the key already in the ignition — Tyler's habit.",
        "suggested_duration": 6,
        "action_summary": "Drew slides into Charger, grips steering wheel, adjusts mirror — finds key already in ignition",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "pre_dawn_blue_dashboard_glow", "motivated_source": "pre_dawn_light_through_windshield"},
            "atmosphere": {"ambient_motion": "pine_air_freshener_swaying"},
            "materials_present": ["leather seats", "steering wheel", "rearview mirror", "pine air freshener"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "24mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "slides_in_grips_wheel_adjusts_mirror", "posture": "sitting",
             "emotion": "nervous_resolve", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "at_mirror", "screen_position": "frame_center",
             "looking_at": "rearview_mirror", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "posture"]},
        ],
        "dialogue_ids": [],
    },

    # f_s60: Turns key — V8 rumble splits the morning silence
    {
        "frame_id": fid(60), "scene_id": "scene_03", "sequence_index": 60,
        "formula_tag": "F03", "location_id": "loc_015_drew_driveway",
        "time_of_day": "dawn",
        "narrative_beat": "Deep breath. Holds it. Turns key. Engine fires — throaty V8 rumble splits morning silence like thunderclap.",
        "source_text": "He takes a deep breath. Holds it. Turns the key. The engine fires up — a throaty V8 rumble that splits the morning silence like a thunderclap.",
        "suggested_duration": 5,
        "action_summary": "Drew takes deep breath, turns key — V8 engine ROARS to life, splitting pre-dawn silence",
        "emotional_arc": "peak",
        "visual_flow_element": "beat",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "pre_dawn_blue_plus_dashboard", "motivated_source": "pre_dawn_plus_instrument_panel"},
            "atmosphere": {"ambient_motion": "engine_vibration_roar"},
            "materials_present": ["ignition key", "dashboard", "steering wheel"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "action"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "turns_key_engine_fires_v8_rumble", "posture": "sitting",
             "emotion": "thrilling_fear_excitement", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_dashboard", "screen_position": "frame_center",
             "looking_at": "ignition", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt unbuttoned", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s61: Drew's face in rearview — sunglasses, Hawaiian shirt, jaw set
    {
        "frame_id": fid(61), "scene_id": "scene_03", "sequence_index": 61,
        "formula_tag": "F11", "location_id": "loc_015_drew_driveway",
        "time_of_day": "dawn",
        "narrative_beat": "Drew's face in rearview mirror — sunglasses pushed up, Hawaiian shirt collar popped, jaw set. Man on a mission.",
        "source_text": "Drew's face in the rearview mirror — sunglasses pushed up, Hawaiian shirt collar popped, jaw set. He looks like a man on a mission.",
        "suggested_duration": 4,
        "action_summary": "Rearview mirror shot — Drew with sunglasses up, Hawaiian collar popped, jaw set like a man on a mission",
        "emotional_arc": "peak",
        "visual_flow_element": "detail",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "pre_dawn_blue", "motivated_source": "pre_dawn_light"},
            "atmosphere": {},
            "materials_present": ["rearview mirror", "car interior"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "reflected_in_rearview_jaw_set", "posture": "sitting",
             "emotion": "steely_determination", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_mirror", "screen_position": "frame_center",
             "looking_at": "rearview_mirror", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt collar popped", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": [], "delta_fields": ["action", "clothing_current"]},
        ],
        "dialogue_ids": [],
    },

    # f_s62: Reverse — clips trash can, "Sorry, baby bro!"
    {
        "frame_id": fid(62), "scene_id": "scene_03", "sequence_index": 62,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "dawn",
        "narrative_beat": "Shifts to reverse. Eases off brake. Car rolls backward — clips trash can. It topples with plastic clatter, lid spinning. Drew winces: 'Sorry, baby bro!'",
        "source_text": "He shifts into reverse. Eases off the brake. The car rolls backward — slowly, slowly — and clips the trash can at the end of the driveway. It topples with a plastic clatter, lid spinning into the street. DREW (wincing, whispering) Sorry, baby bro!",
        "suggested_duration": 6,
        "action_summary": "Drew reverses the Charger, clips trash can which topples with a clatter — winces and whispers apology",
        "emotional_arc": "static",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "pre_dawn_blue", "motivated_source": "pre_dawn_sky"},
            "atmosphere": {"ambient_motion": "trash_can_clattering"},
            "materials_present": ["trash can", "asphalt", "car"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "winces_whispers_sorry_after_clipping_trash", "posture": "sitting",
             "emotion": "sheepish_guilt", "emotion_intensity": 0.5, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_rearview", "screen_position": "frame_center",
             "looking_at": "rearview_mirror", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt collar popped", "undershirt", "jeans", "fanny pack", "aviator sunglasses on forehead", "sneakers"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s63: Charger straightens and pulls away — disappearing down empty street
    {
        "frame_id": fid(63), "scene_id": "scene_03", "sequence_index": 63,
        "formula_tag": "F01", "location_id": "loc_006_neighborhood_street",
        "time_of_day": "dawn",
        "narrative_beat": "Charger straightens and pulls away, engine growling low, disappearing down the empty street.",
        "source_text": "The Charger straightens and pulls away, engine growling low, disappearing down the empty street.",
        "suggested_duration": 5,
        "action_summary": "Charger straightens out of driveway and pulls away into empty pre-dawn street, engine growling",
        "emotional_arc": "rising",
        "visual_flow_element": "motion",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "pre_dawn_blue", "motivated_source": "pre_dawn_sky"},
            "atmosphere": {"ambient_motion": "engine_growl_fading"},
            "materials_present": ["asphalt street", "car"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "static", "focus": "action"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "drives_away_down_empty_street", "posture": "sitting",
             "emotion": "determined_freedom", "emotion_intensity": 0.8, "spatial_position": "center_receding",
             "facing_direction": "away", "eye_direction": "forward", "screen_position": "frame_center",
             "looking_at": "road_ahead", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt", "jeans", "fanny pack", "aviator sunglasses", "sneakers"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # BEAT 7: INT. DREW'S KITCHEN / EXT. DRIVEWAY — MORNING (Tyler discovers)
    # ═══════════════════════════════════════════════════════════════════

    # f_s64: Tyler's morning — kitchen, mechanic uniform, Pop-Tarts, coffee
    {
        "frame_id": fid(64), "scene_id": "scene_03", "sequence_index": 64,
        "formula_tag": "F01", "location_id": "loc_016_drew_kitchen",
        "time_of_day": "morning",
        "narrative_beat": "Bright morning. Small clean kitchen — magnets on fridge, chore chart on wall. Tyler in grease-stained mechanic uniform, pops Pop-Tarts in toaster, pours coffee, grimaces, adds sugar.",
        "source_text": "Bright morning. The kitchen is small and clean — magnets on the fridge, a chore chart on the wall. TYLER — dressed now in his grease-stained mechanic's uniform, name patch over the breast pocket — pops two Pop-Tarts into the toaster and pours coffee from a half-full pot. He takes a sip, grimaces, adds more sugar.",
        "suggested_duration": 6,
        "action_summary": "Tyler in mechanic uniform pops Pop-Tarts, pours coffee, grimaces, adds sugar — routine morning",
        "emotional_arc": "static",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "harsh", "color_temp": "warm_morning", "motivated_source": "kitchen_window_morning_light", "shadow_behavior": "soft_bright"},
            "atmosphere": {"ambient_motion": "toaster_clicking_coffee_pouring", "temperature_feel": "warm"},
            "materials_present": ["toaster", "Pop-Tarts", "coffee pot", "sugar", "fridge magnets", "chore chart"],
            "foreground_objects": ["toaster with Pop-Tarts"],
            "midground_detail": "Tyler at counter with coffee",
            "background_depth": "Fridge with magnets, chore chart on wall",
        },
        "background": {
            "visible_description": "Small clean kitchen — fridge magnets, chore chart, morning light through window",
            "camera_facing": "north",
            "background_action": "Toaster heating, coffee steaming",
            "background_sound": "Toaster ticking, coffee pot gurgling",
            "depth_layers": ["foreground: counter with toaster", "midground: Tyler at coffee", "far: fridge, chore chart"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "pops_poptarts_pours_coffee_grimaces_adds_sugar", "posture": "standing",
             "emotion": "routine_neutral", "emotion_intensity": 0.3, "spatial_position": "center_frame",
             "facing_direction": "profile_right", "eye_direction": "at_coffee", "screen_position": "frame_center",
             "looking_at": "coffee_cup", "clothing_state": "base", "active_state_tag": "work_morning",
             "clothing_current": ["grease-stained mechanic uniform", "name patch", "work boots"],
             "props_held": ["coffee_cup"], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s65: Tyler reaches for key rack — hand pats empty hook
    {
        "frame_id": fid(65), "scene_id": "scene_03", "sequence_index": 65,
        "formula_tag": "F11", "location_id": "loc_016_drew_kitchen",
        "time_of_day": "morning",
        "narrative_beat": "Tyler reaches for key rack by door. Hand pats the empty hook. Pats again. Looks.",
        "source_text": "He reaches for the key rack by the door. His hand pats the empty hook. He pats it again. Looks.",
        "suggested_duration": 4,
        "action_summary": "Tyler reaches for key rack — hand finds empty hook, pats again, looks with dawning confusion",
        "emotional_arc": "rising",
        "visual_flow_element": "detail",
        "environment": {
            "lighting": {"direction": "ambient", "quality": "harsh", "color_temp": "warm_morning", "motivated_source": "kitchen_window"},
            "atmosphere": {},
            "materials_present": ["key rack", "empty hook", "door frame"],
            "foreground_objects": ["Tyler's hand on empty hook"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "pats_empty_key_hook_twice_looks", "posture": "standing",
             "emotion": "dawning_confusion", "emotion_intensity": 0.5, "spatial_position": "center_frame",
             "facing_direction": "profile_right", "eye_direction": "at_key_rack", "screen_position": "frame_center",
             "looking_at": "empty_key_hook", "active_state_tag": "work_morning",
             "clothing_current": ["grease-stained mechanic uniform", "name patch", "work boots"],
             "props_held": [], "delta_fields": ["action", "emotion", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # f_s66: Tyler — "Mom! Seen my keys?" / Serena OS: "Have you checked your car?"
    {
        "frame_id": fid(66), "scene_id": "scene_03", "sequence_index": 66,
        "formula_tag": "F04", "location_id": "loc_016_drew_kitchen",
        "time_of_day": "morning",
        "narrative_beat": "Tyler calls toward hallway: 'Mom! Seen my keys?' Serena from somewhere: 'Have you checked your car?' Tyler sets down coffee.",
        "source_text": "TYLER (calling toward the hallway, casual) Mom! Seen my keys? SERENA (O.S.) (from somewhere in the house) Have you checked your car? Tyler sets down his coffee.",
        "suggested_duration": 5,
        "action_summary": "Tyler calls out for his keys, Serena suggests checking the car — Tyler sets down coffee with first hint of concern",
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "harsh", "color_temp": "warm_morning", "motivated_source": "kitchen_window"},
            "atmosphere": {},
            "materials_present": ["coffee cup", "counter"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "calls_for_keys_sets_down_coffee", "posture": "standing",
             "emotion": "casual_confusion", "emotion_intensity": 0.4, "spatial_position": "center_frame",
             "facing_direction": "profile_left", "eye_direction": "toward_hallway", "screen_position": "frame_center",
             "looking_at": "hallway", "active_state_tag": "work_morning",
             "clothing_current": ["grease-stained mechanic uniform", "name patch", "work boots"],
             "props_held": [], "delta_fields": ["action", "facing_direction"]},
        ],
        "dialogue_ids": [],
    },

    # f_s67: Tyler turns corner — FREEZES — empty driveway, crumpled cover, toppled trash can
    {
        "frame_id": fid(67), "scene_id": "scene_03", "sequence_index": 67,
        "formula_tag": "F03", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler strolls around house, coffee in hand. Turns corner and — FREEZES. Driveway empty. Car cover crumpled on pavement like shed skin. Trash can on its side.",
        "source_text": "Tyler strolls around the side of the house, coffee still in hand. He turns the corner to the driveway and — Freezes. The driveway is empty. The car cover lies crumpled on the pavement like a shed skin. The trash can is on its side at the curb.",
        "suggested_duration": 6,
        "action_summary": "Tyler rounds corner and FREEZES — empty driveway, crumpled car cover, toppled trash can. The horror dawns.",
        "emotional_arc": "peak",
        "visual_flow_element": "beat",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_morning", "motivated_source": "morning_sun"},
            "atmosphere": {"ambient_motion": "terrible_stillness"},
            "materials_present": ["crumpled car cover", "toppled trash can", "empty driveway"],
            "foreground_objects": ["Tyler frozen"],
            "midground_detail": "Crumpled car cover on pavement",
            "background_depth": "Empty driveway, trash can on side at curb",
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "static", "focus": "environment"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "freezes_seeing_empty_driveway", "posture": "standing",
             "emotion": "dawning_horror", "emotion_intensity": 0.9, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "scanning_driveway", "screen_position": "frame_left",
             "looking_at": "empty_driveway", "active_state_tag": "work_morning",
             "clothing_current": ["grease-stained mechanic uniform", "name patch", "work boots"],
             "props_held": ["coffee_cup"], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s68: Tyler — "No..." CU, stunned
    {
        "frame_id": fid(68), "scene_id": "scene_03", "sequence_index": 68,
        "formula_tag": "F04", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Tyler's coffee cup lowers. Mouth opens. Eyes scan — left, right, ground. 'No...'",
        "source_text": "Tyler's coffee cup lowers slowly. His mouth opens. His eyes scan the space — left, right, ground — like a detective at a crime scene. TYLER (stunned, voice dropping) No...",
        "suggested_duration": 4,
        "action_summary": "Tyler's coffee lowers, mouth drops open, eyes scan the crime scene — whispers 'No...'",
        "emotional_arc": "falling",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_morning", "motivated_source": "morning_sun"},
            "atmosphere": {},
            "materials_present": ["coffee cup"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "coffee_lowers_mouth_opens_whispers_no", "posture": "standing",
             "emotion": "stunned_disbelief", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "scanning", "screen_position": "frame_center",
             "looking_at": "empty_driveway", "active_state_tag": "work_morning",
             "clothing_current": ["grease-stained mechanic uniform", "name patch", "work boots"],
             "props_held": ["coffee_cup"], "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s69: Tyler drops coffee, grabs car cover, screams "NOOOOO! Mom!!!"
    {
        "frame_id": fid(69), "scene_id": "scene_03", "sequence_index": 69,
        "formula_tag": "F03", "location_id": "loc_015_drew_driveway",
        "time_of_day": "morning",
        "narrative_beat": "Coffee cup drops, bounces on concrete. 'NO!' Grabs crumpled cover, holds it against chest like wounded friend. 'NOOOOO! Mom!!!' Bolts for front door, cover trailing.",
        "source_text": "He drops the coffee cup. It bounces on the concrete. TYLER (CONT'D) (growing, anguished) NO! He grabs the crumpled car cover off the ground and holds it against his chest like a wounded friend. TYLER (CONT'D) (screaming, running toward the house) NOOOOO! Mom!!!",
        "suggested_duration": 7,
        "action_summary": "Tyler drops coffee, screams NO, clutches car cover to chest, screams NOOOOO Mom! and bolts for house",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_morning", "motivated_source": "morning_sun"},
            "atmosphere": {"ambient_motion": "coffee_cup_bouncing"},
            "materials_present": ["coffee cup", "crumpled car cover", "concrete"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "tracking", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_004_tyler", "frame_role": "subject", "action": "drops_coffee_grabs_cover_screams_bolts", "posture": "running",
             "emotion": "anguished_devastation", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "toward_house", "screen_position": "frame_center",
             "looking_at": "front_door", "active_state_tag": "work_morning",
             "clothing_current": ["grease-stained mechanic uniform", "name patch", "work boots"],
             "props_held": ["crumpled_car_cover"], "delta_fields": ["action", "emotion", "posture", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # BEAT 8: EXT. THE WHITE ROOM — PARKING LOT (The Pickup / Departure)
    # ═══════════════════════════════════════════════════════════════════

    # f_s70: Charger in parking lot — gleaming, Drew leaning against it
    {
        "frame_id": fid(70), "scene_id": "scene_03", "sequence_index": 70,
        "formula_tag": "F07", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "Full sun. Parking lot shimmers. Charger parked dead center, gleaming. Drew leans against driver's door — Hawaiian shirt buttoned now, electric yellow/green. Mirrored aviators. Fanny pack. Toothpick in mouth.",
        "source_text": "Full sun. The bridal shop's parking lot shimmers with heat. [...] Drew leans against the driver's side door. His Hawaiian shirt — buttoned now, the tropical print electric yellow and green — practically vibrates in the sunlight. Mirrored aviators reflect the sky. Fanny pack secure on his hip. A toothpick dangles from the corner of his mouth.",
        "suggested_duration": 7,
        "action_summary": "Establishing: Charger gleaming in parking lot, Drew leaning against it in full escape outfit — Hawaiian shirt, aviators, fanny pack, toothpick",
        "emotional_arc": "rising",
        "visual_flow_element": "establishment",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun", "shadow_behavior": "short_hard_shadows"},
            "atmosphere": {"weather": "clear", "ambient_motion": "heat_shimmer_on_asphalt", "temperature_feel": "hot"},
            "materials_present": ["black car paint", "chrome wheels", "asphalt", "heat shimmer"],
            "foreground_objects": ["Tyler's Dodge Charger"],
            "midground_detail": "Drew leaning against driver door",
            "background_depth": "Bridal shop exterior, parked cars, blazing sun",
        },
        "background": {
            "visible_description": "Bridal shop parking lot, blazing sun, Charger gleaming center frame",
            "camera_facing": "west",
            "background_action": "Heat shimmer on asphalt, parked cars",
            "background_sound": "Engine ticking after drive, distant traffic, heat",
            "depth_layers": ["foreground: Charger", "midground: Drew posing", "far: shop exterior, other cars"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T5.6", "movement": "static", "focus": "environment"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "leans_against_car_posing_toothpick", "posture": "leaning",
             "emotion": "confident_swagger", "emotion_intensity": 0.8, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_shop_door", "screen_position": "frame_center",
             "looking_at": "shop_door", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers", "toothpick"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s71: Drew tries poses — elbow on roof, ankle crossed
    {
        "frame_id": fid(71), "scene_id": "scene_03", "sequence_index": 71,
        "formula_tag": "F01", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "Drew shifts weight. Crosses arms. Uncrosses them. Tries a pose — elbow on roof, one ankle crossed. Looks like he's auditioning for a car commercial.",
        "source_text": "He shifts his weight. Crosses his arms. Uncrosses them. Tries a pose — elbow on the roof, one ankle crossed over the other. He looks like he's auditioning for a car commercial and absolutely believes he's nailing it.",
        "suggested_duration": 5,
        "action_summary": "Drew cycles through poses against the car — arms crossed, uncrossed, elbow on roof — completely believes he's nailing it",
        "emotional_arc": "static",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {"temperature_feel": "hot"},
            "materials_present": ["car roof", "chrome"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "tries_poses_elbow_on_roof_ankle_crossed", "posture": "leaning",
             "emotion": "comic_confidence", "emotion_intensity": 0.7, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_shop_door", "screen_position": "frame_center",
             "looking_at": "shop_door", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers", "toothpick"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "posture"]},
        ],
        "dialogue_ids": [],
    },

    # f_s72: Molly emerges — backpack, wedding dress, face lights up
    {
        "frame_id": fid(72), "scene_id": "scene_03", "sequence_index": 72,
        "formula_tag": "F01", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "Side door swings open. Molly steps out — backpack over one shoulder, wedding dress draped over other arm on hanger. White fabric catches the breeze. She sees him. Face lights up completely.",
        "source_text": "The side door of the shop swings open. MOLLY steps out — backpack slung over one shoulder, a wedding dress draped over her other arm, still on its hanger. The white fabric catches the breeze. She sees him. Her face lights up — the kind of light that rewrites a face completely.",
        "suggested_duration": 6,
        "action_summary": "Molly emerges with backpack and wedding dress — sees Drew, face completely transforms with joy",
        "emotional_arc": "peak",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {"ambient_motion": "white_fabric_catching_breeze"},
            "materials_present": ["backpack", "wedding dress", "doorframe"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "emerges_backpack_dress_face_lights_up", "posture": "walking",
             "emotion": "radiant_joy", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_001_drew", "clothing_state": "base", "active_state_tag": "work_escape",
             "clothing_current": ["modest professional dress", "flats", "backpack"],
             "props_held": ["prop_008_wedding_dress", "backpack"], "delta_fields": ["all"]},
        ],
        "dialogue_ids": [],
    },

    # f_s73: Exchange — "Hi, baby!" / "Hi, angel!" (MS, handheld/static)
    {
        "frame_id": fid(73), "scene_id": "scene_03", "sequence_index": 73,
        "formula_tag": "F04", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "Molly beaming: 'Hi, baby!' Drew with finger guns: 'Hi, angel!'",
        "source_text": "MOLLY (beaming, practically bouncing) Hi, baby! DREW (finger guns, grinning) Hi, angel!",
        "suggested_duration": 4,
        "action_summary": "Molly bounces with joy — 'Hi, baby!' Drew fires back finger guns — 'Hi, angel!'",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "handheld", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "bouncing_beaming_hi_baby", "posture": "standing",
             "emotion": "exuberant_joy", "emotion_intensity": 1.0, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "at_other_character", "screen_position": "frame_left",
             "looking_at": "cast_001_drew", "active_state_tag": "work_escape",
             "clothing_current": ["modest professional dress", "flats", "backpack"],
             "props_held": ["prop_008_wedding_dress"], "delta_fields": ["action"]},
            {"cast_id": "cast_001_drew", "frame_role": "object", "action": "finger_guns_grinning", "posture": "standing",
             "emotion": "charming_swagger", "emotion_intensity": 0.9, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_002_molly", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers"],
             "delta_fields": ["action", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s74: Drew struts, strikes pose — "Hot, or not?" / "Oh, totally hot!" (WIDE, slow pan / CU)
    {
        "frame_id": fid(74), "scene_id": "scene_03", "sequence_index": 74,
        "formula_tag": "F04", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "Drew struts toward her — chest out, shoulders rolling, three parts swagger. Spins slowly, arms out. 'So what do you think? Hot, or not?' Molly: 'Oh, totally hot!'",
        "source_text": "DREW (CONT'D) (spinning slowly, arms out) So what do you think? Hot, or not? MOLLY (nodding vigorously, hand over heart) Oh, totally hot!",
        "suggested_duration": 6,
        "action_summary": "Drew struts and spins with full swagger — 'Hot, or not?' Molly nods vigorously — 'Oh, totally hot!'",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "slow_pan", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "struts_spins_arms_out_swagger", "posture": "standing",
             "emotion": "maximum_swagger", "emotion_intensity": 0.9, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_center",
             "looking_at": "cast_002_molly", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers"],
             "props_held": [], "delta_fields": ["action", "posture"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "nods_vigorously_hand_over_heart", "posture": "standing",
             "emotion": "adoring_delight", "emotion_intensity": 0.9, "spatial_position": "frame_right",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_001_drew", "active_state_tag": "work_escape",
             "clothing_current": ["modest professional dress", "flats", "backpack"],
             "delta_fields": ["action", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s75: "Rock 'n Roll!" / Elvis hip swivel / "Vegas, Baby!!!"
    {
        "frame_id": fid(75), "scene_id": "scene_03", "sequence_index": 75,
        "formula_tag": "F04", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "'You ready to Rock n Roll?' 'Rock n Roll!' Drew breaks into full Elvis hip swivel — pelvis forward, knees bent, hand to sky. 'Vegas, Baby!!!'",
        "source_text": "DREW (clapping once, bouncing) Alright! You ready to Rock 'n Roll, my Lady?! MOLLY (pumping her fist) Rock 'n Roll! Drew breaks into a full Elvis hip swivel [...] DREW (full Elvis, maximum volume) Vegas, Baby!!!",
        "suggested_duration": 7,
        "action_summary": "Drew claps, Molly pumps fist, Drew breaks into full Elvis hip swivel — 'Vegas, Baby!!!' at maximum volume",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "is_dialogue": True,
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T4.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "elvis_hip_swivel_vegas_baby", "posture": "standing",
             "emotion": "explosive_joy", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "toward_camera", "eye_direction": "at_sky", "screen_position": "frame_center",
             "looking_at": "sky", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers"],
             "props_held": [], "delta_fields": ["action", "posture", "emotion"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "pumps_fist_cheering", "posture": "standing",
             "emotion": "jubilant", "emotion_intensity": 1.0, "spatial_position": "frame_right",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_001_drew", "active_state_tag": "work_escape",
             "clothing_current": ["modest professional dress", "flats", "backpack"],
             "delta_fields": ["action"]},
        ],
        "dialogue_ids": [],
    },

    # f_s76: Drew loads backpack and dress into back seat
    {
        "frame_id": fid(76), "scene_id": "scene_03", "sequence_index": 76,
        "formula_tag": "F01", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "Drew takes backpack from Molly's shoulder, dress from her arm. Tosses backpack into back seat. Lays wedding dress across seat like it's made of glass.",
        "source_text": "He takes the backpack from Molly's shoulder with one hand and the dress from her arm with the other. Tosses the backpack into the back seat. Lays the wedding dress across the seat like it's made of glass.",
        "suggested_duration": 5,
        "action_summary": "Drew takes Molly's bags — tosses backpack in back, lays wedding dress across seat with reverent care",
        "emotional_arc": "static",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {},
            "materials_present": ["backpack", "wedding dress", "car back seat"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "action"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "tosses_backpack_lays_dress_reverently", "posture": "standing",
             "emotion": "careful_reverence", "emotion_intensity": 0.6, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "at_dress", "screen_position": "frame_center",
             "looking_at": "prop_008_wedding_dress", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers"],
             "props_held": ["prop_008_wedding_dress"], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "props_held"]},
        ],
        "dialogue_ids": [],
    },

    # f_s77: Drew opens passenger door for Molly — sweeping gesture
    {
        "frame_id": fid(77), "scene_id": "scene_03", "sequence_index": 77,
        "formula_tag": "F01", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "Drew moves to passenger side. Opens door with sweep of his arm — gesture stolen from every movie he's loved. Molly slips inside, seatbelt across chest.",
        "source_text": "Then he moves to the passenger side. Opens the door with a sweep of his arm — a gesture stolen directly from every movie he's ever loved. Molly beams. She slips inside, pulling the seatbelt across her chest.",
        "suggested_duration": 5,
        "action_summary": "Drew sweeps passenger door open with movie-star flourish — Molly slips in beaming, pulls seatbelt",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {},
            "materials_present": ["car door", "seatbelt"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "sweeps_door_open_movie_star_flourish", "posture": "standing",
             "emotion": "chivalrous_pride", "emotion_intensity": 0.8, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "at_other_character", "screen_position": "frame_left",
             "looking_at": "cast_002_molly", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "posture"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "slips_in_pulls_seatbelt_beaming", "posture": "sitting",
             "emotion": "trusting_radiance", "emotion_intensity": 0.9, "spatial_position": "frame_right",
             "facing_direction": "toward_camera", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_001_drew", "active_state_tag": "work_escape",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "posture", "spatial_position"]},
        ],
        "dialogue_ids": [],
    },

    # f_s78: The look — two people in a car, wearing their best, nowhere to be but together
    {
        "frame_id": fid(78), "scene_id": "scene_03", "sequence_index": 78,
        "formula_tag": "F02", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "He looks at her. She looks at him. One breath — before the screech, before the speed — just two people in a car, wearing their best, with everything they own in the back seat and nowhere to be but together.",
        "source_text": "He looks at her. She looks at him. For one breath — before the screech, before the speed, before whatever comes next — they're just two people sitting in a car, wearing their best, with everything they own in the back seat and nowhere to be but together.",
        "suggested_duration": 6,
        "action_summary": "One perfect breath — Drew and Molly look at each other in the car, everything they own behind them, nowhere to be but together",
        "emotional_arc": "peak",
        "visual_flow_element": "pause",
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_golden", "motivated_source": "sun_through_windshield"},
            "atmosphere": {"ambient_motion": "engine_idling"},
            "materials_present": ["car interior", "seatbelts", "dashboard"],
        },
        "composition": {"shot": "two_shot", "angle": "eye_level", "lens": "35mm T2.0", "movement": "static", "focus": "character"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "looks_at_her_one_perfect_breath", "posture": "sitting",
             "emotion": "profound_love", "emotion_intensity": 1.0, "spatial_position": "frame_left",
             "facing_direction": "profile_right", "eye_direction": "at_other_character", "screen_position": "frame_left",
             "looking_at": "cast_002_molly", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "undershirt", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers"],
             "props_held": [], "delta_fields": ["action", "emotion", "posture"]},
            {"cast_id": "cast_002_molly", "frame_role": "subject", "action": "looks_at_him_total_trust", "posture": "sitting",
             "emotion": "radiant_trust", "emotion_intensity": 1.0, "spatial_position": "frame_right",
             "facing_direction": "profile_left", "eye_direction": "at_other_character", "screen_position": "frame_right",
             "looking_at": "cast_001_drew", "active_state_tag": "work_escape",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action", "emotion"]},
        ],
        "dialogue_ids": [],
    },

    # f_s79: SCREECH — Charger peels out, tires biting, rubber smoke
    {
        "frame_id": fid(79), "scene_id": "scene_03", "sequence_index": 79,
        "formula_tag": "F03", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "SCREECH. Charger peels out — tires biting asphalt, rubber smoke curling, engine roaring full-throated.",
        "source_text": "SCREECH. Tyler's Charger peels out of the parking lot — tires biting asphalt, rubber smoke curling behind, the engine roaring full-throated into the morning.",
        "suggested_duration": 5,
        "action_summary": "SCREECH — Charger peels out of parking lot, tires biting asphalt, rubber smoke curling, engine roaring",
        "emotional_arc": "peak",
        "visual_flow_element": "action",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden", "motivated_source": "full_sun"},
            "atmosphere": {"ambient_motion": "rubber_smoke_tire_screech"},
            "materials_present": ["asphalt", "rubber smoke", "car"],
        },
        "composition": {"shot": "wide", "angle": "slight_low", "lens": "24mm T5.6", "movement": "static", "focus": "action"},
        "cast_present": [
            {"cast_id": "cast_001_drew", "frame_role": "subject", "action": "peels_out_tires_screeching", "posture": "sitting",
             "emotion": "exhilarated_freedom", "emotion_intensity": 1.0, "spatial_position": "center_frame",
             "facing_direction": "away", "eye_direction": "forward", "screen_position": "frame_center",
             "looking_at": "road_ahead", "active_state_tag": "escape",
             "clothing_current": ["yellow Hawaiian shirt buttoned", "jeans", "fanny pack", "mirrored aviator sunglasses", "sneakers"],
             "props_held": [], "props_interacted": ["prop_005_dodge_charger"], "delta_fields": ["action", "emotion"]},
            {"cast_id": "cast_002_molly", "frame_role": "object", "action": "passenger_being_launched_forward", "posture": "sitting",
             "emotion": "thrilled", "emotion_intensity": 1.0, "spatial_position": "frame_right",
             "facing_direction": "away", "eye_direction": "forward", "screen_position": "frame_right",
             "looking_at": "road_ahead", "active_state_tag": "work_escape",
             "clothing_current": ["modest professional dress", "flats"],
             "delta_fields": ["action"]},
        ],
        "dialogue_ids": [],
    },

    # f_s80: Car shrinks into distance — sun blazes, road stretches, FADE TO BLACK
    {
        "frame_id": fid(80), "scene_id": "scene_03", "sequence_index": 80,
        "formula_tag": "F07", "location_id": "loc_005b_white_room_ext",
        "time_of_day": "midday",
        "narrative_beat": "The car shrinks into the distance. The sun blazes. The road stretches out ahead — wide, open, and uncertain. FADE TO BLACK.",
        "source_text": "The car shrinks into the distance. The sun blazes. The road stretches out ahead of them — wide, open, and uncertain. FADE TO BLACK.",
        "suggested_duration": 8,
        "action_summary": "Charger shrinks into distance under blazing sun — road wide, open, uncertain. Fade to black.",
        "emotional_arc": "falling",
        "visual_flow_element": "resolution",
        "environment": {
            "lighting": {"direction": "top", "quality": "harsh", "color_temp": "warm_golden_blazing", "motivated_source": "full_sun", "shadow_behavior": "long_road_shadows"},
            "atmosphere": {"weather": "clear", "ambient_motion": "heat_shimmer_engine_fading", "temperature_feel": "hot"},
            "materials_present": ["asphalt road", "sky", "sun"],
            "foreground_objects": [],
            "midground_detail": "Empty road stretching",
            "background_depth": "Charger shrinking into distance, blazing sun, open sky",
        },
        "background": {
            "visible_description": "Open road stretching to horizon, blazing sun, Charger receding into distance",
            "camera_facing": "east",
            "background_action": "Car shrinking, heat shimmer, road ahead",
            "background_sound": "Engine fading, wind, silence growing",
            "depth_layers": ["foreground: empty road", "midground: heat shimmer", "far: Charger shrinking, sun, horizon"],
        },
        "composition": {"shot": "extreme_wide", "angle": "eye_level", "lens": "16mm T8.0", "movement": "static", "focus": "environment"},
        "cast_present": [],
        "dialogue_ids": [],
    },
]

# ══════════════════════════════════════════════════════════════════════════════
# WRITE FRAMES TO GRAPH
# ══════════════════════════════════════════════════════════════════════════════

for i, f in enumerate(frames):
    # Set frame linking
    if i == 0:
        # Link first frame of scene 3 to last frame of scene 2
        if last_prev_frame_id:
            f["previous_frame_id"] = last_prev_frame_id
            f["continuity_chain"] = False  # Scene boundary
            # Update previous scene's last frame to point to this one
            if last_prev_frame_id in graph.frames:
                graph.frames[last_prev_frame_id].next_frame_id = f["frame_id"]
    if i > 0:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
        f["continuity_chain"] = (f.get("location_id") == frames[i-1].get("location_id") and f["scene_id"] == frames[i-1]["scene_id"])
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]

    # Build cast states
    cast_states = []
    for cs_data in f.get("cast_present", []):
        cs = CastFrameState(
            cast_id=cs_data["cast_id"],
            frame_id=f["frame_id"],
            frame_role=cs_data.get("frame_role", "background"),
            action=cs_data.get("action"),
            posture=cs_data.get("posture"),
            emotion=cs_data.get("emotion"),
            emotion_intensity=cs_data.get("emotion_intensity"),
            spatial_position=cs_data.get("spatial_position"),
            facing_direction=cs_data.get("facing_direction"),
            eye_direction=cs_data.get("eye_direction"),
            screen_position=cs_data.get("screen_position"),
            looking_at=cs_data.get("looking_at"),
            clothing_state=cs_data.get("clothing_state", "base"),
            clothing_current=cs_data.get("clothing_current", []),
            active_state_tag=cs_data.get("active_state_tag", "base"),
            hair_state=cs_data.get("hair_state"),
            props_held=cs_data.get("props_held", []),
            props_interacted=cs_data.get("props_interacted", []),
            delta_fields=cs_data.get("delta_fields", []),
            provenance=prov(f["source_text"][:100]),
        )
        cast_states.append(cs)
        # Also store in flat registry
        state_key = f"{cs.cast_id}@{f['frame_id']}"
        graph.cast_frame_states[state_key] = cs

    # Build environment
    env_data = f.get("environment", {})
    env = FrameEnvironment(
        lighting=FrameLighting(**env_data.get("lighting", {})),
        atmosphere=FrameAtmosphere(**env_data.get("atmosphere", {})),
        materials_present=env_data.get("materials_present", []),
        foreground_objects=env_data.get("foreground_objects", []),
        midground_detail=env_data.get("midground_detail"),
        background_depth=env_data.get("background_depth"),
    )

    # Build composition
    comp_data = f.get("composition", {})
    comp = FrameComposition(**comp_data)

    # Build background
    bg_data = f.get("background", {})
    bg = schema.FrameBackground(**bg_data) if bg_data else schema.FrameBackground()

    frame_node = FrameNode(
        frame_id=f["frame_id"],
        scene_id=f["scene_id"],
        sequence_index=f["sequence_index"],
        formula_tag=f.get("formula_tag"),
        narrative_beat=f.get("narrative_beat", ""),
        source_text=f.get("source_text", ""),
        location_id=f.get("location_id"),
        time_of_day=f.get("time_of_day"),
        is_dialogue=f.get("is_dialogue", False),
        dialogue_ids=f.get("dialogue_ids", []),
        cast_states=cast_states,
        environment=env,
        composition=comp,
        background=bg,
        emotional_arc=f.get("emotional_arc"),
        visual_flow_element=f.get("visual_flow_element"),
        suggested_duration=f.get("suggested_duration"),
        action_summary=f.get("action_summary", ""),
        continuity_chain=f.get("continuity_chain", False),
        previous_frame_id=f.get("previous_frame_id"),
        next_frame_id=f.get("next_frame_id"),
        provenance=prov(f.get("source_text", "")[:100]),
    )
    graph.frames[frame_node.frame_id] = frame_node
    graph.frame_order.append(frame_node.frame_id)

# Update scene with frame IDs
scene_03 = graph.scenes["scene_03"]
scene_03.frame_ids = [f["frame_id"] for f in frames]
scene_03.frame_count = len(frames)

print(f"\nScene 03 complete: {len(frames)} frames processed")
print(f"  Frame range: {frames[0]['frame_id']} - {frames[-1]['frame_id']}")
print(f"  Cast frame states: {len([k for k in graph.cast_frame_states if any(c in k for c in ['cast_001', 'cast_002', 'cast_004'])])}")

# ══════════════════════════════════════════════════════════════════════════════
# DIALOGUE NODES — Scene 3
# ══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    # --- DRIVEWAY: Drew declares mission ---
    {"dialogue_id": did(1), "scene_id": "scene_03", "order": dialogue_start, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(13), "end_frame": fid(13), "primary_visual_frame": fid(13),
     "line": "[raising voice over music, squinting | ENV: outdoor, wide, shouting] Where are you going?",
     "raw_line": "Where are you going?",
     "performance_direction": "raising voice over music, squinting", "env_tags": "outdoor, wide, shouting",
     "env_location": "outdoor", "env_distance": "wide", "env_intensity": "shouting"},

    {"dialogue_id": did(2), "scene_id": "scene_03", "order": dialogue_start + 1, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(14), "end_frame": fid(14), "primary_visual_frame": fid(14),
     "line": "[shouting back, gripping handlebars | ENV: outdoor, medium, shouting] I'm going to get my girl back!",
     "raw_line": "I'm going to get my girl back!",
     "performance_direction": "shouting back, gripping handlebars", "env_tags": "outdoor, medium, shouting",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "shouting"},

    {"dialogue_id": did(3), "scene_id": "scene_03", "order": dialogue_start + 2, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(15), "end_frame": fid(15), "primary_visual_frame": fid(15),
     "line": "[cupping his ear | ENV: outdoor, medium, normal] What did you say?",
     "raw_line": "What did you say?",
     "performance_direction": "cupping his ear", "env_tags": "outdoor, medium, normal",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": did(4), "scene_id": "scene_03", "order": dialogue_start + 3, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(16), "end_frame": fid(16), "primary_visual_frame": fid(16),
     "line": "[louder, standing on pedals | ENV: outdoor, medium, screaming] I'M GOING TO GET MY GIRL BACK!",
     "raw_line": "I'M GOING TO GET MY GIRL BACK!",
     "performance_direction": "louder, standing on the pedals", "env_tags": "outdoor, medium, screaming",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "screaming"},

    {"dialogue_id": did(5), "scene_id": "scene_03", "order": dialogue_start + 4, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(18), "end_frame": fid(18), "primary_visual_frame": fid(18),
     "line": "[nodding, genuine | ENV: outdoor, medium, normal] Alright! That's my boy. It may take a miracle, but you got this!",
     "raw_line": "Alright! That's my boy. It may take a miracle, but you got this!",
     "performance_direction": "nodding, genuine", "env_tags": "outdoor, medium, normal",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": did(6), "scene_id": "scene_03", "order": dialogue_start + 5, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(19), "end_frame": fid(19), "primary_visual_frame": fid(19),
     "line": "[grinning, launching forward | ENV: outdoor, medium, shouting] Peace out, baby bro!",
     "raw_line": "Peace out, baby bro!",
     "performance_direction": "grinning, launching forward", "env_tags": "outdoor, medium, shouting",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "shouting"},

    {"dialogue_id": did(7), "scene_id": "scene_03", "order": dialogue_start + 6, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(20), "end_frame": fid(20), "primary_visual_frame": fid(20),
     "line": "[saluting with microfiber cloth | ENV: outdoor, medium, normal] Good luck, Romeo!",
     "raw_line": "Good luck, Romeo!",
     "performance_direction": "saluting with the microfiber cloth", "env_tags": "outdoor, medium, normal",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    # --- WHITE ROOM: Molly at work ---
    {"dialogue_id": did(8), "scene_id": "scene_03", "order": dialogue_start + 7, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(25), "end_frame": fid(25), "primary_visual_frame": fid(25),
     "line": "[genuine, encouraging | ENV: indoor, medium, normal] I'd say yes to that dress! It's perfect on you.",
     "raw_line": "I'd say yes to that dress! It's perfect on you.",
     "performance_direction": "genuine, encouraging", "env_tags": "indoor, medium, normal",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": did(9), "scene_id": "scene_03", "order": dialogue_start + 8, "speaker": "Bride", "cast_id": "cast_009_sales_lady",
     "start_frame": fid(26), "end_frame": fid(26), "primary_visual_frame": fid(26),
     "line": "[hand to chest, beaming | ENV: indoor, close, normal] Ahh. Thank you!",
     "raw_line": "Ahh. Thank you!",
     "performance_direction": "hand to chest, beaming", "env_tags": "indoor, close, normal",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    # --- WHITE ROOM RACKS: Drew finds Molly ---
    {"dialogue_id": did(10), "scene_id": "scene_03", "order": dialogue_start + 9, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(29), "end_frame": fid(29), "primary_visual_frame": fid(29),
     "line": "[stage whisper, from between racks | ENV: indoor, close, whisper] Pssst... Molly.",
     "raw_line": "Pssst... Molly.",
     "performance_direction": "stage whisper, from somewhere in the racks", "env_tags": "indoor, close, whisper",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "whisper"},

    {"dialogue_id": did(11), "scene_id": "scene_03", "order": dialogue_start + 10, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(30), "end_frame": fid(30), "primary_visual_frame": fid(30),
     "line": "[confused, parting dresses | ENV: indoor, close, quiet] Drew...?",
     "raw_line": "Drew...?",
     "performance_direction": "confused, parting the dresses", "env_tags": "indoor, close, quiet",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": did(12), "scene_id": "scene_03", "order": dialogue_start + 11, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(32), "end_frame": fid(32), "primary_visual_frame": fid(32),
     "line": "[whisper-shouting, hands on his arms | ENV: indoor, intimate, loud_whisper] What are you doing here?!",
     "raw_line": "What are you doing here?!",
     "performance_direction": "whisper-shouting, hands on his arms", "env_tags": "indoor, intimate, loud_whisper",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "loud_whisper"},

    {"dialogue_id": did(13), "scene_id": "scene_03", "order": dialogue_start + 12, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(33), "end_frame": fid(33), "primary_visual_frame": fid(33),
     "line": "[holding both her hands, urgent | ENV: indoor, intimate, normal] Why didn't you return my messages?",
     "raw_line": "Why didn't you return my messages?",
     "performance_direction": "holding both her hands, urgent", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(14), "scene_id": "scene_03", "order": dialogue_start + 13, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(34), "end_frame": fid(34), "primary_visual_frame": fid(34),
     "line": "[quiet, sad | ENV: indoor, intimate, quiet] My Papa took my phone away.",
     "raw_line": "My Papa took my phone away.",
     "performance_direction": "quiet, sad", "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": did(15), "scene_id": "scene_03", "order": dialogue_start + 14, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(35), "end_frame": fid(35), "primary_visual_frame": fid(35),
     "line": "[brow furrowing, indignant | ENV: indoor, intimate, normal] He can't do that.",
     "raw_line": "He can't do that.",
     "performance_direction": "brow furrowing, indignant", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(16), "scene_id": "scene_03", "order": dialogue_start + 15, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(36), "end_frame": fid(36), "primary_visual_frame": fid(36),
     "line": "[small shrug, weight visible | ENV: indoor, intimate, quiet] Well... he did. And he said I'm not allowed to see you anymore. That's what I heard him say to Mommy...",
     "raw_line": "Well... he did. And he said I'm not allowed to see you anymore. That's what I heard him say to Mommy...",
     "performance_direction": "small shrug, the weight of it visible", "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": did(17), "scene_id": "scene_03", "order": dialogue_start + 16, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(37), "end_frame": fid(37), "primary_visual_frame": fid(37),
     "line": "[shaking head slowly | ENV: indoor, intimate, quiet] That's no fair.",
     "raw_line": "That's no fair.",
     "performance_direction": "shaking his head slowly", "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": did(18), "scene_id": "scene_03", "order": dialogue_start + 17, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(38), "end_frame": fid(38), "primary_visual_frame": fid(38),
     "line": "[looking up, eyes wet | ENV: indoor, intimate, quiet] They also said we shouldn't have babies.",
     "raw_line": "They also said we shouldn't have babies.",
     "performance_direction": "looking up, eyes wet", "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": did(19), "scene_id": "scene_03", "order": dialogue_start + 18, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(39), "end_frame": fid(39), "primary_visual_frame": fid(39),
     "line": "[eyes widening, rocked | ENV: indoor, intimate, normal] Oh man! Why not?!",
     "raw_line": "Oh man! Why not?!",
     "performance_direction": "eyes widening, rocked", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(20), "scene_id": "scene_03", "order": dialogue_start + 19, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(38), "end_frame": fid(38), "primary_visual_frame": fid(38),
     "line": "[steady, brave, holding his gaze | ENV: indoor, intimate, quiet] I don't know, Drew. They wanted me to sign a paper at the doctor's that says I don't want babies. But I didn't sign it.",
     "raw_line": "I don't know, Drew. They wanted me to sign a paper at the doctor's that says I don't want babies. But I didn't sign it.",
     "performance_direction": "steady, brave, holding his gaze", "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": did(21), "scene_id": "scene_03", "order": dialogue_start + 20, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(40), "end_frame": fid(40), "primary_visual_frame": fid(40),
     "line": "[intense, focused, every word deliberate | ENV: indoor, intimate, intense] Listen to me very carefully. This is our life, Molly. And I am in love with you! IN LOVE!!!",
     "raw_line": "Listen to me very carefully. This is our life, Molly. And I am in love with you! IN LOVE!!!",
     "performance_direction": "intense, focused, every word deliberate", "env_tags": "indoor, intimate, intense",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "intense"},

    {"dialogue_id": did(22), "scene_id": "scene_03", "order": dialogue_start + 21, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(41), "end_frame": fid(41), "primary_visual_frame": fid(41),
     "line": "[tears forming, smiling through them | ENV: indoor, intimate, quiet] I'm in love with you too, Drew.",
     "raw_line": "I'm in love with you too, Drew.",
     "performance_direction": "tears forming, smiling through them", "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": did(23), "scene_id": "scene_03", "order": dialogue_start + 22, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(42), "end_frame": fid(42), "primary_visual_frame": fid(42),
     "line": "[muttering, intense | ENV: indoor, intimate, whisper] Think... Think... THINK!",
     "raw_line": "Think... Think... THINK!",
     "performance_direction": "muttering, intense", "env_tags": "indoor, intimate, whisper",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": did(24), "scene_id": "scene_03", "order": dialogue_start + 23, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(43), "end_frame": fid(43), "primary_visual_frame": fid(43),
     "line": "[eyes snapping to hers | ENV: indoor, intimate, normal] Ok. I got it!",
     "raw_line": "Ok. I got it!",
     "performance_direction": "eyes snapping to hers", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(25), "scene_id": "scene_03", "order": dialogue_start + 24, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(44), "end_frame": fid(44), "primary_visual_frame": fid(44),
     "line": "[leaning in, hopeful | ENV: indoor, intimate, normal] What is it?!",
     "raw_line": "What is it?!",
     "performance_direction": "leaning in, hopeful", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(26), "scene_id": "scene_03", "order": dialogue_start + 25, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(45), "end_frame": fid(45), "primary_visual_frame": fid(45),
     "line": "[whispering, the most important plan ever | ENV: indoor, intimate, whisper] We run away together and get married. Just like in the movies. And we live happily ever after.",
     "raw_line": "We run away together and get married. Just like in the movies. And we live happily ever after.",
     "performance_direction": "whispering like it's the most important plan ever conceived", "env_tags": "indoor, intimate, whisper",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": did(27), "scene_id": "scene_03", "order": dialogue_start + 26, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(46), "end_frame": fid(46), "primary_visual_frame": fid(46),
     "line": "[starstruck, grabbing his arm | ENV: indoor, intimate, normal] That's a wonderful idea, Drew!",
     "raw_line": "That's a wonderful idea, Drew!",
     "performance_direction": "starstruck, grabbing his arm", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(28), "scene_id": "scene_03", "order": dialogue_start + 27, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(47), "end_frame": fid(47), "primary_visual_frame": fid(47),
     "line": "[eyes sparkling, whispering | ENV: indoor, intimate, whisper] I just saw a movie about two lovers that got married in Las Vegas. It looked so magical!",
     "raw_line": "I just saw a movie about two lovers that got married in Las Vegas. It looked so magical!",
     "performance_direction": "eyes sparkling, whispering", "env_tags": "indoor, intimate, whisper",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": did(29), "scene_id": "scene_03", "order": dialogue_start + 28, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(48), "end_frame": fid(48), "primary_visual_frame": fid(48),
     "line": "[snapping fingers | ENV: indoor, intimate, normal] Perfect! I can drive us there!",
     "raw_line": "Perfect! I can drive us there!",
     "performance_direction": "snapping his fingers", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(30), "scene_id": "scene_03", "order": dialogue_start + 29, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(48), "end_frame": fid(48), "primary_visual_frame": fid(48),
     "line": "[wide-eyed | ENV: indoor, intimate, normal] You can?!",
     "raw_line": "You can?!",
     "performance_direction": "wide-eyed", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(31), "scene_id": "scene_03", "order": dialogue_start + 30, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(49), "end_frame": fid(49), "primary_visual_frame": fid(49),
     "line": "[grabbing both hands, locking eyes | ENV: indoor, intimate, normal] Yeah! I'll be here tomorrow to pick you up. Look at me.",
     "raw_line": "Yeah! I'll be here tomorrow to pick you up. Look at me.",
     "performance_direction": "grabbing both her hands again, locking eyes", "env_tags": "indoor, intimate, normal",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": did(32), "scene_id": "scene_03", "order": dialogue_start + 31, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(49), "end_frame": fid(49), "primary_visual_frame": fid(49),
     "line": "[fierce, low, a promise | ENV: indoor, intimate, intense] No one is going to stop us from getting married. No one!",
     "raw_line": "No one is going to stop us from getting married. No one!",
     "performance_direction": "fierce, low, a promise", "env_tags": "indoor, intimate, intense",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "intense"},

    # --- CHARGER THEFT ---
    {"dialogue_id": did(33), "scene_id": "scene_03", "order": dialogue_start + 32, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(62), "end_frame": fid(62), "primary_visual_frame": fid(62),
     "line": "[wincing, whispering | ENV: outdoor, close, whisper] Sorry, baby bro!",
     "raw_line": "Sorry, baby bro!",
     "performance_direction": "wincing, whispering", "env_tags": "outdoor, close, whisper",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "whisper"},

    # --- TYLER'S DISCOVERY ---
    {"dialogue_id": did(34), "scene_id": "scene_03", "order": dialogue_start + 33, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(66), "end_frame": fid(66), "primary_visual_frame": fid(66),
     "line": "[calling toward hallway, casual | ENV: indoor, medium, normal] Mom! Seen my keys?",
     "raw_line": "Mom! Seen my keys?",
     "performance_direction": "calling toward the hallway, casual", "env_tags": "indoor, medium, normal",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": did(35), "scene_id": "scene_03", "order": dialogue_start + 34, "speaker": "Serena", "cast_id": "cast_006_serena",
     "start_frame": fid(66), "end_frame": fid(66), "primary_visual_frame": fid(66),
     "line": "[from somewhere in the house, off-screen | ENV: indoor, far, normal] Have you checked your car?",
     "raw_line": "Have you checked your car?",
     "performance_direction": "from somewhere in the house", "env_tags": "indoor, far, normal",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "normal"},

    {"dialogue_id": did(36), "scene_id": "scene_03", "order": dialogue_start + 35, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(68), "end_frame": fid(68), "primary_visual_frame": fid(68),
     "line": "[stunned, voice dropping | ENV: outdoor, close, quiet] No...",
     "raw_line": "No...",
     "performance_direction": "stunned, voice dropping", "env_tags": "outdoor, close, quiet",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": did(37), "scene_id": "scene_03", "order": dialogue_start + 36, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(69), "end_frame": fid(69), "primary_visual_frame": fid(69),
     "line": "[growing, anguished | ENV: outdoor, medium, screaming] NO!",
     "raw_line": "NO!",
     "performance_direction": "growing, anguished", "env_tags": "outdoor, medium, screaming",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "screaming"},

    {"dialogue_id": did(38), "scene_id": "scene_03", "order": dialogue_start + 37, "speaker": "Tyler", "cast_id": "cast_004_tyler",
     "start_frame": fid(69), "end_frame": fid(69), "primary_visual_frame": fid(69),
     "line": "[screaming, running toward house | ENV: outdoor, wide, screaming] NOOOOO! Mom!!!",
     "raw_line": "NOOOOO! Mom!!!",
     "performance_direction": "screaming, running toward the house", "env_tags": "outdoor, wide, screaming",
     "env_location": "outdoor", "env_distance": "wide", "env_intensity": "screaming"},

    # --- PARKING LOT: Reunion and departure ---
    {"dialogue_id": did(39), "scene_id": "scene_03", "order": dialogue_start + 38, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(73), "end_frame": fid(73), "primary_visual_frame": fid(73),
     "line": "[beaming, practically bouncing | ENV: outdoor, medium, normal] Hi, baby!",
     "raw_line": "Hi, baby!",
     "performance_direction": "beaming, practically bouncing", "env_tags": "outdoor, medium, normal",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": did(40), "scene_id": "scene_03", "order": dialogue_start + 39, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(73), "end_frame": fid(73), "primary_visual_frame": fid(73),
     "line": "[finger guns, grinning | ENV: outdoor, medium, normal] Hi, angel!",
     "raw_line": "Hi, angel!",
     "performance_direction": "finger guns, grinning", "env_tags": "outdoor, medium, normal",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": did(41), "scene_id": "scene_03", "order": dialogue_start + 40, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(74), "end_frame": fid(74), "primary_visual_frame": fid(74),
     "line": "[spinning slowly, arms out | ENV: outdoor, wide, normal] So what do you think? Hot, or not?",
     "raw_line": "So what do you think? Hot, or not?",
     "performance_direction": "spinning slowly, arms out", "env_tags": "outdoor, wide, normal",
     "env_location": "outdoor", "env_distance": "wide", "env_intensity": "normal"},

    {"dialogue_id": did(42), "scene_id": "scene_03", "order": dialogue_start + 41, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(74), "end_frame": fid(74), "primary_visual_frame": fid(74),
     "line": "[nodding vigorously, hand over heart | ENV: outdoor, close, normal] Oh, totally hot!",
     "raw_line": "Oh, totally hot!",
     "performance_direction": "nodding vigorously, hand over heart", "env_tags": "outdoor, close, normal",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": did(43), "scene_id": "scene_03", "order": dialogue_start + 42, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(75), "end_frame": fid(75), "primary_visual_frame": fid(75),
     "line": "[clapping once, bouncing | ENV: outdoor, medium, shouting] Alright! You ready to Rock 'n Roll, my Lady?!",
     "raw_line": "Alright! You ready to Rock 'n Roll, my Lady?!",
     "performance_direction": "clapping once, bouncing", "env_tags": "outdoor, medium, shouting",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "shouting"},

    {"dialogue_id": did(44), "scene_id": "scene_03", "order": dialogue_start + 43, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": fid(75), "end_frame": fid(75), "primary_visual_frame": fid(75),
     "line": "[pumping her fist | ENV: outdoor, medium, shouting] Rock 'n Roll!",
     "raw_line": "Rock 'n Roll!",
     "performance_direction": "pumping her fist", "env_tags": "outdoor, medium, shouting",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "shouting"},

    {"dialogue_id": did(45), "scene_id": "scene_03", "order": dialogue_start + 44, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": fid(75), "end_frame": fid(75), "primary_visual_frame": fid(75),
     "line": "[full Elvis, maximum volume | ENV: outdoor, wide, screaming] Vegas, Baby!!!",
     "raw_line": "Vegas, Baby!!!",
     "performance_direction": "full Elvis, maximum volume", "env_tags": "outdoor, wide, screaming",
     "env_location": "outdoor", "env_distance": "wide", "env_intensity": "screaming"},
]

for d in dialogue_data:
    dn = DialogueNode(**d, provenance=prov(d["raw_line"]))
    graph.dialogue[dn.dialogue_id] = dn
    graph.dialogue_order.append(dn.dialogue_id)

    # Update frame dialogue_ids
    for f_id in [d["start_frame"], d["primary_visual_frame"], d["end_frame"]]:
        if f_id in graph.frames:
            if d["dialogue_id"] not in graph.frames[f_id].dialogue_ids:
                graph.frames[f_id].dialogue_ids.append(d["dialogue_id"])
            graph.frames[f_id].is_dialogue = True

# Update cast dialogue counts
for d in dialogue_data:
    cid = d["cast_id"]
    if cid in graph.cast:
        graph.cast[cid].dialogue_line_count += 1

print(f"  Dialogue lines: {len(dialogue_data)}")
print(f"  Dialogue range: {dialogue_data[0]['dialogue_id']} - {dialogue_data[-1]['dialogue_id']}")
print(f"\nTotal frames in graph: {len(graph.frame_order)}")
print(f"Total dialogue in graph: {len(graph.dialogue_order)}")
print("Scene 03 — The Great Escape — fully processed.")
