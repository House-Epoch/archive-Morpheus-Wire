# process_scene_02.py — Scene 2: The Game of Go
# Frames f_014 through f_033, Dialogue d_003 through d_009
# graph, api, schema, all types and functions are pre-loaded

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()

def prov(text, conf=1.0):
    return {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf, "created_at": now}

SID = "scene_02"

# ═══════════════════════════════════════════════════════════════════════════════
# FRAMES — Scene 2
# ═══════════════════════════════════════════════════════════════════════════════

frames = [
    # f_014 — Establishing: Chamber at night, Go board, tea service
    {
        "frame_id": "f_014", "scene_id": SID, "sequence_index": 14,
        "formula_tag": "F07",
        "narrative_beat": "Oil lamps burn at four corners behind glass screens, throwing warm honeyed light across polished wood. Shadows pool in silk screen folds. Go board at center of mahogany table — single black stone holding its intersection. Tea service on lacquered tray: clay teapot glazed river-stone color, two small cups, steam curling in a thin patient thread. The chamber has transformed with the hour — intimate, staged, waiting.",
        "source_text": "The chamber has transformed with the hour. Oil lamps burn at the four corners, their flames steady behind glass screens that throw warm, honeyed light across the polished wood surfaces. Shadows pool in the folds of the silk screen. The Go board sits at the center of the mahogany table, its single black stone still holding the intersection.",
        "location_id": "loc_003_chamber",
        "previous_frame_id": "f_013",
        "continuity_chain": False,
    },
    # f_015 — Mei kneeling, composed, heart pounding
    {
        "frame_id": "f_015", "scene_id": SID, "sequence_index": 15,
        "formula_tag": "F01",
        "narrative_beat": "Warm lamplight on pale blue silk pooling on bamboo mat. Mei kneels at the south side — spine straight, hands on thighs, chin slightly lifted. Jade comb catches lamplight. Blue ribbon threaded through hair like a vein of sky in dark water. Composed exterior; beneath her ribs, the pounding heart visible in a subtle pulse at her throat.",
        "source_text": "Mei kneels at the south side of the table, her posture exact — spine straight, hands resting on her thighs, chin slightly lifted. The blue silk of her kimono pools around her on the bamboo mat. The jade comb catches the lamplight. The blue ribbon is threaded through her hair like a vein of sky in dark water.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_016 — Min Zhu enters, surveys room, sees Go board
    {
        "frame_id": "f_016", "scene_id": SID, "sequence_index": 16,
        "formula_tag": "F10",
        "narrative_beat": "Heavy footsteps announce Min Zhu through the corridor — floorboards creaking. He ducks through the doorway, steadying the frame with one hand, straightens to full height. Broad-shouldered in dark plum silk with gold-thread embroidery, silver-streaked beard, merchant's appraising eyes. His gaze sweeps the room — lands on the Go board. Eyebrows rise. A slow, genuine smile spreads. He had not expected this.",
        "source_text": "A heavy footstep in the corridor. Then another. The floorboards announce Min Zhu before he appears — a man whose body has learned to take up space. He ducks through the doorway, one hand steadying the frame, and straightens to his full height. His gaze sweeps the room and lands on the Go board. His eyebrows rise. A smile, slow and genuine, spreads across his face.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_017 — Min Zhu: "You play Go?" + Mei's formal bow
    {
        "frame_id": "f_017", "scene_id": SID, "sequence_index": 17,
        "formula_tag": "F05",
        "narrative_beat": "Over-shoulder from behind Mei. Min Zhu in doorway, amused, intrigued — 'You play Go?' Mei bows deep from kneeling position, forehead nearly touching mat. When she rises, expression gracious, warm, impenetrable. She gestures to the cushion across from her. 'Please. Sit.' He crosses the room with easy confidence, lowers onto the cushion cross-legged.",
        "source_text": "You play Go? Mei bows from her kneeling position — a deep, formal bow, her forehead nearly touching the mat. When she rises, her expression is gracious, warm, impenetrable. Please. Sit.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_018 — Min Zhu examines board, taps edge — "What is the occasion?"
    {
        "frame_id": "f_018", "scene_id": SID, "sequence_index": 18,
        "formula_tag": "F08",
        "narrative_beat": "Close-up on Min Zhu's thick finger tapping the edge of the Go board. He leans forward, cross-legged, forearms on thighs, studying the single black stone at center. 'This is unexpected. What is the occasion?' His merchant's eyes appraise — the board, the setup, the woman across from him.",
        "source_text": "He studies the board. The single black stone at center. This is unexpected. What is the occasion?",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_019 — Mei presents the wager — coin pouch on table
    {
        "frame_id": "f_019", "scene_id": SID, "sequence_index": 19,
        "formula_tag": "F02",
        "narrative_beat": "Medium two-shot across the Go table. Mei reaches beside her, lifts the coin pouch, places it on the table between them — deliberately, like placing a piece on a board. Coins shift with muffled clink. Her eyes hold his, steady, direct. 'I have saved everything I have earned... If I defeat you at this board, you match my sum and I purchase my contract from Madame Chou. If you win — I am yours at half the price.'",
        "source_text": "Mei reaches beside her and lifts the coin pouch. She places it on the table between them — deliberately, the way one places a piece on a board. I have saved everything I have earned. Every coin from every dance, every evening, every performance. If I defeat you at this board, you match my sum and I purchase my contract.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_020 — Min Zhu weighs pouch — "This is... not insignificant"
    {
        "frame_id": "f_020", "scene_id": SID, "sequence_index": 20,
        "formula_tag": "F04",
        "narrative_beat": "ECU on Min Zhu's face — new interest, reassessment. His hand reaches slowly, picks up the coin pouch, bounces it in his palm feeling the weight. Low whistle through his teeth. 'This is... not insignificant.' Sets it down. Rubs thumb across lower lip. The merchant's calculus visible on his face — odds, entertainment value, the insult of refusing.",
        "source_text": "His hand reaches out — slowly, almost reverently — and picks it up. He bounces it once in his palm, feeling the weight. This is... not insignificant.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_021 — "You have a gambling spirit. I accept." — Game begins
    {
        "frame_id": "f_021", "scene_id": SID, "sequence_index": 21,
        "formula_tag": "F02",
        "narrative_beat": "Medium shot: Min Zhu breaks into a broad smile, slaps his knee. 'You have a gambling spirit, Mei. I accept.' He pulls the bowl of white stones toward him, lifts one between thick but practiced fingers. The game begins. Anticipation across the table — two players who understand the language.",
        "source_text": "You have a gambling spirit, Mei. I accept. He pulls the bowl of white stones toward him. Lifts one between his fingers — thick fingers, but practiced. He has played before. Many times. The game begins.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_022 — Top-down: game progresses, stones accumulate
    {
        "frame_id": "f_022", "scene_id": SID, "sequence_index": 22,
        "formula_tag": "F12",
        "narrative_beat": "TOP-DOWN shot: the Go board fills the frame. Grid of lines, two bowls, hands entering from opposite edges. Click. Click. Black. White. Stones accumulate in corners, then along edges — opening formations. Time compresses. Cycling angles: wide shots of opponents facing each other, close-ups of fingers selecting stones. Min Zhu plays aggressive occupation. Mei plays tight, defensive, yielding ground.",
        "source_text": "The camera rises to a TOP-DOWN SHOT — the board filling the frame, the grid of lines. Black. White. Click. Click. The stones accumulate in the corners first, then along the edges. Time compresses. Min Zhu plays with deliberate aggression, his stones pushing into the center. Mei plays defensively — her formations tight, efficient, but yielding ground.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_023 — Mei losing: jaw tight, scanning the board
    {
        "frame_id": "f_023", "scene_id": SID, "sequence_index": 23,
        "formula_tag": "F01",
        "narrative_beat": "Close-up on the board in mid-game: Min Zhu's white stones commanding upper quadrants, Mei's black stones clustering in defensive pockets — alive but shrinking. Camera finds Mei's face. Tightness at her jaw. Eyes scan the board — calculating five, six moves ahead. She sees what is coming. Her position is deteriorating. The merchant is better. Her hand hovers over the stone bowl, touches a stone with fingertip, rolls it, does not pick it up. Her eyes drift to the tea service.",
        "source_text": "A CLOSE-UP on the board in mid-game. Min Zhu's white stones form a commanding presence across the upper quadrants. Mei's black stones cluster in defensive pockets — alive, but shrinking. Her hand hovers over the stone bowl. She touches a black stone with her fingertip, rolls it slightly, does not pick it up. Her eyes leave the board for the first time — they drift to the tea service.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_024 — THE PIVOT: Mei rises, moves toward tea tray
    {
        "frame_id": "f_024", "scene_id": SID, "sequence_index": 24,
        "formula_tag": "F10",
        "narrative_beat": "Mei rises — fluid, unhurried, graceful as water finding its level. Kimono whispers against mat. Min Zhu watches, stone poised in his fingers, brow furrowing slightly. 'You must be tired from the evening. Let me pour you something warm.' She lifts the clay teapot with one hand. Moves around the table — each step deliberate, the space between two points itself a performance.",
        "source_text": "Instead, Mei rises. The motion is fluid — unhurried, graceful, as natural as water finding its level. She unfolds from her kneeling position, her kimono whispering against the mat, and stands. You must be tired from the evening. Let me pour you something warm.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_025 — Low angle: Mei arrives behind Min Zhu, pours tea
    {
        "frame_id": "f_025", "scene_id": SID, "sequence_index": 25,
        "formula_tag": "F05",
        "narrative_beat": "LOW ANGLE from Min Zhu's perspective — Mei tall above him, framed by lamplight behind her, blue kimono catching gold at edges. She leans forward over his right shoulder, tilting the teapot. Tea pours in thin amber stream into cup — sound intimate, precise, close to his ear.",
        "source_text": "She arrives behind Min Zhu. Standing above him. The camera shifts to his perspective — LOW ANGLE looking up. She is tall from here, framed by the lamplight behind her. She leans forward over his right shoulder, tilting the teapot. The tea pours in a thin amber stream into the cup before him — the sound intimate, precise, close to his ear.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_026 — THE RIBBON: hair cascades, scent, body contact
    {
        "frame_id": "f_026", "scene_id": SID, "sequence_index": 26,
        "formula_tag": "F18",
        "narrative_beat": "Cinematic emphasis, slow: Her left hand rises to her hair. Fingers find the blue ribbon. She pulls — slowly, like drawing a thread from a seam. The ribbon slides free. Hair unravels in cascading stages — dark strands spilling over her left shoulder in a curtain swinging close to his face, close enough that a strand brushes his cheek. Her scent crosses him: jasmine, warm skin, something beneath both that is simply her. She leans further forward to set cup down — body presses against his shoulder and ear. Contact deliberate, unhurried, held one beat longer than necessary.",
        "source_text": "Her fingers find the blue ribbon. She pulls — slowly, the way one draws a thread from a seam — and the ribbon slides free. Her hair unravels. It does not fall all at once but cascades in stages — the dark strands spilling over her left shoulder in a curtain that swings forward, close to his face. Close enough that a strand brushes his cheek. Her scent crosses him. Jasmine. Warm skin. She leans further forward to set the cup down. As she does, the soft weight of her body presses against his shoulder, against his ear.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_027 — Mei returns to seat, plays stone, composed
    {
        "frame_id": "f_027", "scene_id": SID, "sequence_index": 27,
        "formula_tag": "F01",
        "narrative_beat": "Mei withdraws. Returns to her seat as if nothing remarkable has occurred. Kneels. Smooths kimono. Hair now loose and dark around her shoulders, shifting as she settles. Hand reaches into bowl of black stones. She plays. Click.",
        "source_text": "Then she withdraws. Straightens. Returns to her seat as if she has done nothing more remarkable than pour tea. She kneels. She smooths her kimono. Her hair, now loose and dark around her shoulders, shifts as she settles. Her hand reaches into the bowl of black stones. She plays.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_028 — FANTASY: warm haze, red silk, imagined intimacy
    {
        "frame_id": "f_028", "scene_id": SID, "sequence_index": 28,
        "formula_tag": "F13",
        "narrative_beat": "SHIFT — MIN ZHU'S PERSPECTIVE. Warm haze begins at frame edges — focus softens, color deepens. Lamplight turns golden, amber, then deep red of silk bedding. Sound drops to silence except breathing. Fantasy imagery: his hands on her shoulders, blue kimono parting at neck, fabric sliding down revealing shoulder blades, vertebrae like stepping stones in still water. Laying her on red silken bedding — hair spreading across pillow like ink on crimson. Her eyes half-closed, waiting. Legs rising, pulling forward. Warmth through silk. Breath against neck.",
        "source_text": "SHIFT — MIN ZHU'S PERSPECTIVE. The camera enters his mind. The warm haze begins at the edges of the frame — a softening of focus, a deepening of color. He imagines standing behind her. His hands on her shoulders — the blue kimono parting at the neck. He imagines laying her down on the red silken bedding — her hair spreading across the pillow like ink spilled on crimson.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_029 — CLICK: fantasy shatters, decisive stone
    {
        "frame_id": "f_029", "scene_id": SID, "sequence_index": 29,
        "formula_tag": "F18",
        "narrative_beat": "CLICK. Sharp, clean, absolute — black stone strikes wood with finality of a door shutting. Fantasy SHATTERS. Color snaps back to warm yellow lamplight. Sound rushes in — distant street murmur, building creaking, Min Zhu's own ragged breathing. He blinks, refocuses on the board. Mei's stone sits at an intersection deep in his territory — connects to a cluster dismissed three moves ago. The connection cuts his largest formation in two, severing the lifeline.",
        "source_text": "CLICK. The sound is sharp, clean, and absolute — a black stone striking wood with the finality of a door being shut. The fantasy shatters. Color snaps back to the warm yellow of lamplight. Mei's stone sits at an intersection deep in his territory — a placement that cuts his largest formation in two — severing the lifeline between his upper and lower groups.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_030 — Min Zhu realizes: dead territory, no responses work
    {
        "frame_id": "f_030", "scene_id": SID, "sequence_index": 30,
        "formula_tag": "F04",
        "narrative_beat": "ECU on Min Zhu. Jaw working, eyes fixed on board. His hand reaches for white stone, hovers, sets it down. Reaches again. Eyes trace possible responses — one, two, three, four variations. Each collapses. His largest territory is dead. The silence is the loudest sound in the room.",
        "source_text": "His hand reaches for a white stone. Hovers. Sets it down. Reaches again. His eyes trace possible responses — one, two, three, four variations. Each one collapses. His largest territory is dead.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_031 — Endgame clicks, Min Zhu concedes — "You play more than one game"
    {
        "frame_id": "f_031", "scene_id": SID, "sequence_index": 31,
        "formula_tag": "F02",
        "narrative_beat": "Rapid exchange: click, click, click — each exchange tightens the noose. Min Zhu's movements become smaller, confined. Mei's are precise, unhesitating. He sets remaining stones beside the bowl. Hands flatten on table. Long moment looking down. When he looks up — the burn of defeat, but recognition beneath it. 'You play more than one game at once, Mei.'",
        "source_text": "Min Zhu picks up a white stone. Places it. Mei responds instantly — click. Each exchange tightens the noose. He sets his remaining stones down beside the bowl. His hands flatten on the table. You play more than one game at once, Mei.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_032 — Coin pouch slides across table — "Our agreement"
    {
        "frame_id": "f_032", "scene_id": SID, "sequence_index": 32,
        "formula_tag": "F11",
        "narrative_beat": "Close-up on Mei's hand pushing the coin pouch across polished table — sound of everything she has, crossing the distance. Pull back to medium close-up on her face: steady, controlled, no wavering. 'Our agreement, Master Min Zhu.' He takes the pouch. Stands heavily. Looks down at her. Bows — not merchant to courtesan, but player to player.",
        "source_text": "Mei holds his gaze. Her hand reaches for the coin pouch and slides it across the polished table toward him. The pouch scrapes softly against the wood — the sound of everything she has, crossing the distance between them. Our agreement, Master Min Zhu.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_033 — Min Zhu exits: "She would have been worth twice the price"
    {
        "frame_id": "f_033", "scene_id": SID, "sequence_index": 33,
        "formula_tag": "F06",
        "narrative_beat": "Wide shot from Mei's POV: Min Zhu turns, walks to the door — footsteps slower than when he entered. At the threshold, one hand on door frame, he does not look back. 'She would have been worth twice the price.' Almost to himself. Door slides shut behind him.",
        "source_text": "He turns and walks to the door. His footsteps are slower than when he entered. At the threshold he pauses, one hand on the door frame. He does not look back. She would have been worth twice the price. The door slides shut behind him.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_034 — Mei alone: composure breaks
    {
        "frame_id": "f_034", "scene_id": SID, "sequence_index": 34,
        "formula_tag": "F01",
        "narrative_beat": "Close-up, steady, unmoving: Mei's face for three seconds. Lamplight flickers. Shadow moves on silk screen. Then composure breaks — not shattering but folding, like a paper crane unfolded to flat. Shoulders drop. Chin dips. A sound escapes — not sob, not laugh, something between with no name. Hands rise, grip table edge, knuckles white. Arms tremble — fine continuous tremor. Eyes squeeze shut, open, vision swims. She is free.",
        "source_text": "The camera holds on her face — CLOSE-UP, steady, unmoving. For three full seconds, nothing happens. Then her composure breaks. It does not shatter — it folds, like a paper crane being unfolded back to flat. Her shoulders drop. Her chin dips. A sound escapes her — not a sob, not a laugh, something between the two that has no name. Her hands rise from her thighs and grip the edge of the mahogany table. Her knuckles whiten. Her arms tremble.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_035 — Forehead on table, breathing, then lifts head — sees Lin's lantern
    {
        "frame_id": "f_035", "scene_id": SID, "sequence_index": 35,
        "formula_tag": "F01",
        "narrative_beat": "Mei presses forehead against the table edge — cool wood against skin. Short, sharp breaths. One. Two. Three. Then she lifts her head. Eyes find the terrace doors — still open, night air moving silk curtains in slow undulations. Beyond the railing, in the dark below, a lantern glows in a flower shop window. Lin.",
        "source_text": "She presses her forehead against the table's edge — the cool wood against her skin — and stays there. One breath. Two. Three. Then she lifts her head. Her eyes find the terrace doors — beyond the railing, somewhere below in the dark, a lantern glows in a flower shop window. Lin.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
    # f_036 — Mei rises, looks at board one last time, walks out barefoot
    {
        "frame_id": "f_036", "scene_id": SID, "sequence_index": 36,
        "formula_tag": "F09",
        "narrative_beat": "Mei rises on unsteady legs. Does not fix her hair. Does not find shoes. Moves toward the door, stops, turns back. One last look at the Go board — stones scattered in their final constellation, record of a game that was never about Go. She turns away. Walks through the door. Bare feet silent on the wooden corridor floor. Transition: from captivity to freedom.",
        "source_text": "Mei rises. Her legs are unsteady beneath her but they hold. She does not fix her hair. She does not find her shoes. She moves toward the door — then stops, turns back, and looks at the Go board one last time. She turns away. She walks through the door. Her bare feet are silent on the wooden floor of the corridor.",
        "location_id": "loc_003_chamber",
        "continuity_chain": True,
    },
]

# Wire frame links
for i, f in enumerate(frames):
    if i > 0:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
    elif f["frame_id"] == "f_014":
        f["previous_frame_id"] = "f_013"  # Link to Scene 1 end
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]
    upsert_node(graph, "frame", f, prov(f["source_text"][:120]))

# Update scene 1 last frame link
if "f_013" in graph.frames:
    graph.frames["f_013"].next_frame_id = "f_014"

# Update scene with frame IDs
scene = graph.scenes["scene_02"]
scene.frame_ids = [f["frame_id"] for f in frames]
scene.frame_count = len(frames)

print(f"  Scene 2: {len(frames)} frames created")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE — Scene 2
# ═══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    {
        "dialogue_id": "d_003", "scene_id": SID, "order": 3,
        "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
        "start_frame": "f_016", "end_frame": "f_017", "primary_visual_frame": "f_016",
        "reaction_frame_ids": ["f_017"],
        "line": "[amused, intrigued | ENV: indoor, close, normal] You play Go?",
        "raw_line": "You play Go?",
        "performance_direction": "amused, intrigued",
        "env_tags": "indoor, close, normal",
        "env_location": "indoor", "env_distance": "close", "env_intensity": "normal",
    },
    {
        "dialogue_id": "d_004", "scene_id": SID, "order": 4,
        "speaker": "Mei", "cast_id": "cast_001_mei",
        "start_frame": "f_017", "end_frame": "f_017", "primary_visual_frame": "f_017",
        "line": "[formal, measured | ENV: indoor, close, quiet] Please. Sit.",
        "raw_line": "Please. Sit.",
        "performance_direction": "formal, measured",
        "env_tags": "indoor, close, quiet",
        "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_005", "scene_id": SID, "order": 5,
        "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
        "start_frame": "f_018", "end_frame": "f_018", "primary_visual_frame": "f_018",
        "line": "[leaning forward, curious | ENV: indoor, close, normal] This is unexpected. What is the occasion?",
        "raw_line": "This is unexpected. What is the occasion?",
        "performance_direction": "leaning forward, curious",
        "env_tags": "indoor, close, normal",
        "env_location": "indoor", "env_distance": "close", "env_intensity": "normal",
    },
    {
        "dialogue_id": "d_006", "scene_id": SID, "order": 6,
        "speaker": "Mei", "cast_id": "cast_001_mei",
        "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
        "reaction_frame_ids": ["f_020"],
        "line": "[steady, direct, eyes holding his | ENV: indoor, medium, normal] I have saved everything I have earned. Every coin from every dance, every evening, every performance. If I defeat you at this board, you match my sum and I purchase my contract from Madame Chou. If you win — I am yours at half the price.",
        "raw_line": "I have saved everything I have earned. Every coin from every dance, every evening, every performance. If I defeat you at this board, you match my sum and I purchase my contract from Madame Chou. If you win — I am yours at half the price.",
        "performance_direction": "steady, direct, eyes holding his",
        "env_tags": "indoor, medium, normal",
        "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal",
    },
    {
        "dialogue_id": "d_007", "scene_id": SID, "order": 7,
        "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
        "start_frame": "f_020", "end_frame": "f_021", "primary_visual_frame": "f_020",
        "line": "[low whistle, weighing pouch, then broad smile, slaps knee | ENV: indoor, close, normal] This is... not insignificant. You have a gambling spirit, Mei. I accept.",
        "raw_line": "This is... not insignificant. You have a gambling spirit, Mei. I accept.",
        "performance_direction": "low whistle, weighing pouch, then broad smile, slaps knee",
        "env_tags": "indoor, close, normal",
        "env_location": "indoor", "env_distance": "close", "env_intensity": "normal",
    },
    {
        "dialogue_id": "d_008", "scene_id": SID, "order": 8,
        "speaker": "Mei", "cast_id": "cast_001_mei",
        "start_frame": "f_024", "end_frame": "f_024", "primary_visual_frame": "f_024",
        "line": "[low, warm, almost a murmur — moving toward tea tray | ENV: indoor, intimate, quiet] You must be tired from the evening. Let me pour you something warm.",
        "raw_line": "You must be tired from the evening. Let me pour you something warm.",
        "performance_direction": "low, warm, almost a murmur — moving toward tea tray",
        "env_tags": "indoor, intimate, quiet",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_009", "scene_id": SID, "order": 9,
        "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
        "start_frame": "f_031", "end_frame": "f_031", "primary_visual_frame": "f_031",
        "line": "[dry, grudging admiration, hands flat on table | ENV: indoor, medium, quiet] You play more than one game at once, Mei.",
        "raw_line": "You play more than one game at once, Mei.",
        "performance_direction": "dry, grudging admiration, hands flat on table",
        "env_tags": "indoor, medium, quiet",
        "env_location": "indoor", "env_distance": "medium", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_010", "scene_id": SID, "order": 10,
        "speaker": "Mei", "cast_id": "cast_001_mei",
        "start_frame": "f_032", "end_frame": "f_032", "primary_visual_frame": "f_032",
        "line": "[steady, controlled, voice does not waver | ENV: indoor, medium, quiet] Our agreement, Master Min Zhu.",
        "raw_line": "Our agreement, Master Min Zhu.",
        "performance_direction": "steady, controlled, voice does not waver",
        "env_tags": "indoor, medium, quiet",
        "env_location": "indoor", "env_distance": "medium", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_011", "scene_id": SID, "order": 11,
        "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
        "start_frame": "f_033", "end_frame": "f_033", "primary_visual_frame": "f_033",
        "line": "[over his shoulder, almost to himself, not looking back | ENV: indoor, far, quiet] She would have been worth twice the price.",
        "raw_line": "She would have been worth twice the price.",
        "performance_direction": "over his shoulder, almost to himself, not looking back",
        "env_tags": "indoor, far, quiet",
        "env_location": "indoor", "env_distance": "far", "env_intensity": "quiet",
    },
]

for d in dialogue_data:
    upsert_node(graph, "dialogue", d, prov(d["raw_line"]))
    print(f"  Dialogue {d['dialogue_id']}: {d['speaker']} — '{d['raw_line'][:40]}...'")

# Link dialogue to frames
graph.frames["f_016"].dialogue_ids = ["d_003"]
graph.frames["f_017"].dialogue_ids = ["d_003", "d_004"]
graph.frames["f_018"].dialogue_ids = ["d_005"]
graph.frames["f_019"].dialogue_ids = ["d_006"]
graph.frames["f_020"].dialogue_ids = ["d_007"]
graph.frames["f_021"].dialogue_ids = ["d_007"]
graph.frames["f_024"].dialogue_ids = ["d_008"]
graph.frames["f_031"].dialogue_ids = ["d_009"]
graph.frames["f_032"].dialogue_ids = ["d_010"]
graph.frames["f_033"].dialogue_ids = ["d_011"]

# ═══════════════════════════════════════════════════════════════════════════════
# CAST FRAME STATES — Scene 2
# ═══════════════════════════════════════════════════════════════════════════════

# Mei — Scene 2 (continues from f_013 state)
mei_s2 = [
    ("f_014", {"frame_role": "background", "posture": "kneeling", "emotion": "unseen — establishing only", "spatial_position": "implied", "action": "implied at table"}),
    ("f_015", {"frame_role": "subject", "posture": "kneeling", "emotion": "composed intensity masking fear — heart pounding", "emotion_intensity": 0.8, "spatial_position": "center_frame_south", "facing_direction": "toward_camera", "eye_direction": "forward", "action": "kneels with exact posture, hands on thighs, chin lifted", "clothing_state": "base"}),
    ("f_017", {"frame_role": "subject", "posture": "kneeling", "emotion": "gracious warmth masking calculation", "emotion_intensity": 0.7, "spatial_position": "center_left", "facing_direction": "toward_min_zhu", "action": "deep formal bow then rises, gestures to seat"}),
    ("f_019", {"frame_role": "subject", "posture": "kneeling", "emotion": "steady directness — eyes hold his", "emotion_intensity": 0.85, "spatial_position": "center_left", "facing_direction": "toward_min_zhu", "action": "lifts coin pouch, places on table deliberately, presents the wager", "props_held": [], "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_022", {"frame_role": "subject", "posture": "kneeling", "emotion": "focused calculation", "emotion_intensity": 0.7, "spatial_position": "center_south", "action": "plays defensive Go — tight formations yielding ground", "props_interacted": ["prop_003_go_board"]}),
    ("f_023", {"frame_role": "subject", "posture": "kneeling", "emotion": "jaw-tight anxiety — seeing defeat approaching", "emotion_intensity": 0.9, "spatial_position": "center_frame", "facing_direction": "downward", "eye_direction": "drifting_to_tea_service", "action": "touches stone, doesn't pick up — eyes drift to tea service", "props_interacted": ["prop_003_go_board"]}),
    ("f_024", {"frame_role": "subject", "posture": "standing", "emotion": "calculated grace masking desperation", "emotion_intensity": 0.85, "spatial_position": "moving_around_table", "facing_direction": "toward_min_zhu", "action": "rises fluidly, lifts teapot, moves around table with deliberate steps", "props_held": ["prop_006_tea_service"], "props_interacted": ["prop_006_tea_service"]}),
    ("f_025", {"frame_role": "subject", "posture": "standing", "emotion": "controlled seduction — intimate precision", "emotion_intensity": 0.9, "spatial_position": "behind_min_zhu", "facing_direction": "downward_over_shoulder", "action": "leans over Min Zhu's shoulder, pours tea in thin amber stream close to his ear", "props_held": ["prop_006_tea_service"]}),
    ("f_026", {"frame_role": "subject", "posture": "leaning", "emotion": "seduction as weapon — calculated vulnerability", "emotion_intensity": 0.95, "spatial_position": "pressing_against_min_zhu", "facing_direction": "downward_close", "action": "pulls blue ribbon — hair cascades, scent crosses him, body presses against shoulder and ear, holds one beat too long", "hair_state": "loose_cascading", "props_interacted": ["prop_004_blue_ribbon"]}),
    ("f_027", {"frame_role": "subject", "posture": "kneeling", "emotion": "composed calm — as if nothing happened", "emotion_intensity": 0.6, "spatial_position": "center_south", "facing_direction": "downward", "hair_state": "loose_around_shoulders", "action": "returns to seat, smooths kimono, plays stone — click", "props_interacted": ["prop_003_go_board"]}),
    ("f_028", {"frame_role": "referenced", "posture": "lying", "emotion": "imagined — fantasy version", "spatial_position": "fantasy_scene", "action": "fantasy: kimono parting, laid on red bedding, eyes half-closed"}),
    ("f_029", {"frame_role": "subject", "posture": "kneeling", "emotion": "cold precision — the killing blow", "emotion_intensity": 0.95, "spatial_position": "center_south", "facing_direction": "downward", "hair_state": "loose_around_shoulders", "action": "places decisive stone at intersection deep in his territory — CLICK — cuts his formation in two", "props_interacted": ["prop_003_go_board"]}),
    ("f_031", {"frame_role": "subject", "posture": "kneeling", "emotion": "controlled mastery — precise, unhesitating", "emotion_intensity": 0.8, "spatial_position": "center_south", "action": "responds instantly to each exchange — click, click — tightening the noose", "props_interacted": ["prop_003_go_board"]}),
    ("f_032", {"frame_role": "subject", "posture": "kneeling", "emotion": "steady control — voice does not waver", "emotion_intensity": 0.85, "spatial_position": "center_frame", "facing_direction": "toward_min_zhu", "action": "slides coin pouch across table to Min Zhu", "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_033", {"frame_role": "background", "posture": "kneeling", "emotion": "held composure, watching him leave", "emotion_intensity": 0.7, "spatial_position": "background_center", "facing_direction": "toward_door", "action": "holds gaze as Min Zhu bows and exits"}),
    ("f_034", {"frame_role": "subject", "posture": "kneeling", "emotion": "composure breaking — not shattering but folding, like paper crane unfolding to flat. Terror and joy of freedom.", "emotion_intensity": 1.0, "spatial_position": "center_frame", "facing_direction": "toward_camera", "action": "shoulders drop, chin dips, nameless sound escapes, grips table edge, knuckles white, arms tremble"}),
    ("f_035", {"frame_role": "subject", "posture": "kneeling", "emotion": "raw relief, forehead on wood, then lifting — hope finding the lantern", "emotion_intensity": 0.9, "spatial_position": "center_frame", "facing_direction": "toward_terrace", "eye_direction": "toward_lantern_below", "action": "presses forehead to table, breathes, lifts head, eyes find Lin's lantern through terrace doors"}),
    ("f_036", {"frame_role": "subject", "posture": "walking", "emotion": "unsteady determination — free, barefoot, wild", "emotion_intensity": 0.85, "spatial_position": "center_frame_moving", "facing_direction": "toward_door", "hair_state": "loose_wild", "clothing_state": "base", "action": "rises on unsteady legs, doesn't fix hair or find shoes, looks at board one last time, walks out barefoot"}),
]

prev = "f_013"
for fid, mut in mei_s2:
    propagate_cast_state(graph, "cast_001_mei", prev, fid, mut)
    prev = fid

# Min Zhu — Scene 2
mz_states = [
    ("f_016", {"frame_role": "subject", "posture": "standing", "emotion": "amused confidence, pleasantly surprised", "emotion_intensity": 0.6, "spatial_position": "doorway", "facing_direction": "toward_camera", "clothing_state": "base", "action": "ducks through doorway, surveys room, eyes land on Go board, genuine smile"}),
    ("f_017", {"frame_role": "subject", "posture": "standing", "emotion": "amused, intrigued", "emotion_intensity": 0.5, "spatial_position": "moving_to_cushion", "action": "'You play Go?' — crosses room, lowers onto cushion cross-legged"}),
    ("f_018", {"frame_role": "subject", "posture": "sitting", "emotion": "curious, assessing", "emotion_intensity": 0.5, "spatial_position": "center_north", "facing_direction": "toward_mei", "action": "leans forward, taps board edge, studies single stone"}),
    ("f_019", {"frame_role": "object", "posture": "sitting", "emotion": "silence, recalculating", "emotion_intensity": 0.6, "spatial_position": "center_north", "action": "does not move, eyes drop to pouch"}),
    ("f_020", {"frame_role": "subject", "posture": "sitting", "emotion": "impressed, merchant's calculus working", "emotion_intensity": 0.65, "spatial_position": "center_frame", "facing_direction": "toward_camera", "action": "picks up pouch, bounces it, whistles, sets down, rubs thumb on lip", "props_held": ["prop_001_coin_pouch"], "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_021", {"frame_role": "subject", "posture": "sitting", "emotion": "broad amusement, acceptance", "emotion_intensity": 0.7, "spatial_position": "center_north", "action": "slaps knee, accepts wager, pulls white stone bowl, lifts first stone", "props_held": [], "props_interacted": ["prop_003_go_board"]}),
    ("f_022", {"frame_role": "subject", "posture": "sitting", "emotion": "aggressive confidence — deliberate occupation", "emotion_intensity": 0.7, "spatial_position": "center_north", "action": "plays aggressively, pushing into center, claiming territory"}),
    ("f_023", {"frame_role": "background", "posture": "sitting", "emotion": "dominating satisfaction", "emotion_intensity": 0.6, "spatial_position": "center_north", "action": "commands upper quadrants, watching Mei struggle"}),
    ("f_025", {"frame_role": "object", "posture": "sitting", "emotion": "arrested attention — stone poised, brow furrowing", "emotion_intensity": 0.75, "spatial_position": "center_north", "facing_direction": "upward_at_mei", "action": "watches Mei approach from behind, stone still in fingers"}),
    ("f_026", {"frame_role": "object", "posture": "sitting", "emotion": "sensory overwhelm — jasmine, warmth, touch", "emotion_intensity": 0.9, "spatial_position": "center_north", "facing_direction": "forward_dazed", "action": "strand of hair brushes cheek, scent crosses face, her body presses his shoulder and ear"}),
    ("f_028", {"frame_role": "subject", "posture": "sitting", "emotion": "lost in fantasy — desire consuming focus", "emotion_intensity": 1.0, "spatial_position": "center_frame", "action": "mind enters fantasy — red silk, imagined intimacy"}),
    ("f_029", {"frame_role": "subject", "posture": "sitting", "emotion": "SHOCK — fantasy shattering, reality snapping back", "emotion_intensity": 0.95, "spatial_position": "center_north", "facing_direction": "downward_at_board", "action": "blinks, refocuses, traces line of influence from Mei's stone, sees dead territory"}),
    ("f_030", {"frame_role": "subject", "posture": "sitting", "emotion": "devastation — jaw working, no responses work", "emotion_intensity": 0.9, "spatial_position": "center_frame", "facing_direction": "downward", "eye_direction": "tracing_board", "action": "reaches for stone, hovers, sets down, traces four variations — all collapse"}),
    ("f_031", {"frame_role": "subject", "posture": "sitting", "emotion": "defeat with recognition — outplayed at a game he didn't know he was playing", "emotion_intensity": 0.8, "spatial_position": "center_north", "action": "exchanges tighten noose, sets stones down, hands flatten, looks up with complex expression"}),
    ("f_032", {"frame_role": "object", "posture": "standing", "emotion": "stung honor — keeping his word", "emotion_intensity": 0.7, "spatial_position": "center_north", "action": "takes pouch, stands heavily, looks down at Mei, bows player to player", "props_held": ["prop_001_coin_pouch"]}),
    ("f_033", {"frame_role": "subject", "posture": "walking", "emotion": "grudging admiration, quiet dignity in defeat", "emotion_intensity": 0.6, "spatial_position": "doorway_receding", "facing_direction": "away", "action": "walks to door slowly, pauses at threshold, speaks over shoulder without looking back, exits", "props_held": ["prop_001_coin_pouch"]}),
]

prev_mz = None
for fid, mut in mz_states:
    if prev_mz:
        propagate_cast_state(graph, "cast_003_min_zhu", prev_mz, fid, mut)
    else:
        mut["cast_id"] = "cast_003_min_zhu"
        mut["frame_id"] = fid
        state = CastFrameState(**{k: v for k, v in mut.items() if k in CastFrameState.__fields__},
                                provenance=Provenance(**prov("Min Zhu enters chamber, Scene 2")))
        graph.cast_frame_states[f"cast_003_min_zhu@{fid}"] = state
    prev_mz = fid

# Wire cast states to frames
for f in frames:
    fid = f["frame_id"]
    frame_obj = graph.frames[fid]
    frame_cast_states = [cs for cs in graph.cast_frame_states.values() if cs.frame_id == fid]
    frame_obj.cast_states = frame_cast_states

print(f"  Cast states wired for Scene 2")

# ═══════════════════════════════════════════════════════════════════════════════
# PROP FRAME STATES — Scene 2
# ═══════════════════════════════════════════════════════════════════════════════

# Go board states
for fid in ["f_014", "f_015", "f_017", "f_018", "f_019"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_003_go_board", "frame_id": fid,
        "condition": "intact", "condition_detail": "Single black stone at center",
        "spatial_position": "on_table_center", "visibility": "visible",
        "frame_role": "passive_present",
    }, prov("Go board with single black stone"))

for fid in ["f_021", "f_022", "f_023"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_003_go_board", "frame_id": fid,
        "condition": "intact", "condition_detail": "Game in progress, stones accumulating",
        "spatial_position": "on_table_center", "visibility": "visible",
        "frame_role": "active_focal",
    }, prov("The game begins. Stones accumulate"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_003_go_board", "frame_id": "f_029",
    "condition": "intact", "condition_detail": "Decisive stone placed — cuts formation in two",
    "spatial_position": "on_table_center", "visibility": "visible",
    "frame_role": "active_focal",
}, prov("Mei's stone cuts his largest formation in two"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_003_go_board", "frame_id": "f_036",
    "condition": "intact", "condition_detail": "Final constellation — game complete, stones scattered",
    "spatial_position": "on_table_center", "visibility": "visible",
    "frame_role": "passive_present",
}, prov("Go board with stones in their final constellation"))

# Coin pouch — wagered f_019, weighed f_020, passed f_032, held by MZ f_033
upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_001_coin_pouch", "frame_id": "f_019",
    "condition": "intact", "holder_cast_id": None, "spatial_position": "on_table_between",
    "visibility": "visible", "frame_role": "active_focal",
}, prov("She places it on the table between them — deliberately"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_001_coin_pouch", "frame_id": "f_020",
    "condition": "intact", "holder_cast_id": "cast_003_min_zhu", "spatial_position": "in_hand",
    "visibility": "visible", "frame_role": "transferred",
}, prov("His hand reaches out and picks it up. He bounces it"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_001_coin_pouch", "frame_id": "f_032",
    "condition": "intact", "holder_cast_id": None, "spatial_position": "sliding_across_table",
    "visibility": "visible", "frame_role": "transferred",
}, prov("slides it across the polished table toward him"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_001_coin_pouch", "frame_id": "f_033",
    "condition": "intact", "holder_cast_id": "cast_003_min_zhu", "spatial_position": "in_hand",
    "visibility": "visible", "frame_role": "active_held",
}, prov("Min Zhu takes pouch, exits"))

# Tea service
upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_006_tea_service", "frame_id": "f_014",
    "condition": "intact", "condition_detail": "Clay teapot, steam curling, two cups",
    "spatial_position": "on_lacquered_tray_left_of_board", "visibility": "visible",
    "frame_role": "introduced",
}, prov("The tea service rests on a lacquered tray"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_006_tea_service", "frame_id": "f_024",
    "condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hand",
    "visibility": "visible", "frame_role": "active_held",
}, prov("She lifts the clay teapot with one hand"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_006_tea_service", "frame_id": "f_025",
    "condition": "intact", "condition_detail": "Tea pouring in thin amber stream",
    "holder_cast_id": "cast_001_mei", "spatial_position": "pouring_over_shoulder",
    "visibility": "visible", "frame_role": "active_held",
}, prov("tilting the teapot. The tea pours in a thin amber stream"))

# Blue ribbon — removed in f_026
for fid in ["f_015", "f_017", "f_019", "f_022", "f_023", "f_024", "f_025"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_004_blue_ribbon", "frame_id": fid,
        "condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hair",
        "visibility": "visible", "frame_role": "passive_present",
    }, prov("blue ribbon threaded through hair"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_004_blue_ribbon", "frame_id": "f_026",
    "condition": "removed", "condition_detail": "Pulled free during seduction — hair cascades",
    "holder_cast_id": None, "spatial_position": "discarded",
    "visibility": "partially_hidden", "frame_role": "active_focal",
}, prov("She pulls — slowly — and the ribbon slides free"))

# Jade comb — dislodged with hair
for fid in ["f_015", "f_017", "f_019", "f_022", "f_023", "f_024", "f_025"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_005_jade_comb", "frame_id": fid,
        "condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hair",
        "visibility": "visible", "frame_role": "passive_present",
    }, prov("jade comb anchoring hair coil"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_005_jade_comb", "frame_id": "f_026",
    "condition": "dislodged", "holder_cast_id": None, "spatial_position": "fallen",
    "visibility": "partially_hidden", "frame_role": "passive_present",
}, prov("hair unravels — jade comb dislodged"))

# Wire prop states to frames
for f in frames:
    fid = f["frame_id"]
    frame_obj = graph.frames[fid]
    frame_prop_states = [ps for ps in graph.prop_frame_states.values() if ps.frame_id == fid]
    frame_obj.prop_states = frame_prop_states

print(f"  Prop states wired for Scene 2")

# ═══════════════════════════════════════════════════════════════════════════════
# FRAME ENVIRONMENTS — Scene 2
# ═══════════════════════════════════════════════════════════════════════════════

# Base chamber lighting for Scene 2
base_lighting = FrameLighting(direction="ambient", quality="flickering", color_temp="warm_honeyed_gold", motivated_source="oil_lamps_at_four_corners_behind_glass", shadow_behavior="deep_pools_in_silk_screen_folds")
base_atmosphere = FrameAtmosphere(ambient_motion="candle_flame_steady", temperature_feel="warm_enclosed")
base_materials = ["polished_mahogany", "silk_screen", "bamboo_mat", "glass_lamp_screens", "lacquered_tray", "clay_teapot"]

envs = {
    "f_014": FrameEnvironment(
        lighting=base_lighting, atmosphere=base_atmosphere,
        materials_present=base_materials + ["go_board_wood", "stone_bowls"],
        foreground_objects=["Go board with single stone", "tea service on lacquered tray"],
        midground_detail="mahogany table center, oil lamps at corners",
        background_depth="silk screen with crane painting, shadows pooling"
    ),
    "f_015": FrameEnvironment(
        lighting=FrameLighting(direction="side_right", quality="flickering", color_temp="warm_honeyed_gold", motivated_source="oil_lamp_catching_jade_comb", shadow_behavior="warm_on_blue_silk"),
        atmosphere=base_atmosphere,
        materials_present=["pale_blue_silk", "bamboo_mat", "jade_comb", "blue_ribbon"],
        foreground_objects=["Mei's blue kimono pooling on bamboo mat"],
        midground_detail="Go table edge, stone bowls",
        background_depth="silk screen behind"
    ),
    "f_016": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="flickering", color_temp="warm_honeyed_gold", motivated_source="chamber_lamps_behind_min_zhu", shadow_behavior="doorway_shadow_into_corridor"),
        atmosphere=FrameAtmosphere(ambient_motion="floorboard_creak", temperature_feel="warm"),
        materials_present=["dark_plum_silk", "gold_thread_embroidery", "wooden_doorframe"],
        foreground_objects=["Min Zhu's broad form in doorway"],
        midground_detail="doorframe, his hand steadying it",
        background_depth="lit chamber interior beyond"
    ),
    "f_017": FrameEnvironment(
        lighting=base_lighting, atmosphere=base_atmosphere,
        materials_present=base_materials + ["cushion", "plum_silk"],
        foreground_objects=["Mei bowing from kneeling position"],
        midground_detail="Go table between them",
        background_depth="Min Zhu settling onto cushion"
    ),
    "f_018": FrameEnvironment(
        lighting=FrameLighting(direction="top", quality="flickering", color_temp="warm_gold", motivated_source="overhead_lamp", shadow_behavior="finger_shadow_on_board"),
        atmosphere=base_atmosphere,
        materials_present=["go_board_surface", "stone", "thick_fingers"],
        foreground_objects=["Min Zhu's finger tapping board edge"],
        midground_detail="Go board with single stone",
        background_depth="table surface, stone bowls"
    ),
    "f_019": FrameEnvironment(
        lighting=base_lighting, atmosphere=base_atmosphere,
        materials_present=base_materials + ["cloth_coin_pouch", "metal_coins"],
        foreground_objects=["coin pouch placed on table between players"],
        midground_detail="Go board, two players across table",
        background_depth="silk screen, oil lamps"
    ),
    "f_020": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_gold", motivated_source="nearest_oil_lamp", shadow_behavior="half_face_shadow"),
        atmosphere=base_atmosphere,
        materials_present=["cloth_coin_pouch", "silver_streaked_beard", "plum_silk"],
        foreground_objects=["coin pouch bouncing in Min Zhu's palm"],
        midground_detail="Min Zhu's face — ECU",
        background_depth="chamber blur"
    ),
    "f_021": FrameEnvironment(
        lighting=base_lighting, atmosphere=FrameAtmosphere(ambient_motion="anticipation_settling", temperature_feel="warm"),
        materials_present=base_materials + ["white_stones_in_bowl"],
        foreground_objects=["Min Zhu's hand lifting white stone"],
        midground_detail="two players seated across Go table",
        background_depth="chamber"
    ),
    "f_022": FrameEnvironment(
        lighting=FrameLighting(direction="top", quality="soft", color_temp="warm_gold", motivated_source="overhead_top_down_angle", shadow_behavior="grid_lines_casting_micro_shadows"),
        atmosphere=FrameAtmosphere(ambient_motion="stones_clicking_rhythmic", temperature_feel="warm"),
        materials_present=["go_board", "black_stones", "white_stones", "player_hands"],
        foreground_objects=["Go board filling frame — stones accumulating"],
        midground_detail="hands entering from opposite edges",
        background_depth="table surface, bowls at edges"
    ),
    "f_023": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_amber", motivated_source="oil_lamp", shadow_behavior="tension_shadows_on_jaw"),
        atmosphere=FrameAtmosphere(ambient_motion="stillness_of_held_breath", temperature_feel="warm_tense"),
        materials_present=["go_board_midgame", "black_stones_clustered", "white_stones_commanding", "tea_tray"],
        foreground_objects=["board close-up: white commanding, black defensive"],
        midground_detail="Mei's tightened jaw, hovering hand",
        background_depth="tea service at edge"
    ),
    "f_024": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="flickering", color_temp="warm_gold", motivated_source="oil_lamps", shadow_behavior="moving_shadow_as_mei_rises"),
        atmosphere=FrameAtmosphere(ambient_motion="kimono_whispering_against_mat", temperature_feel="warm"),
        materials_present=["blue_silk_kimono", "clay_teapot", "bamboo_mat"],
        foreground_objects=["Mei rising, kimono flowing"],
        midground_detail="tea tray, teapot lifted",
        background_depth="Go table, Min Zhu seated"
    ),
    "f_025": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="flickering", color_temp="warm_gold", motivated_source="lamps_behind_mei_silhouette", shadow_behavior="mei_backlit_above_min_zhu"),
        atmosphere=FrameAtmosphere(ambient_motion="tea_pouring_thin_stream", temperature_feel="warm_intimate"),
        materials_present=["clay_teapot", "tea_cup", "amber_tea", "blue_silk_from_above"],
        foreground_objects=["tea cup, thin amber stream of tea"],
        midground_detail="Min Zhu's perspective looking up at Mei",
        background_depth="Mei backlit by lamplight, blue kimono catching gold"
    ),
    "f_026": FrameEnvironment(
        lighting=FrameLighting(direction="rim", quality="soft", color_temp="warm_amber", motivated_source="lamp_rim_light_on_falling_hair", shadow_behavior="hair_shadow_cascading"),
        atmosphere=FrameAtmosphere(particles="jasmine_scent_crossing", ambient_motion="hair_cascading_in_stages_slow", temperature_feel="warm_intimate"),
        materials_present=["blue_silk_ribbon", "dark_hair", "blue_silk_kimono", "skin"],
        foreground_objects=["blue ribbon sliding free, hair cascading — dark curtain"],
        midground_detail="Mei's body pressing against Min Zhu's shoulder and ear",
        background_depth="chamber in soft blur"
    ),
    "f_027": FrameEnvironment(
        lighting=base_lighting, atmosphere=base_atmosphere,
        materials_present=base_materials + ["loose_dark_hair"],
        foreground_objects=["Mei's hand reaching into stone bowl"],
        midground_detail="Mei settled, hair now loose around shoulders",
        background_depth="Go table, Min Zhu across"
    ),
    "f_028": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="soft", color_temp="deep_red_gold", motivated_source="fantasy_warm_haze", shadow_behavior="soft_dream_shadows"),
        atmosphere=FrameAtmosphere(particles="warm_haze_at_frame_edges", ambient_motion="slow_dreamlike", temperature_feel="warm_sensual"),
        materials_present=["red_silk_bedding", "blue_kimono_parting", "skin", "dark_hair_on_crimson_pillow"],
        foreground_objects=["hands on shoulders, kimono parting"],
        midground_detail="red silk bedding, hair spreading like ink on crimson",
        background_depth="warm red haze, dissolving edges"
    ),
    "f_029": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="flickering", color_temp="warm_yellow_SNAP", motivated_source="oil_lamps_reality_restored", shadow_behavior="sharp_contrast_after_fantasy"),
        atmosphere=FrameAtmosphere(ambient_motion="street_murmur_returning_building_creak", temperature_feel="warm_sharp"),
        materials_present=["go_board", "black_stone_decisive", "polished_wood"],
        foreground_objects=["black stone at intersection — the killing move"],
        midground_detail="Go board: white formations severed",
        background_depth="Min Zhu blinking, refocusing"
    ),
    "f_030": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_amber", motivated_source="oil_lamp", shadow_behavior="shadows_deepening_on_defeat"),
        atmosphere=FrameAtmosphere(ambient_motion="silence_the_loudest_sound", temperature_feel="warm"),
        materials_present=["go_board_endgame", "white_stones_dead", "silver_beard"],
        foreground_objects=["Min Zhu's face ECU, jaw working"],
        midground_detail="hand hovering over stones, setting down",
        background_depth="board showing dead territory"
    ),
    "f_031": FrameEnvironment(
        lighting=base_lighting, atmosphere=base_atmosphere,
        materials_present=base_materials + ["endgame_stones"],
        foreground_objects=["stones exchanging rapidly — click click"],
        midground_detail="two players, endgame exchange",
        background_depth="chamber, oil lamps steady"
    ),
    "f_032": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_amber", motivated_source="oil_lamp", shadow_behavior="pouch_shadow_sliding_on_polished_wood"),
        atmosphere=FrameAtmosphere(ambient_motion="pouch_scraping_softly_on_wood", temperature_feel="warm"),
        materials_present=["polished_mahogany_surface", "cloth_coin_pouch", "skin_of_hand"],
        foreground_objects=["coin pouch sliding across table surface"],
        midground_detail="Mei's hand pushing, then pulling back to her face",
        background_depth="Min Zhu standing"
    ),
    "f_033": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="flickering", color_temp="warm_amber", motivated_source="lamps_behind_mei_pov", shadow_behavior="min_zhu_silhouette_in_doorway"),
        atmosphere=FrameAtmosphere(ambient_motion="footsteps_slower_than_entering", temperature_feel="warm"),
        materials_present=["wooden_doorframe", "plum_silk_receding", "corridor_beyond"],
        foreground_objects=["Min Zhu's back in doorway"],
        midground_detail="door frame, his hand resting on it",
        background_depth="corridor darkness beyond"
    ),
    "f_034": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_amber", motivated_source="oil_lamp", shadow_behavior="shadow_on_silk_screen_moving"),
        atmosphere=FrameAtmosphere(ambient_motion="lamplight_flickering_silk_screen_shadow_shifting", temperature_feel="warm"),
        materials_present=["polished_mahogany_edge", "loose_dark_hair", "blue_silk"],
        foreground_objects=["Mei's face — composure breaking"],
        midground_detail="table edge gripped, knuckles white",
        background_depth="silk screen, flickering shadow"
    ),
    "f_035": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="flickering", color_temp="warm_amber_to_night_blue", motivated_source="lamps_inside_plus_night_through_terrace", shadow_behavior="split_warm_and_cool"),
        atmosphere=FrameAtmosphere(ambient_motion="silk_curtains_undulating_in_night_air", temperature_feel="cool_air_mixing_warm"),
        materials_present=["mahogany_table_surface", "terrace_silk_curtains", "night_sky"],
        foreground_objects=["Mei's forehead on table edge"],
        midground_detail="terrace doors open, curtains moving",
        background_depth="Lin's lantern glowing below in the dark"
    ),
    "f_036": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="soft", color_temp="warm_amber", motivated_source="chamber_lamps_behind", shadow_behavior="mei_silhouette_leaving"),
        atmosphere=FrameAtmosphere(ambient_motion="kimono_flowing_in_motion", temperature_feel="warm_to_cool"),
        materials_present=["go_board_final", "wooden_corridor", "bare_feet_on_wood"],
        foreground_objects=["Go board — final constellation of stones"],
        midground_detail="Mei's unsteady legs, bare feet",
        background_depth="doorway to corridor"
    ),
}

