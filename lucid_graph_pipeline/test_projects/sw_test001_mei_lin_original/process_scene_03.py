# process_scene_03.py — Scene 3: The Letter and the Door
# Frames f_037 through f_053, Dialogue d_012 through d_017
# graph, api, schema, all types and functions are pre-loaded

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()

def prov(text, conf=1.0):
    return {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf, "created_at": now}

SID = "scene_03"

# ═══════════════════════════════════════════════════════════════════════════════
# FRAMES — Scene 3
# ═══════════════════════════════════════════════════════════════════════════════

frames = [
    # f_037 — Establishing: Lin's flower shop at night
    {
        "frame_id": "f_037", "scene_id": SID, "sequence_index": 37,
        "formula_tag": "F07",
        "narrative_beat": "Lin's flower shop at night — door closed. Single brass-frame lantern on worktable throws warm gold circle on scarred wood. Beyond the circle, soft shadow: clay pots of orchids on shelves, hanging baskets of dried lavender, pruning shears and twine arranged with unconscious neatness. Peonies by the door have closed — petals folded like hands in prayer. Orchid catches lantern light, petals translucent, veined with violet. Air: damp earth, cut stems, sleeping flowers.",
        "source_text": "The shop is closed but not dark. A single lantern sits on Lin's worktable — a brass frame with glass panes, its flame steady, throwing a circle of warm gold across the scarred wooden surface. The peonies by the front door have closed for the night — their petals folded inward like hands in prayer.",
        "location_id": "loc_004_flower_shop",
        "previous_frame_id": "f_036",
        "continuity_chain": False,
    },
    # f_038 — Lin at worktable with unfolded letter
    {
        "frame_id": "f_038", "scene_id": SID, "sequence_index": 38,
        "formula_tag": "F01",
        "narrative_beat": "Lin at worktable, still in work clothes — cotton shirt soil-stained at cuffs, leather apron removed. Hands scrubbed but dark at nail beds rest on either side of unfolded paper. Red wax seal broken, fragments scattered like petals from a dying bloom. He stares at precise calligraphy. Picks letter up, holds it closer to lantern — paper glows amber at edges.",
        "source_text": "Lin sits at the worktable. He is still in his work clothes — the leather apron removed but the cotton shirt beneath stained with soil at the cuffs. His hands, scrubbed but still dark at the nail beds, rest on either side of an unfolded piece of paper. The letter. Its red wax seal is broken, the fragments scattered on the table like petals from a dying bloom.",
        "location_id": "loc_004_flower_shop",
        "continuity_chain": True,
    },
    # f_039 — Lin reads: "I have seen you every day..."
    {
        "frame_id": "f_039", "scene_id": SID, "sequence_index": 39,
        "formula_tag": "F04",
        "narrative_beat": "ECU on Lin's face — lantern light warm on one side, shadow on the other. He reads aloud, voice quiet and careful: 'I have seen you every day...' He pauses. Brow creases. Looks up — not at anything, the way a person looks up when a sentence lands somewhere unexpected inside them. Then continues: '...and yet I know you have never seen me.'",
        "source_text": "I have seen you every day... He pauses. His brow creases. He looks up — not at anything, but the way a person looks up when a sentence has landed somewhere unexpected inside them. ...and yet I know you have never seen me.",
        "location_id": "loc_004_flower_shop",
        "is_dialogue": True,
        "continuity_chain": True,
    },
    # f_040 — INTERCUT: Letter VO + game visual — ribbon/hair/tea seduction
    {
        "frame_id": "f_040", "scene_id": SID, "sequence_index": 40,
        "formula_tag": "F13",
        "narrative_beat": "INTERCUT — PARALLEL TIMELINE. Lin's voice carries as V.O.: 'I have watched you love your flowers in every way, and I have come to know my love through you.' IMAGE: Flashback to Mei's chamber — Mei standing behind Min Zhu, ribbon sliding free, hair cascading over shoulder in dark curtain swinging close to merchant's face. Tea pouring in thin amber stream. Her body pressing against his shoulder. Scent crossing his face like a ghost.",
        "source_text": "I have watched you love your flowers in every way, and I have come to know my love through you. INTERCUT IMAGE: Mei standing behind Min Zhu. The ribbon sliding free. Her hair cascading. The tea pouring in its thin amber stream. Her body pressing against his shoulder.",
        "location_id": "loc_003_chamber",
        "is_dialogue": True,
        "continuity_chain": False,
    },
    # f_041 — Back to Lin reading, hand curling around table edge
    {
        "frame_id": "f_041", "scene_id": SID, "sequence_index": 41,
        "formula_tag": "F04",
        "narrative_beat": "Cut back to Lin's shop. He reads on, free hand drifting to table edge, fingers curling around the wood. Voice growing warmer, more invested. Medium close-up — letter lowering slightly as his eyes lose focus. 'I do not know what my future brings to me... or if you will ever meet me.' A slight tremor entering his voice.",
        "source_text": "CUT BACK TO: Lin's shop. He reads on. His free hand has drifted to the edge of the table, fingers curling around the wood. I do not know what my future brings to me... or if you will ever meet me.",
        "location_id": "loc_004_flower_shop",
        "is_dialogue": True,
        "continuity_chain": False,
    },
    # f_042 — INTERCUT: decisive stone, Min Zhu's face, hands flatten
    {
        "frame_id": "f_042", "scene_id": SID, "sequence_index": 42,
        "formula_tag": "F13",
        "narrative_beat": "INTERCUT IMAGE: The decisive stone — Mei's hand placing it. CLICK — sharp and final. Min Zhu's face transforming — realization spreading like a crack through porcelain. His hands going flat on the table. The game turning in a single move.",
        "source_text": "INTERCUT IMAGE: The decisive stone. Mei's hand placing it — click — the sound sharp and final. Min Zhu's face transforming. His eyes tracing the board. The realization spreading across his features like a crack through porcelain. His hands going flat on the table.",
        "location_id": "loc_003_chamber",
        "continuity_chain": False,
    },
    # f_043 — Lin stopped reading, hand to chest — "But I cannot wait..."
    {
        "frame_id": "f_043", "scene_id": SID, "sequence_index": 43,
        "formula_tag": "F04",
        "narrative_beat": "ECU on Lin — lantern flame reflected in moisture gathering in his eyes. He has stopped reading momentarily. Chest rises and falls with a breath deeper than before. Something blooming behind his eyes — not understanding yet, but the ache that precedes it. His hand rises to his chest, presses flat against sternum. Then reads: 'But I cannot wait to have my chance for you to see me.'",
        "source_text": "His chest rises and falls — a breath deeper than the ones before it. His eyes are bright. Something has begun to bloom behind them — not understanding, not yet, but the ache that precedes understanding. His hand rises to his chest. Presses flat against his sternum. But I cannot wait to have my chance for you to see me.",
        "location_id": "loc_004_flower_shop",
        "is_dialogue": True,
        "continuity_chain": False,
    },
    # f_044 — INTERCUT: coin pouch sliding, Min Zhu bowing, door shut, Mei trembling
    {
        "frame_id": "f_044", "scene_id": SID, "sequence_index": 44,
        "formula_tag": "F13",
        "narrative_beat": "INTERCUT IMAGE: Mei sliding coin pouch across table. Min Zhu's hand closing around it. His bow — player to player. His retreat through the doorway. Door sliding shut. Then: Mei alone — composure breaking. Forehead pressed to table. The trembling.",
        "source_text": "INTERCUT IMAGE: Mei sliding the coin pouch across the table. Min Zhu's hand closing around it. His bow. His retreat. The door sliding shut. Then Mei — alone — her composure breaking. Her forehead pressed to the table. The trembling.",
        "location_id": "loc_003_chamber",
        "continuity_chain": False,
    },
    # f_045 — Lin reads final passage — whispered, reverent — "From the terrace... Mei."
    {
        "frame_id": "f_045", "scene_id": SID, "sequence_index": 45,
        "formula_tag": "F04",
        "narrative_beat": "Close-up slowly pulling back to medium as Lin lifts eyes from page. Voice barely above a whisper, words moving through him like water through cloth. 'I ask that you accept me... and treat me like your flowers every day... and teach me how you love. Know I will give everything I have for that opportunity. From the terrace over your shop — Mei.' His voice breaks on the name. He lowers the letter. Looks up slowly, deliberately — toward the ceiling. Toward the floor above. Toward a terrace he has walked beneath a thousand times and never once looked up at. Lips part. Silent: Mei.",
        "source_text": "I ask that you accept me... and treat me like your flowers every day... and teach me how you love. Know I will give everything I have for that opportunity. From the terrace over your shop — Mei. The name hangs in the air. Lin lowers the letter. He looks up — slowly, deliberately — toward the ceiling.",
        "location_id": "loc_004_flower_shop",
        "is_dialogue": True,
        "continuity_chain": False,
    },
    # f_046 — The dirt road establishing shot
    {
        "frame_id": "f_046", "scene_id": SID, "sequence_index": 46,
        "formula_tag": "F07",
        "narrative_beat": "The pressed dirt road at evening. Narrow, empty. Paper lanterns strung between buildings cast pools of warm orange on packed earth — circles of glow separated by blue dark. Evening air: cooking fires from distant kitchens, last incense from the temple. A sound — bare feet on packed dirt. Fast. Getting closer.",
        "source_text": "The street is narrow and empty. Paper lanterns strung between the buildings cast pools of warm orange light on the packed earth — circles of glow separated by stretches of blue dark. A sound — bare feet on packed dirt. Fast. Getting closer.",
        "location_id": "loc_005_dirt_road",
        "continuity_chain": False,
    },
    # f_047 — Mei runs — tracking shot, barefoot, wild
    {
        "frame_id": "f_047", "scene_id": SID, "sequence_index": 47,
        "formula_tag": "F10",
        "narrative_beat": "Tracking shot at waist height alongside Mei running. Barefoot, soles kicking up dust clouds hanging in lantern light like ghosts. Blue kimono flows behind, hem darkened with dirt. Hair — loose since the ribbon — streams in wild dark threads caught by wind. Her face: terror, joy, the reckless wide-eyed expression of a woman who has wagered her life and won and runs toward the only thing she has ever truly wanted. Lips parted, sharp visible breaths in cool air. Passing through pools of light — golden, then shadow, then light. Each pool a heartbeat.",
        "source_text": "Mei runs. The camera tracks alongside her at waist height. She is barefoot, the soles of her feet kicking up small clouds of dust that hang in the lantern light behind her like ghosts. Her blue kimono flows behind her, its hem already darkened with dirt. Her hair streams behind her in wild dark threads. Her face is a landscape of everything at once. Terror. Joy.",
        "location_id": "loc_005_dirt_road",
        "continuity_chain": True,
    },
    # f_048 — Mei arrives at flower shop door, catches breath
    {
        "frame_id": "f_048", "scene_id": SID, "sequence_index": 48,
        "formula_tag": "F01",
        "narrative_beat": "Mei slows — run to jog to walk to stillness before the flower shop door. Chest heaving. Hair across face in wild tangles. Dust on kimono hem. Bare toes curling against cold packed earth. She pushes hair from face with one hand. Other hand trembles at her side. Looks at the door — rough wood, iron ring handle, crack of warm light at threshold. Everything she has ever done has brought her here.",
        "source_text": "Mei slows. Her run becomes a jog, then a walk, then stillness. She stands before the door, her chest heaving, her hair across her face in wild tangles. Dust clings to the hem of her kimono. Her bare toes curl against the cold packed earth.",
        "location_id": "loc_005_dirt_road",
        "continuity_chain": True,
    },
    # f_049 — Three knocks
    {
        "frame_id": "f_049", "scene_id": SID, "sequence_index": 49,
        "formula_tag": "F18",
        "narrative_beat": "Cinematic emphasis: She raises her fist. KNOCK — sharp against wood. KNOCK — louder, knuckles white. KNOCK — deliberate. Final. Each knock distinct, each carries the weight of every decision.",
        "source_text": "She raises her fist. KNOCK. The sound is sharp against the wood. KNOCK. Louder. Her knuckles white. KNOCK. Deliberate. Final.",
        "location_id": "loc_005_dirt_road",
        "continuity_chain": True,
    },
    # f_050 — Inside: Lin startles, letter slips, stares at door
    {
        "frame_id": "f_050", "scene_id": SID, "sequence_index": 50,
        "formula_tag": "F01",
        "narrative_beat": "Inside the shop: Lin startles. Letter slips from his fingers — flutters to table, face up, characters catching lamplight. He stares at the door. Hand grips worktable edge. Stands — stool scraping stone floor, too loud in the quiet. The orchid petals tremble from his footstep vibrations.",
        "source_text": "Inside, Lin startles. The letter slips from his fingers — it flutters and lands on the table, face up, the characters catching lamplight. He stares at the door. He stands. The stool scrapes against the stone floor.",
        "location_id": "loc_004_flower_shop",
        "continuity_chain": False,
    },
    # f_051 — Lin crosses shop — past orchids, peonies, shears, twine
    {
        "frame_id": "f_051", "scene_id": SID, "sequence_index": 51,
        "formula_tag": "F10",
        "narrative_beat": "Lin crosses the room — past orchids trembling on their shelf, past clay pots of closed peonies, past pruning shears on their hook, coil of twine, watering can with long brass spout. Every object he passes is evidence of the man he is — touched with care, patience, love. Arranged along the path between his table and his door. His hand finds the iron ring. Cool metal against palm.",
        "source_text": "He crosses the room — past the shelf of orchids, their petals trembling from the vibration of his footsteps. Past the clay pots of peonies, closed and waiting. Past the pruning shears hung on their hook, the coil of twine, the watering can with its long brass spout. His hand finds the iron ring.",
        "location_id": "loc_004_flower_shop",
        "continuity_chain": True,
    },
    # f_052 — Door opens: the most beautiful woman he has ever seen
    {
        "frame_id": "f_052", "scene_id": SID, "sequence_index": 52,
        "formula_tag": "F18",
        "narrative_beat": "He pulls. Door opens inward, carrying cool evening air — dust, cooking smoke, sweetness of his own flowers outside. Lantern light spills forward through opening in a long golden wedge across threshold into night. She stands there. The most beautiful woman he has ever seen. Barefoot on packed dirt. Blue kimono darkened with dust and the ghost of the road. Hair wild, blown across face, dark strands catching lantern light like threads of black silk caught in honey. Eyes bright — not tears, something fiercer: hope stripped to its bones. She looks up at him. And she smiles. Not a courtesan's smile — not practiced, not measured. Crooked, trembling, full. Breaking across her face the way dawn breaks across water.",
        "source_text": "He pulls. The door opens inward. She stands there. The most beautiful woman he has ever seen. Barefoot on the packed dirt. Her hair — dark, wild, blown across her face by the evening wind in strands that catch the lantern light like threads of black silk caught in honey. She looks up at him. And she smiles. It is the smile of a woman who has nothing left to perform.",
        "location_id": "loc_004_flower_shop",
        "continuity_chain": True,
    },
    # f_053 — HOLD: the doorway, the threshold, the beginning
    {
        "frame_id": "f_053", "scene_id": SID, "sequence_index": 53,
        "formula_tag": "F07",
        "narrative_beat": "WIDE SHOT from inside the shop: Lin in foreground, back to camera, door frame surrounding him. Mei in the doorway, framed by the night, lit by the lantern. Flowers on either side of the door. His hand on the door. Behind him: shop, flowers, tools, careful quiet life. Behind her: the night, the road, the dust, the brothel she will never return to. Between them: the doorway, the width of a single step. The lantern flame leans toward the open door, as if even the light is reaching for her. HOLD. Five seconds. Six. The most beautiful frame in the film. FADE TO BLACK.",
        "source_text": "The camera holds. WIDE SHOT from inside the shop — Lin in the foreground, his back to us, the door frame surrounding him. Mei in the doorway, framed by the night, lit by the lantern. The flowers on either side of the door. The frame holds. Five seconds. Six. The lantern flame leans toward the open door, as if even the light is reaching for her. FADE TO BLACK.",
        "location_id": "loc_004_flower_shop",
        "continuity_chain": True,
    },
]

