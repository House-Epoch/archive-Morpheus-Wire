# process_scene_01.py — Scene 1: The Terrace and the Letter
# Frames f_001 through f_013, Dialogue d_001 through d_002
# graph, api, schema, all types and functions are pre-loaded

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()

def prov(text, conf=1.0):
    return {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf, "created_at": now}

SID = "scene_01"

# ═══════════════════════════════════════════════════════════════════════════════
# FRAMES — Scene 1
# ═══════════════════════════════════════════════════════════════════════════════

frames = [
    # f_001 — Establishing: Camera drifts down, finds terrace
    {
        "frame_id": "f_001", "scene_id": SID, "sequence_index": 1,
        "formula_tag": "F07",
        "narrative_beat": "Golden hour light presses amber warmth into merchant quarter rooftops. Camera drifts down from pale sky to the upper floor of the Lu Xian brothel — carved wooden balustrade draped in translucent silk curtains lifting and falling with the afternoon wind. Below, the narrow street: a noodle vendor packing, children chasing a dog. The silk curtains draw us inward toward the terrace.",
        "source_text": "The camera drifts down from a pale sky streaked with amber — golden hour pressing its last warmth into the rooftops of the merchant quarter. We find the upper floor of the Lu Xian brothel, its carved wooden balustrade draped in translucent silk curtains that lift and fall with the breath of the afternoon wind.",
        "location_id": "loc_002_terrace",
        "continuity_chain": False,
    },
    # f_002 — Mei at railing, watching Lin below
    {
        "frame_id": "f_002", "scene_id": SID, "sequence_index": 2,
        "formula_tag": "F01",
        "narrative_beat": "Warm golden side light catches the ripples of a pale blue silk kimono. Mei sits at the terrace railing, chin resting on the heel of her hand, hair pinned high with jade comb and blue ribbon threaded through dark strands. Only her eyes move — watching downward. Below: Lin's flower shop spilling color onto pressed dirt, clay pots of peonies, orchids in woven baskets, fading hand-painted sign.",
        "source_text": "Mei sits at the railing's edge, her chin resting on the heel of her hand. She wears a pale blue silk kimono, its fabric catching the last of the sun in ripples of light. Her hair is pinned high and elaborate — a jade comb anchoring the coil, a blue ribbon threaded through dark strands like a river through stone.",
        "location_id": "loc_002_terrace",
        "continuity_chain": True,
    },
    # f_003 — Close on Lin's hands with orchid
    {
        "frame_id": "f_003", "scene_id": SID, "sequence_index": 3,
        "formula_tag": "F08",
        "narrative_beat": "Warm afternoon light on soil-stained fingers. Close detail shot: Lin kneels among orchids, holding a stem between thumb and forefinger, tilting it toward the last wedge of sunlight. His other hand ties a thin strip of cloth around its base. Leather apron over plain cotton shirt. His lips move — speaking to the flower — brow soft, focused, tender. The private tenderness of a man caring for living things.",
        "source_text": "Lin kneels among his orchids. He is perhaps twenty-five, with the lean frame of a man who works with his hands and forgets to eat. A leather apron over a plain cotton shirt. Soil darkens his fingers to the second knuckle. He holds a stem between his thumb and forefinger — tilting it toward the last wedge of sunlight — and with his other hand ties a thin strip of cloth around its base, guiding it upward. His lips move. He is speaking to the flower.",
        "location_id": "loc_004_flower_shop",
        "continuity_chain": False,
    },
    # f_004 — ECU Mei watching, micro-smile, mirroring gesture
    {
        "frame_id": "f_004", "scene_id": SID, "sequence_index": 4,
        "formula_tag": "F01",
        "narrative_beat": "Extreme close-up: golden hour light on Mei's face. Her eyes are wet though she is not crying. Corner of her mouth lifts — a micro-smile she is unaware of. Her fingers on the wooden railing press together unconsciously, thumb and forefinger echoing Lin's pruning gesture below. Warmth fading to dusk in the background. A moment of private devotion.",
        "source_text": "The camera lifts back to Mei. A close-up now — ECU on her face. Her eyes are wet, though she is not crying. The corner of her mouth lifts — a micro-smile that she does not seem aware of. Her fingers, resting on the wooden railing, move unconsciously — thumb and forefinger pressing together, a ghostly echo of Lin's pruning gesture below.",
        "location_id": "loc_002_terrace",
        "continuity_chain": False,
    },
    # f_005 — Lin finishes, carries peonies inside. Light shifts. Mei exhales.
    {
        "frame_id": "f_005", "scene_id": SID, "sequence_index": 5,
        "formula_tag": "F02",
        "narrative_beat": "Split composition — upper terrace and street below. Dusk light shifting from gold to amber. Lin carries a bundle of peonies inside his shop, his figure diminishing. On the terrace above, Mei exhales — the last time she will watch from this vantage. Then something shifts behind her eyes: softness contracts, jaw sets with the stillness of a decision that cannot be unmade.",
        "source_text": "Lin finishes, carries a bundle of peonies inside his shop. The light shifts — dusk approaching. Mei exhales. This is the last time she watches from above. Then something shifts behind her eyes. The softness contracts. Her jaw sets — not with anger but with the particular stillness of a woman who has made a decision she cannot unmake.",
        "location_id": "loc_002_terrace",
        "continuity_chain": True,
    },
    # f_006 — Mei turns, moves through curtains into chamber
    {
        "frame_id": "f_006", "scene_id": SID, "sequence_index": 6,
        "formula_tag": "F09",
        "narrative_beat": "Silk curtains billow as Mei rises in a single fluid motion and turns from the terrace. Camera follows her through screen doors from golden exterior into amber-lit chamber interior. Polished mahogany catches lamplight. A silk screen painted with cranes divides the space. The air shifts — sandalwood and jasmine. Transition from open longing to enclosed resolve.",
        "source_text": "Mei rises from the railing in a single fluid motion, silk whispering against the bamboo mat as she turns. The camera follows her through the screen doors into the chamber proper — a room of quiet refinement. Polished mahogany surfaces catch the lamplight. A silk screen painted with cranes divides the sleeping area from the receiving space. The air smells of sandalwood and jasmine.",
        "location_id": "loc_003_chamber",
        "continuity_chain": False,
    },
    # f_007 — Mei writes the letter
    {
        "frame_id": "f_007", "scene_id": SID, "sequence_index": 7,
        "formula_tag": "F11",
        "narrative_beat": "Amber lamplight on a low dark wood writing desk, surface worn smooth. Porcelain inkstone, brush in cradle, rice paper stack. Mei kneels, grinds ink — stone against stone, rhythmic, purposeful. Camera holds on her hand: brush moving in vertical strokes, precise and unhurried. Fragments of characters forming: 'I have seen you every day...' Each stroke is a commitment. Controlled breathing.",
        "source_text": "She moves to her writing table — a low desk of dark wood, its surface worn smooth from years of use. A porcelain inkstone. A brush resting in its cradle. She kneels. She grinds the ink. The sound is deliberate — stone against stone, rhythmic, purposeful. She writes. The camera holds on her hand — the brush moving in vertical strokes, precise and unhurried. We see fragments of the characters forming: I have seen you every day...",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_008 — Letter sealed, handed to Servant Girl + dialogue
    {
        "frame_id": "f_008", "scene_id": SID, "sequence_index": 8,
        "formula_tag": "F04",
        "narrative_beat": "Warm amber lamplight. Medium close-up: Mei folds the paper — crisp edges pressed with thumbnail — and seals it with red wax from the candle's edge. She turns, looking over her shoulder. Whispered intimacy: 'Take this to the florist on the corner.' The Servant Girl — slight figure in plain grey cotton — steps forward from the doorway shadow, takes the letter with both hands, bows deep. A half-second glance between them — loyalty made visible. The girl slips out, bare feet silent on wood.",
        "source_text": "She folds the paper once, twice, three times — crisp edges pressed with her thumbnail — and seals it with a drop of red wax from the candle at the desk's edge. Take this to the florist on the corner. The Servant Girl stands just inside the doorway — a slight figure, perhaps fifteen, in a plain grey cotton dress.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_009 — Empty doorway beat, Mei alone
    {
        "frame_id": "f_009", "scene_id": SID, "sequence_index": 9,
        "formula_tag": "F08",
        "narrative_beat": "Static shot: the empty doorway holds after the Servant Girl's departure. Amber lamplight on wooden frame. Dust motes drift in the corridor light. Silence settles. Mei is alone — the weight of the sent letter hangs in the still air.",
        "source_text": "The camera holds on the empty doorway for a beat after she is gone. Mei is alone.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_010 — Coin pouch from hidden compartment
    {
        "frame_id": "f_010", "scene_id": SID, "sequence_index": 10,
        "formula_tag": "F11",
        "narrative_beat": "Warm lamplight on cracked lacquered vanity surface. Mei kneels before the carved vanity, reaches beneath to a hidden compartment. A cloth pouch slides out — heavy, coins clinking softly. She holds it in both hands at chest height, thumbs pressing into fabric, feeling each coin. ECU on her face: these are years of work cupped in her palms. 'One game. That is all I need.' Barely voiced, internal.",
        "source_text": "She kneels before it and reaches beneath, fingers finding a hidden compartment in the base. A small cloth pouch slides out — heavy, the weight settling in her palm with a soft clink of coin against coin. She holds it in both hands. Weighs it.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_011 — Go board setup
    {
        "frame_id": "f_011", "scene_id": SID, "sequence_index": 11,
        "formula_tag": "F11",
        "narrative_beat": "Overhead angle on mahogany table with lotus-stem carved legs. Mei places the thick wooden Go board at center — grid of burned lines. Two wooden bowls of black and white stones positioned at north and south edges. Coin pouch set beside table's edge. Hands smooth the bamboo mat, pressing out an invisible crease. The ritual precision of a woman preparing her arena.",
        "source_text": "She carries the pouch to the center of the room where the mahogany table sits — a square, solid piece with legs carved in the shape of lotus stems. She sets the pouch beside the table's edge. From a shelf behind the silk screen, she retrieves the Go board — a thick wooden slab, its grid of lines burned into the surface — and places it precisely at the table's center.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_012 — Single stone placed — the declaration
    {
        "frame_id": "f_012", "scene_id": SID, "sequence_index": 12,
        "formula_tag": "F18",
        "narrative_beat": "Cinematic emphasis: Mei kneels at the south edge, framed by silk screen and lantern light catching jade comb. The Go board's nineteen-by-nineteen grid stretches before her, empty, waiting. She lifts a black stone between middle and index fingers — proper grip — holds it suspended above the center intersection. One long moment. Then: CLICK. Stone meets wood, sharp as a blade through silk. Her hand withdraws. The black stone sits alone on the vast grid — small, deliberate, irreversible.",
        "source_text": "She reaches into the bowl of black stones. Lifts one between her middle and index fingers — the proper grip, precise. She holds it above the board for a long moment, suspended. Then she places it at the center intersection. The stone meets wood with a single, clean click that cuts through the silence of the room like a blade through silk.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_013 — Pull back to terrace, Lin's lantern below
    {
        "frame_id": "f_013", "scene_id": SID, "sequence_index": 13,
        "formula_tag": "F07",
        "narrative_beat": "Slow pull back: past Mei's kneeling reflection in polished table surface, past the Go board with its lone black stone, past the coin pouch, through screen doors to the terrace. Silk curtains lift and fall. Last light bleeds from gold to amber to deep approaching-night blue. Below, in Lin's flower shop, a lantern flickers to life — warm gold in the gathering dark. Lin is closing up for the evening. He does not look up.",
        "source_text": "The camera pulls back slowly — past her kneeling form, past the Go board with its single stone, past the coin pouch resting beside the table, through the screen doors to the terrace where the silk curtains still lift and fall. Below, in the flower shop, a lantern flickers to life. Lin is closing up for the evening. He does not look up.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
]

# Wire frame links
for i, f in enumerate(frames):
    if i > 0:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]
    upsert_node(graph, "frame", f, prov(f["source_text"][:120]))

# Update scene with frame IDs
scene = graph.scenes["scene_01"]
scene.frame_ids = [f["frame_id"] for f in frames]
scene.frame_count = len(frames)

print(f"  Scene 1: {len(frames)} frames created")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE — Scene 1
# ═══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    {
        "dialogue_id": "d_001",
        "scene_id": SID,
        "order": 1,
        "speaker": "Mei",
        "cast_id": "cast_001_mei",
        "start_frame": "f_008",
        "end_frame": "f_008",
        "primary_visual_frame": "f_008",
        "reaction_frame_ids": [],
        "line": "[whispered, intimate | ENV: indoor, intimate, quiet] Take this to the florist on the corner. Place it in his hand. Tell him not to open it until the lanterns are lit.",
        "raw_line": "Take this to the florist on the corner. Place it in his hand. Tell him not to open it until the lanterns are lit.",
        "performance_direction": "whispered, intimate",
        "env_tags": "indoor, intimate, quiet",
        "env_location": "indoor",
        "env_distance": "intimate",
        "env_intensity": "whisper",
    },
    {
        "dialogue_id": "d_002",
        "scene_id": SID,
        "order": 2,
        "speaker": "Mei",
        "cast_id": "cast_001_mei",
        "start_frame": "f_010",
        "end_frame": "f_010",
        "primary_visual_frame": "f_010",
        "reaction_frame_ids": [],
        "line": "[internal, barely voiced | ENV: indoor, intimate, whisper] One game. That is all I need.",
        "raw_line": "One game. That is all I need.",
        "performance_direction": "internal, barely voiced",
        "env_tags": "indoor, intimate, whisper",
        "env_location": "indoor",
        "env_distance": "intimate",
        "env_intensity": "whisper",
    },
]

for d in dialogue_data:
    upsert_node(graph, "dialogue", d, prov(d["raw_line"]))
    print(f"  Dialogue {d['dialogue_id']}: {d['speaker']} — '{d['raw_line'][:40]}...'")

# Link dialogue to frames
graph.frames["f_008"].dialogue_ids = ["d_001"]
graph.frames["f_010"].dialogue_ids = ["d_002"]

# ═══════════════════════════════════════════════════════════════════════════════
# CAST FRAME STATES — Scene 1
# ═══════════════════════════════════════════════════════════════════════════════

# Mei's states across Scene 1
mei_states = [
    ("f_001", {"frame_role": "background", "posture": "sitting", "emotion": "unseen — establishing only", "spatial_position": "not_visible", "facing_direction": "away", "clothing_state": "base", "props_held": [], "action": "implied presence on terrace"}),
    ("f_002", {"frame_role": "subject", "posture": "sitting", "emotion": "quiet longing, private devotion", "emotion_intensity": 0.6, "spatial_position": "center_frame", "facing_direction": "profile_left", "eye_direction": "downward_to_street", "clothing_state": "base", "props_held": [], "action": "sits at railing, chin on hand, watching Lin below"}),
    ("f_004", {"frame_role": "subject", "posture": "sitting", "emotion": "tender, unconscious love — wet eyes, micro-smile", "emotion_intensity": 0.7, "spatial_position": "center_frame", "facing_direction": "toward_camera", "eye_direction": "downward", "action": "fingers mirror Lin's pruning gesture on railing"}),
    ("f_005", {"frame_role": "subject", "posture": "sitting", "emotion": "exhale of finality, then jaw-set resolve", "emotion_intensity": 0.75, "spatial_position": "upper_frame", "facing_direction": "profile_left", "action": "exhales, watches Lin leave, expression hardens with resolve"}),
    ("f_006", {"frame_role": "subject", "posture": "walking", "emotion": "composed resolve", "emotion_intensity": 0.7, "spatial_position": "center_frame", "facing_direction": "away", "action": "rises in fluid motion, walks through silk curtains into chamber"}),
    ("f_007", {"frame_role": "subject", "posture": "kneeling", "emotion": "deliberate focus, controlled intensity", "emotion_intensity": 0.65, "spatial_position": "center_frame", "facing_direction": "downward", "eye_direction": "at_paper", "action": "kneels at writing desk, grinds ink, writes letter with precise brush strokes", "props_interacted": ["prop_002_letter"]}),
    ("f_008", {"frame_role": "subject", "posture": "kneeling", "emotion": "whispered urgency beneath composure", "emotion_intensity": 0.7, "spatial_position": "center_left", "facing_direction": "profile_right", "action": "folds letter, seals with red wax, hands to Servant Girl with whispered instructions", "props_held": ["prop_002_letter"], "props_interacted": ["prop_002_letter"]}),
    ("f_009", {"frame_role": "background", "posture": "standing", "emotion": "solitary weight of commitment", "emotion_intensity": 0.6, "spatial_position": "off_frame", "action": "alone after Servant Girl departs"}),
    ("f_010", {"frame_role": "subject", "posture": "kneeling", "emotion": "the weight of years in her palms — fear beneath resolve", "emotion_intensity": 0.8, "spatial_position": "center_frame", "facing_direction": "toward_camera", "action": "retrieves coin pouch from hidden compartment, holds in both hands, weighs it", "props_held": ["prop_001_coin_pouch"], "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_011", {"frame_role": "subject", "posture": "kneeling", "emotion": "ritual precision masking fear", "emotion_intensity": 0.7, "spatial_position": "center_frame", "facing_direction": "downward", "action": "places Go board at table center, positions stone bowls, smooths bamboo mat", "props_interacted": ["prop_003_go_board"]}),
    ("f_012", {"frame_role": "subject", "posture": "kneeling", "emotion": "suspended commitment — the moment before irreversibility", "emotion_intensity": 0.85, "spatial_position": "center_frame", "facing_direction": "downward", "eye_direction": "at_board", "action": "lifts black stone, holds suspended, places at center — CLICK — the declaration", "props_interacted": ["prop_003_go_board"]}),
    ("f_013", {"frame_role": "subject", "posture": "kneeling", "emotion": "calm before the storm, tremor of fear beneath", "emotion_intensity": 0.75, "spatial_position": "center_midground", "facing_direction": "away", "action": "kneels at table, reflected in polished surface, staring at lone stone"}),
]

prev_frame = None
for frame_id, mutations in mei_states:
    if prev_frame:
        state = propagate_cast_state(graph, "cast_001_mei", prev_frame, frame_id, mutations)
    else:
        mutations["cast_id"] = "cast_001_mei"
        mutations["frame_id"] = frame_id
        state = CastFrameState(**{k: v for k, v in mutations.items() if k in CastFrameState.__fields__},
                                provenance=Provenance(**prov("Mei at terrace, Scene 1 opening")))
        graph.cast_frame_states[f"cast_001_mei@{frame_id}"] = state
    prev_frame = frame_id

# Lin's states (distant, Scene 1)
lin_states = [
    ("f_003", {"frame_role": "subject", "posture": "kneeling", "emotion": "gentle absorption, tender focus", "emotion_intensity": 0.5, "spatial_position": "center_frame", "facing_direction": "downward", "action": "kneels among orchids, ties cloth strip around stem, speaks to flower", "props_interacted": []}),
    ("f_005", {"frame_role": "background", "posture": "walking", "emotion": "content", "emotion_intensity": 0.4, "spatial_position": "lower_frame", "facing_direction": "away", "action": "carries bundle of peonies inside shop"}),
    ("f_013", {"frame_role": "background", "posture": "standing", "emotion": "unaware, content", "emotion_intensity": 0.3, "spatial_position": "background_below", "facing_direction": "away", "action": "closing shop, lantern flickering to life — does not look up"}),
]

prev_lin = None
for frame_id, mutations in lin_states:
    if prev_lin:
        propagate_cast_state(graph, "cast_002_lin", prev_lin, frame_id, mutations)
    else:
        mutations["cast_id"] = "cast_002_lin"
        mutations["frame_id"] = frame_id
        state = CastFrameState(**{k: v for k, v in mutations.items() if k in CastFrameState.__fields__},
                                provenance=Provenance(**prov("Lin tending flowers, Scene 1")))
        graph.cast_frame_states[f"cast_002_lin@{frame_id}"] = state
    prev_lin = frame_id

# Servant Girl state (f_008 only)
sg_state = CastFrameState(
    cast_id="cast_004_servant_girl", frame_id="f_008",
    frame_role=CastFrameRole.OBJECT, posture=Posture.STANDING,
    emotion="attentive loyalty, slight nervousness", emotion_intensity=0.5,
    spatial_position="background_right", facing_direction="toward_mei",
    action="steps forward from doorway shadow, takes letter with both hands, bows deep, then departs",
    props_held=["prop_002_letter"], props_interacted=["prop_002_letter"],
    provenance=Provenance(**prov("The Servant Girl stands just inside the doorway — a slight figure")),
)
graph.cast_frame_states["cast_004_servant_girl@f_008"] = sg_state

# Wire cast states to frames
for fid in [f["frame_id"] for f in frames]:
    frame_obj = graph.frames[fid]
    frame_cast_states = []
    for key, cs in graph.cast_frame_states.items():
        if cs.frame_id == fid:
            frame_cast_states.append(cs)
    frame_obj.cast_states = frame_cast_states

print(f"  Cast frame states: {sum(1 for k in graph.cast_frame_states if k.split('@')[1].startswith('f_0') and int(k.split('@')[1][2:]) <= 13)}")

# ═══════════════════════════════════════════════════════════════════════════════
# PROP FRAME STATES — Scene 1
# ═══════════════════════════════════════════════════════════════════════════════

# Letter — written f_007, sealed+handed f_008
upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_002_letter", "frame_id": "f_007",
    "condition": "being_written", "condition_detail": "Brush strokes on rice paper, ink still wet",
    "holder_cast_id": "cast_001_mei", "spatial_position": "on_writing_desk",
    "visibility": "visible", "frame_role": "active_focal",
}, prov("She writes. The camera holds on her hand"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_002_letter", "frame_id": "f_008",
    "condition": "sealed", "condition_detail": "Folded, sealed with red wax, passed to Servant Girl",
    "holder_cast_id": "cast_004_servant_girl", "spatial_position": "in_hand",
    "visibility": "visible", "frame_role": "transferred",
}, prov("seals it with a drop of red wax from the candle"))

# Coin pouch — revealed f_010, placed f_011
upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_001_coin_pouch", "frame_id": "f_010",
    "condition": "intact", "condition_detail": "Heavy cloth pouch, coins clinking",
    "holder_cast_id": "cast_001_mei", "spatial_position": "in_hands_at_chest",
    "visibility": "visible", "frame_role": "introduced",
}, prov("A small cloth pouch slides out — heavy, the weight settling"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_001_coin_pouch", "frame_id": "f_011",
    "condition": "intact", "holder_cast_id": None, "spatial_position": "on_table_edge",
    "visibility": "visible", "frame_role": "passive_present",
}, prov("She sets the pouch beside the table's edge"))

# Go board — placed f_011, stone f_012
upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_003_go_board", "frame_id": "f_011",
    "condition": "intact", "condition_detail": "Empty board, grid of burned lines, stone bowls at N/S",
    "holder_cast_id": None, "spatial_position": "on_table_center",
    "visibility": "visible", "frame_role": "introduced",
}, prov("she retrieves the Go board — a thick wooden slab"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_003_go_board", "frame_id": "f_012",
    "condition": "intact", "condition_detail": "Single black stone placed at center intersection",
    "holder_cast_id": None, "spatial_position": "on_table_center",
    "visibility": "visible", "frame_role": "active_focal",
}, prov("she places it at the center intersection. The stone meets wood with a single, clean click"))

