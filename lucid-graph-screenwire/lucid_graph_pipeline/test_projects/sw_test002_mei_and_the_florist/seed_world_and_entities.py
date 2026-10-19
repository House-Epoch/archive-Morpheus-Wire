# Stage B — Seed World Context, Visual Direction, Cast, Locations, Props, Scenes, Edges
# graph, api, schema, and all types/functions are pre-loaded

import datetime
now = datetime.datetime.now(datetime.timezone.utc).isoformat()

# Import types not in default namespace
WorldContext = schema.WorldContext
VisualDirection = schema.VisualDirection
NarrativeRole = schema.NarrativeRole

prov = lambda text, conf=1.0: {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf}

# ═══════════════════════════════════════════════════════════════════
# 1. PROJECT NODE — World Context & Visual Direction
# ═══════════════════════════════════════════════════════════════════

graph.project.title = "Mei and the Florist"
graph.project.pipeline = "pitch_idea"
graph.project.stickiness_level = 5
graph.project.stickiness_permission = "Full creative freedom"
graph.project.output_size = "short"
graph.project.aspect_ratio = "16:9"

# World Context
graph.project.world = WorldContext(
    era="Imperial China, late Qing dynasty aesthetic",
    current_period="Pre-modern, lantern-lit evenings, merchant quarter",
    culture="Han Chinese, Jiangnan region traditions — courtesan culture, literary arts, Go as intellectual pastime",
    clothing_norms="Silk kimonos for courtesans, cotton tunics for commoners, embroidered robes for merchants. Jade accessories denote status.",
    traditions="Courtesans trained in music, calligraphy, seduction. Freedom can be purchased by matching a contract price.",
    social_norms="Women in brothels are property until contracts bought out. Merchants gamble; a wager is socially acceptable.",
    governance="Merchant-class economy, brothel run by a madame with full authority over contracts",
    social_structure="Rigid class: merchants (wealth), courtesans (commodity), commoners (tradespeople like florists)",
    biome="Temperate river valley, Jiangnan — lush, humid summers, mild winters",
    climate="Warm dusk transitioning to cool evening. Dust in dry streets, humidity near the river.",
    technology_level="Pre-industrial: oil lanterns, paper, ink, bamboo, lacquerware, brass instruments",
    central_conflict="Mei's captivity vs. her desire for love and freedom. She must weaponize her training to escape.",
    conflict_stakes="If Mei loses the Go game, she becomes Min Zhu's property at a discount. If she wins, she buys her own contract.",
    genre="romance, drama, period",
    mood="intimate, bittersweet, hopeful, tense",
    themes="Love as cultivation, freedom as self-purchase, sight and being seen",
    architecture_style="Jiangnan timber-frame: carved lattice screens, tile roofs with curling eaves, lacquered wood, paper lanterns",
    color_palette="Amber, gold, copper, deep blue silk, crimson silk, jade green, warm wood tones",
    lighting_style="Lantern-lit interiors (warm amber), dusk exteriors (copper-gold fading to blue), oil lamp intimacy",
    flora_desc="Orchids (white, green, violet), jasmine, dried lavender, herbs drying under wooden awnings",
    provenance=Provenance(source_prose_chunk="Story set in historical China, merchant quarter with brothel and flower shop", generated_by="morpheus", confidence=1.0),
)

# Visual Direction
graph.project.visual = VisualDirection(
    media_type="live_action",
    style_direction=["cinematic", "period_drama"],
    genre_influence=["romance", "drama"],
    mood_palette=["intimate", "bittersweet", "hopeful"],
    visual_tone_per_act={
        "act_1": "Warm amber contemplation, lattice-filtered dusk light, slow rhythm",
        "act_2": "Tension building through warm intimacy — lantern glow, incense smoke, seductive closeness. Intercut lyrical counterpoint in Lin's shop.",
        "act_3": "Frenetic freedom into breathless stillness — blue-dark streets, gold doorway, orchid warmth",
    },
    style_prefix="35mm film grain, period drama, Jiangnan China, warm amber palette, cinematic composition",
    provenance=Provenance(source_prose_chunk="cinematic period drama, live action, intimate bittersweet hopeful", generated_by="morpheus", confidence=1.0),
)

graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True
print("  [OK] Project node, world context, visual direction seeded")

# ═══════════════════════════════════════════════════════════════════
# 2. CAST NODES
# ═══════════════════════════════════════════════════════════════════

cast_data = [
    {
        "cast_id": "cast_001_mei",
        "name": "Mei",
        "personality": "Calculating, yearning, brave — composed exterior masking terror and desire",
        "role": "protagonist",
        "arc_summary": "Caged jewel → free woman choosing love. Uses her training as weapon of liberation.",
        "voice_notes": "Quiet, deliberate, each word placed like a stone. Whispers that carry the weight of vows.",
        "importance_score": 1.0,
        "first_appearance": "scene_01",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "relationships": [
            {"target": "cast_002_lin", "type": "love_interest", "description": "Loves Lin from afar, has watched him tend flowers for months"},
            {"target": "cast_003_min_zhu", "type": "adversary", "description": "Her opponent in the Go wager — she must outplay him to win freedom"},
            {"target": "cast_004_chou", "type": "authority", "description": "Madame Chou owns her contract"},
            {"target": "cast_005_lian", "type": "confidante", "description": "Her attendant and willing accomplice"},
        ],
        "identity": {
            "age_descriptor": "early 20s",
            "gender": "female",
            "ethnicity": "Chinese, Han",
            "build": "slender, graceful",
            "skin": "pale, powdered along collarbones",
            "hair_length": "long",
            "hair_style": "pinned high with jade combs (Scene 1-2 start), loose after seduction (Scene 2 mid), wild and free (Scene 3)",
            "hair_color": "black",
            "clothing": ["blue silk kimono"],
            "clothing_style": "courtesan regalia, elegant formal",
            "clothing_fabric": "silk, embroidered",
            "footwear": "slippers (removed during game), barefoot from Scene 2 onward",
            "accessories": ["jade combs", "hair ribbon"],
            "physical_description": "A young Chinese woman in her early 20s, slender and graceful, with pale powdered skin, long black hair pinned high with jade combs. She carries herself with the poise of a courtesan — every gesture deliberate, every stillness intentional.",
            "wardrobe_description": "Blue silk kimono with embroidered details, the fabric catching lantern light in shifting azure. Jade combs in her upswept hair. A silk ribbon binding the arrangement. Light powder along her collarbones.",
        },
    },
    {
        "cast_id": "cast_002_lin",
        "name": "Lin",
        "personality": "Gentle, devoted, unaware — absorbed in the quiet art of cultivation",
        "role": "supporting",
        "arc_summary": "Quietly content → awakened by Mei's letter → awed recognition at the door",
        "voice_notes": "Reads aloud softly, testing words against silence. Voice breaks at the edges. Gentle, unhurried.",
        "importance_score": 0.85,
        "first_appearance": "scene_01",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "relationships": [
            {"target": "cast_001_mei", "type": "love_interest", "description": "Unaware of Mei until the letter; then overwhelmed by her declaration"},
        ],
        "identity": {
            "age_descriptor": "mid 20s",
            "gender": "male",
            "ethnicity": "Chinese, Han",
            "build": "lean, wiry from physical work",
            "skin": "warm-toned, sun-touched",
            "hair_length": "medium",
            "hair_style": "simple, tied back loosely",
            "hair_color": "black",
            "clothing": ["simple cotton tunic", "work apron"],
            "clothing_style": "commoner work clothes",
            "clothing_fabric": "cotton, linen",
            "footwear": "simple cloth shoes",
            "accessories": [],
            "physical_description": "A Chinese man in his mid 20s, lean and wiry from daily work with plants. Warm sun-touched skin, black hair tied back simply. Soil-stained gentle fingers — the same hands that bind wilting stems with precise care.",
            "wardrobe_description": "Simple cotton tunic with rolled sleeves, a damp work apron over it. Practical, humble, honest clothes. No adornment.",
        },
    },
    {
        "cast_id": "cast_003_min_zhu",
        "name": "Min Zhu",
        "personality": "Shrewd, indulgent, prideful — a merchant who reads faces and cannot resist a wager",
        "role": "antagonist",
        "arc_summary": "Confident buyer → outplayed and humbled by Mei's seduction gambit",
        "voice_notes": "Amused, expansive, generous with his certainty. Testing, probing. A half-smile voice.",
        "importance_score": 0.7,
        "first_appearance": "scene_02",
        "scenes_present": ["scene_02"],
        "relationships": [
            {"target": "cast_001_mei", "type": "adversary", "description": "Suitor turned opponent. Expects to purchase her; instead is outplayed."},
        ],
        "identity": {
            "age_descriptor": "50s",
            "gender": "male",
            "ethnicity": "Chinese, Han",
            "build": "heavy, wide-waisted, imposing",
            "skin": "weathered, amber in lantern light",
            "hair_length": "short",
            "hair_style": "traditional topknot or cap",
            "hair_color": "greying black",
            "clothing": ["embroidered robe in deep plum", "gold-threaded belt"],
            "clothing_style": "rich merchant attire",
            "clothing_fabric": "embroidered silk, gold thread",
            "footwear": "fine leather boots",
            "accessories": ["jade rings on three fingers", "folding fan"],
            "physical_description": "A Chinese merchant in his 50s, heavy and imposing with a wide waist cinched by a gold-threaded belt. Weathered face, shrewd eyes that have assessed a thousand deals. Jade rings on three fingers.",
            "wardrobe_description": "Embroidered robe in deep plum with gold-threaded belt. Jade rings on three fingers catching lantern light. A folding fan in his right hand — his prop of authority.",
        },
    },
    {
        "cast_id": "cast_004_chou",
        "name": "Madame Chou",
        "personality": "Pragmatic, commanding, unsentimental",
        "role": "supporting",
        "arc_summary": "Authority figure → powerless bystander to Mei's gambit (off-screen)",
        "voice_notes": "Not heard in the film. Her authority is implied through Mei's circumstances.",
        "importance_score": 0.2,
        "first_appearance": "scene_02",
        "scenes_present": [],
        "relationships": [
            {"target": "cast_001_mei", "type": "authority", "description": "Owns Mei's contract. Referenced but never seen."},
        ],
        "identity": {
            "age_descriptor": "50s",
            "gender": "female",
            "ethnicity": "Chinese, Han",
            "build": "medium",
            "physical_description": "Referenced only. The unseen proprietress of Lu Xian.",
            "wardrobe_description": "Not visually depicted.",
        },
    },
    {
        "cast_id": "cast_005_lian",
        "name": "Lian",
        "personality": "Loyal, nervous, quick — obedient servant becoming willing accomplice",
        "role": "supporting",
        "arc_summary": "Obedient servant → willing accomplice in Mei's gambit",
        "voice_notes": "Nervous, barely above a whisper. Searching, protective.",
        "importance_score": 0.5,
        "first_appearance": "scene_01",
        "scenes_present": ["scene_01"],
        "relationships": [
            {"target": "cast_001_mei", "type": "alliance", "description": "Mei's attendant and confidante"},
        ],
        "identity": {
            "age_descriptor": "teens",
            "gender": "female",
            "ethnicity": "Chinese, Han",
            "build": "petite",
            "skin": "warm-toned",
            "hair_length": "medium",
            "hair_style": "simple braid",
            "hair_color": "black",
            "clothing": ["grey cotton garment"],
            "clothing_style": "servant attire, simple",
            "clothing_fabric": "cotton",
            "footwear": "cloth shoes",
            "accessories": [],
            "physical_description": "A Chinese teenage girl, petite with quick movements. Simple braid, earnest eyes that search for answers she knows she won't receive.",
            "wardrobe_description": "Grey cotton servant's garment. Simple, unremarkable. She carries a lacquered tray of cosmetics.",
        },
    },
]

