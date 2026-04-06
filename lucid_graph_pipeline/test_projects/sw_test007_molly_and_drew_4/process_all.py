# Process all 3 scenes — frames, dialogue, states, env, composition
# graph, api, schema, all helpers pre-loaded
LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality
FrameBackground = schema.FrameBackground

def P(text, conf=1.0):
    return {"source_prose_chunk": text or "n/a", "generated_by": "morpheus", "confidence": conf}

# Lens map by formula
LENS_MAP = {
    "F01": ("medium_close_up", "eye_level", "75mm T2.0", "static"),
    "F02": ("medium_two_shot", "eye_level", "50mm T2.8", "static"),
    "F03": ("wide_group", "eye_level", "35mm T2.8", "slow_pan"),
    "F04": ("close_up", "eye_level", "85mm T1.8", "subtle_drift"),
    "F05": ("over_shoulder", "eye_level", "65mm T2.5", "static"),
    "F06": ("wide_dialogue", "eye_level", "35mm T2.8", "static"),
    "F07": ("wide", "eye_level", "24mm T5.6", "slow_pan"),
    "F08": ("insert", "varies", "100mm T2.8", "static"),
    "F09": ("wide", "eye_level", "35mm T4", "tracking"),
    "F10": ("medium_action", "eye_level", "50mm T2.8", "tracking"),
    "F11": ("close_up_detail", "slight_high", "50mm T2.0", "push_into_detail"),
    "F12": ("wide", "eye_level", "35mm T4", "slow_pan"),
    "F17": ("wide", "eye_level", "35mm T4", "static"),
    "F18": ("medium_close_up", "low", "50mm T2.0", "slow_push"),
}

ALL_FRAMES = []  # global ordered list

def add_frame(scene_id, location_id, formula, beat, source, action_summary,
              duration, time_of_day, cast_states, env, bg, prop_states=None,
              composition_override=None, dialogue=False, dialogue_ids=None):
    fid = f"f_{len(graph.frames)+1:03d}"
    shot, angle, lens, movement = LENS_MAP.get(formula, LENS_MAP["F01"])
    if composition_override:
        shot = composition_override.get("shot", shot)
        movement = composition_override.get("movement", movement)
        angle = composition_override.get("angle", angle)

    frame = FrameNode(
        frame_id=fid,
        scene_id=scene_id,
        sequence_index=len(graph.frames)+1,
        formula_tag=FormulaTag(formula),
        narrative_beat=beat,
        source_text=source,
        location_id=location_id,
        time_of_day=TimeOfDay(time_of_day),
        suggested_duration=duration,
        action_summary=action_summary,
        is_dialogue=dialogue,
        dialogue_ids=dialogue_ids or [],
        environment=env,
        composition=FrameComposition(shot=shot, angle=angle, lens=lens, movement=movement, focus="character"),
        background=bg,
        provenance=Provenance(**P(source)),
    )
    graph.frames[fid] = frame
    graph.frame_order.append(fid)
    ALL_FRAMES.append(fid)

    # cast states
    for cs in cast_states:
        cs_full = dict(cs)
        cs_full["frame_id"] = fid
        cs_full.setdefault("provenance", Provenance(**P(source)).model_dump())
        key = f"{cs['cast_id']}@{fid}"
        graph.cast_frame_states[key] = CastFrameState(**cs_full)
    # prop states
    for ps in (prop_states or []):
        ps_full = dict(ps)
        ps_full["frame_id"] = fid
        ps_full.setdefault("provenance", Provenance(**P(source)).model_dump())
        graph.prop_frame_states[f"{ps['prop_id']}@{fid}"] = PropFrameState(**ps_full)
    return fid

def env(direction, quality, color, source_motivated, materials, mid=None, bg_depth=None,
        particles=None, ambient=None, fg=None):
    return FrameEnvironment(
        lighting=FrameLighting(direction=LightingDirection(direction), quality=LightingQuality(quality),
                               color_temp=color, motivated_source=source_motivated),
        atmosphere=FrameAtmosphere(particles=particles, ambient_motion=ambient),
        materials_present=materials,
        foreground_objects=fg or [],
        midground_detail=mid,
        background_depth=bg_depth,
    )

def bg(visible, facing=None, action=None, sound=None, music=None, layers=None):
    return FrameBackground(visible_description=visible, camera_facing=facing,
                           background_action=action, background_sound=sound,
                           background_music=music, depth_layers=layers or [])

def add_dialogue(scene_id, speaker, cast_id, line, raw, perf, env_intensity,
                 env_location, primary_frame, start_frame=None, end_frame=None, reactions=None):
    did = f"d_{len(graph.dialogue)+1:03d}"
    d = DialogueNode(
        dialogue_id=did,
        scene_id=scene_id,
        order=len(graph.dialogue)+1,
        speaker=speaker,
        cast_id=cast_id,
        start_frame=start_frame or primary_frame,
        end_frame=end_frame or primary_frame,
        primary_visual_frame=primary_frame,
        reaction_frame_ids=reactions or [],
        line=line,
        raw_line=raw,
        performance_direction=perf,
        env_tags=f"{env_location}|{env_intensity}",
        env_intensity=env_intensity,
        env_location=env_location,
        provenance=Provenance(**P(raw)),
    )
    graph.dialogue[did] = d
    graph.dialogue_order.append(did)
    # tag the primary frame
    f = graph.frames[primary_frame]
    f.is_dialogue = True
    if did not in f.dialogue_ids:
        f.dialogue_ids.append(did)
    return did

# ============================================================================
# SCENE 1 — TWO WORLDS, ONE RING
# ============================================================================
S1 = "scene_01"

# F1 EXT Drive-In day establishing
f1 = add_frame(S1, "loc_001_snow_white_ext", "F07",
    "Afternoon sun bakes asphalt. Cherry-red Snow White neon dormant against blue sky. Picnic tables crowded with families, paper boats of fries, sweating milkshakes.",
    "EXT. SNOW WHITE DRIVE-IN — DAY. Afternoon sun bakes the asphalt. The Snow White Drive-In sign towers above, cherry-red neon dormant in the daylight. Families crowd picnic tables — paper boats of fries, sweating milkshake cups, kids chasing each other between benches.",
    "Wide establishing pan across the bustling drive-in lot — children dart between picnic tables as sun bakes the asphalt and neon sign looms overhead",
    8, "afternoon",
    cast_states=[],
    env=env("top","harsh","warm_daylight","sun",["asphalt","neon tubing","picnic wood","paper"],
            mid="picnic tables, sweating milkshakes", bg_depth="Snow White Drive-In sign tower",
            particles="heat_shimmer", ambient="children running"),
    bg=bg("Drive-in lot full of families, neon sign overhead, parking spaces beyond",
          facing="north", action="Kids chasing between benches", sound="Family chatter, distant cars, sizzle from kitchen vent",
          layers=["foreground: picnic tables and milkshakes","midground: families dining","background: neon sign tower"]))