# Wire frame links
for i, f in enumerate(frames):
    if i > 0:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
    elif f["frame_id"] == "f_037":
        f["previous_frame_id"] = "f_036"
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]
    upsert_node(graph, "frame", f, prov(f["source_text"][:120]))

# Link Scene 2 end to Scene 3 start
if "f_036" in graph.frames:
    graph.frames["f_036"].next_frame_id = "f_037"

# Update scene
scene = graph.scenes["scene_03"]
scene.frame_ids = [f["frame_id"] for f in frames]
scene.frame_count = len(frames)

print(f"  Scene 3: {len(frames)} frames created")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE — Scene 3 (Lin reading the letter aloud in fragments)
# ═══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    {
        "dialogue_id": "d_012", "scene_id": SID, "order": 12,
        "speaker": "Lin", "cast_id": "cast_002_lin",
        "start_frame": "f_039", "end_frame": "f_039", "primary_visual_frame": "f_039",
        "line": "[quiet, careful, reading aloud something he does not yet understand | ENV: indoor, intimate, quiet] I have seen you every day... and yet I know you have never seen me.",
        "raw_line": "I have seen you every day... and yet I know you have never seen me.",
        "performance_direction": "quiet, careful, reading aloud something he does not yet understand",
        "env_tags": "indoor, intimate, quiet",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_013", "scene_id": SID, "order": 13,
        "speaker": "Lin", "cast_id": "cast_002_lin",
        "start_frame": "f_040", "end_frame": "f_040", "primary_visual_frame": "f_041",
        "reaction_frame_ids": ["f_040"],
        "line": "[voice growing warmer, more invested — V.O. over intercut | ENV: indoor, intimate, quiet] I have watched you love your flowers in every way, and I have come to know my love through you.",
        "raw_line": "I have watched you love your flowers in every way, and I have come to know my love through you.",
        "performance_direction": "voice growing warmer, more invested — V.O. over intercut",
        "env_tags": "indoor, intimate, quiet",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_014", "scene_id": SID, "order": 14,
        "speaker": "Lin", "cast_id": "cast_002_lin",
        "start_frame": "f_041", "end_frame": "f_042", "primary_visual_frame": "f_041",
        "reaction_frame_ids": ["f_042"],
        "line": "[slight tremor entering voice, eyes losing focus | ENV: indoor, intimate, quiet] I do not know what my future brings to me... or if you will ever meet me.",
        "raw_line": "I do not know what my future brings to me... or if you will ever meet me.",
        "performance_direction": "slight tremor entering voice, eyes losing focus",
        "env_tags": "indoor, intimate, quiet",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_015", "scene_id": SID, "order": 15,
        "speaker": "Lin", "cast_id": "cast_002_lin",
        "start_frame": "f_043", "end_frame": "f_044", "primary_visual_frame": "f_043",
        "reaction_frame_ids": ["f_044"],
        "line": "[voice catching, lantern flame in wet eyes | ENV: indoor, intimate, whisper] But I cannot wait to have my chance for you to see me.",
        "raw_line": "But I cannot wait to have my chance for you to see me.",
        "performance_direction": "voice catching, lantern flame in wet eyes",
        "env_tags": "indoor, intimate, whisper",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper",
    },
    {
        "dialogue_id": "d_016", "scene_id": SID, "order": 16,
        "speaker": "Lin", "cast_id": "cast_002_lin",
        "start_frame": "f_045", "end_frame": "f_045", "primary_visual_frame": "f_045",
        "line": "[whispering, reverent, voice breaks on the name | ENV: indoor, intimate, whisper] I ask that you accept me... and treat me like your flowers every day... and teach me how you love. Know I will give everything I have for that opportunity. From the terrace over your shop — Mei.",
        "raw_line": "I ask that you accept me... and treat me like your flowers every day... and teach me how you love. Know I will give everything I have for that opportunity. From the terrace over your shop — Mei.",
        "performance_direction": "whispering, reverent, voice breaks on the name",
        "env_tags": "indoor, intimate, whisper",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper",
    },
]