# Blue ribbon — present in hair (passive) throughout Scene 1
for fid in ["f_002", "f_004", "f_005", "f_006", "f_007", "f_008", "f_012"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_004_blue_ribbon", "frame_id": fid,
        "condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hair",
        "visibility": "visible", "frame_role": "passive_present",
    }, prov("a blue ribbon threaded through the dark strands like a river through stone"))

# Jade comb — same
for fid in ["f_002", "f_004", "f_005", "f_006", "f_007", "f_008", "f_012"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_005_jade_comb", "frame_id": fid,
        "condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hair",
        "visibility": "visible", "frame_role": "passive_present",
    }, prov("a jade comb anchoring the coil"))

# Lantern — flickers to life f_013
upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_007_lantern_lin", "frame_id": "f_013",
    "condition": "lit", "holder_cast_id": None, "spatial_position": "in_flower_shop_window",
    "visibility": "visible", "frame_role": "passive_present",
}, prov("a lantern flickers to life. Lin is closing up for the evening"))

# Wire prop states to frames
for fid in [f["frame_id"] for f in frames]:
    frame_obj = graph.frames[fid]
    frame_prop_states = []
    for key, ps in graph.prop_frame_states.items():
        if ps.frame_id == fid:
            frame_prop_states.append(ps)
    frame_obj.prop_states = frame_prop_states