# F2 server takes order
f2 = add_frame(S1, "loc_001_snow_white_ext", "F10",
    "Server scribbles order at weathered outdoor table, tucks pad in apron, turns toward entrance.",
    "A SERVER finishes scribbling an order at a weathered outdoor table, tucks the pad into her apron.",
    "Server finishes scribbling an order on her pad, tucks it into her apron, and turns purposefully for the screen door",
    5, "afternoon",
    cast_states=[],
    env=env("side_left","soft","warm_daylight","sun",["paper pad","apron cotton","wood table"],
            mid="picnic table, ketchup bottle"),
    bg=bg("Picnic table foreground, drive-in entrance behind",
          facing="north", sound="Pen on paper, distant family chatter"))

# F3 follow into kitchen — transition
f3 = add_frame(S1, "loc_002_snow_white_int", "F09",
    "Camera follows server through screen door past ticket wheel into kitchen heat.",
    "She turns for the entrance, and the camera follows her in one continuous motion — through the screen door, past the counter where tickets hang on a spinning wheel, into the belly of the kitchen.",
    "Single tracking move follows server through screen door, past the spinning ticket wheel, into the smoke-bright kitchen",
    6, "afternoon",
    cast_states=[],
    env=env("ambient","diffused","mixed","fluorescent",["screen door mesh","ticket paper","stainless"],
            mid="ticket wheel spinning", particles="steam", ambient="screen door swing"),
    bg=bg("Screen door foreground, ticket wheel midground, kitchen glow beyond",
          facing="north", sound="Screen door slap, rising kitchen clatter",
          layers=["foreground: screen door","midground: ticket wheel","background: kitchen glow"]))

# F4 INT kitchen wide — Drew at center
f4 = add_frame(S1, "loc_002_snow_white_int", "F07",
    "Smoke curls from flat-top in lazy ribbons. Fluorescent strips burn over grease-slick steel. Drew at center, sweatband dark, apron streaked, working the grill like a machine.",
    "INT. SNOW WHITE DRIVE-IN — NIGHT. Smoke curls up from the flat-top in lazy grey ribbons. The kitchen burns bright under fluorescent strips — grease-slick steel, clattering pans, fryer baskets hissing, tickets streaming in, overlapping voices stacking like a traffic jam. DREW stands at the center of it.",
    "Handheld wide tracks across the smoke-filled kitchen, settling on Drew at the center of the flat-top with a spatula in each hand",
    7, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","action":"working_grill","posture":"standing",
         "facing_direction":"three_quarter","spatial_position":"center_frame","screen_position":"frame_center",
         "looking_at":"prop_grill","emotion":"triumphant_focus","emotion_intensity":0.8,
         "clothing_state":"changed","clothing_current":["sweatband","grease-streaked apron","work shirt","jeans"],
         "active_state_tag":"base","props_held":["spatula"]},
        {"cast_id":"cast_008_shift_supervisor","frame_role":"background","posture":"standing",
         "spatial_position":"background_right","screen_position":"frame_right_third","looking_at":"cast_001_drew",
         "action":"running_fry_station","clothing_state":"base","active_state_tag":"base"},
    ],
    env=env("top","harsh","cool_fluorescent","fluorescent strips",
            ["stainless steel","grease","cotton apron","ticket paper"],
            mid="flat-top with patties sizzling", bg_depth="ticket rail with streaming orders",
            particles="grease_smoke", ambient="steam billows",
            fg=["spatula","patties on grill"]),
    bg=bg("Stainless prep counter behind, ticket rail with hanging orders, fryer station",
          facing="south", action="Cook bustling at fry station, tickets streaming",
          sound="Clattering pans, fryer hiss, overlapping voices",
          layers=["foreground: flat-top patties","midground: prep counter","background: ticket rail"]))

# F5 Drew shouts orders — dialogue
f5 = add_frame(S1, "loc_002_snow_white_int", "F04",
    "Close on Drew shouting orders, sweat-bright face, mouth open mid-call.",
    "DREW (shouting over the chaos, triumphant) Seven smash burgers! Coming in hot!",
    "Drew throws his head up mid-flip and shouts the order, sweat shining on his temple, eyes blazing with kitchen-warrior joy",
    4, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","action":"shouting_order","posture":"standing",
         "facing_direction":"three_quarter","screen_position":"frame_center","looking_at":"distance",
         "emotion":"triumphant","emotion_intensity":0.9,
         "clothing_state":"changed","clothing_current":["sweatband","grease-streaked apron","work shirt"],
         "active_state_tag":"base","props_held":["spatula"]},
    ],
    env=env("top","harsh","cool_fluorescent","fluorescent strips",["stainless","grease","cotton"],
            particles="grease_smoke"),
    bg=bg("Smoke and steel out of focus behind Drew", facing="south", sound="Sizzle, ticket printer"))
add_dialogue(S1,"Drew","cast_001_drew","[shouting over the chaos, triumphant | ENV: indoor|loud] Seven smash burgers! Coming in hot!",
             "Seven smash burgers! Coming in hot!","shouting over the chaos, triumphant","loud","indoor",f5)

# F6 Drew slaps cheese, slides tray
f6 = add_frame(S1, "loc_002_snow_white_int", "F11",
    "Insert: Drew slaps American cheese on patties, edges curling instantly in the heat. Loaded tray slides toward pickup window.",
    "He slaps American cheese onto each patty — the edges curling instantly in the heat. Lines up toasted buns along the counter. Slides the loaded tray toward the pickup window with a two-handed push.",
    "Tight on Drew's hands slapping cheese onto each patty, then a two-handed shove sends the loaded tray skating to the pickup window",
    5, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","action":"plating_burgers","posture":"standing",
         "screen_position":"frame_center","looking_at":"prop_grill","emotion":"focused_joy","emotion_intensity":0.7,
         "clothing_state":"changed","clothing_current":["sweatband","grease apron","work shirt"],
         "active_state_tag":"base","props_held":["tray"]},
    ],
    env=env("top","harsh","warm_grease","fluorescent overhead",["american cheese","toasted bun","stainless tray"],
            particles="steam"),
    bg=bg("Pickup window slot beyond, ticket rail in background", facing="south", sound="Wet slap of cheese on patty, plate clatter"))