for d in dialogue_data:
    upsert_node(graph, "dialogue", d, prov(d["raw_line"][:80]))
    print(f"  Dialogue {d['dialogue_id']}: {d['speaker']} — '{d['raw_line'][:40]}...'")

# Link dialogue to frames
graph.frames["f_039"].dialogue_ids = ["d_012"]
graph.frames["f_040"].dialogue_ids = ["d_013"]
graph.frames["f_041"].dialogue_ids = ["d_013", "d_014"]
graph.frames["f_042"].dialogue_ids = ["d_014"]
graph.frames["f_043"].dialogue_ids = ["d_015"]
graph.frames["f_044"].dialogue_ids = ["d_015"]
graph.frames["f_045"].dialogue_ids = ["d_016"]

# ═══════════════════════════════════════════════════════════════════════════════
# CAST FRAME STATES — Scene 3
# ═══════════════════════════════════════════════════════════════════════════════

# Lin states — Scene 3
lin_s3 = [
    ("f_037", {"frame_role": "background", "posture": "sitting", "emotion": "unseen — establishing", "spatial_position": "implied_at_table", "clothing_state": "base"}),
    ("f_038", {"frame_role": "subject", "posture": "sitting", "emotion": "curious, gentle — does not know what to expect", "emotion_intensity": 0.5, "spatial_position": "center_frame", "facing_direction": "downward_at_letter", "action": "sits at worktable, picks up letter, holds to lantern light", "props_held": ["prop_002_letter"], "props_interacted": ["prop_002_letter"]}),
    ("f_039", {"frame_role": "subject", "posture": "sitting", "emotion": "quiet wonder — sentence landing unexpectedly inside him", "emotion_intensity": 0.6, "spatial_position": "center_frame", "facing_direction": "toward_camera", "eye_direction": "upward_unfocused", "action": "reads aloud, pauses, brow creases, looks up"}),
    ("f_041", {"frame_role": "subject", "posture": "sitting", "emotion": "growing warmth, tremor of feeling", "emotion_intensity": 0.7, "spatial_position": "center_frame", "facing_direction": "downward_at_letter", "action": "reads on, hand drifts to table edge, fingers curl around wood"}),
    ("f_043", {"frame_role": "subject", "posture": "sitting", "emotion": "the ache that precedes understanding — eyes bright", "emotion_intensity": 0.85, "spatial_position": "center_frame", "facing_direction": "toward_camera", "eye_direction": "upward", "action": "hand rises to chest, presses flat against sternum, reads with catching voice"}),
    ("f_045", {"frame_role": "subject", "posture": "sitting", "emotion": "whispering reverence — voice breaks on her name", "emotion_intensity": 0.95, "spatial_position": "center_frame", "facing_direction": "toward_camera", "eye_direction": "upward_toward_ceiling_toward_terrace", "action": "whispers final words, lowers letter, looks up toward ceiling/terrace, lips form silent 'Mei'", "props_held": ["prop_002_letter"]}),
    ("f_050", {"frame_role": "subject", "posture": "sitting", "emotion": "startled wonder", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "startles at knock, letter slips to table, stares at door, grips table, stands — stool scraping"}),
    ("f_051", {"frame_role": "subject", "posture": "walking", "emotion": "approaching unknown — hope mixed with disbelief", "emotion_intensity": 0.85, "spatial_position": "moving_toward_door", "facing_direction": "toward_door", "action": "crosses shop past orchids, peonies, shears, twine — every object evidence of who he is. Hand finds iron ring."}),
    ("f_052", {"frame_role": "subject", "posture": "standing", "emotion": "awestruck — the particular disbelief of a man who opens a door and finds the world changed", "emotion_intensity": 1.0, "spatial_position": "doorway", "facing_direction": "toward_mei", "eye_direction": "at_mei", "action": "pulls door open, evening air rushes in, sees her — lips part, eyes wide"}),
    ("f_053", {"frame_role": "subject", "posture": "standing", "emotion": "stunned, awed — world changed", "emotion_intensity": 1.0, "spatial_position": "foreground_doorway", "facing_direction": "toward_mei", "action": "stands in doorway, hand on door, half gold half night on his face"}),
]

