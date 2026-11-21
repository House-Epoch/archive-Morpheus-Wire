# Stage C: Process Scene 2 — First Threads
# Frames f_022 through f_039
# graph, api, schema, store, and all types/functions are pre-loaded

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()
LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

prov = lambda text, conf=1.0: Provenance(
    source_prose_chunk=text, generated_by="morpheus", confidence=conf, created_at=now,
)

def build_env(ld, lq, ct, src, shd, particles=None, weather=None, ambient=None, temp=None, mat=None, fg=None, mg=None, bg=None):
    return FrameEnvironment(
        lighting=FrameLighting(direction=LightingDirection(ld) if ld else None, quality=LightingQuality(lq) if lq else None,
                               color_temp=ct, motivated_source=src, shadow_behavior=shd),
        atmosphere=FrameAtmosphere(particles=particles, weather=weather, ambient_motion=ambient, temperature_feel=temp),
        materials_present=mat or [], foreground_objects=fg or [], midground_detail=mg, background_depth=bg)

COMP_MAP = {
    "F01": ("medium_close_up", "eye_level", "75mm T2.0", "static", "character"),
    "F02": ("medium_two_shot", "eye_level", "50mm T2.8", "static", "character"),
    "F04": ("close_up", "eye_level", "85mm T1.8", "subtle_drift", "character"),
    "F05": ("over_shoulder", "eye_level", "65mm T2.5", "static", "character"),
    "F06": ("wide_dialogue", "eye_level", "35mm T4.0", "static", "character"),
    "F07": ("wide", "eye_level", "24mm T5.6", "slow_pan", "environment"),
    "F08": ("close_up_detail", "eye_level", "100mm T2.0", "static", "prop"),
    "F09": ("medium_wide", "eye_level", "35mm T4.0", "tracking", "character"),
    "F10": ("medium_shot", "eye_level", "50mm T2.0", "tracking", "character"),
    "F11": ("medium_close_up", "slight_high", "50mm T2.0", "push_into_detail", "prop"),
    "F17": ("medium_shot", "eye_level", "50mm T2.8", "static", "environment"),
    "F18": ("dramatic", "eye_level", "50mm T2.0", "slow_push", "character"),
}
def build_comp(tag, ov=None):
    s, a, l, m, f = COMP_MAP.get(tag, ("medium_shot", "eye_level", "50mm T2.8", "static", "character"))
    c = FrameComposition(shot=s, angle=a, lens=l, movement=m, focus=f)
    if ov:
        for k, v in ov.items(): setattr(c, k, v)
    return c

scene_id = "scene_02"
frames = []

# f_022 — Crash site establishing
frames.append({
    "frame_id": "f_022", "sequence_index": 22, "formula_tag": "F07",
    "narrative_beat": "Profound ringing silence after metallic impact. Emergency pod half-buried in shallow crater, heat shields glowing dull angry red, smoke curling from ruptured seams. Scorched earth fanning outward in dark star. Sunlight pouring unfiltered through towering verdant canopy in dappled green and gold. Thick scent of rich soil and blooming flowers.",
    "source_text": "Silence. A profound, ringing silence after the metallic shriek of impact. The emergency pod lies half-buried in a shallow crater.",
    "location_id": "loc_011_crash_site",
    "suggested_duration": 8, "emotional_arc": "static", "visual_flow_element": "establishment",
    "action_summary": "Smoke curls from the half-buried escape pod in a sun-dappled forest clearing, scorched earth radiating outward in a dark star pattern as silence replaces the shriek of impact",
    "env": build_env("top", "dappled", "warm_golden_green", "sunlight_through_canopy", "dappled_shadow_patterns_on_ground",
                     particles="smoke_from_pod", weather="clear", ambient="insects_chirping", temp="warm_humid",
                     mat=["scorched earth", "grass", "pod metal", "tree bark"], fg=["smoking pod in crater", "scorched earth star"],
                     mg="towering verdant trees", bg="sunlight streaming through dense canopy"),
    "comp": build_comp("F07"),
})

# f_023 — Lyra crawls out, sensory overwhelm
frames.append({
    "frame_id": "f_023", "sequence_index": 23, "formula_tag": "F10",
    "narrative_beat": "Pod hatch twists with grunt of effort, swings open with mournful groan. Lyra crawls out — limbs stiff, clumsy, recalibrating to gravity. Tumbles forward onto grass. Cool damp blades against golden fur. Fingers dig into soil. She pushes up — four ears swiveling, drinking in symphony of insects, rustling leaves, distant flowing water. Sun warms her face — she tilts back, closes eyes, feeling real unfiltered light for the first time.",
    "source_text": "Lyra crawls out. Her fingers dig into the soil. She stands. The sun warms her face. She tilts her head back and closes her eyes.",
    "location_id": "loc_011_crash_site",
    "suggested_duration": 8, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Lyra crawls from the pod onto grass for the first time — fingers digging into soil, standing on trembling legs, tilting face to the sun with eyes closed as four ears swivel to catch every sound",
    "env": build_env("top", "dappled", "warm_golden", "direct_sunlight", "dappled_on_golden_fur",
                     particles="pollen", weather="clear", ambient="insects_birds_water", temp="warm_humid",
                     mat=["grass", "soil", "golden fur", "pod metal"], fg=["Lyra's hands in grass"], mg="smoking pod behind", bg="towering forest canopy"),
    "comp": build_comp("F10", {"shot": "close_up_to_medium", "movement": "rising_with_character"}),
})