print(f"  Prop frame states: {len([k for k in graph.prop_frame_states if any(k.endswith(f'@f_{str(i).zfill(3)}') for i in range(1,14))])}")

# ═══════════════════════════════════════════════════════════════════════════════
# FRAME ENVIRONMENTS — Scene 1
# ═══════════════════════════════════════════════════════════════════════════════

environments = {
    "f_001": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_golden", motivated_source="golden_hour_sun", shadow_behavior="long_warm_shadows_on_rooftops"),
        atmosphere=FrameAtmosphere(particles="dust_motes_in_golden_light", weather="clear", ambient_motion="silk_curtains_lifting_and_falling", temperature_feel="warm_fading"),
        materials_present=["carved_wood_balustrade", "translucent_silk_curtains", "rooftop_tiles", "packed_dirt_street"],
        foreground_objects=["silk_curtains"],
        midground_detail="carved wooden balustrade of Lu Xian upper floor",
        background_depth="narrow street below — noodle vendor, children, dog"
    ),
    "f_002": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_golden", motivated_source="golden_hour_sun_through_railing", shadow_behavior="railing_shadows_on_skin"),
        atmosphere=FrameAtmosphere(particles="golden_light_catching_silk_ripples", ambient_motion="silk_curtains_gentle", temperature_feel="warm_fading"),
        materials_present=["pale_blue_silk", "wooden_railing", "jade_comb", "blue_ribbon"],
        foreground_objects=["Mei's blue kimono catching light"],
        midground_detail="terrace railing edge",
        background_depth="Lin's flower shop below — clay pots, peonies, orchids, fading sign"
    ),
    "f_003": FrameEnvironment(
        lighting=FrameLighting(direction="side_right", quality="soft", color_temp="warm_golden", motivated_source="last_wedge_of_sunlight", shadow_behavior="soft_on_soil_and_hands"),
        atmosphere=FrameAtmosphere(particles="pollen_and_soil_dust", ambient_motion="orchid_stems_swaying", temperature_feel="warm"),
        materials_present=["soil", "clay_pots", "cotton_shirt", "leather_apron", "cloth_strip", "orchid_stems"],
        foreground_objects=["Lin's soil-stained fingers on orchid stem"],
        midground_detail="orchids in clay pots",
        background_depth="flower shop interior, wooden shelves"
    ),
    "f_004": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_golden_fading", motivated_source="golden_hour_last_light", shadow_behavior="half_face_in_warm_shadow"),
        atmosphere=FrameAtmosphere(ambient_motion="faint_curtain_sway", temperature_feel="warm_cooling"),
        materials_present=["wooden_railing", "pale_blue_silk", "skin"],
        foreground_objects=["Mei's face ECU — wet eyes, micro-smile"],
        midground_detail="railing edge with her fingers",
        background_depth="fading golden sky"
    ),
    "f_005": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="diffused", color_temp="warm_amber_transition", motivated_source="dusk_light_shift", shadow_behavior="lengthening_dusk_shadows"),
        atmosphere=FrameAtmosphere(ambient_motion="light_shifting_gold_to_amber", temperature_feel="cooling"),
        materials_present=["terrace_wood", "silk_curtains", "street_below"],
        foreground_objects=["Mei at railing"],
        midground_detail="terrace railing",
        background_depth="street below, Lin carrying peonies inside"
    ),
    "f_006": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="soft", color_temp="warm_amber_transition", motivated_source="terrace_golden_to_chamber_lamplight", shadow_behavior="silhouette_transitioning_to_interior_light"),
        atmosphere=FrameAtmosphere(particles="sandalwood_and_jasmine_scent_implied", ambient_motion="silk_curtains_billowing_behind", temperature_feel="warm_enclosed"),
        materials_present=["silk_screen_doors", "polished_mahogany", "silk_screen_painted_cranes", "bamboo_mat"],
        foreground_objects=["silk curtains being pushed through"],
        midground_detail="Mei's silhouette moving through screen doors",
        background_depth="chamber interior — mahogany surfaces, crane silk screen, lamplight"
    ),
    "f_007": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_amber", motivated_source="oil_lamp_on_desk", shadow_behavior="brush_shadow_on_rice_paper"),
        atmosphere=FrameAtmosphere(particles="ink_scent_implied", ambient_motion="brush_strokes_rhythmic_motion", temperature_feel="warm_enclosed"),
        materials_present=["dark_wood_desk_worn_smooth", "porcelain_inkstone", "brush_in_cradle", "rice_paper", "ink"],
        foreground_objects=["Mei's hand with brush, ink-wet characters"],
        midground_detail="low writing desk surface, porcelain inkstone",
        background_depth="chamber interior shadows"
    ),
    "f_008": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_amber", motivated_source="candle_and_oil_lamp", shadow_behavior="flickering_on_face_during_whisper"),
        atmosphere=FrameAtmosphere(particles="red_wax_smoke_wisp", ambient_motion="candle_flame_flicker", temperature_feel="warm"),
        materials_present=["rice_paper", "red_wax", "candle", "grey_cotton_dress", "wooden_doorway"],
        foreground_objects=["folded letter with red wax seal"],
        midground_detail="Mei turning, Servant Girl stepping from shadow",
        background_depth="corridor beyond doorway"
    ),
    "f_009": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="soft", color_temp="warm_amber", motivated_source="oil_lamp_distant", shadow_behavior="deep_corridor_shadows"),
        atmosphere=FrameAtmosphere(particles="dust_motes_in_corridor_light", ambient_motion="stillness", temperature_feel="warm_enclosed"),
        materials_present=["wooden_doorframe", "corridor_wood_floor"],
        foreground_objects=["empty doorway"],
        midground_detail="wooden door frame",
        background_depth="dim corridor"
    ),
    "f_010": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_amber", motivated_source="oil_lamp", shadow_behavior="vanity_surface_reflections"),
        atmosphere=FrameAtmosphere(ambient_motion="stillness — weight of the moment", temperature_feel="warm"),
        materials_present=["lacquered_vanity_cracked_surface", "cloth_pouch", "coin_metal", "hidden_compartment_wood"],
        foreground_objects=["coin pouch in Mei's hands at chest height"],
        midground_detail="carved vanity with cracked lacquer",
        background_depth="chamber interior"
    ),
    "f_011": FrameEnvironment(
        lighting=FrameLighting(direction="top", quality="soft", color_temp="warm_amber", motivated_source="oil_lamp_overhead_angle", shadow_behavior="board_grid_shadows"),
        atmosphere=FrameAtmosphere(ambient_motion="hands_smoothing_bamboo_mat", temperature_feel="warm"),
        materials_present=["mahogany_table_lotus_legs", "wood_go_board_burned_grid", "black_white_stones", "bamboo_mat", "cloth_pouch"],
        foreground_objects=["Go board on table, stone bowls at N/S edges"],
        midground_detail="mahogany table with lotus-stem carved legs",
        background_depth="silk screen behind"
    ),
    "f_012": FrameEnvironment(
        lighting=FrameLighting(direction="side_right", quality="flickering", color_temp="warm_amber", motivated_source="lantern_light_catching_jade_comb", shadow_behavior="single_stone_shadow_on_grid"),
        atmosphere=FrameAtmosphere(ambient_motion="held_breath_stillness_then_CLICK", temperature_feel="warm_tense"),
        materials_present=["polished_go_board", "black_stone", "jade_comb", "silk_screen", "bamboo_mat"],
        foreground_objects=["Mei's fingers holding black stone above center intersection"],
        midground_detail="Go board grid, nineteen-by-nineteen lines",
        background_depth="silk screen with cranes, lantern light"
    ),
    "f_013": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="soft", color_temp="warm_amber_to_deep_blue", motivated_source="fading_daylight_through_terrace_plus_lantern_below", shadow_behavior="long_pull_back_shadows"),
        atmosphere=FrameAtmosphere(ambient_motion="silk_curtains_lifting_and_falling", temperature_feel="cooling_evening"),
        materials_present=["polished_table_surface", "go_board", "coin_pouch", "silk_curtains", "terrace_railing"],
        foreground_objects=["Mei's reflection in polished table"],
        midground_detail="Go board with single stone, coin pouch beside",
        background_depth="terrace doors to night sky, Lin's lantern flickering below in flower shop"
    ),
}