prev_lin = "f_013"  # Last Lin state from Scene 1
for fid, mut in lin_s3:
    propagate_cast_state(graph, "cast_002_lin", prev_lin, fid, mut)
    prev_lin = fid

# Mei states — Scene 3 (continues from f_036)
mei_s3 = [
    ("f_040", {"frame_role": "subject", "posture": "standing", "emotion": "flashback — calculated seduction replayed", "emotion_intensity": 0.9, "spatial_position": "center_frame", "facing_direction": "downward_over_shoulder", "hair_state": "loose_cascading", "action": "INTERCUT flashback: ribbon sliding free, hair cascading, tea pouring, body pressing against Min Zhu"}),
    ("f_044", {"frame_role": "subject", "posture": "kneeling", "emotion": "flashback — composure breaking, trembling", "emotion_intensity": 1.0, "spatial_position": "center_frame", "hair_state": "loose_wild", "action": "INTERCUT flashback: pouch sliding, Min Zhu exiting, alone, forehead on table, trembling"}),
    ("f_047", {"frame_role": "subject", "posture": "running", "emotion": "terror, joy, reckless hope — everything at once", "emotion_intensity": 1.0, "spatial_position": "center_frame_moving", "facing_direction": "toward_camera_three_quarter", "hair_state": "loose_streaming_wild", "clothing_state": "base", "action": "runs barefoot, dust kicking up, kimono flowing, hair streaming, face wild with hope and terror, sharp breaths visible in cool air"}),
    ("f_048", {"frame_role": "subject", "posture": "standing", "emotion": "catching breath — everything she has brought her here", "emotion_intensity": 0.9, "spatial_position": "center_frame", "facing_direction": "toward_door", "hair_state": "wild_tangles_across_face", "action": "slows to stillness, chest heaving, pushes hair from face, other hand trembles, toes curl on cold earth"}),
    ("f_049", {"frame_role": "subject", "posture": "standing", "emotion": "deliberate finality — every knock carries the weight of decision", "emotion_intensity": 0.95, "spatial_position": "center_frame_at_door", "facing_direction": "toward_door", "action": "raises fist, three knocks — each sharp, deliberate, final, knuckles white"}),
    ("f_052", {"frame_role": "subject", "posture": "standing", "emotion": "hope stripped to its bones — then the smile breaks across her face like dawn across water", "emotion_intensity": 1.0, "spatial_position": "doorway_exterior", "facing_direction": "toward_lin", "eye_direction": "upward_at_lin", "hair_state": "wild_wind_blown_lantern_catching_strands", "action": "stands barefoot, dusty kimono, wild hair catching lantern light like black silk in honey — looks up, smiles — crooked, trembling, full, not practiced, not measured"}),
    ("f_053", {"frame_role": "subject", "posture": "standing", "emotion": "radiant — everything given, nothing left to perform", "emotion_intensity": 1.0, "spatial_position": "doorway_exterior", "facing_direction": "toward_lin", "action": "framed by night, lit by lantern — the most beautiful frame in the film"}),
]