# F7 fist bump with shift super
f7 = add_frame(S1, "loc_002_snow_white_int", "F02",
    "Two-shot: Drew pivots and throws a fist bump at the Shift Supervisor who catches it without breaking stride.",
    "Drew pivots and throws a fist bump at the SHIFT SUPERVISOR, who catches it without breaking stride.",
    "Drew pivots from the grill, fist out — Supervisor catches the bump on the move, both grinning",
    4, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"cast_008_shift_supervisor","action":"fist_bump",
         "emotion":"jubilant","emotion_intensity":0.8,"active_state_tag":"base"},
        {"cast_id":"cast_008_shift_supervisor","frame_role":"object","posture":"walking",
         "screen_position":"frame_right","facing_direction":"profile_left","looking_at":"cast_001_drew",
         "action":"returning_fist_bump","emotion":"approving","emotion_intensity":0.5,"active_state_tag":"base"},
    ],
    env=env("top","harsh","cool_fluorescent","fluorescent",["stainless","cotton apron"]),
    bg=bg("Kitchen line and prep counter blurred", facing="south"))
add_dialogue(S1,"Drew","cast_001_drew","[chest puffed, grinning | ENV: indoor|loud] Order up! Boom! I'm killing it, bro!",
             "Order up! Boom! I'm killing it, bro!","chest puffed grinning","loud","indoor",f7)
add_dialogue(S1,"Shift Supervisor","cast_008_shift_supervisor","[approving, matter-of-fact | ENV: indoor|normal] I can see that. Nice pace, Drew. Keep it moving.",
             "I can see that. Nice pace, Drew. Keep it moving.","approving matter-of-fact","normal","indoor",f7)

# F8 supervisor reads ticket
f8 = add_frame(S1, "loc_002_snow_white_int", "F11",
    "Insert: Supervisor pulls a fresh ticket and scans it, fryer steam billowing between them.",
    "The Supervisor slides past Drew, dumps a fresh basket of golden fries into a paper-lined bowl. Steam billows up between them.",
    "Supervisor scans a fresh ticket while dumping golden fries into a paper-lined bowl, steam curling up around his face",
    4, "night",
    cast_states=[
        {"cast_id":"cast_008_shift_supervisor","frame_role":"subject","action":"reading_ticket","posture":"standing",
         "screen_position":"frame_center","looking_at":"prop_ticket","emotion":"focused","emotion_intensity":0.5,"active_state_tag":"base"},
    ],
    env=env("top","harsh","warm_grease","fryer light",["paper ticket","golden fries","paper bowl","oil"],
            particles="oil_steam"),
    bg=bg("Fryer baskets and stainless line", facing="south", sound="Fryer hiss, paper crinkle"))
add_dialogue(S1,"Shift Supervisor","cast_008_shift_supervisor","[reading a fresh ticket | ENV: indoor|normal] Fries coming in hot. Give me five more cheesed-up smashers. Let's roll.",
             "Fries coming in hot. Give me five more cheesed-up smashers. Let's roll.","reading a ticket","normal","indoor",f8)

# F9 Drew salutes, push in
f9 = add_frame(S1, "loc_002_snow_white_int", "F01",
    "Drew snaps to attention, military salute, eyes blazing.",
    "DREW (snapping to attention, military salute) Ten-four, Captain! LET'S GO!!!",
    "Drew snaps a tight military salute, eyes wide and shining, mouth open mid-shout — slow push in",
    4, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","action":"saluting","posture":"standing",
         "screen_position":"frame_center","looking_at":"distance","facing_direction":"toward_camera",
         "emotion":"explosive_joy","emotion_intensity":1.0,
         "clothing_state":"changed","clothing_current":["sweatband","grease apron","work shirt"],
         "active_state_tag":"base"},
    ],
    env=env("top","harsh","cool_fluorescent","fluorescent",["stainless","grease","cotton"],
            particles="grease_smoke"),
    bg=bg("Smoke-blurred kitchen", facing="south"),
    composition_override={"movement":"push_in"})
add_dialogue(S1,"Drew","cast_001_drew","[snapping to attention, military salute | ENV: indoor|shouting] Ten-four, Captain! LET'S GO!!!",
             "Ten-four, Captain! LET'S GO!!!","military salute","shouting","indoor",f9)

# F10 Drew slams patties on grill
f10 = add_frame(S1, "loc_002_snow_white_int", "F11",
    "ECU: Drew slams five patties one by one onto the searing flat-top, each sizzling on contact.",
    "Drew yanks open the meat drawer — cold air gusts against kitchen heat. He grabs five balled patties, one by one, and SLAMS them down onto the searing flat-top.",
    "Drew slams five raw patties one after another onto the searing flat-top, each one detonating into sizzle and steam",
    5, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","action":"slamming_patties","posture":"standing",
         "screen_position":"frame_center","looking_at":"prop_grill","emotion":"explosive_focus","emotion_intensity":0.95,
         "clothing_state":"changed","clothing_current":["sweatband","grease apron"],"active_state_tag":"base"},
    ],
    env=env("top","harsh","warm_grease","grill heat",["raw beef","steel grill","grease","steam"],
            particles="searing_steam", ambient="cold_air_meeting_heat", fg=["raw patties","grill press"]),
    bg=bg("Kitchen line out of focus", facing="south", sound="Cold drawer slam, instant searing hiss"))

# F11 HULK SMASH
f11 = add_frame(S1, "loc_002_snow_white_int", "F01",
    "Drew roars with delight, pressing patties flat with full body weight.",
    "DREW (roaring, delighted with himself) HULK SMASH!!!",
    "Drew leans his entire body weight into the press, head thrown back, roaring HULK SMASH at the ceiling",
    4, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","action":"pressing_patties","posture":"hunched",
         "screen_position":"frame_center","facing_direction":"three_quarter","looking_at":"prop_grill",
         "emotion":"euphoric_aggression","emotion_intensity":1.0,
         "clothing_state":"changed","clothing_current":["sweatband","grease apron"],"active_state_tag":"base"},
    ],
    env=env("top","harsh","warm_grease","grill",["beef","steel"], particles="searing_steam"),
    bg=bg("Smoke wall behind", facing="south"))
add_dialogue(S1,"Drew","cast_001_drew","[roaring, delighted | ENV: indoor|shouting] HULK SMASH!!!",
             "HULK SMASH!!!","roaring delighted","shouting","indoor",f11)

# F12 supervisor amused MS
f12 = add_frame(S1, "loc_002_snow_white_int", "F01",
    "Supervisor at fry station shaking his head with a grin, amused.",
    "The Shift Supervisor watches from the fry station, shaking his head with a grin.",
    "Supervisor at fry station shakes his head, grin spreading as he watches Drew off-camera",
    4, "night",
    cast_states=[
        {"cast_id":"cast_008_shift_supervisor","frame_role":"subject","posture":"standing",
         "screen_position":"frame_center","facing_direction":"three_quarter","looking_at":"cast_001_drew",
         "action":"shaking_head","emotion":"amused_affection","emotion_intensity":0.6,"active_state_tag":"base"},
    ],
    env=env("top","harsh","warm_grease","fryer",["stainless","oil"], particles="oil_steam"),
    bg=bg("Fryer station and ticket rail behind", facing="north"))