for fid, env in envs.items():
    graph.frames[fid].environment = env

print(f"  Environments: {len(envs)} frames")

# ═══════════════════════════════════════════════════════════════════════════════
# FRAME COMPOSITIONS — Scene 2
# ═══════════════════════════════════════════════════════════════════════════════

comps = {
    "f_014": FrameComposition(shot="wide", angle="eye_level", lens="24mm T5.6", movement="static", focus="environment", transition="scene_open"),
    "f_015": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="static", focus="character"),
    "f_016": FrameComposition(shot="medium_shot", angle="eye_level", lens="50mm T2.8", movement="static", focus="character", transition="entrance"),
    "f_017": FrameComposition(shot="over_shoulder", angle="eye_level", lens="65mm T2.5", movement="static", focus="character", grouping="two_shot_across_table"),
    "f_018": FrameComposition(shot="close_up", angle="slight_high", lens="85mm T1.8", movement="static", focus="prop"),
    "f_019": FrameComposition(shot="medium_two_shot", angle="eye_level", lens="50mm T2.8", movement="static", focus="character_and_prop", grouping="across_table"),
    "f_020": FrameComposition(shot="extreme_close_up", angle="eye_level", lens="100mm T2.0", movement="subtle_drift", focus="character"),
    "f_021": FrameComposition(shot="medium_two_shot", angle="eye_level", lens="50mm T2.8", movement="static", focus="character"),
    "f_022": FrameComposition(shot="overhead_wide", angle="high", lens="24mm T5.6", movement="static_to_cycling", focus="prop"),
    "f_023": FrameComposition(shot="close_up", angle="eye_level", lens="85mm T1.8", movement="subtle_drift", focus="character"),
    "f_024": FrameComposition(shot="medium_shot", angle="eye_level", lens="50mm T2.8", movement="tracking_follow", focus="character"),
    "f_025": FrameComposition(shot="close_up", angle="low", lens="50mm T2.0", movement="static", focus="character"),
    "f_026": FrameComposition(shot="close_up", angle="eye_level", lens="85mm T1.8", movement="slow_drift", focus="character_and_prop", rule="cinematic_emphasis"),
    "f_027": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="static", focus="character"),
    "f_028": FrameComposition(shot="medium_close_up", angle="low", lens="50mm T2.0", movement="slow_drift", focus="character", rule="fantasy_dreamlike"),
    "f_029": FrameComposition(shot="close_up", angle="eye_level", lens="85mm T1.8", movement="snap_static", focus="prop", transition="hard_cut_fantasy_break"),
    "f_030": FrameComposition(shot="extreme_close_up", angle="eye_level", lens="100mm T2.0", movement="static", focus="character"),
    "f_031": FrameComposition(shot="medium_two_shot", angle="eye_level", lens="50mm T2.8", movement="static", focus="character"),
    "f_032": FrameComposition(shot="close_up_to_medium", angle="eye_level", lens="85mm T1.8", movement="slow_pull_back", focus="character_and_prop"),
    "f_033": FrameComposition(shot="wide", angle="eye_level", lens="35mm T4.0", movement="static", focus="character", rule="departure_framing"),
    "f_034": FrameComposition(shot="close_up", angle="eye_level", lens="85mm T1.8", movement="static_hold", focus="character"),
    "f_035": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="subtle_push", focus="character"),
    "f_036": FrameComposition(shot="medium_shot", angle="eye_level", lens="50mm T2.8", movement="tracking_follow", focus="character", transition="scene_bridge"),
}