for fid, env in environments.items():
    graph.frames[fid].environment = env

print(f"  Environments: {len(environments)} frames")

# ═══════════════════════════════════════════════════════════════════════════════
# FRAME COMPOSITIONS — Scene 1
# ═══════════════════════════════════════════════════════════════════════════════

compositions = {
    "f_001": FrameComposition(shot="wide", angle="high_descending", lens="24mm T5.6", movement="slow_descending_drift", focus="environment", transition="fade_in", rule="establishing_wide"),
    "f_002": FrameComposition(shot="medium_shot", angle="eye_level", lens="50mm T2.8", movement="static", focus="character", placement="rule_of_thirds_left", rule="over_shoulder_wide"),
    "f_003": FrameComposition(shot="close_up", angle="slight_high", lens="85mm T1.8", movement="static", focus="prop", rule="detail_intimacy"),
    "f_004": FrameComposition(shot="extreme_close_up", angle="eye_level", lens="100mm T2.0", movement="subtle_drift", focus="character", rule="emotional_portrait"),
    "f_005": FrameComposition(shot="wide_two_shot", angle="eye_level", lens="35mm T4.0", movement="static", focus="character_and_environment", grouping="split_vertical_upper_lower", rule="distance_between_worlds"),
    "f_006": FrameComposition(shot="tracking_medium", angle="eye_level", lens="50mm T2.8", movement="tracking_follow", focus="character", transition="space_transition", rule="threshold_crossing"),
    "f_007": FrameComposition(shot="close_up", angle="slight_high", lens="85mm T1.8", movement="static", focus="prop", rule="detail_action"),
    "f_008": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="static", focus="character", rule="dialogue_intimate"),
    "f_009": FrameComposition(shot="medium_shot", angle="eye_level", lens="50mm T2.8", movement="static", focus="environment", rule="negative_space_absence"),
    "f_010": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="subtle_push", focus="character_and_prop", rule="emotional_weight"),
    "f_011": FrameComposition(shot="overhead", angle="high", lens="35mm T4.0", movement="static", focus="prop", rule="ritual_arrangement"),
    "f_012": FrameComposition(shot="medium_close_up", angle="eye_level", lens="50mm T2.0", movement="slow_push_to_ECU_on_stone", focus="character_and_prop", rule="cinematic_emphasis"),
    "f_013": FrameComposition(shot="wide_pull_back", angle="eye_level", lens="24mm T5.6", movement="slow_pull_back", focus="environment", transition="scene_end", rule="reveal_context"),
}

for fid, comp in compositions.items():
    graph.frames[fid].composition = comp

# Emotional arcs
arcs = {
    "f_001": ("static", "establishment"),
    "f_002": ("rising", "weight"),
    "f_003": ("static", "establishment"),
    "f_004": ("rising", "reaction"),
    "f_005": ("peak", "action"),
    "f_006": ("falling", "motion"),
    "f_007": ("rising", "action"),
    "f_008": ("rising", "dialogue"),
    "f_009": ("falling", "weight"),
    "f_010": ("rising", "action"),
    "f_011": ("rising", "action"),
    "f_012": ("peak", "action"),
    "f_013": ("falling", "establishment"),
}

for fid, (arc, flow) in arcs.items():
    graph.frames[fid].emotional_arc = EmotionalArc(arc)
    graph.frames[fid].visual_flow_element = flow

print(f"  Compositions: {len(compositions)} frames")
print(f"  Scene 1 COMPLETE: {len(frames)} frames, {len(dialogue_data)} dialogue lines")