add_dialogue(S1,"Shift Supervisor","cast_008_shift_supervisor","[amused | ENV: indoor|normal] Man's on a mission tonight!",
             "Man's on a mission tonight!","amused to no one","normal","indoor",f12)

# ─── Ballet studio ───
f13 = add_frame(S1, "loc_003_ballet_studio", "F07",
    "Soft piano. Sunlight streaming through tall studio windows catching powder motes drifting like slow snow. Hardwood glows warm. Mirrors double the room into infinity. Row of dancers at the barre.",
    "INT. BALLET STUDIO — DAY. Soft piano replaces kitchen clatter. Sunlight streams through tall studio windows, catching powder motes that drift like slow snow. A row of dancers stands at the barre. Hardwood floors glow warm. Mirrors double the room into infinity.",
    "Slow pan across the sunlit ballet studio — powder motes drift through window light, dancers stand poised at the barre, mirrors doubling the room into infinity",
    9, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"background","posture":"standing","screen_position":"frame_right_third",
         "looking_at":"window","action":"at_barre",
         "clothing_state":"changed","clothing_current":["pink leotard","leg warmers","ballet shoes","hair in bun"],
         "active_state_tag":"casual","emotion":"composed","emotion_intensity":0.4},
    ],
    env=env("side_left","soft","warm_daylight","tall windows",["hardwood","mirror glass","tulle","barre wood"],
            mid="row of dancers at barre", bg_depth="mirror reflections doubling room",
            particles="powder_motes", ambient="dust_drift"),
    bg=bg("Tall studio windows, hardwood floor, mirror wall, dancers along barre",
          facing="east", music="Soft piano (diegetic class accompaniment)",
          sound="Soft piano, ballet shoes on hardwood",
          layers=["foreground: barre","midground: dancers","background: window light through tall windows"]))

# F14 Molly plié focused
f14 = add_frame(S1, "loc_003_ballet_studio", "F01",
    "Molly mid-plié — back straight, arms soft, knees bending with careful focus, lips pressed.",
    "MOLLY moves through a plié alongside the group — her back straight, arms soft, knees bending with careful focus. Her face holds determined concentration, lips pressed together.",
    "Molly bends through a careful plié, lips pressed together in concentration, hand grazing the barre",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","action":"plie",
         "screen_position":"frame_center","facing_direction":"profile_right","looking_at":"distance",
         "emotion":"determined_focus","emotion_intensity":0.6,
         "clothing_state":"changed","clothing_current":["pink leotard","leg warmers","ballet shoes","hair in bun"],
         "active_state_tag":"casual"},
    ],
    env=env("side_left","soft","warm_daylight","window",["hardwood","wood barre","tulle","cotton leotard"],
            particles="powder_motes"),
    bg=bg("Mirror reflection of dancers behind her", facing="east", music="Soft piano"))

# F15 Molly pirouette joy
f15 = add_frame(S1, "loc_003_ballet_studio", "F18",
    "Molly turns — determination melts into radiance — she loses herself in the movement, joy pouring out.",
    "The class flows from the barre to the open floor. Pirouettes. Molly turns — and something shifts in her expression. The determination melts into radiance. She loses herself in the movement.",
    "Molly spins through a pirouette — face transforming from concentration to pure radiant joy mid-turn",
    7, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","action":"pirouette",
         "screen_position":"frame_center","facing_direction":"three_quarter","looking_at":"distance",
         "emotion":"radiant_joy","emotion_intensity":0.95,
         "clothing_state":"changed","clothing_current":["pink leotard","leg warmers","ballet shoes","hair in bun"],
         "active_state_tag":"casual","hair_state":"tied_back_bun"},
    ],
    env=env("side_left","soft","warm_daylight","window light",["hardwood","tulle","cotton"],
            particles="powder_motes", ambient="skirt_motion"),
    bg=bg("Mirror wall doubling the studio, sunbeams crossing", facing="east", music="Soft piano swelling"))

# F16 instructor encourages
f16 = add_frame(S1, "loc_003_ballet_studio", "F02",
    "Instructor passes behind Molly, offering quiet shoulder touch and a nod of encouragement.",
    "The instructor passes behind her, offering a quiet touch on the shoulder and a nod of encouragement.",
    "Instructor glides behind Molly mid-class, fingertips brushing her shoulder, exchanging a small encouraging nod",
    4, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"distance","emotion":"warmed","emotion_intensity":0.7,
         "active_state_tag":"casual"},
    ],
    env=env("side_left","soft","warm_daylight","window",["hardwood","cotton leotard"]),
    bg=bg("Other dancers continuing across floor", facing="east", music="Soft piano"))

# F17 Molly on pointe ECU smile
f17 = add_frame(S1, "loc_003_ballet_studio", "F11",
    "Insert: Molly rises on pointe — holds it — ankles trembling slightly. A beam breaks across her face, pure and unguarded.",
    "Molly rises on pointe — holds it — surprisingly elegant. A beam breaks across her face, pure and unguarded.",
    "Tight on Molly's slippered feet as she rises onto pointe and holds, then tilt up to her face breaking into an unguarded beam",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","action":"on_pointe",
         "screen_position":"frame_center","emotion":"transcendent_joy","emotion_intensity":1.0,
         "active_state_tag":"casual"},
    ],
    env=env("side_left","soft","warm_daylight","tall window",["pointe satin","hardwood","cotton"],
            particles="powder_motes"),
    bg=bg("Studio mirror behind, sunbeam crossing", facing="east"))

# F18 silhouette twirling — establishing reveal
f18 = add_frame(S1, "loc_003_ballet_studio", "F18",
    "Molly's silhouette twirling in studio mirror — form framed in golden window-light, a young woman fully alive in her own beauty and strength.",
    "The camera lingers on her silhouette twirling in the mirror. Her form framed in golden window-light — a young woman fully alive in her own beauty and strength.",
    "Long lingering hold on Molly's silhouette twirling slowly in the mirror, framed in golden window light",
    9, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","action":"twirling",
         "screen_position":"frame_center","emotion":"radiant","emotion_intensity":0.9,"active_state_tag":"casual"},
    ],
    env=env("back","volumetric","golden_hour","tall window",["mirror","hardwood","tulle","golden light"],
            particles="powder_motes_in_beams", ambient="silhouette_motion"),
    bg=bg("Golden window-light behind, studio mirror reflecting", facing="east", music="Soft piano lifting"))