prev_mei = "f_036"
for fid, mut in mei_s3:
    propagate_cast_state(graph, "cast_001_mei", prev_mei, fid, mut)
    prev_mei = fid

# Wire cast states to frames
for f in frames:
    fid = f["frame_id"]
    frame_obj = graph.frames[fid]
    frame_cast_states = [cs for cs in graph.cast_frame_states.values() if cs.frame_id == fid]
    frame_obj.cast_states = frame_cast_states

print(f"  Cast states wired for Scene 3")

# ═══════════════════════════════════════════════════════════════════════════════
# PROP FRAME STATES — Scene 3
# ═══════════════════════════════════════════════════════════════════════════════

# Letter — unfolded, read, dropped
upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_002_letter", "frame_id": "f_038",
    "condition": "opened", "condition_detail": "Unfolded, red wax seal broken, fragments on table",
    "holder_cast_id": "cast_002_lin", "spatial_position": "on_worktable_then_in_hands",
    "visibility": "visible", "frame_role": "active_focal",
}, prov("His hands rest on either side of an unfolded piece of paper. The letter."))

for fid in ["f_039", "f_041", "f_043"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_002_letter", "frame_id": fid,
        "condition": "opened", "holder_cast_id": "cast_002_lin", "spatial_position": "in_hands",
        "visibility": "visible", "frame_role": "active_held",
    }, prov("He reads aloud, holding letter to lantern light"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_002_letter", "frame_id": "f_045",
    "condition": "opened", "holder_cast_id": "cast_002_lin", "spatial_position": "in_hands_lowering",
    "visibility": "visible", "frame_role": "active_focal",
}, prov("He lowers the letter. He looks up toward the ceiling."))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_002_letter", "frame_id": "f_050",
    "condition": "opened", "condition_detail": "Slipped from fingers, face up on table",
    "holder_cast_id": None, "spatial_position": "on_table_face_up",
    "visibility": "visible", "frame_role": "passive_present",
}, prov("The letter slips from his fingers — flutters and lands on the table, face up"))