for c in cast_data:
    identity_data = c.pop("identity", {})
    cast_node = CastNode(
        **c,
        identity=CastIdentity(**identity_data),
        provenance=Provenance(source_prose_chunk=f"Character roster: {c['name']} — {c.get('arc_summary', '')}", generated_by="morpheus", confidence=1.0),
    )
    graph.cast[cast_node.cast_id] = cast_node
    print(f"  [OK] Cast: {cast_node.name} ({cast_node.cast_id})")

graph.seeded_domains["cast_identity"] = True
print(f"  Total cast: {len(graph.cast)}")

# ═══════════════════════════════════════════════════════════════════
# 3. LOCATION NODES
# ═══════════════════════════════════════════════════════════════════

locations_data = [
    {
        "location_id": "loc_001_mei_chamber",
        "name": "Mei's Chamber",
        "parent_location_id": "loc_000_lu_xian",
        "description": "Upper floor chamber of Lu Xian brothel. Carved vanity, jade combs in porcelain dish, bronze mirror, silk draping, lacquered dresser with brass handles. A bed with lantern beside it. Lattice screens carve the room into strips of gold and shadow.",
        "atmosphere": "Amber lantern light through lattice screens, incense smoke threading upward, distant pipa music and laughter from below",
        "narrative_purpose": "Mei's cage and staging ground — where she prepares, decides, and dispatches her plan",
        "material_palette": ["silk", "lacquer", "jade", "bronze", "carved_wood", "porcelain", "incense"],
        "architecture_keywords": ["lattice_screens", "carved_vanity", "lacquered_dresser", "paper_lanterns"],
        "mood_per_scene": {"scene_01": "contemplative, yearning, warm amber", "scene_03": "abandoned, cold aftermath"},
        "time_of_day_variants": ["afternoon", "dusk", "evening"],
        "scenes_used": ["scene_01", "scene_03"],
        "location_type": "interior, private chamber",
    },
    {
        "location_id": "loc_002_mei_terrace",
        "name": "Mei's Terrace",
        "parent_location_id": "loc_000_lu_xian",
        "description": "Open balcony terrace on upper floor of Lu Xian, overlooking the merchant quarter. Weathered wooden railing. View directly down to Lin's flower shop on the corner. Rooftops stretch south in clay tile and curling eaves.",
        "atmosphere": "Open sky, copper dusk light fading to blue-dark, dust motes in air, paper lanterns igniting behind",
        "narrative_purpose": "Mei's observation point — where she watches Lin, where she makes her decision, where she watches Lian deliver the letter",
        "material_palette": ["weathered_wood", "clay_tile", "dust", "copper_light"],
        "architecture_keywords": ["wooden_railing", "open_balcony", "lattice_frame_doorway", "rooftop_view"],
        "mood_per_scene": {"scene_01": "yearning, contemplative, building resolve"},
        "time_of_day_variants": ["dusk"],
        "scenes_used": ["scene_01"],
        "location_type": "exterior, elevated terrace",
    },
    {
        "location_id": "loc_003_lin_shop",
        "name": "Lin's Flower Shop",
        "description": "Corner flower shop at street level. Wooden shelves lined with ceramic pots of orchids, jasmine cuttings in water jars, bundles of dried lavender from ceiling hooks. Single oil lantern on work table. Shuttered window. Pressed-dirt street visible through open door.",
        "atmosphere": "Warm, earthy, quiet. Oil lantern flame stretched tall in still air. The smell of soil and jasmine.",
        "narrative_purpose": "Lin's world of quiet devotion — flowers as metaphor for love. The destination of Mei's journey.",
        "material_palette": ["wood", "ceramic", "soil", "glass_jars", "brass_lantern", "iron_latch", "dried_herbs"],
        "architecture_keywords": ["wooden_shelves", "work_table", "shuttered_window", "wooden_awning", "iron_door_latch"],
        "flora": "Orchids (white, green, violet), jasmine cuttings, dried lavender bundles",
        "mood_per_scene": {"scene_01": "content, absorbed", "scene_02": "intimate, revelatory, emotionally awakening", "scene_03": "warm beacon, sanctuary, arrival"},
        "time_of_day_variants": ["afternoon", "evening", "night"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "location_type": "interior, shop",
    },
    {
        "location_id": "loc_004_mei_private_room",
        "name": "Mei's Private Room",
        "parent_location_id": "loc_000_lu_xian",
        "description": "Inner chamber of Lu Xian designed for private encounters. Bamboo mats on floor, low mahogany table at center with Go board. Tea set on wooden tray. Beyond carved partition: red silk bedding, embroidered pillows. Bronze incense holder near wall.",
        "atmosphere": "Warm lantern glow on lacquered surfaces, incense smoke curling, intimate and tense. A moth circles the lantern.",
        "narrative_purpose": "The arena of the wager — where Mei performs her greatest gambit",
        "material_palette": ["bamboo_mat", "mahogany", "lacquer", "red_silk", "bronze", "incense", "polished_wood"],
        "architecture_keywords": ["carved_partition", "low_table", "bamboo_mats", "sliding_door"],
        "mood_per_scene": {"scene_02": "tense, seductive, building to release"},
        "time_of_day_variants": ["evening"],
        "scenes_used": ["scene_02"],
        "location_type": "interior, private room",
    },
    {
        "location_id": "loc_005_street",
        "name": "The Street",
        "description": "Pressed-dirt road between Lu Xian brothel and the flower shop. Paper lanterns strung between buildings on hemp cord. Dust, evening light fading to night. Vendor carts along edges. A dog in the far gutter.",
        "atmosphere": "Gold lantern light on dust, blue darkness above, cool night air, nearly empty, quiet",
        "narrative_purpose": "The passage from captivity to freedom — the physical space Mei crosses to reach Lin",
        "material_palette": ["pressed_dirt", "hemp_cord", "paper_lanterns", "wood_carts", "stone_threshold"],
        "architecture_keywords": ["lantern_strung_street", "vendor_carts", "building_facades", "wooden_awning"],
        "mood_per_scene": {"scene_01": "quiet, fading dusk", "scene_03": "frenetic freedom, breathless arrival"},
        "time_of_day_variants": ["dusk", "night"],
        "scenes_used": ["scene_01", "scene_03"],
        "location_type": "exterior, street",
    },
    {
        "location_id": "loc_000_lu_xian",
        "name": "Lu Xian Brothel",
        "description": "The legendary brothel of the merchant quarter. Multi-story timber-frame building with lattice screens, silk lanterns in amber and rose lining corridors, carved wood and lacquered surfaces. Music, laughter, clinking porcelain.",
        "atmosphere": "Warm, perfumed, opulent. Silk lanterns cast amber and rose light. Pipa music drifts through floorboards.",
        "narrative_purpose": "Mei's cage — the institution she must escape",
        "material_palette": ["timber_frame", "silk_lanterns", "carved_wood", "lacquer", "tile_roof"],
        "architecture_keywords": ["multi_story", "corridors", "silk_lanterns", "sliding_doors", "lattice_screens"],
        "mood_per_scene": {"scene_01": "opulent captivity", "scene_03": "blurred passage, escape"},
        "time_of_day_variants": ["afternoon", "dusk", "evening", "night"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "location_type": "interior/exterior, brothel complex",
    },
    {
        "location_id": "loc_006_lu_xian_corridor",
        "name": "Lu Xian Corridor",
        "parent_location_id": "loc_000_lu_xian",
        "description": "Long dim corridor lined with silk lanterns in amber and rose. Wooden floorboards. Sliding doors to private rooms. Distant pipa music, women's laughter.",
        "atmosphere": "Amber and rose lantern light streaking past, sounds of the house",
        "narrative_purpose": "Mei's escape route — the passage she runs through to reach the street",
        "material_palette": ["wood_floorboards", "silk_lanterns", "sliding_doors"],
        "architecture_keywords": ["long_corridor", "silk_lanterns", "wooden_floors"],
        "mood_per_scene": {"scene_03": "blurred motion, escape, freedom"},
        "time_of_day_variants": ["evening"],
        "scenes_used": ["scene_03"],
        "location_type": "interior, corridor",
    },
]

for loc in locations_data:
    upsert_node(graph, "location", loc, prov(f"Location roster: {loc['name']} — {loc['description'][:80]}"))
    print(f"  [OK] Location: {loc['name']} ({loc['location_id']})")

graph.seeded_domains["locations"] = True
print(f"  Total locations: {len(graph.locations)}")

# ═══════════════════════════════════════════════════════════════════
# 4. PROP NODES
# ═══════════════════════════════════════════════════════════════════

props_data = [
    {
        "prop_id": "prop_001_coin_pouch",
        "name": "Coin Pouch",
        "description": "Small embroidered coin pouch. Modest, finite — everything Mei has earned from years of dancing and hosting. Embroidered stitching on fabric.",
        "narrative_significance": "Mei's entire savings — the physical weight of her life measured in a palm. Her wager stake.",
        "material_context": ["embroidered_fabric", "coins"],
        "associated_cast": ["cast_001_mei", "cast_003_min_zhu"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_008",
    },
    {
        "prop_id": "prop_002_letter",
        "name": "The Letter",
        "description": "Folded rice paper letter with precise edges. Mei's declaration of love to Lin, written before the story begins.",
        "narrative_significance": "The emotional core — carries Mei's love across distance. Read aloud by Lin as intercut counterpoint to the Go game.",
        "material_context": ["rice_paper", "ink"],
        "associated_cast": ["cast_001_mei", "cast_002_lin", "cast_005_lian"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "introduction_frame": "f_009",
    },
    {
        "prop_id": "prop_003_go_board",
        "name": "Go Board & Stones",
        "description": "Polished wood grid Go board with two bowls of black and white stones. Set on the mahogany table.",
        "narrative_significance": "The arena of the wager. The visual representation of Mei's strategic battle.",
        "material_context": ["polished_wood", "stone_pieces", "wooden_bowls"],
        "associated_cast": ["cast_001_mei", "cast_003_min_zhu"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_015",
    },
    {
        "prop_id": "prop_004_hair_ribbon",
        "name": "Hair Ribbon",
        "description": "Silk ribbon binding Mei's hair arrangement with jade combs. When pulled loose, her hair cascades free.",
        "narrative_significance": "Symbol of captivity. Left behind on the floor — she leaves it with her old life.",
        "material_context": ["silk"],
        "associated_cast": ["cast_001_mei"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_002",
    },
    {
        "prop_id": "prop_005_jade_combs",
        "name": "Jade Combs",
        "description": "Jade combs in Mei's hair, sitting in a porcelain dish on her vanity. Part of her courtesan regalia.",
        "narrative_significance": "Status markers — the trappings of her captivity that also make her beautiful.",
        "material_context": ["jade", "porcelain"],
        "associated_cast": ["cast_001_mei"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_001",
    },
    {
        "prop_id": "prop_006_tea_set",
        "name": "Tea Set",
        "description": "Ceramic tea set on a wooden tray. Teapot and cups. The vehicle of Mei's seduction.",
        "narrative_significance": "Mei's excuse to rise, cross behind Min Zhu, lean close — the instrument of her tactical seduction.",
        "material_context": ["ceramic", "wood_tray"],
        "associated_cast": ["cast_001_mei", "cast_003_min_zhu"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_015",
    },
    {
        "prop_id": "prop_007_fan",
        "name": "Min Zhu's Fan",
        "description": "Folding fan, carried in Min Zhu's right hand. His prop of authority and composure.",
        "narrative_significance": "Indicator of Min Zhu's control — snaps shut when surprised, taps when testing, lies forgotten when he loses focus.",
        "material_context": ["folding_paper", "bamboo_ribs"],
        "associated_cast": ["cast_003_min_zhu"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_016",
    },
    {
        "prop_id": "prop_008_oil_lantern",
        "name": "Lin's Oil Lantern",
        "description": "Single oil lantern on Lin's work table. Flame stretched tall in still air. The warm eye in the growing dark.",
        "narrative_significance": "Lin's beacon — the light that draws Mei across the street. Warm gold through door slats.",
        "material_context": ["brass", "glass", "oil"],
        "associated_cast": ["cast_002_lin"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "introduction_frame": "f_006",
    },
    {
        "prop_id": "prop_009_orchid",
        "name": "Lin's Orchid",
        "description": "The specific orchid Lin nursed back from browning — bent stem staked and bound, now upright with white petals open.",
        "narrative_significance": "Love as cultivation personified. Lin's tenderness with this plant is what Mei recognizes as love. Final petal on threshold resolves the motif.",
        "material_context": ["ceramic_pot", "soil", "white_petals", "bamboo_stake"],
        "associated_cast": ["cast_002_lin"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "introduction_frame": "f_006",
    },
    {
        "prop_id": "prop_010_bronze_mirror",
        "name": "Bronze Mirror",
        "description": "Bronze mirror on Mei's carved vanity, catching the amber glow. Mei's reflection watches her.",
        "narrative_significance": "The mirror reflects who she is — the courtesan image. She turns away from it toward the terrace and Lin.",
        "material_context": ["bronze"],
        "associated_cast": ["cast_001_mei"],
        "scenes_used": ["scene_01"],
        "introduction_frame": "f_001",
    },
]

for p in props_data:
    upsert_node(graph, "prop", p, prov(f"Prop tracking: {p['name']} — {p['narrative_significance'][:60]}"))
    print(f"  [OK] Prop: {p['name']} ({p['prop_id']})")

graph.seeded_domains["props"] = True
print(f"  Total props: {len(graph.props)}")

# ═══════════════════════════════════════════════════════════════════
# 5. SCENE NODES
# ═══════════════════════════════════════════════════════════════════

scenes_data = [
    {
        "scene_id": "scene_01",
        "scene_number": 1,
        "title": "The Terrace at Dusk",
        "location_id": "loc_001_mei_chamber",
        "time_of_day": "dusk",
        "int_ext": "INT/EXT",
        "scene_heading": "INT. MEI'S CHAMBER, LU XIAN BROTHEL — LATE AFTERNOON",
        "mood_keywords": ["contemplative", "yearning", "amber", "resolve", "slow-burn"],
        "pacing": "slow-burn, contemplative, building toward resolve",
        "emotional_arc": "Yearning → decision → commitment → terrified hope",
        "cast_present": ["cast_001_mei", "cast_005_lian", "cast_002_lin"],
        "props_present": ["prop_001_coin_pouch", "prop_002_letter", "prop_004_hair_ribbon", "prop_005_jade_combs", "prop_010_bronze_mirror", "prop_008_oil_lantern", "prop_009_orchid"],
        "entry_conditions": "Mei dressed in full courtesan regalia at vanity. Lian arranging cosmetics. Lin tending orchids below, unaware.",
        "exit_conditions": "Mei on terrace gripping railing, coin pouch in fist. Lian delivering letter to Lin. Lanterns igniting behind Mei. Night approaching.",
        "continuity_notes": [
            "Coin pouch introduced at dresser (beat 8), held at scene end",
            "Letter dispatched via Lian — Lin receives it",
            "Blue kimono established — same through all scenes",
            "Hair pinned with jade combs — will be let down in Scene 2",
            "Lanterns begin lighting at dusk — time marker",
        ],
    },
    {
        "scene_id": "scene_02",
        "scene_number": 2,
        "title": "The Wager",
        "location_id": "loc_004_mei_private_room",
        "time_of_day": "night",
        "int_ext": "INT",
        "scene_heading": "INT. MEI'S PRIVATE ROOM, LU XIAN — EVENING",
        "mood_keywords": ["tense", "seductive", "intimate", "strategic", "building"],
        "pacing": "tense, seductive, building — with intercut lyrical counterpoint",
        "emotional_arc": "Controlled tension → losing position → seduction gambit → fantasy → turning point → victory → shaking release",
        "cast_present": ["cast_001_mei", "cast_003_min_zhu", "cast_002_lin"],
        "props_present": ["prop_001_coin_pouch", "prop_003_go_board", "prop_004_hair_ribbon", "prop_005_jade_combs", "prop_006_tea_set", "prop_007_fan", "prop_002_letter", "prop_008_oil_lantern", "prop_009_orchid"],
        "entry_conditions": "Mei seated at Go board, hair pinned, coin pouch beside board. Min Zhu arrives expecting pleasure. Lin in his shop with unread letter.",
        "exit_conditions": "Mei alone, hair loose, hands trembling on table — free. Min Zhu gone with coin pouch. Lin has read entire letter, standing, someone knocking.",
        "continuity_notes": [
            "Hair ribbon pulled during seduction — left on floor, NOT carried to Scene 3",
            "Coin pouch given to Min Zhu after defeat",
            "Blue kimono same garment",
            "Mei barefoot — slippers removed during game",
            "Go board remains showing finished game",
            "Lin has read letter fully, carries it to door",
        ],
    },
    {
        "scene_id": "scene_03",
        "scene_number": 3,
        "title": "The Door",
        "location_id": "loc_005_street",
        "time_of_day": "night",
        "int_ext": "INT/EXT",
        "scene_heading": "INT. MEI'S PRIVATE ROOM → EXT. STREET → INT. LIN'S FLOWER SHOP — EVENING",
        "mood_keywords": ["frenetic", "breathless", "beautiful", "tender", "stillness"],
        "pacing": "frenetic (the run) → breathless pause (at the door) → weight (the meeting) → stillness (the final frame)",
        "emotional_arc": "Sudden momentum → desperate freedom → hesitation → knock → recognition → awe → tenderness → home",
        "cast_present": ["cast_001_mei", "cast_002_lin"],
        "props_present": ["prop_002_letter", "prop_003_go_board", "prop_009_orchid", "prop_008_oil_lantern"],
        "entry_conditions": "Mei in private room, free, shaking. Lin in shop, letter in hand, moving toward door.",
        "exit_conditions": "Both inside Lin's shop. Door closed. Orchid petal on threshold.",
        "continuity_notes": [
            "Mei's hair wild and loose (from Scene 2)",
            "Mei barefoot (from Scene 2)",
            "Blue kimono dusty at hem from running",
            "Lin holds letter against chest",
            "Orchid petal on threshold — final image resolving flower motif",
        ],
    },
]

for s in scenes_data:
    upsert_node(graph, "scene", s, prov(f"Scene spec: {s['title']} — {s.get('emotional_arc', '')[:80]}"))
    print(f"  [OK] Scene: {s['title']} ({s['scene_id']})")

graph.seeded_domains["scenes"] = True
print(f"  Total scenes: {len(graph.scenes)}")

# ═══════════════════════════════════════════════════════════════════
# 6. RELATIONSHIP EDGES
# ═══════════════════════════════════════════════════════════════════

edges = [
    # Cast relationships
    ("cast_001_mei", "cast_002_lin", "alliance", "Mei loves Lin from afar, has watched him tend flowers for months"),
    ("cast_001_mei", "cast_003_min_zhu", "conflict", "Mei must outplay Min Zhu in Go to win her freedom"),
    ("cast_001_mei", "cast_005_lian", "alliance", "Lian is Mei's attendant and willing accomplice"),
    ("cast_004_chou", "cast_001_mei", "authority", "Madame Chou owns Mei's contract"),
    ("cast_003_min_zhu", "cast_001_mei", "aversion", "Min Zhu is a suitor who becomes the wager opponent"),
    # Possession edges
    ("cast_001_mei", "prop_001_coin_pouch", "possession", "Mei holds her coin pouch — everything she has earned"),
    ("cast_001_mei", "prop_002_letter", "possession", "Mei wrote the letter to Lin"),
    ("cast_003_min_zhu", "prop_007_fan", "possession", "Min Zhu carries his folding fan"),
    # Location containment
    ("loc_000_lu_xian", "cast_001_mei", "containment", "Mei is contained within Lu Xian brothel"),
    ("loc_003_lin_shop", "cast_002_lin", "containment", "Lin works in his flower shop"),
]

for src, tgt, etype, prose_text in edges:
    create_edge(graph, src, tgt, etype, prov(prose_text))
    print(f"  [OK] Edge: {src} --{etype}--> {tgt}")

graph.seeded_domains["edges_relationships"] = True
print(f"  Total edges: {len(graph.edges)}")

print("\n=== Stage B Complete: World, Cast, Locations, Props, Scenes, Edges seeded ===")
