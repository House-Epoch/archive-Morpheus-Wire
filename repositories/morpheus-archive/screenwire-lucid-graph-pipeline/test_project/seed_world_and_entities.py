# seed_world_and_entities.py — Stage A + B: Project config, world, cast, locations, props, scenes, edges
# graph, api, schema, all types and functions are pre-loaded

from datetime import datetime, timezone

now = datetime.now(timezone.utc).isoformat()

def prov(text, conf=1.0):
    return {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf, "created_at": now}

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE A — Project config & visual direction
# ═══════════════════════════════════════════════════════════════════════════════

graph.project.pipeline = "pitch_idea"
graph.project.stickiness_level = 3
graph.project.stickiness_permission = "Follow the original direction; you may add transitional scenes, flesh out environments, and apply full literary craft."
graph.project.output_size = "short"
graph.project.aspect_ratio = "16:9"

# World Context
world = graph.project.world
world.era = "Imperial China, late dynastic period (circa Ming-Qing transition)"
world.current_period = "Merchant quarter of a prosperous trading town"
world.culture = "Chinese — refined court culture filtered through merchant-class brothel society"
world.clothing_norms = "Silk kimonos/robes for courtesans; cotton tunics for commoners; plum silk with gold embroidery for wealthy merchants"
world.traditions = "Go as intellectual pursuit; letter-writing with calligraphy; incense and tea ceremony; lantern-lit evenings"
world.social_norms = "Courtesans are educated, refined but owned; freedom purchasable via contract; merchant class powerful"
world.social_structure = "Madame Chou owns brothel contracts; merchants buy courtesans; florists/artisans are common folk"
world.climate = "Temperate — warm afternoons fading to cool evenings, jasmine-scented air"
world.central_conflict = "Mei's fight for freedom through a Go wager against the merchant who would buy her"
world.conflict_factions = "Mei (courtesan seeking freedom) vs. Min Zhu (merchant expecting purchase)"
world.conflict_stakes = "Mei's entire life savings and her freedom"
world.genre = "romance, drama, period"
world.mood = "intimate, bittersweet, hopeful"
world.themes = "Agency through vulnerability; love as witness; the gamble of selfhood"
world.architecture_style = "Traditional Chinese — carved wooden balustrades, silk screens, lacquered surfaces, bamboo mats, mahogany furniture with lotus-stem carvings"
world.color_palette = "Warm golden hour amber, blue silk, dark polished wood, jade green, plum, red wax, pale paper"
world.lighting_style = "Golden hour transitioning to oil lamp and lantern light; warm amber; flickering candlelight"
world.flora_desc = "Peonies, orchids, chrysanthemums, jasmine, dried lavender; flower shop spilling color onto dirt street"
world.biome = "Urban merchant quarter — narrow streets, pressed dirt roads, paper lanterns strung between buildings"
world.technology_level = "Pre-industrial — oil lamps, brushes and ink, wooden Go boards, clay teapots"
world.provenance = Provenance(source_prose_chunk="Set in historical China. Merchant quarter, Lu Xian brothel, flower shop.", generated_by="morpheus", confidence=1.0, created_at=now)
print("  World context seeded")

# Visual Direction
visual = graph.project.visual
visual.media_type = "live_action"
visual.style_direction = ["cinematic", "period_drama"]
visual.genre_influence = ["romance", "drama"]
visual.mood_palette = ["intimate", "bittersweet", "hopeful"]
visual.visual_tone_per_act = {
    "scene_01": "Golden hour warmth → amber lantern intimacy. Contemplative, slow-burn.",
    "scene_02": "Warm lamplight, honeyed gold. Tension building through seduction. Fantasy in deep red.",
    "scene_03": "Lantern warmth in flower shop → cool night road → warm doorway reunion. Emotional crescendo."
}
visual.style_prefix = "Photorealistic cinematic still, professional lighting, shallow depth of field, "
visual.provenance = Provenance(source_prose_chunk="cinematic, period_drama, romance, live_action, 16:9", generated_by="morpheus", confidence=1.0, created_at=now)
print("  Visual direction seeded")

graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Cast
# ═══════════════════════════════════════════════════════════════════════════════