# ─── Arcade ───
f19 = add_frame(S1, "loc_004_arcade_corner", "F08",
    "Neon Snow White sign powers down, parking lot empties, restaurant shuttered.",
    "EXT — The neon Snow White sign flickers once, twice, and powers down. The parking lot empties. The restaurant is officially closed.",
    "Snow White neon sign flickers twice and clicks off, leaving the empty parking lot in dusk shadow",
    5, "dusk",
    cast_states=[],
    env=env("ambient","flickering","cool_dusk","neon",["neon tubing","painted metal"], particles="dust"),
    bg=bg("Empty parking lot, sign tower against dusk sky", facing="north"))

# F20 Drew at claw machine — establishing dim arcade
f20 = add_frame(S1, "loc_004_arcade_corner", "F07",
    "Dim diner. Claw machine glows electric blue and pink — only thing alive in shuttered diner. Pile of empty plastic capsules at Drew's feet.",
    "INT. SNOW WHITE DRIVE-IN — ARCADE CORNER — LATER. Dim light. The claw machine glows electric blue and pink in the corner — the only thing still alive in the shuttered diner. A pile of empty plastic capsules sits on the linoleum beside Drew's feet.",
    "Wide reveal of dim closed diner — Drew silhouetted at claw machine, blue and pink neon lighting his face, capsules piled at his feet",
    7, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"leaning","action":"working_joystick",
         "screen_position":"frame_right","facing_direction":"profile_left","looking_at":"prop_001_plastic_ring",
         "emotion":"laser_focus","emotion_intensity":0.85,
         "clothing_state":"changed","clothing_current":["work shirt","jeans","fanny pack"],
         "active_state_tag":"base","props_held":["joystick"]},
    ],
    env=env("side_right","soft","cool_neon","claw machine",["plastic capsules","linoleum","glass","painted steel"],
            mid="claw machine glow", bg_depth="dim shuttered diner", particles="dust", ambient="neon hum",
            fg=["pile of empty capsules"]),
    bg=bg("Empty dim diner stretching behind, chairs stacked", facing="east", sound="Neon hum, claw motor"))

# F21 claw drops bouncy ball - reaction
f21 = add_frame(S1, "loc_004_arcade_corner", "F11",
    "Insert: Capsule drops into chute. Drew pops it open — bouncy ball — face falls.",
    "The claw descends. Grips. Lifts. The capsule drops into the chute. Drew pops it open — a bouncy ball. His face falls.",
    "Claw drops the capsule into the chute, Drew pops it open and his face falls when he sees a bouncy ball inside",
    5, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "looking_at":"prop","emotion":"disappointed","emotion_intensity":0.6,"active_state_tag":"base","props_held":["plastic capsule","bouncy ball"]},
    ],
    env=env("side_right","soft","cool_neon","claw machine",["plastic capsule","rubber"], particles="dust"),
    bg=bg("Glass face of claw machine reflecting blue", facing="east"))
add_dialogue(S1,"Drew","cast_001_drew","[disappointed, tossing ball | ENV: indoor|quiet] Still not it.",
             "Still not it.","disappointed tossing","quiet","indoor",f21)

# F22 shift manager calls
f22 = add_frame(S1, "loc_004_arcade_corner", "F02",
    "Shift Manager appears in doorway, keys jingling.",
    "The SHIFT MANAGER appears in the doorway, keys jingling. SHIFT MANAGER: I'm locking up in five.",
    "Shift Manager appears in distant doorway, keys jingling, calling across the dim room",
    4, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"object","posture":"leaning","screen_position":"frame_right",
         "facing_direction":"profile_left","looking_at":"prop","action":"working_joystick","active_state_tag":"base"},
        {"cast_id":"cast_008_shift_supervisor","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"cast_001_drew","action":"calling_across","active_state_tag":"base"},
    ],
    env=env("ambient","soft","mixed","claw machine + door light",["keys","linoleum"]),
    bg=bg("Doorway behind manager, kitchen light beyond", facing="north"))
add_dialogue(S1,"Shift Manager","cast_008_shift_supervisor","[calling across | ENV: indoor|normal] I'm locking up in five. See you next week.",
             "I'm locking up in five. See you next week.","calling across","normal","indoor",f22)
add_dialogue(S1,"Drew","cast_001_drew","[not looking away | ENV: indoor|normal] Ten-four, Captain!",
             "Ten-four, Captain!","not looking away","normal","indoor",f22)

# F23 Drew feeds quarters — close on hands
f23 = add_frame(S1, "loc_004_arcade_corner", "F11",
    "Close on Drew's hands feeding quarters from fanny pack into the slot, coins clinking one by one.",
    "Drew unzips his fanny pack and pulls out a stack of quarters, counting them by feel. He feeds the machine — coins clinking one after another into the slot.",
    "Tight on Drew's hands counting quarters by feel and sliding them one by one into the coin slot, each clink crisp",
    5, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"leaning","screen_position":"frame_center",
         "looking_at":"prop_002_fanny_pack","action":"feeding_quarters","active_state_tag":"base","props_held":["quarters","fanny pack"]},
    ],
    env=env("side_right","soft","cool_neon","claw machine",["coins","nylon fanny pack","plastic"]),
    bg=bg("Glass machine face glowing", facing="east", sound="Coins clink"))

# F24 ring drops — face lights up
f24 = add_frame(S1, "loc_004_arcade_corner", "F18",
    "ECU on plastic capsule containing the cheap diamond ring. Drew's whole face lights up — staring at it like the Hope Diamond.",
    "This time: a cheap plastic diamond ring, glinting under the machine's neon. Drew's hands freeze on the joystick. His eyes go wide. His whole face lights up.",
    "ECU on the capsule rolling into the chute revealing a plastic diamond ring, then pull back to Drew's face exploding into wonder",
    7, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "facing_direction":"toward_camera","looking_at":"prop_001_plastic_ring",
         "emotion":"wonderstruck","emotion_intensity":1.0,"active_state_tag":"base","props_interacted":["prop_001_plastic_ring"]},
    ],
    env=env("under","soft","cool_neon","claw machine glow",["plastic ring","capsule","glass","linoleum"],
            ambient="neon glow on face", fg=["plastic capsule","ring"]),
    bg=bg("Glass machine face filling background, blue/pink glow", facing="east"))
add_dialogue(S1,"Drew","cast_001_drew","[barely breathing then exploding | ENV: indoor|loud] Whoohooo!!! I got it. I GOT IT!",
             "Whoohooo! I got it. I GOT IT!","barely breathing then exploding","loud","indoor",f24)