for fid, comp in comps.items():
    graph.frames[fid].composition = comp

arcs = {
    "f_014": ("static", "establishment"), "f_015": ("rising", "weight"),
    "f_016": ("rising", "action"), "f_017": ("rising", "dialogue"),
    "f_018": ("rising", "dialogue"), "f_019": ("peak", "dialogue"),
    "f_020": ("rising", "reaction"), "f_021": ("rising", "action"),
    "f_022": ("static", "action"), "f_023": ("rising", "weight"),
    "f_024": ("rising", "action"), "f_025": ("rising", "action"),
    "f_026": ("peak", "action"), "f_027": ("falling", "action"),
    "f_028": ("rising", "weight"), "f_029": ("peak", "action"),
    "f_030": ("falling", "reaction"), "f_031": ("falling", "dialogue"),
    "f_032": ("static", "action"), "f_033": ("falling", "dialogue"),
    "f_034": ("release", "reaction"), "f_035": ("rising", "weight"),
    "f_036": ("rising", "motion"),
}

for fid, (arc, flow) in arcs.items():
    graph.frames[fid].emotional_arc = EmotionalArc(arc)
    graph.frames[fid].visual_flow_element = flow

print(f"  Compositions: {len(comps)} frames")
print(f"  Scene 2 COMPLETE: {len(frames)} frames, {len(dialogue_data)} dialogue lines")