# f_024 — Lyra's joy erupts
frames.append({
    "frame_id": "f_024", "sequence_index": 24, "formula_tag": "F10",
    "narrative_beat": "A laugh erupts — bright, free, from deep in Lyra's chest. Head thrown back. Arms spread wide. She runs — long legs carrying her across clearing, bare feet springing off soft ground. Spins with arms outstretched, solid unmoving earth beneath her. Joy incarnate.",
    "source_text": "A laugh escapes her. She throws her head back. She runs across the clearing, bare feet springing off the soft ground. She spins, arms outstretched.",
    "location_id": "loc_011_crash_site",
    "suggested_duration": 6, "emotional_arc": "peak", "visual_flow_element": "motion",
    "action_summary": "Lyra throws her head back laughing, runs across the clearing with long legs springing off soft ground, spins with arms outstretched in pure joy — bare feet, golden fur, sunlight",
    "env": build_env("top", "dappled", "warm_golden", "sunlight", "spinning_shadow_patterns",
                     weather="clear", ambient="laughter_birds", temp="warm",
                     mat=["grass", "soft earth"], fg=["Lyra spinning in sunlight"], mg="forest clearing", bg="towering canopy, blue sky glimpses"),
    "comp": build_comp("F10", {"shot": "wide_tracking", "movement": "tracking_spin"}),
})

# f_025 — Officers arrive, Watanabe
frames.append({
    "frame_id": "f_025", "sequence_index": 25, "formula_tag": "F02",
    "narrative_beat": "Distant sirens cut through trance. Two officers emerge from foliage — dark uniforms, faces mixing awe, bewilderment, professional concern. Lyra raises hand in peace gesture. More vehicles arrive. Sleek black sedan — Dr. Watanabe emerges: grey hair, grey beard, round magnifying glasses, white lab coat. 'We had anticipated a more controlled arrival.'",
    "source_text": "Two officers emerge. Lyra raises a hand. Dr. Watanabe emerges from the sedan. 'We had anticipated a more controlled arrival.'",
    "location_id": "loc_011_crash_site",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "falling", "visual_flow_element": "dialogue",
    "action_summary": "Officers emerge from foliage as sirens approach, then Watanabe steps from a black sedan — Lyra raises a hand in peace greeting, their first exchange tinged with his dry humor and her bright apology",
    "env": build_env("top", "dappled", "warm_golden", "sunlight_through_canopy", "dappled",
                     ambient="sirens_fading_insects", mat=["foliage", "car metal", "lab coat fabric", "grass"],
                     fg=["Lyra and officers"], mg="police cars, black sedan", bg="forest clearing with smoking pod"),
    "comp": build_comp("F02", {"shot": "medium_wide_to_medium"}),
})

# f_026 — Hotel room, package, directive
frames.append({
    "frame_id": "f_026", "sequence_index": 26, "formula_tag": "F11",
    "narrative_beat": "Modest hotel room — single bed, stark white walls, small lamp. Functional emptiness. Small package on bed. Lyra opens it: sleek black credit card, smartphone, handwritten note. Translator renders Japanese. Press conference tomorrow. Her father's directive — since she couldn't wait, she announces the delegation. She looks at her outfit: rumpled, stained. She needs new clothes.",
    "source_text": "A sleek black credit card, a smartphone, and a handwritten note. A press conference. Tomorrow. She looks at her outfit — rumpled and stained.",
    "location_id": "loc_012_hotel_room",
    "suggested_duration": 6, "emotional_arc": "static", "visual_flow_element": "action",
    "action_summary": "Lyra opens a package on the stark hotel bed — credit card, phone, handwritten note — her ears flatten then rise reading the press conference directive, then she looks down at her rumpled stained outfit",
    "env": build_env("side_right", "harsh", "cool_white", "overhead_fluorescent_and_small_lamp", "flat_clinical",
                     mat=["white walls", "bed linen", "credit card metal", "phone glass", "paper"],
                     fg=["package contents on bed"], mg="Lyra sitting on bed", bg="stark white walls, small lamp"),
    "comp": build_comp("F11"),
})

# f_027 — Mall humiliation
frames.append({
    "frame_id": "f_027", "sequence_index": 27, "formula_tag": "F01",
    "narrative_beat": "Harsh fluorescent light. Sterile racks of garments. Young assistant tries garment after garment on Lyra. Pants won't pass thighs. Skirts can't accommodate tail. Shirts too tight across shoulders, seam strains audibly. Nothing fits. 'Your proportions are just very different.' Lyra's ears droop, tail curls. Assistant brightens: 'I know someone — Petey.'",
    "source_text": "Pants won't pull past Lyra's thighs. Skirts have no accommodation for her tail. Shirts too tight. 'Your proportions are just very different.'",
    "location_id": "loc_013_mall",
    "is_dialogue": True,
    "suggested_duration": 7, "emotional_arc": "falling", "visual_flow_element": "action",
    "action_summary": "Lyra tugs at garment after garment that won't fit — pants stuck at thighs, tail bunching skirts, shoulders straining shirts — the assistant's smile faltering before she suggests Petey the tailor",
    "env": build_env("top", "harsh", "cool_white_fluorescent", "overhead_fluorescent_tubes", "flat_unflattering",
                     mat=["synthetic fabric", "metal racks", "plastic hangers", "fluorescent fixtures"],
                     fg=["garments being tried"], mg="Lyra and assistant amid racks", bg="sterile bright mall store"),
    "comp": build_comp("F01"),
})