# F25 Drew places ring in fanny pack
f25 = add_frame(S1, "loc_004_arcade_corner", "F11",
    "Insert: Drew lifts ring reverently, places it in fanny pack and zips it shut, patting it twice.",
    "He cradles the capsule in both hands. Carefully — reverently — he opens it, lifts out the ring, and holds it up to the claw machine light. Then he places it gently into his fanny pack and zips it shut, patting it twice for safekeeping.",
    "Drew tenderly slips the plastic ring into his fanny pack, zips it carefully, and pats it twice for safekeeping",
    5, "night",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "looking_at":"prop_002_fanny_pack","action":"securing_ring","emotion":"reverent","emotion_intensity":0.8,
         "active_state_tag":"base","props_held":["fanny pack","ring"],"props_interacted":["prop_001_plastic_ring","prop_002_fanny_pack"]},
    ],
    env=env("side_right","soft","cool_neon","claw machine",["nylon","plastic","metal zipper"]),
    bg=bg("Claw machine glass face behind", facing="east", sound="Zipper, two soft pats"))

# ─── Bridal shop ───
f26 = add_frame(S1, "loc_005_white_room", "F07",
    "Soft light. White everywhere — gowns on padded hangers, lace veils on mannequins, glass cases of jewelry catching window-light.",
    "INT. THE WHITE ROOM — DAY. Soft light. White everywhere — gowns on padded hangers, lace veils on mannequin heads, glass cases of jewelry catching window-light. A bell over the door chimes with every entrance.",
    "Slow pan across the bridal shop — racks of white gowns, mannequin veils, jewelry cases catching morning window light",
    8, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"background","posture":"sitting","screen_position":"frame_right_third",
         "looking_at":"prop","action":"sorting_jewelry",
         "clothing_state":"changed","clothing_current":["modest blouse","skirt","apron"],
         "active_state_tag":"base","emotion":"content","emotion_intensity":0.6},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","lace","tulle","glass","wood floors"],
            particles="dust_motes_in_beam"),
    bg=bg("Front desk, jewelry cases, gown racks beyond, large mirror reflecting all",
          facing="east", sound="Soft retail music, distant traffic",
          layers=["foreground: jewelry boxes","midground: gown racks","background: full-length mirror"]))

# F27 Molly greets customers
f27 = add_frame(S1, "loc_005_white_room", "F02",
    "Bell jingles. Two customers step in. Molly greets them warmly, hands clasped.",
    "MOLLY: Hi, ladies! Welcome to The White Room! Feel free to look around.",
    "Door bell jingles, Molly rises from the desk with a warm smile, hands clasped, greeting two customers",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"distance","action":"greeting","emotion":"warm","emotion_intensity":0.8,
         "clothing_state":"changed","clothing_current":["modest blouse","skirt"],"active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","wood","glass"]),
    bg=bg("Two customers entering through glass door behind", facing="west", sound="Bell jingle"))
add_dialogue(S1,"Molly","cast_002_molly","[warmly rising | ENV: indoor|normal] Hi, ladies! Welcome to The White Room! Feel free to look around, and let me know if I can help you with anything.",
             "Hi, ladies! Welcome to The White Room!","warmly rising","normal","indoor",f27)

# F28 Sales Lady takes over
f28 = add_frame(S1, "loc_005_white_room", "F03",
    "Sales Lady steps in smoothly, guiding customers toward dress displays.",
    "A SALES LADY steps in smoothly from the side, taking over with practiced ease. She places a hand on the customer's elbow.",
    "Sales Lady glides in, hand on a customer's elbow, steering them toward the gown racks while Molly watches",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_009_sales_lady","frame_role":"subject","posture":"walking","screen_position":"frame_center",
         "looking_at":"distance","action":"guiding_customers","emotion":"professional_warm","emotion_intensity":0.6,"active_state_tag":"base"},
        {"cast_id":"cast_002_molly","frame_role":"background","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"cast_009_sales_lady","emotion":"content","emotion_intensity":0.5,"active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","tulle","wood"]),
    bg=bg("Gown racks ahead, jewelry desk behind", facing="east", sound="Soft retail music"))
add_dialogue(S1,"Sales Lady","cast_009_sales_lady","[professional warmth | ENV: indoor|normal] Are we shopping for the big day?",
             "Are we shopping for the big day?","professional warmth","normal","indoor",f28)

# F29 EXT Drew arrives bike with bouquet
f29 = add_frame(S1, "loc_006_white_room_ext", "F10",
    "Drew skids up to the shop on his bike, wild bouquet in hand. Dismounts, peers through glass, breath fogging a small circle.",
    "EXT. THE WHITE ROOM — DAY. Drew pulls up outside on his bike, braking with a skid. A slightly wild bouquet of flowers juts from his fist. He peers through the glass.",
    "Drew skids up on his bike, dismounts, raises a wild bouquet, then leans in to fog the glass and peek through into the shop",
    6, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "facing_direction":"three_quarter","looking_at":"window","action":"peering_through_glass",
         "emotion":"nervous_anticipation","emotion_intensity":0.85,
         "clothing_state":"changed","clothing_current":["work shirt","jeans","fanny pack"],
         "active_state_tag":"base","props_held":["prop_004_bouquet","prop_003_drew_bike"]},
    ],
    env=env("side_left","soft","warm_morning","sun",["asphalt","glass","bouquet petals","steel bike"],
            ambient="curbside breeze", particles="pollen"),
    bg=bg("Bridal shop facade, glass door, sidewalk", facing="east", sound="Bike skid, breath fog"))

# F30 INT — Molly spinning pirouettes alone in front of mirror
f30 = add_frame(S1, "loc_005_white_room", "F18",
    "Inside the shop, Molly spins tiny pirouettes between dress racks and the tall mirror — slow, delicate, lost in a daydream. White gowns flutter as she passes.",
    "INT. THE WHITE ROOM — MOMENTS LATER. Inside the shop, between the dress racks and the tall three-panel mirror, Molly is spinning. She moves in tiny pirouettes — slow, delicate, lost in a daydream.",
    "Molly turns slow tiny pirouettes between the dress racks, white gowns fluttering, her reflection multiplied in the three-panel mirror",
    8, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","action":"pirouette",
         "screen_position":"frame_center","facing_direction":"three_quarter","looking_at":"mirror",
         "emotion":"daydreaming","emotion_intensity":0.85,
         "clothing_state":"changed","clothing_current":["modest blouse","skirt"],"active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","tulle","mirror","wood"],
            ambient="gowns_swaying", particles="dust_motes"),
    bg=bg("Three-panel mirror behind reflecting Molly multiplied", facing="east", music="Soft retail music"))