# Lin's lantern
for fid in ["f_037", "f_038", "f_039", "f_041", "f_043", "f_045", "f_050", "f_051"]:
    upsert_frame_state(graph, "prop_frame_state", {
        "prop_id": "prop_007_lantern_lin", "frame_id": fid,
        "condition": "lit", "spatial_position": "on_worktable",
        "visibility": "visible", "frame_role": "passive_present",
    }, prov("A single lantern sits on Lin's worktable — brass frame, steady flame"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_007_lantern_lin", "frame_id": "f_052",
    "condition": "lit", "condition_detail": "Light spills through door opening in golden wedge",
    "spatial_position": "on_worktable_casting_through_door",
    "visibility": "visible", "frame_role": "active_focal",
}, prov("The lantern light from inside spills forward through the opening, casting a long golden wedge"))

upsert_frame_state(graph, "prop_frame_state", {
    "prop_id": "prop_007_lantern_lin", "frame_id": "f_053",
    "condition": "lit", "condition_detail": "Flame leans toward open door, reaching for her",
    "spatial_position": "on_worktable",
    "visibility": "visible", "frame_role": "active_focal",
}, prov("The lantern flame leans toward the open door, as if even the light is reaching for her"))

# Wire prop states
for f in frames:
    fid = f["frame_id"]
    frame_obj = graph.frames[fid]
    frame_obj.prop_states = [ps for ps in graph.prop_frame_states.values() if ps.frame_id == fid]

print(f"  Prop states wired for Scene 3")

# ═══════════════════════════════════════════════════════════════════════════════
# FRAME ENVIRONMENTS — Scene 3
# ═══════════════════════════════════════════════════════════════════════════════

shop_lighting = FrameLighting(direction="side_left", quality="flickering", color_temp="warm_gold", motivated_source="brass_lantern_on_worktable", shadow_behavior="circle_of_gold_on_scarred_wood_shadow_beyond")
shop_atmo = FrameAtmosphere(particles="damp_earth_scent", ambient_motion="flame_steady", temperature_feel="warm_enclosed")
shop_mats = ["scarred_wood_worktable", "brass_lantern", "glass_panes", "clay_pots", "orchid_petals", "dried_lavender", "stone_floor"]

# Intercut frames use chamber lighting (recall)
chamber_intercut_lighting = FrameLighting(direction="ambient", quality="flickering", color_temp="warm_amber", motivated_source="oil_lamps_chamber_recall", shadow_behavior="silk_screen_shadows")