# f_028 — Street mockery
frames.append({
    "frame_id": "f_028", "sequence_index": 28, "formula_tag": "F01",
    "narrative_beat": "Outside mall. Three fashionable girls approach — selfie request. Lyra's ears perk, tail swishes enthusiastically. Camera flash. Then one grabs her tail. Yanks. 'It's real! Like a fluffy cat tail!' Another tugs an ear. 'Does it shed?' Lyra's smile falters, ears flatten, tail tucks. She pulls away, stammering. Walking away through crowded streets — every stare, whisper, phone camera a small stinging cut. Ears flattened. Tail tucked. Tears building.",
    "source_text": "One girl grabs Lyra's tail. Yanks. 'It's real! Like a big fluffy cat tail!' Lyra's smile falters. She turns and walks quickly away.",
    "location_id": "loc_014_street",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "falling", "visual_flow_element": "reaction",
    "action_summary": "Girls grab Lyra's tail and tug her ears mockingly — her smile shatters, ears flatten, tail tucks as she pulls away and walks through crowded streets, every stare and whisper a cut, tears building",
    "env": build_env("top", "harsh", "neutral_daylight", "overhead_sun", "hard_midday_shadows",
                     mat=["concrete sidewalk", "glass storefronts", "phone screens"],
                     fg=["phone cameras pointing at Lyra"], mg="crowded street, staring faces", bg="modern buildings, mall exterior"),
    "comp": build_comp("F01", {"shot": "medium_to_close_up", "movement": "handheld_following", "angle": "low"}),
})

# f_029 — Finds Petey's shop exterior
frames.append({
    "frame_id": "f_029", "sequence_index": 29, "formula_tag": "F07",
    "narrative_beat": "Old district — quieter, narrower streets, traditional wooden buildings. Crowds thin. Relief. Then she sees it: nestled between noodle bar and tea house, elegant display window with mannequins in understated elegance — dark suit, deep blue dress. Above the door: Petey's Tailoring. Warm inviting golden hour light through the display window. Lyra takes a deep breath, trembling hand reaches for the handle. Bell tinkles.",
    "source_text": "The old district is quieter. She sees it — a shop with a large, elegant display window. Above the door: Petey's Tailoring.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 7, "emotional_arc": "rising", "visual_flow_element": "establishment",
    "action_summary": "Lyra finds Petey's shop in the quiet old district — warm light glowing through the elegant display window as she takes a deep breath, trembling hand reaching for the handle, bell tinkling above",
    "env": build_env("side_right", "soft", "warm_golden_hour", "late_afternoon_sun", "warm_inviting_glow_through_glass",
                     mat=["traditional wood", "display glass", "fabric on mannequins"],
                     fg=["shop door handle", "Lyra's trembling hand"], mg="display window with mannequins", bg="old district street, noodle bar and tea house flanking"),
    "comp": build_comp("F07", {"shot": "medium_wide_to_close"}),
})

# f_030 — First meeting, eyes meet
frames.append({
    "frame_id": "f_030", "sequence_index": 30, "formula_tag": "F02",
    "narrative_beat": "Warm air. Comforting scents of wool, cotton, silk, old paper, clean linen. Late afternoon sun through arched windows catching dust motes in golden light. Petey at cutting table, hands moving over fabric — looks up as bell chimes. His eyes — warm, intelligent, kind — meet hers. Breath catches. She stands in doorway, golden fur drinking afternoon sun, luminous amethyst eyes with hope and weariness. Neither speaks. Then she steps inside. Bell tinkles behind her.",
    "source_text": "His eyes — warm, intelligent, kind — meet hers. For a moment, neither speaks. She stands in the doorway, golden fur drinking in the afternoon sun.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 7, "emotional_arc": "rising", "visual_flow_element": "weight",
    "action_summary": "Petey looks up from his cutting table as the bell chimes — his eyes meet Lyra's in the doorway, golden fur lit by afternoon sun, a suspended moment of recognition before she steps inside",
    "env": build_env("side_right", "soft", "warm_golden", "late_afternoon_through_arched_windows", "long_golden_slants_catching_dust",
                     particles="dust_motes_in_golden_light", temp="warm",
                     mat=["warm wood", "fabric bolts", "silk", "wool", "clean linen", "old paper"],
                     fg=["Petey's hands on fabric", "shears"], mg="cutting table, fabric bolts", bg="arched windows with golden light streaming in"),
    "comp": build_comp("F02"),
})