cast_data = [
    {
        "cast_id": "cast_001_mei",
        "name": "Mei",
        "personality": "Calculated, yearning, courageous",
        "role": "protagonist",
        "arc_summary": "Captive jewel → free woman choosing love. From composed courtesan observing Lin from her terrace, through the desperate gamble of the Go game where she weaponizes her beauty, to running barefoot through the night to knock on the door of the man she loves.",
        "voice_notes": "Whispered intimacy when giving instructions. Measured formality when presenting the wager. Low, warm murmur during seduction. Steady control when claiming victory. Silent in the final scene — her smile speaks.",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "first_appearance": "scene_01",
        "importance_score": 1.0,
        "relationships": [
            {"target": "cast_002_lin", "type": "love_interest", "detail": "Loves Lin from watching him tend flowers; has never spoken to him"},
            {"target": "cast_003_min_zhu", "type": "antagonist", "detail": "Must defeat Min Zhu at Go to buy her freedom"},
            {"target": "cast_004_servant_girl", "type": "authority", "detail": "Mei's trusted servant, dispatches her with the letter"}
        ],
        "identity": CastIdentity(
            age_descriptor="early 20s",
            gender="female",
            ethnicity="Chinese",
            build="slender",
            skin="pale",
            hair_length="long",
            hair_style="elaborate updo pinned with jade comb and blue ribbon",
            hair_color="black",
            clothing=["pale blue silk kimono"],
            clothing_style="elegant courtesan formal",
            clothing_fabric="silk",
            clothing_fit="flowing, pooling around her when kneeling",
            footwear="silk slippers (removed by Scene 3 — barefoot)",
            accessories=["jade comb", "blue hair ribbon"],
            physical_description="A beautiful young Chinese woman in her early 20s with pale skin, dark eyes that can shift from soft tenderness to steely resolve. Slender frame, graceful movements trained through years as Lu Xian's premier courtesan. Long black hair normally pinned in an elaborate updo.",
            wardrobe_description="Pale blue silk kimono that catches light in ripples, fabric pooling elegantly around her when seated. Jade comb anchoring her hair coil, blue ribbon threaded through dark strands like a river through stone."
        ),
    },
    {
        "cast_id": "cast_002_lin",
        "name": "Lin",
        "personality": "Gentle, dedicated, unassuming",
        "role": "supporting",
        "arc_summary": "Unknowing stranger → man confronted by love. Tends flowers in quiet devotion, unaware of Mei's existence until her letter arrives. Reads her words with growing wonder, then opens the door to find her standing there.",
        "voice_notes": "Quiet, careful reading voice — a man reading something he doesn't yet understand. Voice grows warmer, catches, breaks on Mei's name. Whispered reverence.",
        "scenes_present": ["scene_01", "scene_03"],
        "first_appearance": "scene_01",
        "importance_score": 0.85,
        "relationships": [
            {"target": "cast_001_mei", "type": "love_interest", "detail": "Does not know Mei exists until the letter; becomes awestruck upon seeing her"}
        ],
        "identity": CastIdentity(
            age_descriptor="late 20s",
            gender="male",
            ethnicity="Chinese",
            build="lean",
            skin="weathered, work-tanned",
            hair_length="medium",
            hair_style="simple, practical",
            hair_color="black",
            clothing=["plain cotton shirt", "leather apron (when working)"],
            clothing_style="simple working clothes",
            clothing_fabric="cotton",
            clothing_fit="functional, rolled sleeves",
            footwear="simple shoes",
            accessories=[],
            physical_description="A lean man in his late 20s with the frame of someone who works with his hands and forgets to eat. Work-weathered skin, soil darkening his fingers to the second knuckle. Gentle, focused features with soft brow.",
            wardrobe_description="Plain cotton shirt with soil stains at the cuffs. Leather apron when working, removed when reading the letter. Simple, functional — the clothes of a man who cares more for his flowers than his appearance."
        ),
    },
    {
        "cast_id": "cast_003_min_zhu",
        "name": "Min Zhu",
        "personality": "Shrewd, indulgent, overconfident",
        "role": "antagonist",
        "arc_summary": "Confident buyer → outmaneuvered loser. Arrives expecting to purchase Mei, amused by her Go wager. Plays with aggressive confidence. Undone by her calculated seduction — fantasy fractures his focus. Loses with grudging dignity, honors the bet.",
        "voice_notes": "Amused, intrigued baritone. Low whistle of impressed assessment. Broad smile breaking into acceptance. Dry, grudging admiration in defeat. Quiet final line almost to himself.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "importance_score": 0.7,
        "relationships": [
            {"target": "cast_001_mei", "type": "conflict", "detail": "Intends to buy Mei; accepts her Go wager as entertainment; is outplayed"}
        ],
        "identity": CastIdentity(
            age_descriptor="50s",
            gender="male",
            ethnicity="Chinese",
            build="broad-shouldered, thick through the middle",
            skin="weathered, flushed from wine",
            hair_length="short",
            hair_style="trimmed close",
            hair_color="silver-streaked black",
            clothing=["dark plum silk robes with gold-thread embroidery at cuffs and collar"],
            clothing_style="wealthy merchant formal",
            clothing_fabric="silk with gold thread",
            clothing_fit="expansive, takes up space",
            footwear="fine shoes",
            accessories=["silver-streaked beard"],
            physical_description="A broad-shouldered man in his 50s, thick through the middle, whose body has learned to take up space. Sharp merchant's eyes trained to appraise. Close-trimmed beard streaked with silver. Smells of rice wine and sandalwood.",
            wardrobe_description="Dark plum silk robes embroidered with gold thread at the cuffs and collar. The clothes of a man who has dined well and expects the evening to continue in his favor."
        ),
    },
    {
        "cast_id": "cast_004_servant_girl",
        "name": "Servant Girl",
        "personality": "Loyal, quiet, swift",
        "role": "supporting",
        "arc_summary": "Messenger dispatched → mission complete. Takes Mei's letter to Lin with silent loyalty and understanding.",
        "voice_notes": "No dialogue lines. Silent presence.",
        "scenes_present": ["scene_01"],
        "first_appearance": "scene_01",
        "importance_score": 0.3,
        "relationships": [
            {"target": "cast_001_mei", "type": "alliance", "detail": "Mei's trusted servant; silent understanding between them"}
        ],
        "identity": CastIdentity(
            age_descriptor="teens, perhaps 15",
            gender="female",
            ethnicity="Chinese",
            build="slight",
            skin="pale",
            hair_length="long",
            hair_style="simple",
            hair_color="black",
            clothing=["plain grey cotton dress"],
            clothing_style="servant attire",
            clothing_fabric="cotton",
            clothing_fit="plain, unadorned",
            footwear="barefoot",
            accessories=[],
            physical_description="A slight figure, perhaps fifteen, with the practiced stillness of a shadow. Her bare feet are silent on wooden floors.",
            wardrobe_description="Plain grey cotton dress — unadorned servant attire. No accessories, no adornment."
        ),
    },
]