envs = {
    "f_037": FrameEnvironment(
        lighting=shop_lighting, atmosphere=shop_atmo,
        materials_present=shop_mats + ["peonies_closed", "woven_baskets"],
        foreground_objects=["brass lantern circle of gold on worktable"],
        midground_detail="shelves of orchids, hanging baskets, pruning tools",
        background_depth="front door closed, peonies folded like hands in prayer"
    ),
    "f_038": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_gold", motivated_source="lantern_on_paper", shadow_behavior="paper_glowing_amber_at_edges"),
        atmosphere=shop_atmo,
        materials_present=shop_mats + ["rice_paper_letter", "red_wax_fragments", "cotton_shirt_soil_cuffs"],
        foreground_objects=["unfolded letter on worktable, red wax seal fragments"],
        midground_detail="Lin's soil-stained hands on either side of letter",
        background_depth="shop interior in soft shadow"
    ),
    "f_039": FrameEnvironment(
        lighting=FrameLighting(direction="split", quality="flickering", color_temp="warm_gold", motivated_source="lantern_one_side", shadow_behavior="half_face_gold_half_shadow"),
        atmosphere=FrameAtmosphere(ambient_motion="stillness_of_reading", temperature_feel="warm"),
        materials_present=["lantern_light", "skin", "letter_paper"],
        foreground_objects=["Lin's face ECU — lantern warm one side, shadow other"],
        midground_detail="letter edge visible",
        background_depth="shop blur"
    ),
    "f_040": FrameEnvironment(
        lighting=chamber_intercut_lighting,
        atmosphere=FrameAtmosphere(particles="jasmine_scent_recalled", ambient_motion="hair_falling_slow_intercut", temperature_feel="warm_remembered"),
        materials_present=["blue_silk", "dark_hair", "amber_tea", "plum_silk_shoulder"],
        foreground_objects=["ribbon sliding free, hair cascading — flashback"],
        midground_detail="Mei behind Min Zhu, tea pouring",
        background_depth="chamber lamplight — memory"
    ),
    "f_041": FrameEnvironment(
        lighting=shop_lighting, atmosphere=shop_atmo,
        materials_present=shop_mats + ["letter_paper"],
        foreground_objects=["Lin's hand curling around table edge"],
        midground_detail="letter lowering, Lin's unfocused eyes",
        background_depth="shop, lantern glow"
    ),
    "f_042": FrameEnvironment(
        lighting=chamber_intercut_lighting,
        atmosphere=FrameAtmosphere(ambient_motion="stone_CLICK_sharp", temperature_feel="warm_sharp"),
        materials_present=["go_board", "black_stone", "white_stones_dead"],
        foreground_objects=["decisive stone placement — CLICK"],
        midground_detail="Min Zhu's face cracking with realization",
        background_depth="chamber, game board"
    ),
    "f_043": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_gold", motivated_source="lantern_reflected_in_wet_eyes", shadow_behavior="warm_moisture_catching_light"),
        atmosphere=FrameAtmosphere(ambient_motion="breath_deepening", temperature_feel="warm"),
        materials_present=["lantern_flame_reflection", "skin", "cotton_shirt"],
        foreground_objects=["Lin's face ECU, lantern flame in wet eyes"],
        midground_detail="hand pressing flat against chest",
        background_depth="shop blur"
    ),
    "f_044": FrameEnvironment(
        lighting=chamber_intercut_lighting,
        atmosphere=FrameAtmosphere(ambient_motion="door_sliding_shut_trembling", temperature_feel="warm_raw"),
        materials_present=["coin_pouch_cloth", "mahogany_table", "blue_silk", "loose_hair"],
        foreground_objects=["coin pouch sliding, Min Zhu's hand closing"],
        midground_detail="Min Zhu bowing, retreating, door shutting",
        background_depth="Mei alone, forehead on table, trembling"
    ),
    "f_045": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_gold", motivated_source="lantern", shadow_behavior="pulling_back_shadow_widening"),
        atmosphere=FrameAtmosphere(ambient_motion="stillness_then_looking_up", temperature_feel="warm"),
        materials_present=["letter_paper", "lantern", "ceiling_wood"],
        foreground_objects=["letter lowering in Lin's hands"],
        midground_detail="Lin's face, eyes lifting from page toward ceiling",
        background_depth="ceiling — toward the terrace above"
    ),
    "f_046": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="soft", color_temp="warm_orange_and_blue", motivated_source="paper_lanterns_strung_between_buildings", shadow_behavior="pools_of_warm_separated_by_blue_dark"),
        atmosphere=FrameAtmosphere(particles="evening_dust", weather="clear", ambient_motion="distant_cooking_fire_smell", temperature_feel="cool_evening"),
        materials_present=["packed_dirt", "paper_lanterns", "building_facades"],
        foreground_objects=["pressed dirt road, empty"],
        midground_detail="paper lanterns casting orange pools",
        background_depth="narrow street between buildings, temple at end"
    ),
    "f_047": FrameEnvironment(
        lighting=FrameLighting(direction="side_raking", quality="dappled", color_temp="warm_orange_alternating_blue", motivated_source="paper_lanterns_passing_through", shadow_behavior="light_shadow_light_shadow_heartbeat_rhythm"),
        atmosphere=FrameAtmosphere(particles="dust_clouds_from_bare_feet_hanging_in_lantern_light", weather="clear", ambient_motion="feet_slapping_dirt_percussive", temperature_feel="cool_sharp_breaths_visible"),
        materials_present=["packed_dirt", "dust", "blue_silk_kimono_flowing", "bare_feet", "wild_dark_hair"],
        foreground_objects=["Mei running — bare feet, dust, flowing kimono"],
        midground_detail="lantern pools of light passing through",
        background_depth="dark street receding behind"
    ),
    "f_048": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_gold", motivated_source="flower_shop_lantern_through_shutters", shadow_behavior="warm_glow_on_door_surface"),
        atmosphere=FrameAtmosphere(particles="settling_dust", ambient_motion="heaving_breath_slowing", temperature_feel="cool_cold_earth_under_feet"),
        materials_present=["rough_wood_door", "iron_ring_handle", "packed_dirt", "dust_on_kimono", "hanging_orchid_silhouettes"],
        foreground_objects=["Mei before the door — hair wild, chest heaving"],
        midground_detail="rough wood door, crack of light at threshold",
        background_depth="dark street behind, lantern glow"
    ),
    "f_049": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_gold", motivated_source="light_through_door_crack", shadow_behavior="fist_shadow_on_wood"),
        atmosphere=FrameAtmosphere(ambient_motion="KNOCK_vibration", temperature_feel="cool"),
        materials_present=["rough_wood_door", "knuckles", "iron_ring"],
        foreground_objects=["Mei's fist against door — three knocks"],
        midground_detail="door surface, iron ring",
        background_depth="darkness"
    ),
    "f_050": FrameEnvironment(
        lighting=shop_lighting, atmosphere=FrameAtmosphere(ambient_motion="stool_scraping_stone_too_loud", temperature_feel="warm"),
        materials_present=shop_mats + ["letter_on_table_face_up", "stool"],
        foreground_objects=["letter fluttering to table face up"],
        midground_detail="Lin startling, gripping table, standing",
        background_depth="door at far end of shop"
    ),
    "f_051": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="flickering", color_temp="warm_gold", motivated_source="lantern_behind_him", shadow_behavior="lin_shadow_reaching_toward_door"),
        atmosphere=FrameAtmosphere(ambient_motion="orchid_petals_trembling_from_footsteps", temperature_feel="warm"),
        materials_present=["orchid_shelf", "clay_peonies", "pruning_shears_hook", "twine_coil", "brass_watering_can", "iron_ring_handle"],
        foreground_objects=["orchids trembling, peonies closed"],
        midground_detail="Lin crossing past tools — evidence of who he is",
        background_depth="door with iron ring, approaching"
    ),
    "f_052": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="soft", color_temp="warm_gold_spilling_into_cool_night", motivated_source="lantern_casting_golden_wedge_through_door", shadow_behavior="long_golden_light_wedge_on_threshold"),
        atmosphere=FrameAtmosphere(particles="evening_dust_and_flower_sweetness", weather="clear", ambient_motion="evening_air_rushing_in_cool", temperature_feel="warm_inside_cool_outside"),
        materials_present=["wooden_door_open", "iron_ring", "packed_dirt_threshold", "blue_silk_dusty", "wild_dark_hair", "lantern_light_golden_wedge"],
        foreground_objects=["Mei in doorway — barefoot, dusty, hair wild with lantern honey"],
        midground_detail="door open, golden light wedge across threshold",
        background_depth="night behind Mei, flower pots flanking door"
    ),
    "f_053": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="soft", color_temp="warm_gold_versus_cool_night", motivated_source="lantern_inside_reaching_out", shadow_behavior="two_figures_warm_and_cool"),
        atmosphere=FrameAtmosphere(particles="lantern_flame_leaning_toward_door", ambient_motion="flame_reaching", temperature_feel="warm_meeting_cool"),
        materials_present=["wooden_door_frame", "flowers_flanking_door", "lantern", "blue_silk", "night"],
        foreground_objects=["Lin's back, door frame surrounding him"],
        midground_detail="Mei in doorway, framed by night, lit by lantern",
        background_depth="the most beautiful frame: warm shop behind Lin, cool night behind Mei, flowers, lantern flame reaching"
    ),
}