# F31 Drew watches captivated from doorway
f31 = add_frame(S1, "loc_005_white_room", "F01",
    "Drew stands in doorway, bouquet at his side, grin growing slow and helpless as he watches Molly spin.",
    "Drew stands in the doorway, bouquet at his side. He watches her. His grin grows — slow, unconscious, helpless. He doesn't move.",
    "Drew frozen in the doorway, bouquet hanging at his side, helpless grin spreading across his face as he watches Molly spin",
    6, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"three_quarter","looking_at":"cast_002_molly","emotion":"awestruck_love","emotion_intensity":0.9,
         "active_state_tag":"base","props_held":["prop_004_bouquet"]},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","cotton","petals"]),
    bg=bg("Glass door behind, sidewalk visible through it", facing="east"))

# F32 Molly sees him in the mirror
f32 = add_frame(S1, "loc_005_white_room", "F04",
    "Molly finishes a spin, studies her reflection, sees Drew in the mirror behind her, gasps.",
    "Molly finishes a spin and pauses, studying her own reflection. She tilts her head. Then she sees him. In the mirror. MOLLY: Drew! You scared me!",
    "Molly pauses mid-spin to study her reflection — then her eyes catch Drew standing behind her in the mirror and she gasps",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "facing_direction":"away","looking_at":"mirror","emotion":"startled_delight","emotion_intensity":0.85,
         "active_state_tag":"base"},
        {"cast_id":"cast_001_drew","frame_role":"object","posture":"standing","screen_position":"frame_right_third",
         "facing_direction":"toward_camera","looking_at":"cast_002_molly","emotion":"awestruck","emotion_intensity":0.9,
         "active_state_tag":"base","props_held":["prop_004_bouquet"]},
    ],
    env=env("side_left","diffused","soft_white","window",["mirror","satin"]),
    bg=bg("Mirror filling the frame, reflecting Drew behind Molly", facing="east"))
add_dialogue(S1,"Molly","cast_002_molly","[gasping spinning around | ENV: indoor|normal] Drew! You scared me!",
             "Drew! You scared me!","gasping spinning","normal","indoor",f32)

# F33 Drew "Angel" line
f33 = add_frame(S1, "loc_005_white_room", "F02",
    "Two-shot: Drew speaks softly, awed. Molly's expression melts.",
    "DREW (soft, awed): Sorry. I couldn't help it. You look like an Angel.",
    "Drew speaks the words 'You look like an Angel' soft and awed, Molly's shoulders dropping as her surprise melts into warmth",
    6, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"cast_002_molly","emotion":"reverent","emotion_intensity":0.9,
         "active_state_tag":"base","props_held":["prop_004_bouquet"]},
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_right",
         "facing_direction":"profile_left","looking_at":"cast_001_drew","emotion":"melting_warmth","emotion_intensity":0.85,
         "active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","cotton"]),
    bg=bg("Gown racks behind both characters", facing="north"))
add_dialogue(S1,"Drew","cast_001_drew","[soft awed not moving | ENV: indoor|quiet] Sorry. I couldn't help it. You look like an Angel.",
             "Sorry. I couldn't help it. You look like an Angel.","soft awed","quiet","indoor",f33)

# F34 Drew presents flowers
f34 = add_frame(S1, "loc_005_white_room", "F11",
    "Drew presents bouquet with both hands, tiny bow. Molly takes them, presses face into petals.",
    "DREW: For you, my lady. Molly takes the bouquet. She presses her face into the petals and breathes in.",
    "Drew bows tiny and offers the bouquet with both hands, Molly accepts and presses her face into the petals breathing deep",
    6, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"cast_002_molly","action":"presenting_flowers","emotion":"earnest","emotion_intensity":0.9,
         "active_state_tag":"base"},
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_right",
         "facing_direction":"profile_left","looking_at":"prop_004_bouquet","action":"breathing_in_petals","emotion":"moved","emotion_intensity":0.9,
         "active_state_tag":"base","props_held":["prop_004_bouquet"]},
    ],
    env=env("side_left","diffused","soft_white","window",["petals","satin"], particles="pollen"),
    bg=bg("Mirror panels and gown racks behind", facing="east"))
add_dialogue(S1,"Drew","cast_001_drew","[tiny bow presenting | ENV: indoor|normal] For you, my lady.",
             "For you, my lady.","tiny bow","normal","indoor",f34)
add_dialogue(S1,"Molly","cast_002_molly","[lifting face beaming | ENV: indoor|normal] Oh, Drew... they're perfect!",
             "Oh, Drew... they're perfect!","lifting face beaming","normal","indoor",f34)

# F35 most perfect girl
f35 = add_frame(S1, "loc_005_white_room", "F02",
    "Drew steps closer, dead serious. Molly giggles, ducks head, bouquet to chest.",
    "DREW: Just like you, Molly. The most perfect girl in the whole wide world. Molly giggles — bright, bubbling.",
    "Drew steps closer dead-serious, delivering 'the most perfect girl in the whole wide world' — Molly ducks her head laughing into the bouquet",
    6, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_left",
         "facing_direction":"profile_right","looking_at":"cast_002_molly","emotion":"earnest_devotion","emotion_intensity":0.95,"active_state_tag":"base"},
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_right",
         "facing_direction":"profile_left","looking_at":"prop_004_bouquet","emotion":"giddy","emotion_intensity":0.9,
         "active_state_tag":"base","props_held":["prop_004_bouquet"]},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","petals"]),
    bg=bg("Gown racks and mirror behind", facing="east"))
add_dialogue(S1,"Drew","cast_001_drew","[stepping closer dead serious | ENV: indoor|normal] Just like you, Molly. The most perfect girl in the whole wide world.",
             "The most perfect girl in the whole wide world.","dead serious","normal","indoor",f35)
add_dialogue(S1,"Molly","cast_002_molly","[teasing | ENV: indoor|quiet] You're not too bad lookin' yourself, you know.",
             "You're not too bad lookin' yourself.","teasing","quiet","indoor",f35)

# F36 Drew nervous fanny pack fidget
f36 = add_frame(S1, "loc_005_white_room", "F01",
    "Drew fidgets, shifts weight, hands move to fanny pack and back. Voice drops.",
    "Drew fidgets. Shifts his weight from foot to foot. His hands move to his fanny pack, then away, then back. DREW: I... ah... won you something really special, Molly.",
    "Drew fidgets in place, hands twitching toward his fanny pack and back, gathering courage to deliver his line",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "facing_direction":"toward_camera","looking_at":"cast_002_molly","action":"fidgeting","emotion":"nervous","emotion_intensity":0.85,"active_state_tag":"base","props_interacted":["prop_002_fanny_pack"]},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","cotton","nylon"]),
    bg=bg("Mirror reflecting his back", facing="east"))
add_dialogue(S1,"Drew","cast_001_drew","[nervous voice dropping | ENV: indoor|quiet] I... ah... won you something really special, Molly.",
             "I won you something really special, Molly.","nervous voice dropping","quiet","indoor",f36)