for c in cast_data:
    identity = c.pop("identity")
    rels = c.pop("relationships")
    node = CastNode(
        **c,
        identity=identity,
        relationships=rels,
        provenance=Provenance(**prov(f"Character roster: {c['name']} — {c.get('arc_summary', '')[:80]}")),
    )
    graph.cast[node.cast_id] = node
    print(f"  Seeded cast: {node.name} ({node.cast_id})")

graph.seeded_domains["cast_identity"] = True

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Locations
# ═══════════════════════════════════════════════════════════════════════════════

locations_data = [
    {
        "location_id": "loc_001_lu_xian",
        "name": "Lu Xian Brothel",
        "description": "The legendary Lu Xian brothel, upper floor. Carved wooden balustrade, silk curtains, polished mahogany surfaces. An establishment of quiet refinement.",
        "atmosphere": "Warm, intimate, refined. Sandalwood and jasmine scent. Silk screens painted with cranes divide spaces.",
        "narrative_purpose": "Mei's world — the gilded cage she must escape",
        "material_palette": ["polished_mahogany", "silk", "bamboo", "lacquered_wood", "porcelain", "jade"],
        "architecture_keywords": ["carved_balustrade", "silk_screens", "low_writing_desk", "vanity_with_hidden_compartment", "mahogany_go_table"],
        "location_type": "interior",
        "mood_per_scene": {"scene_01": "contemplative, golden-hour warmth", "scene_02": "intimate, tense, lamplit"},
        "time_of_day_variants": ["afternoon", "dusk", "night"],
        "scenes_used": ["scene_01", "scene_02"],
    },
    {
        "location_id": "loc_002_terrace",
        "name": "Mei's Terrace at Lu Xian",
        "parent_location_id": "loc_001_lu_xian",
        "description": "The upper terrace of the Lu Xian brothel, overlooking the narrow street below. Carved wooden railing draped with translucent silk curtains that lift and fall with afternoon wind. Overlooks Lin's flower shop.",
        "atmosphere": "Golden hour light filtered through bamboo slats. Evening jasmine. The gap between Mei's world above and Lin's world below.",
        "narrative_purpose": "The observation point — where Mei watches Lin; the visual bridge between their worlds",
        "material_palette": ["carved_wood_railing", "translucent_silk_curtains", "bamboo"],
        "architecture_keywords": ["terrace_railing", "silk_curtains", "overlooking_street"],
        "location_type": "exterior",
        "mood_per_scene": {"scene_01": "golden, contemplative, longing"},
        "time_of_day_variants": ["afternoon", "dusk"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_003_chamber",
        "name": "Mei's Chamber",
        "parent_location_id": "loc_001_lu_xian",
        "description": "Mei's private chamber at Lu Xian. Polished mahogany surfaces catching lamplight. Silk screen painted with cranes divides sleeping area from receiving space. Low dark wood writing table, worn smooth. Carved vanity with hidden compartment. Mahogany Go table with lotus-stem leg carvings at room center.",
        "atmosphere": "Sandalwood and jasmine. Warm amber lantern light. Rich textures — silk, lacquered wood, bamboo mats. Intimate, refined, controlled.",
        "narrative_purpose": "The arena — where the Go game is played, where Mei's fate is decided",
        "material_palette": ["polished_mahogany", "silk_screen", "bamboo_mat", "lacquered_wood", "dark_wood", "porcelain_inkstone", "red_wax", "rice_paper", "clay_teapot", "glass_lamp_screens"],
        "architecture_keywords": ["mahogany_go_table", "silk_screen_with_cranes", "low_writing_desk", "carved_vanity", "oil_lamps_with_glass_screens"],
        "location_type": "interior",
        "mood_per_scene": {"scene_01": "warm transition from golden to amber", "scene_02": "warm lamplight, honeyed gold, intimate tension"},
        "time_of_day_variants": ["dusk", "night"],
        "scenes_used": ["scene_01", "scene_02"],
    },
    {
        "location_id": "loc_004_flower_shop",
        "name": "Lin's Flower Shop",
        "description": "A warm, intimate flower shop. Scarred wooden worktable at center. Clay pots of orchids on shelves, hanging baskets of dried lavender, bundles of pruning shears and twine. Peonies by the front door. Brass-frame lantern with glass panes. Rough wood door with iron ring handle.",
        "atmosphere": "Damp earth, cut stems, faint sweetness of sleeping flowers. Warm lantern gold against soft shadow. The unconscious neatness of a man who loves his tools.",
        "narrative_purpose": "Lin's world — the destination Mei runs toward; evidence of the man he is",
        "material_palette": ["scarred_wood", "clay_pots", "brass", "iron", "dried_lavender", "woven_baskets", "stone_floor"],
        "architecture_keywords": ["wooden_worktable", "shelves_of_orchids", "hanging_baskets", "front_door_with_iron_ring", "paper_windows"],
        "flora": "Peonies (closed at night), orchids (translucent petals veined with violet), chrysanthemums, dried lavender",
        "location_type": "interior",
        "mood_per_scene": {"scene_01": "distant, warm glow through windows", "scene_03": "intimate, warm, quiet — then transformative at the doorway"},
        "time_of_day_variants": ["afternoon", "evening", "night"],
        "scenes_used": ["scene_01", "scene_03"],
    },
    {
        "location_id": "loc_005_dirt_road",
        "name": "The Dirt Road Between",
        "description": "A narrow, empty street of packed dirt between buildings. Paper lanterns strung between buildings cast pools of warm orange light separated by stretches of blue dark. Evening dust hangs in the air.",
        "atmosphere": "Cool evening air carrying cooking fires and temple incense. Pools of lantern light like heartbeats. Urgency, freedom, pursuit.",
        "narrative_purpose": "The threshold — the space between Mei's old life and her new one",
        "material_palette": ["packed_dirt", "paper_lanterns", "evening_dust", "cold_earth"],
        "architecture_keywords": ["narrow_street", "paper_lanterns_strung_between_buildings", "shop_fronts"],
        "location_type": "exterior",
        "mood_per_scene": {"scene_03": "kinetic, urgent, liberating — barefoot running through light and shadow"},
        "time_of_day_variants": ["evening", "night"],
        "scenes_used": ["scene_03"],
    },
]

for loc in locations_data:
    upsert_node(graph, "location", loc, prov(f"Location roster: {loc['name']} — {loc['description'][:60]}"))
    print(f"  Seeded location: {loc['name']} ({loc['location_id']})")

graph.seeded_domains["locations"] = True

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Props
# ═══════════════════════════════════════════════════════════════════════════════

props_data = [
    {
        "prop_id": "prop_001_coin_pouch",
        "name": "Mei's Coin Pouch",
        "description": "A small cloth pouch heavy with coins, the size of two fists, drawstring pulled tight. Contains years of savings — earned one dance, one evening, one performance at a time.",
        "narrative_significance": "The physical weight of Mei's entire life as a courtesan, wagered for freedom. Transferred to Min Zhu upon victory to purchase her contract.",
        "material_context": ["cloth", "coin", "metal"],
        "associated_cast": ["cast_001_mei", "cast_003_min_zhu"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_010",
    },
    {
        "prop_id": "prop_002_letter",
        "name": "Mei's Letter",
        "description": "Folded rice paper sealed with red wax, bearing precise calligraphy brushstrokes. Contains Mei's declaration of love to Lin — 'I have seen you every day...'",
        "narrative_significance": "The emotional bridge between Mei and Lin. Written in Scene 1, delivered by Servant Girl, read aloud by Lin in Scene 3 as the intercut centerpiece.",
        "material_context": ["rice_paper", "red_wax", "ink"],
        "associated_cast": ["cast_001_mei", "cast_002_lin", "cast_004_servant_girl"],
        "scenes_used": ["scene_01", "scene_03"],
        "introduction_frame": "f_007",
    },
    {
        "prop_id": "prop_003_go_board",
        "name": "Go Board and Stones",
        "description": "A thick wooden slab with grid of lines burned into the surface. Two wooden bowls — one black stones, one white. Placed on mahogany table.",
        "narrative_significance": "The arena of Mei's wager. The game is never really about Go — it's about freedom, seduction, and the decisive click of the winning stone.",
        "material_context": ["wood", "stone", "polished_surface"],
        "associated_cast": ["cast_001_mei", "cast_003_min_zhu"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_011",
    },
    {
        "prop_id": "prop_004_blue_ribbon",
        "name": "Blue Hair Ribbon",
        "description": "A blue silk ribbon threaded through Mei's hair like a river through stone. Part of her formal courtesan appearance.",
        "narrative_significance": "Symbol of Mei's composed identity. Pulled free during the seduction of Min Zhu — her hair cascading becomes the pivot of the game. Absent in Scene 3 — the old self shed.",
        "material_context": ["silk", "blue_dye"],
        "associated_cast": ["cast_001_mei"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_003",
    },
    {
        "prop_id": "prop_005_jade_comb",
        "name": "Jade Comb",
        "description": "A jade comb anchoring Mei's hair coil, catching lamplight with green translucence.",
        "narrative_significance": "Part of Mei's formal appearance. Dislodged when hair falls in Scene 2. Absent in Scene 3.",
        "material_context": ["jade", "carved_stone"],
        "associated_cast": ["cast_001_mei"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_003",
    },
    {
        "prop_id": "prop_006_tea_service",
        "name": "Tea Service",
        "description": "A clay teapot glazed the color of river stone, two cups no larger than a man's closed fist. Steam curls from the pot's lid. On a lacquered tray.",
        "narrative_significance": "The vehicle for Mei's seduction maneuver. She rises to pour tea as the pretext for proximity, hair release, and physical contact with Min Zhu.",
        "material_context": ["glazed_clay", "lacquered_tray"],
        "associated_cast": ["cast_001_mei", "cast_003_min_zhu"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_014",
    },
    {
        "prop_id": "prop_007_lantern_lin",
        "name": "Lin's Lantern",
        "description": "A brass frame lantern with glass panes, its flame steady, throwing a circle of warm gold across the scarred worktable. The warm glow presses through shutters and frames the final doorway shot.",
        "narrative_significance": "The beacon — visible from Mei's terrace, illuminating Lin's reading of the letter, and casting the golden wedge of light across the threshold when the door opens.",
        "material_context": ["brass", "glass", "flame"],
        "associated_cast": ["cast_002_lin"],
        "scenes_used": ["scene_01", "scene_03"],
        "introduction_frame": "f_013",
    },
]

for p in props_data:
    upsert_node(graph, "prop", p, prov(f"Prop from skeleton: {p['name']} — {p['narrative_significance'][:60]}"))
    print(f"  Seeded prop: {p['name']} ({p['prop_id']})")

graph.seeded_domains["props"] = True

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Scenes
# ═══════════════════════════════════════════════════════════════════════════════

scenes_data = [
    {
        "scene_id": "scene_01",
        "scene_number": 1,
        "title": "The Terrace and the Letter",
        "location_id": "loc_002_terrace",  # starts at terrace, moves to chamber
        "time_of_day": "dusk",
        "int_ext": "EXT/INT",
        "scene_heading": "EXT./INT. MEI'S CHAMBERS AND PATIO TERRACE, LU XIAN BROTHEL — LATE AFTERNOON",
        "mood_keywords": ["contemplative", "golden", "resolute", "slow-burn"],
        "pacing": "slow-burn",
        "emotional_arc": "Longing observer → decisive actor. Quiet resolve building to commitment.",
        "cast_present": ["cast_001_mei", "cast_002_lin", "cast_004_servant_girl"],
        "props_present": ["prop_001_coin_pouch", "prop_002_letter", "prop_003_go_board", "prop_004_blue_ribbon", "prop_005_jade_comb", "prop_007_lantern_lin"],
        "entry_conditions": "Mei at terrace railing, blue kimono, hair pinned. Lin below tending flowers. Servant Girl attending inside.",
        "exit_conditions": "Mei kneeling at Go table, single black stone placed. Letter sent via Servant Girl. Lin closing shop, unaware.",
        "continuity_notes": [
            "Coin pouch introduced from hidden compartment — must appear in Scene 2",
            "Letter written and sealed with red wax — dispatched via Servant Girl — read by Lin in Scene 3",
            "Go board placed with single black stone — full game in Scene 2",
            "Blue ribbon and jade comb in hair — ribbon removed in Scene 2 seduction",
            "Lin seen ONLY from distance — must never look up at Mei"
        ],
    },
    {
        "scene_id": "scene_02",
        "scene_number": 2,
        "title": "The Game of Go",
        "location_id": "loc_003_chamber",
        "time_of_day": "night",
        "int_ext": "INT",
        "scene_heading": "INT. MEI'S CHAMBERS, LU XIAN BROTHEL — EVENING",
        "mood_keywords": ["tense", "intimate", "seductive", "decisive"],
        "pacing": "measured → building → slow_seduction → sharp_decisive → raw_aftermath",
        "emotional_arc": "Composed tension → desperate pivot → seduction → fantasy/shock → victory → emotional collapse.",
        "cast_present": ["cast_001_mei", "cast_003_min_zhu"],
        "props_present": ["prop_001_coin_pouch", "prop_003_go_board", "prop_004_blue_ribbon", "prop_005_jade_comb", "prop_006_tea_service"],
        "entry_conditions": "Mei kneeling at Go table, blue kimono, hair pinned, coin pouch nearby, single black stone on board. Min Zhu enters — plum robes, confident.",
        "exit_conditions": "Mei alone, hair loose, barefoot, trembling with relief. Coin pouch given to Min Zhu who has departed. Go game complete.",
        "continuity_notes": [
            "Coin pouch wagered and given to Min Zhu — resolved",
            "Blue ribbon removed during seduction — hair loose from here on",
            "Jade comb dislodged — hair wild",
            "Mei barefoot — shoes lost/left behind",
            "Go board — game complete, stones in final constellation",
            "Min Zhu exits to pay Madame Chou"
        ],
    },
    {
        "scene_id": "scene_03",
        "scene_number": 3,
        "title": "The Letter and the Door",
        "location_id": "loc_004_flower_shop",
        "time_of_day": "night",
        "int_ext": "INT/EXT",
        "scene_heading": "INT. LIN'S FLOWER SHOP — EVENING / EXT. THE PRESSED DIRT ROAD — EVENING",
        "mood_keywords": ["intimate", "wondering", "kinetic", "hopeful", "transcendent"],
        "pacing": "contemplative_reading → intercut_rhythm_builds → kinetic_running → sharp_knock → slow_door_opening → HOLD",
        "emotional_arc": "Quiet wonder → rising emotion → desperate pursuit → climactic meeting.",
        "cast_present": ["cast_001_mei", "cast_002_lin"],
        "props_present": ["prop_002_letter", "prop_007_lantern_lin"],
        "entry_conditions": "Lin seated at worktable with opened letter. Mei in her chamber, hair loose, barefoot, trembling — free.",
        "exit_conditions": "Mei standing in doorway, barefoot, dusty kimono, smiling. Lin in doorway, hand on door, awestruck. Hold.",
        "continuity_notes": [
            "Letter read aloud in full — purpose fulfilled",
            "Blue ribbon absent — removed Scene 2 — hair wild and loose",
            "Coin pouch absent — given to Min Zhu Scene 2",
            "Bare feet — shoes left in chamber",
            "Blue kimono dusty at hem from running",
            "Intercut with game flashback visuals (seduction, decisive stone, aftermath)"
        ],
    },
]

for s in scenes_data:
    upsert_node(graph, "scene", s, prov(f"Scene spec: {s['title']} — {s['scene_heading'][:60]}"))
    print(f"  Seeded scene: {s['title']} ({s['scene_id']})")

graph.scene_order = ["scene_01", "scene_02", "scene_03"]
graph.seeded_domains["scenes"] = True

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Relationship Edges
# ═══════════════════════════════════════════════════════════════════════════════

edges = [
    # Cast relationships
    ("cast_001_mei", "cast_002_lin", "alliance", "Mei loves Lin from watching him tend flowers; has never spoken to him"),
    ("cast_001_mei", "cast_003_min_zhu", "conflict", "Mei must defeat Min Zhu at Go to win her freedom"),
    ("cast_001_mei", "cast_004_servant_girl", "authority", "Mei dispatches servant girl with the letter"),
    ("cast_003_min_zhu", "cast_001_mei", "authority", "Min Zhu intends to purchase Mei — she is commodity to him initially"),
    # Cast-location containment
    ("loc_001_lu_xian", "cast_001_mei", "containment", "Mei lives at Lu Xian — the brothel is her world"),
    ("loc_004_flower_shop", "cast_002_lin", "containment", "Lin works and likely lives at his flower shop"),
    # Cast-prop possession
    ("cast_001_mei", "prop_001_coin_pouch", "possession", "Mei's life savings — years of work cupped in her palms"),
    ("cast_001_mei", "prop_002_letter", "possession", "Mei writes the letter to Lin"),
    ("cast_001_mei", "prop_004_blue_ribbon", "possession", "Blue ribbon in Mei's hair — removed during seduction"),
    ("cast_001_mei", "prop_005_jade_comb", "possession", "Jade comb in Mei's hair"),
]

for src, tgt, etype, evidence_text in edges:
    create_edge(graph, src, tgt, etype, prov(evidence_text), start_frame="f_001")
    print(f"  Edge: {src} --{etype}--> {tgt}")

graph.seeded_domains["edges_relationships"] = True

print(f"\n=== SEED COMPLETE ===")
print(f"Cast: {len(graph.cast)}")
print(f"Locations: {len(graph.locations)}")
print(f"Props: {len(graph.props)}")
print(f"Scenes: {len(graph.scenes)}")
print(f"Edges: {len(graph.edges)}")