# f_031 — Fabric exploration + crimson silk choice
frames.append({
    "frame_id": "f_031", "sequence_index": 31, "formula_tag": "F11",
    "narrative_beat": "Lyra drifts to fabric wall. Fingers ghost over textures — growing delight, tentative tail swish. Silver charmeuse: 'Like solidified moonlight.' Velvet: 'The deep quiet hum of a starship's engine room.' Petey watches fascinated — hand moves automatically to sketchbook and charcoal. He draws: graceful line of her back, curve of legs, coiling tail. She turns: 'I am Lyra.' He smiles: 'Petey.' She returns to fabrics. Hand settles on deep crimson silk with certainty: 'This one. It feels like courage.'",
    "source_text": "She touches silver charmeuse: 'Like solidified moonlight.' Velvet: 'The deep quiet hum of a starship's engine room.' Her hand settles on crimson silk: 'This one. It feels like courage.'",
    "location_id": "loc_002_petey_shop",
    "is_dialogue": True,
    "suggested_duration": 10, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Lyra explores fabrics with sensory wonder — fingers ghosting over charmeuse and velvet — while Petey sketches her secretly, until her hand grips the crimson silk with certainty: 'It feels like courage'",
    "env": build_env("side_right", "soft", "warm_golden", "late_afternoon_through_arched_windows", "fabric_catching_golden_light",
                     particles="dust_motes", mat=["silver charmeuse", "velvet", "crimson silk", "warm wood", "charcoal", "paper"],
                     fg=["Lyra's fingers on fabric", "crimson silk bolt"], mg="fabric wall, bolts standing sentinel", bg="arched windows, golden light"),
    "comp": build_comp("F11", {"shot": "ECU_fingers_to_medium", "movement": "tracking_along_fabric_wall"}),
})

# f_032 — Measurement scene begins
frames.append({
    "frame_id": "f_032", "sequence_index": 32, "formula_tag": "F02",
    "narrative_beat": "Lyra on circular rug in center of room. Petey approaches with soft measuring tape — professional calm, quiet care. 'This process requires proximity. I will tell you exactly what I'm doing. Your comfort is paramount.' Lyra's tail gives appreciative swish. He starts: shoulders — tape a whisper against skin, fingers light, precise, never lingering. Notes different shoulder blades, greater fluidity of movement.",
    "source_text": "This process requires some proximity. If at any point you feel uncomfortable, just say the word. Your comfort is paramount.",
    "location_id": "loc_002_petey_shop",
    "is_dialogue": True,
    "suggested_duration": 7, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Petey approaches with measuring tape, explains the process consent-forward — tape whispers against Lyra's golden fur as he measures her shoulders with light precise fingers, noting her unique anatomy",
    "env": build_env("side_right", "soft", "warm_golden", "late_afternoon_light", "warm_soft_shadows",
                     particles="dust_motes", mat=["soft measuring tape", "golden fur", "fabric tape"],
                     fg=["measuring tape against golden fur"], mg="Petey kneeling, Lyra standing on circular rug", bg="fabric bolts, arched windows"),
    "comp": build_comp("F02", {"shot": "medium_intimate", "movement": "subtle_drift"}),
})

# f_033 — Measurement continues: tail, ankles, calves
frames.append({
    "frame_id": "f_033", "sequence_index": 33, "formula_tag": "F08",
    "narrative_beat": "Petey moves around her. Measures bust, waist. Graceful spine curve. Tail emerging thick and powerful from its base — wrapping around waist almost perfectly. Mental note: garment must be constructed around it. He kneels. Waist to floor — elongated ankles, bone structure creating natural high-heel stance. Why she floats when she walks. Hand brushes calf — incredibly dense solid muscle beneath deceptively soft fur. 'Your musculature is remarkable.'",
    "source_text": "He kneels. Her ankles are elongated — the bone structure creating a natural high-heel stance. His hand brushes her calf. Incredibly dense muscle.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 6, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Petey kneels to measure from waist to floor, discovering her natural high-heel ankle stance and incredibly dense calf musculature — his hand brushes golden fur, breathless: 'Your musculature is remarkable'",
    "env": build_env("side_right", "soft", "warm_golden", "afternoon_sun", "warm_upward_light_on_kneeling_figure",
                     mat=["measuring tape fabric", "golden fur", "warm wood floor"],
                     fg=["measuring tape against ankle", "Petey's hands"], mg="Lyra standing, Petey kneeling", bg="fabric bolts, golden light"),
    "comp": build_comp("F08", {"shot": "close_up", "angle": "low", "lens": "85mm T1.8"}),
})

# f_034 — "Beautiful" moment
frames.append({
    "frame_id": "f_034", "sequence_index": 34, "formula_tag": "F18",
    "narrative_beat": "Petey stands, notepad chaotic with measurements. 'This will take more work than usual.' Lyra's face falls — ears droop, tail curls around legs. 'Oh. Because I'm different.' Petey's heart clenches. Soft but firm: 'No, Lyra. Not because you're different. Because you're unique. Everything about you is a unique design challenge.' Holds her gaze. Quieter: 'Your uniqueness is what makes you so beautiful.' Her head snaps up. Amethyst eyes wide, searching. Finding no mockery. Just a man who sees her. A slow radiant smile — dawn breaking. Ears rise. Tail gives one slow full swish. Dust motes drift between them in golden light.",
    "source_text": "Not because you're different. Because you're unique. Your uniqueness is what makes you so beautiful. A slow smile — radiant, breathtaking. A dawn breaking.",
    "location_id": "loc_002_petey_shop",
    "is_dialogue": True,
    "suggested_duration": 12, "emotional_arc": "peak", "visual_flow_element": "weight",
    "action_summary": "Lyra's face falls hearing 'more work' — but Petey corrects: 'Not different. Unique. Beautiful.' Her head snaps up, amethyst eyes searching his face, finding truth — a radiant dawn-breaking smile spreads as ears rise and tail swishes slow and full",
    "env": build_env("side_right", "soft", "warm_golden_deepening", "late_afternoon_sun", "golden_halos_in_dust_motes",
                     particles="dust_motes_between_them", mat=["warm wood", "fabric", "golden fur", "skin"],
                     fg=["Lyra's face transforming", "dust motes in golden light"], mg="Petey holding her gaze", bg="fabric sanctuary, warm light"),
    "comp": build_comp("F18", {"shot": "close_up_to_ECU", "movement": "slow_push", "lens": "85mm T1.4"}),
})