# F37 Drew on one knee
f37 = add_frame(S1, "loc_005_white_room", "F18",
    "Drew drops to one knee on bridal shop carpet — without ceremony, without grace, with pure sincerity. Molly's hand goes to her mouth, eyes wide.",
    "Drew fumbles at his fanny pack, the zipper catches, he pulls out the plastic capsule. Then — without ceremony, without grace, with pure and total sincerity — he drops to one knee on the bridal shop carpet. Molly's hand goes to her mouth.",
    "Drew drops to one knee on the carpet, fumbles open the capsule, while Molly's hand flies to her mouth as realization dawns",
    7, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"kneeling","screen_position":"frame_left",
         "facing_direction":"three_quarter","looking_at":"cast_002_molly","action":"dropping_to_knee","emotion":"trembling_earnestness","emotion_intensity":1.0,
         "active_state_tag":"base","props_held":["prop_001_plastic_ring","plastic capsule"],"props_interacted":["prop_001_plastic_ring","prop_002_fanny_pack"]},
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_right",
         "facing_direction":"profile_left","looking_at":"cast_001_drew","action":"hand_to_mouth","emotion":"realizing","emotion_intensity":1.0,
         "active_state_tag":"base","props_held":["prop_004_bouquet"]},
    ],
    env=env("side_left","diffused","soft_white","window",["carpet","satin","plastic","petals"]),
    bg=bg("White gown racks framing them, mirror catching the moment", facing="east"),
    composition_override={"angle":"low","movement":"slow_push"})
add_dialogue(S1,"Drew","cast_001_drew","[trembling earnest eyes locked | ENV: indoor|normal] Molly, I love you, and I wanna have babies with you and live happily ever after. Will you... marry me forever?",
             "Will you marry me forever?","trembling earnest","normal","indoor",f37)

# F38 Molly tears yes
f38 = add_frame(S1, "loc_005_white_room", "F04",
    "Close on Molly — eyes flooding with tears, voice cracking, laughing and crying.",
    "Molly's eyes fill. Tears spill down her cheeks. Her whole body shakes. MOLLY (voice cracking): Of course, you dummy!",
    "Tight on Molly's face — tears flooding her eyes as she laugh-cries through 'Of course you dummy!'",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "facing_direction":"toward_camera","looking_at":"cast_001_drew","emotion":"overwhelmed_joy","emotion_intensity":1.0,"active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["satin"]),
    bg=bg("Soft white blur behind", facing="east"))
add_dialogue(S1,"Molly","cast_002_molly","[voice cracking laughing crying | ENV: indoor|normal] Of course, you dummy!",
             "Of course, you dummy!","voice cracking","normal","indoor",f38)

# F39 Drew slides ring on finger
f39 = add_frame(S1, "loc_005_white_room", "F11",
    "ECU on hands: Drew gently slides plastic ring onto Molly's finger.",
    "Drew's face breaks into the biggest grin. He takes her hand — gently, as if it might break — and slides the plastic ring onto her finger.",
    "ECU on Drew's trembling hand sliding the plastic ring onto Molly's outstretched finger, both hands shaking slightly",
    5, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"kneeling","screen_position":"frame_center",
         "looking_at":"prop_001_plastic_ring","action":"sliding_ring","emotion":"reverent_joy","emotion_intensity":1.0,
         "active_state_tag":"base","props_interacted":["prop_001_plastic_ring"]},
        {"cast_id":"cast_002_molly","frame_role":"object","posture":"standing","screen_position":"frame_center",
         "looking_at":"prop_001_plastic_ring","emotion":"trembling_joy","emotion_intensity":1.0,"active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["plastic ring","skin","satin"]),
    bg=bg("Carpet and gown hems blurred behind", facing="east"))

# F40 embrace, kiss, foot lift
f40 = add_frame(S1, "loc_005_white_room", "F18",
    "They rise into each other and kiss — sweet and clumsy. Molly lifts her left foot off the ground behind her like a fairy tale.",
    "They rise into each other. His arms wrap around her. She wraps hers around him. They kiss — a real one, sweet and clumsy and perfect. Molly lifts her left foot off the ground behind her, like it's a fairy tale.",
    "Drew rises into Molly's arms, they kiss sweetly, and Molly lifts her left foot behind her in a storybook fairy-tale flourish",
    7, "morning",
    cast_states=[
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "facing_direction":"profile_right","looking_at":"cast_002_molly","action":"kissing","emotion":"transcendent","emotion_intensity":1.0,"active_state_tag":"base"},
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_center",
         "facing_direction":"profile_left","looking_at":"cast_001_drew","action":"kissing_foot_lifted","emotion":"transcendent","emotion_intensity":1.0,"active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","petals","carpet"], ambient="bouquet_swaying"),
    bg=bg("Soft white gowns blurred behind, mirror catching them", facing="east"),
    composition_override={"movement":"slow_pull_back"})

# F41 Staff customers applause — group reveal
f41 = add_frame(S1, "loc_005_white_room", "F08",
    "Pull back: Staff and customers freeze, then burst into applause. Whistles. Two kids in love in their own little world.",
    "STAFF and CUSTOMERS freeze where they stand — then burst into applause. Someone whistles. Someone gasps. The camera pulls back slowly. The white dresses. The soft light. The applause still going.",
    "Slow pull-back reveals shop staff and customers bursting into applause around the embracing couple, white dresses framing them",
    9, "morning",
    cast_states=[
        {"cast_id":"cast_002_molly","frame_role":"subject","posture":"standing","screen_position":"frame_center","emotion":"hiding_face","emotion_intensity":0.95,"active_state_tag":"base"},
        {"cast_id":"cast_001_drew","frame_role":"subject","posture":"standing","screen_position":"frame_center","emotion":"glowing","emotion_intensity":1.0,"active_state_tag":"base"},
        {"cast_id":"cast_009_sales_lady","frame_role":"background","posture":"standing","screen_position":"frame_left_third","emotion":"delighted","emotion_intensity":0.7,"active_state_tag":"base"},
    ],
    env=env("side_left","diffused","soft_white","window",["satin","tulle","wood"], particles="dust_motes"),
    bg=bg("Customers and staff in a loose ring around the couple, gowns flanking them",
          facing="east", action="Staff and customers applauding, whistling",
          sound="Burst of applause, whistle, gasp",
          layers=["foreground: couple kissing","midground: gown racks","background: applauding staff and customers"]),
    composition_override={"movement":"slow_pull_back"})

print(f"Scene 1 done — {len(graph.frames)} frames so far, {len(graph.dialogue)} dialogue")

# Update scene 1 frame_ids
graph.scenes[S1].frame_ids = [fid for fid in graph.frame_order if graph.frames[fid].scene_id == S1]
graph.scenes[S1].frame_count = len(graph.scenes[S1].frame_ids)