for fid, env in envs.items():
    graph.frames[fid].environment = env

print(f"  Environments: {len(envs)} frames")

# ═══════════════════════════════════════════════════════════════════════════════
# FRAME COMPOSITIONS — Scene 3
# ═══════════════════════════════════════════════════════════════════════════════

comps = {
    "f_037": FrameComposition(shot="wide", angle="eye_level", lens="24mm T5.6", movement="static", focus="environment", transition="scene_open"),
    "f_038": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="static", focus="character_and_prop"),
    "f_039": FrameComposition(shot="extreme_close_up", angle="eye_level", lens="100mm T2.0", movement="subtle_drift", focus="character"),
    "f_040": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="slow_drift", focus="character", transition="intercut"),
    "f_041": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="static", focus="character"),
    "f_042": FrameComposition(shot="close_up", angle="eye_level", lens="85mm T1.8", movement="static", focus="prop", transition="intercut"),
    "f_043": FrameComposition(shot="extreme_close_up", angle="eye_level", lens="100mm T2.0", movement="static", focus="character"),
    "f_044": FrameComposition(shot="medium_shot", angle="eye_level", lens="50mm T2.8", movement="slow_drift", focus="character", transition="intercut"),
    "f_045": FrameComposition(shot="close_up_pulling_to_medium", angle="eye_level", lens="85mm T1.8", movement="slow_pull_back", focus="character"),
    "f_046": FrameComposition(shot="wide", angle="eye_level", lens="24mm T5.6", movement="static", focus="environment"),
    "f_047": FrameComposition(shot="tracking_medium", angle="low_waist", lens="35mm T4.0", movement="tracking_alongside", focus="character"),
    "f_048": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0", movement="static", focus="character"),
    "f_049": FrameComposition(shot="close_up", angle="eye_level", lens="85mm T1.8", movement="slow_push", focus="prop_and_character", rule="cinematic_emphasis"),
    "f_050": FrameComposition(shot="medium_shot", angle="eye_level", lens="50mm T2.8", movement="static", focus="character"),
    "f_051": FrameComposition(shot="tracking_medium", angle="eye_level", lens="50mm T2.8", movement="tracking_follow", focus="character_and_environment"),
    "f_052": FrameComposition(shot="medium_close_up_rising_to_ECU", angle="eye_level", lens="75mm T2.0", movement="slow_push", focus="character", rule="cinematic_emphasis"),
    "f_053": FrameComposition(shot="wide", angle="eye_level", lens="24mm T5.6", movement="static_HOLD", focus="character_and_environment", transition="fade_to_black", rule="golden_ratio"),
}

for fid, comp in comps.items():
    graph.frames[fid].composition = comp

arcs = {
    "f_037": ("static", "establishment"), "f_038": ("rising", "weight"),
    "f_039": ("rising", "dialogue"), "f_040": ("rising", "weight"),
    "f_041": ("rising", "dialogue"), "f_042": ("peak", "action"),
    "f_043": ("rising", "reaction"), "f_044": ("peak", "weight"),
    "f_045": ("peak", "dialogue"), "f_046": ("falling", "establishment"),
    "f_047": ("rising", "motion"), "f_048": ("rising", "weight"),
    "f_049": ("peak", "action"), "f_050": ("rising", "reaction"),
    "f_051": ("rising", "motion"), "f_052": ("peak", "reaction"),
    "f_053": ("release", "weight"),
}

for fid, (arc, flow) in arcs.items():
    graph.frames[fid].emotional_arc = EmotionalArc(arc)
    graph.frames[fid].visual_flow_element = flow

print(f"  Compositions: {len(comps)} frames")

# ═══════════════════════════════════════════════════════════════════════════════
# Mark seeded domains
# ═══════════════════════════════════════════════════════════════════════════════

graph.seeded_domains["frames"] = True
graph.seeded_domains["dialogue"] = True
graph.seeded_domains["cast_frame_states"] = True
graph.seeded_domains["prop_frame_states"] = True
graph.seeded_domains["frame_environments"] = True
graph.seeded_domains["frame_compositions"] = True
graph.seeded_domains["edges_continuity"] = True

print(f"  Scene 3 COMPLETE: {len(frames)} frames, {len(dialogue_data)} dialogue lines")
print(f"\n=== ALL SCENES PROCESSED ===")
print(f"  Total frames: {len(graph.frames)}")
print(f"  Total dialogue: {len(graph.dialogue)}")
print(f"  Total cast states: {len(graph.cast_frame_states)}")
print(f"  Total prop states: {len(graph.prop_frame_states)}")
print(f"  Total edges: {len(graph.edges)}")