# f_035 — Stomach growl
frames.append({
    "frame_id": "f_035", "sequence_index": 35, "formula_tag": "F04",
    "narrative_beat": "Petey clears throat, flustered, focuses on notepad. Kneels again to measure midsection. Concentration absolute. Then: GRRROWWWL. A low rumbling growl echoes through the quiet shop. Lyra freezes, eyes wide with horror. Deep mortified blush beneath golden fur. Petey looks up bewildered. Realization. A grin breaks across his face. 'Hungry?' Lyra: embarrassed laugh. He grabs jacket from hook. 'Come on. Let me show you something.' 'Show me what?' 'Earth. Or at least, this little corner of it.'",
    "source_text": "GRRROWWWL. Lyra freezes, eyes wide with horror. Petey: 'Hungry?' He grabs his jacket. 'Let me show you something.' 'Earth.'",
    "location_id": "loc_002_petey_shop",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "release", "visual_flow_element": "dialogue",
    "action_summary": "A mortifying stomach growl echoes through the shop — Lyra freezes in horror, Petey grins warmly — he grabs his jacket from the hook: 'Let me show you Earth'",
    "env": build_env("side_right", "soft", "warm_golden_fading", "late_afternoon_dimming", "soft_lengthening_shadows",
                     mat=["warm wood", "jacket fabric", "door hook metal"],
                     fg=["Petey grabbing jacket from hook"], mg="Lyra with mortified blush", bg="shop interior fading to dusk"),
    "comp": build_comp("F04", {"shot": "medium_two_shot", "movement": "static"}),
})

# ════════════════════���══════════════════════════════════════════════════════════
# UPSERT ALL FRAMES
# ═══════════════════════════════════════════════════════════════════════════════

for i, f in enumerate(frames):
    fid = f["frame_id"]
    # Link to previous scene's last frame for first frame
    if i == 0:
        f["previous_frame_id"] = "f_021"  # last frame of scene 1
        # Also update f_021's next_frame_id
        if "f_021" in graph.frames:
            graph.frames["f_021"].next_frame_id = fid
    else:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
        if frames[i-1].get("location_id") == f.get("location_id"):
            f["continuity_chain"] = True
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]

    frame_node = FrameNode(
        frame_id=fid, scene_id=scene_id, sequence_index=f["sequence_index"],
        formula_tag=FormulaTag(f["formula_tag"]),
        narrative_beat=f["narrative_beat"], source_text=f["source_text"],
        location_id=f.get("location_id"), is_dialogue=f.get("is_dialogue", False),
        environment=f.get("env", FrameEnvironment()),
        composition=f.get("comp", FrameComposition()),
        emotional_arc=EmotionalArc(f.get("emotional_arc", "static")),
        visual_flow_element=f.get("visual_flow_element"),
        suggested_duration=f.get("suggested_duration"),
        action_summary=f.get("action_summary", ""),
        continuity_chain=f.get("continuity_chain", False),
        previous_frame_id=f.get("previous_frame_id"),
        next_frame_id=f.get("next_frame_id"),
        provenance=prov(f["source_text"]),
    )
    graph.frames[fid] = frame_node
    graph.frame_order.append(fid)
    if scene_id in graph.scenes:
        if fid not in graph.scenes[scene_id].frame_ids:
            graph.scenes[scene_id].frame_ids.append(fid)
            graph.scenes[scene_id].frame_count = len(graph.scenes[scene_id].frame_ids)

print(f"Scene 2: {len(frames)} frames upserted")

# ═════════════════════════════════════════��═════════════════════════════════════
# CAST FRAME STATES
# ══════════════════════════════════════���════════════════════════════════════════

# Lyra states (f_022-f_035) — clothing remains "changed" (rumpled from scene 1)
lyra_s2 = [
    ("f_022", {"frame_role": "background", "posture": "lying", "emotion": "post_crash_daze", "emotion_intensity": 0.4,
               "spatial_position": "inside_pod", "action": "inside_crashed_pod",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_023", {"frame_role": "subject", "posture": "crouching", "emotion": "sensory_ecstasy", "emotion_intensity": 0.8,
               "spatial_position": "center_frame", "facing_direction": "upward", "eye_direction": "closed_then_skyward",
               "action": "crawls_from_pod_fingers_dig_soil_stands_tilts_face_to_sun",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_024", {"frame_role": "subject", "posture": "running", "emotion": "pure_unrestrained_joy", "emotion_intensity": 1.0,
               "spatial_position": "moving_across_frame", "facing_direction": "away_then_spinning",
               "action": "throws_head_back_laughing_runs_spins_arms_outstretched",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_025", {"frame_role": "subject", "posture": "standing", "emotion": "gracious_bright", "emotion_intensity": 0.6,
               "spatial_position": "center_frame", "facing_direction": "toward_watanabe",
               "action": "raises_hand_in_peace_gesture_greets_officers_and_watanabe",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_026", {"frame_role": "subject", "posture": "sitting", "emotion": "mixed_determination_and_worry", "emotion_intensity": 0.5,
               "spatial_position": "center_frame", "eye_direction": "at_note",
               "action": "opens_package_reads_note_ears_flatten_rise_looks_at_outfit",
               "props_interacted": ["prop_008_credit_card_phone"],
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_027", {"frame_role": "subject", "posture": "standing", "emotion": "growing_frustration_and_shame", "emotion_intensity": 0.6,
               "spatial_position": "center_frame", "action": "tugs_at_garments_that_wont_fit_ears_droop_tail_curls",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_028", {"frame_role": "subject", "posture": "walking", "emotion": "humiliation_tears_building", "emotion_intensity": 0.9,
               "spatial_position": "center_frame_shrinking", "facing_direction": "away_from_camera",
               "action": "smile_shatters_as_girls_grab_tail_ears_flatten_walks_away_through_staring_crowd",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_029", {"frame_role": "subject", "posture": "standing", "emotion": "cautious_hope", "emotion_intensity": 0.5,
               "spatial_position": "foreground", "facing_direction": "toward_shop",
               "action": "takes_deep_breath_trembling_hand_reaches_for_door_handle",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_030", {"frame_role": "subject", "posture": "standing", "emotion": "hope_and_weariness", "emotion_intensity": 0.6,
               "spatial_position": "doorway_backlit", "facing_direction": "toward_petey", "eye_direction": "at_petey",
               "action": "stands_in_doorway_golden_fur_drinking_sunlight_steps_inside",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_031", {"frame_role": "subject", "posture": "standing", "emotion": "growing_wonder_and_delight", "emotion_intensity": 0.7,
               "spatial_position": "along_fabric_wall", "action": "ghosts_fingers_over_fabrics_murmurs_poetry_grips_crimson_silk",
               "props_interacted": ["prop_011_crimson_silk"],
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_032", {"frame_role": "subject", "posture": "standing", "emotion": "trusting_vulnerability", "emotion_intensity": 0.5,
               "spatial_position": "center_frame_on_rug", "facing_direction": "toward_camera",
               "action": "stands_on_measurement_rug_tail_gives_appreciative_swish",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_033", {"frame_role": "subject", "posture": "standing", "emotion": "curious_cautious", "emotion_intensity": 0.5,
               "spatial_position": "center_frame_on_rug", "eye_direction": "downward_at_petey",
               "action": "stands_while_petey_measures_looks_down_at_him_kneeling",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_034", {"frame_role": "subject", "posture": "standing", "emotion": "devastation_to_radiant_dawn", "emotion_intensity": 1.0,
               "spatial_position": "center_frame", "facing_direction": "toward_petey", "eye_direction": "at_petey_searching",
               "action": "face_falls_ears_droop_then_head_snaps_up_radiant_smile_ears_rise_tail_swishes",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_035", {"frame_role": "subject", "posture": "standing", "emotion": "mortified_then_relieved", "emotion_intensity": 0.6,
               "spatial_position": "center_frame", "action": "freezes_at_stomach_growl_blushes_embarrassed_laugh",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
]

for fid, m in lyra_s2:
    state = CastFrameState(
        cast_id="cast_003_lyra", frame_id=fid,
        frame_role=CastFrameRole(m.get("frame_role", "subject")),
        action=m.get("action"), posture=Posture(m["posture"]) if "posture" in m else None,
        facing_direction=m.get("facing_direction"), spatial_position=m.get("spatial_position"),
        eye_direction=m.get("eye_direction"), emotion=m.get("emotion"), emotion_intensity=m.get("emotion_intensity"),
        clothing_state=m.get("clothing_state", "base"), clothing_current=m.get("clothing_current", []),
        props_held=m.get("props_held", []), props_interacted=m.get("props_interacted", []),
        delta_fields=list(m.keys()), provenance=prov(f"Lyra state at {fid}"),
    )
    graph.cast_frame_states[f"cast_003_lyra@{fid}"] = state
    if fid in graph.frames: graph.frames[fid].cast_states.append(state)

print(f"  Lyra: {len(lyra_s2)} frame states")

# Watanabe (f_025 only)
state = CastFrameState(
    cast_id="cast_001_watanabe", frame_id="f_025",
    frame_role=CastFrameRole.SUBJECT, posture=Posture.STANDING,
    emotion="calm_amused_fascination", emotion_intensity=0.5,
    spatial_position="foreground_right", facing_direction="toward_lyra",
    action="emerges_from_sedan_introduces_self_with_dry_humor",
    clothing_state="base", delta_fields=["frame_role", "emotion", "action"],
    provenance=prov("Dr. Watanabe emerges from sedan, welcomes Lyra"),
)
graph.cast_frame_states["cast_001_watanabe@f_025"] = state
if "f_025" in graph.frames: graph.frames["f_025"].cast_states.append(state)
print("  Watanabe: 1 frame state")

# Petey (f_029-f_035)
petey_s2 = [
    ("f_029", {"frame_role": "background", "posture": "standing", "emotion": "routine_focus", "emotion_intensity": 0.3,
               "spatial_position": "inside_shop", "action": "working_at_cutting_table"}),
    ("f_030", {"frame_role": "subject", "posture": "standing", "emotion": "startled_recognition", "emotion_intensity": 0.6,
               "spatial_position": "behind_cutting_table", "facing_direction": "toward_lyra", "eye_direction": "at_lyra",
               "action": "looks_up_as_bell_chimes_breath_catches"}),
    ("f_031", {"frame_role": "subject", "posture": "standing", "emotion": "fascinated_wonder", "emotion_intensity": 0.7,
               "spatial_position": "at_cutting_table", "eye_direction": "at_lyra",
               "action": "watches_fascinated_hand_moves_to_sketchbook_draws_her_form",
               "props_interacted": ["prop_010_sketchbook"]}),
    ("f_032", {"frame_role": "subject", "posture": "standing", "emotion": "professional_care", "emotion_intensity": 0.5,
               "spatial_position": "close_to_lyra", "facing_direction": "toward_lyra",
               "action": "approaches_with_tape_explains_consent_measures_shoulders",
               "props_held": ["prop_009_measuring_tape"]}),
    ("f_033", {"frame_role": "subject", "posture": "kneeling", "emotion": "breathless_wonder", "emotion_intensity": 0.7,
               "spatial_position": "kneeling_before_lyra", "facing_direction": "toward_lyra", "eye_direction": "at_ankle_calf",
               "action": "kneels_measures_waist_to_floor_hand_brushes_calf_breathless",
               "props_held": ["prop_009_measuring_tape"]}),
    ("f_034", {"frame_role": "subject", "posture": "standing", "emotion": "fierce_gentle_conviction", "emotion_intensity": 0.9,
               "spatial_position": "center_frame", "facing_direction": "toward_lyra", "eye_direction": "holding_her_gaze",
               "action": "holds_gaze_speaks_unique_beautiful_with_quiet_certainty",
               "props_held": ["prop_009_measuring_tape"]}),
    ("f_035", {"frame_role": "subject", "posture": "kneeling", "emotion": "amused_warmth", "emotion_intensity": 0.6,
               "spatial_position": "center_frame", "action": "grins_at_stomach_growl_stands_grabs_jacket",
               "props_interacted": ["prop_014_petey_glasses"]}),
]

for fid, m in petey_s2:
    state = CastFrameState(
        cast_id="cast_002_petey", frame_id=fid,
        frame_role=CastFrameRole(m.get("frame_role", "subject")),
        action=m.get("action"), posture=Posture(m["posture"]) if "posture" in m else None,
        facing_direction=m.get("facing_direction"), spatial_position=m.get("spatial_position"),
        eye_direction=m.get("eye_direction"), emotion=m.get("emotion"), emotion_intensity=m.get("emotion_intensity"),
        clothing_state="base", props_held=m.get("props_held", []), props_interacted=m.get("props_interacted", []),
        delta_fields=list(m.keys()), provenance=prov(f"Petey state at {fid}"),
    )
    graph.cast_frame_states[f"cast_002_petey@{fid}"] = state
    if fid in graph.frames: graph.frames[fid].cast_states.append(state)

print(f"  Petey: {len(petey_s2)} frame states")

# ════════════════════════════════════���══════════════════════════════════════════
# DIALOGUE
# ═══════════════════════════════════════════════════════════════════════════════

dlg_s2 = [
    {"dialogue_id": "d_022", "order": 22, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_025", "end_frame": "f_025", "primary_visual_frame": "f_025",
     "line": "[bright, gracious | ENV: outdoor, close, normal, wind] Greetings. I am Lyra. I apologize for the unscheduled arrival.",
     "raw_line": "Greetings. I am Lyra. I apologize for the unscheduled arrival.",
     "performance_direction": "bright, gracious", "env_location": "outdoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_023", "order": 23, "speaker": "Dr. Watanabe", "cast_id": "cast_001_watanabe",
     "start_frame": "f_025", "end_frame": "f_025", "primary_visual_frame": "f_025",
     "line": "[precise, calm, amused | ENV: outdoor, medium, normal, wind] I am Dr. Watanabe. We had anticipated a more controlled arrival.",
     "raw_line": "I am Dr. Watanabe. We had anticipated a more controlled arrival.",
     "performance_direction": "precise, calm, amused", "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": "d_024", "order": 24, "speaker": "Shop Assistant", "cast_id": "cast_003_lyra",
     "start_frame": "f_027", "end_frame": "f_027", "primary_visual_frame": "f_027",
     "line": "[professional then frustrated | ENV: indoor, close, normal] Your proportions are just very different. But I know someone — Petey.",
     "raw_line": "Your proportions are just very different. But I know someone — Petey.",
     "performance_direction": "professional then frustrated", "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_025", "order": 25, "speaker": "Girl 1", "cast_id": "cast_003_lyra",
     "start_frame": "f_028", "end_frame": "f_028", "primary_visual_frame": "f_028",
     "line": "[mocking, laughing | ENV: outdoor, close, loud] It's real! Like a big fluffy cat tail! Does it shed?",
     "raw_line": "It's real! Like a big fluffy cat tail! Does it shed?",
     "performance_direction": "mocking, laughing", "env_location": "outdoor", "env_distance": "close", "env_intensity": "loud"},

    {"dialogue_id": "d_026", "order": 26, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_030", "end_frame": "f_030", "primary_visual_frame": "f_030",
     "line": "[soft, melodic, hopeful | ENV: indoor, close, quiet] Hello. I was told you might be able to help me.",
     "raw_line": "Hello. I was told you might be able to help me.",
     "performance_direction": "soft, melodic, hopeful", "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_027", "order": 27, "speaker": "Petey", "cast_id": "cast_002_petey",
     "start_frame": "f_030", "end_frame": "f_030", "primary_visual_frame": "f_030",
     "line": "[warm, finding his voice | ENV: indoor, close, quiet] I can certainly try. What can I do for you?",
     "raw_line": "I can certainly try. What can I do for you?",
     "performance_direction": "warm, finding his voice", "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_028", "order": 28, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_031", "end_frame": "f_031", "primary_visual_frame": "f_031",
     "line": "[murmuring wonder | ENV: indoor, intimate, whisper] This one is like solidified moonlight. This feels like the deep quiet hum of a starship's engine room.",
     "raw_line": "This one is like solidified moonlight. This feels like the deep quiet hum of a starship's engine room.",
     "performance_direction": "murmuring wonder", "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_029", "order": 29, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_031", "end_frame": "f_031", "primary_visual_frame": "f_031",
     "line": "[full of decisiveness | ENV: indoor, close, normal] This one. It feels like courage.",
     "raw_line": "This one. It feels like courage.",
     "performance_direction": "full of decisiveness", "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_030", "order": 30, "speaker": "Petey", "cast_id": "cast_002_petey",
     "start_frame": "f_032", "end_frame": "f_032", "primary_visual_frame": "f_032",
     "line": "[gentle, consent-forward | ENV: indoor, close, quiet] This process requires some proximity. Your comfort is paramount.",
     "raw_line": "This process requires some proximity. Your comfort is paramount.",
     "performance_direction": "gentle, consent-forward", "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_031", "order": 31, "speaker": "Petey", "cast_id": "cast_002_petey",
     "start_frame": "f_033", "end_frame": "f_034", "primary_visual_frame": "f_033",
     "line": "[breathless, genuine wonder | ENV: indoor, intimate, quiet] Your musculature is remarkable. It's incredible.",
     "raw_line": "Your musculature is remarkable. It's incredible.",
     "performance_direction": "breathless, genuine wonder", "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": "d_032", "order": 32, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_034", "end_frame": "f_034", "primary_visual_frame": "f_034",
     "line": "[small, heavy with a lifetime of feeling other | ENV: indoor, close, quiet] Oh. Because I'm different.",
     "raw_line": "Oh. Because I'm different.",
     "performance_direction": "small, heavy with a lifetime of feeling other", "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_033", "order": 33, "speaker": "Petey", "cast_id": "cast_002_petey",
     "start_frame": "f_034", "end_frame": "f_034", "primary_visual_frame": "f_034",
     "line": "[soft but firm, quiet certain | ENV: indoor, intimate, quiet] Not because you're different. Because you're unique. Your uniqueness is what makes you so beautiful.",
     "raw_line": "Not because you're different. Because you're unique. Your uniqueness is what makes you so beautiful.",
     "performance_direction": "soft but firm, quiet certain", "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},

    {"dialogue_id": "d_034", "order": 34, "speaker": "Petey", "cast_id": "cast_002_petey",
     "start_frame": "f_035", "end_frame": "f_035", "primary_visual_frame": "f_035",
     "line": "[warm, gentle | ENV: indoor, close, normal] Hungry? Come on. Let me show you something. Earth.",
     "raw_line": "Hungry? Come on. Let me show you something. Earth.",
     "performance_direction": "warm, gentle", "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},
]

for dd in dlg_s2:
    node = DialogueNode(
        dialogue_id=dd["dialogue_id"], scene_id=scene_id, order=dd["order"],
        speaker=dd["speaker"], cast_id=dd["cast_id"],
        start_frame=dd["start_frame"], end_frame=dd["end_frame"],
        primary_visual_frame=dd["primary_visual_frame"],
        line=dd["line"], raw_line=dd["raw_line"],
        performance_direction=dd.get("performance_direction", ""),
        env_location=dd.get("env_location"), env_distance=dd.get("env_distance"),
        env_medium=dd.get("env_medium"), env_intensity=dd.get("env_intensity"),
        env_atmosphere=dd.get("env_atmosphere", []),
        provenance=prov(dd["raw_line"]),
    )
    graph.dialogue[dd["dialogue_id"]] = node
    graph.dialogue_order.append(dd["dialogue_id"])
    for fid_str in [dd["start_frame"], dd["end_frame"], dd["primary_visual_frame"]]:
        if fid_str in graph.frames:
            if dd["dialogue_id"] not in graph.frames[fid_str].dialogue_ids:
                graph.frames[fid_str].dialogue_ids.append(dd["dialogue_id"])

print(f"  Dialogue: {len(dlg_s2)} lines")
print(f"\n=== Scene 2 Complete ===")
print(f"  Frames: {len(frames)}, Cast states: {len(lyra_s2) + len(petey_s2) + 1}, Dialogue: {len(dlg_s2)}")
