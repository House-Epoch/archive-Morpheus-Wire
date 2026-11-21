# seed_world_and_entities.py — Stage A+B: Project config, world context, cast, locations, props, scenes
# graph, api, schema, and all types/functions are pre-loaded

from datetime import datetime, timezone

prov = lambda text, conf=1.0: Provenance(
    source_prose_chunk=text,
    generated_by="morpheus",
    confidence=conf,
    created_at=datetime.now(timezone.utc).isoformat(),
)

# ══════════════════════════════════════════════════════════════════════════════
# STAGE A — Project Node + Visual Direction
# ══════════════════════════════════════════════════════════════════════════════

graph.project.title = "Molly and Drew Test 3"
graph.project.pipeline = "story_upload"
graph.project.stickiness_level = 2
graph.project.stickiness_permission = "Preserve all original content. Smoothed transitions, tightened phrasing, minor stage directions permitted. No new plot elements, characters, or changed endings."
graph.project.output_size = "auto"
graph.project.aspect_ratio = "16:9"

# World Context
graph.project.world = schema.WorldContext(
    era="Contemporary / Present day",
    current_period="Modern America, 2020s",
    culture="Small-town American, working-class and middle-class families",
    clothing_norms="Casual American — jeans, t-shirts, work uniforms, loungewear at home. Bridal shop staff in modest professional attire.",
    social_norms="Close-knit community. Protective families. People with intellectual disabilities live semi-independently with family support.",
    social_structure="Family-centered. Parents as primary decision-makers for adult children with disabilities. Sibling loyalty runs deep.",
    biome="Suburban American small town",
    climate="Warm — late spring or summer. Long daylight hours, warm evenings.",
    technology_level="Modern — smartphones, FaceTime, cars, TV streaming",
    central_conflict="Two young adults with intellectual disabilities want to marry. Molly's father believes they cannot care for themselves and moves to separate them and sterilize Molly. The couple escapes.",
    genre="romance, drama, slice_of_life",
    mood="warm, nostalgic, intimate",
    themes="The right to love regardless of disability; protection vs. control; fairy-tale faith as courage",
    species="Human",
    architecture_style="American suburban — ranch houses, strip-mall shops, drive-in diners with neon",
    color_palette="Warm golds and tungsten for diner/studio; cool blues for night scenes; bright saturated for escape sequence",
    lighting_style="Naturalistic with motivated sources — fluorescent kitchen, sunlit studio, flashlight tent, dashboard glow, pre-dawn blue",
    principles="Authenticity of disability portrayal; emotional truth over spectacle; fairy-tale framing reflects characters' inner world",
    provenance=prov("Story foundation from skeleton + onboarding config"),
)

# Visual Direction
graph.project.visual = schema.VisualDirection(
    media_type="3d_animation",
    style_direction=["cinematic", "3d_animation"],
    genre_influence=["romance", "drama", "slice_of_life"],
    mood_palette=["warm", "nostalgic", "intimate"],
    visual_tone_per_act={
        "act_1": "Warm, golden, energetic — separate worlds converging in joy",
        "act_2": "Shifts from warm intimacy to cold harsh light — fairy tale shatters",
        "act_3": "Pre-dawn blue to blazing daylight — determination to triumphant escape",
    },
    style_prefix="3D animation, Pixar-quality rendering, expressive character animation, cinematic lighting, ",
    provenance=prov("Onboarding config: 3d_animation, cinematic"),
)

print("Stage A complete: Project + World + Visual Direction")

# ══════════════════════════════════════════════════════════════════════════════
# STAGE B — Cast Nodes
# ══════════════════════════════════════════════════════════════════════════════

cast_data = [
    {
        "cast_id": "cast_001_drew",
        "name": "Drew",
        "personality": "Earnest, explosive, romantic",
        "role": "protagonist",
        "arc_summary": "Carefree worker -> determined lover fighting for his future",
        "voice_notes": "Loud, energetic, speaks with full commitment. Drops volume only for sincere romantic moments. Uses movie references and superhero catchphrases naturally.",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "identity": {
            "age_descriptor": "late 20s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "stocky, athletic",
            "skin": "light",
            "hair_length": "short",
            "hair_style": "messy, slightly sweaty from work",
            "hair_color": "brown",
            "clothing": ["sweatband", "grease-streaked apron", "work shirt", "jeans"],
            "accessories": ["fanny pack"],
            "footwear": "sneakers",
            "physical_description": "Stocky young man in his late 20s with brown hair, light skin, energetic build. Sweatband on forehead, constantly in motion.",
            "wardrobe_description": "Work outfit: sweatband, grease-streaked apron over work shirt, jeans, fanny pack on hip, sneakers",
        },
        "voice": {
            "voice_description": "Energetic young adult male, full-bodied, loud when excited, drops to tender sincerity for romantic moments",
            "tone": "bright, earnest",
            "pitch": "medium-high",
            "delivery_style": "explosive bursts of energy, rapid-fire when excited, slow and deliberate when sincere",
            "tempo": "fast when excited, measured when emotional",
            "emotional_range": "wide — from explosive joy to quiet vulnerability to fierce determination",
        },
        "state_variants": {
            "work": {
                "state_tag": "work",
                "description": "Sweatband dark with effort, grease-streaked apron over work shirt, jeans, sneakers",
                "derived_from": "base",
                "trigger_frame": "f_002",
                "active_through": "f_007",
            },
            "arcade": {
                "state_tag": "arcade",
                "description": "Work shirt (apron/vest removed), jeans, fanny pack on hip, sneakers. No sweatband.",
                "derived_from": "base",
                "trigger_frame": "f_008",
                "active_through": "f_011",
            },
            "casual": {
                "state_tag": "casual",
                "description": "Clean work shirt, jeans, fanny pack on hip, sneakers. Bouquet of flowers in hand (Scene 1). Same outfit through Scene 2 celebration and Romeo scene.",
                "derived_from": "base",
                "trigger_frame": "f_012",
                "active_through": "f_052",
            },
            "escape": {
                "state_tag": "escape",
                "description": "Loud yellow Hawaiian shirt with tropical flowers (unbuttoned over undershirt), jeans, fanny pack stuffed with cash, aviator sunglasses pushed up on forehead, sneakers, duffel bag",
                "derived_from": "base",
                "trigger_frame": "f_069",
                "active_through": "f_085",
            },
        },
        "relationships": [
            {"target": "cast_002_molly", "type": "romance", "detail": "Deeply in love, proposes with plastic ring"},
            {"target": "cast_004_tyler", "type": "kinship", "detail": "Brothers — Drew is older"},
            {"target": "cast_006_serena", "type": "kinship", "detail": "Mother and son"},
        ],
    },
    {
        "cast_id": "cast_002_molly",
        "name": "Molly",
        "personality": "Warm, dreamy, resilient",
        "role": "protagonist",
        "arc_summary": "Sheltered dancer -> woman claiming her own life",
        "voice_notes": "Gentle, warm voice. Giggly when happy. Voice breaks with emotion when confronting her father. Professional warmth at work.",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "identity": {
            "age_descriptor": "27",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "petite, graceful",
            "skin": "light, fair",
            "hair_length": "medium-long",
            "hair_style": "in bun (ballet), down or loosely styled (work/casual)",
            "hair_color": "brown",
            "clothing": ["ballet leotard", "leg warmers", "ballet shoes"],
            "accessories": ["plastic diamond ring (from Drew)"],
            "footwear": "ballet shoes (studio), flats (work)",
            "physical_description": "Petite 27-year-old woman with brown hair, fair skin, graceful build. Features characteristic of Down syndrome — warm, expressive face.",
            "wardrobe_description": "Ballet: leotard, leg warmers, hair in bun, ballet shoes. Work: modest professional dress/blouse, hair down.",
        },
        "voice": {
            "voice_description": "Warm young adult female, gentle, giggly, voice cracks when emotional",
            "tone": "warm, genuine",
            "pitch": "medium",
            "delivery_style": "earnest, sometimes halting, genuine warmth",
            "tempo": "moderate, slows when emotional",
            "emotional_range": "from bubbly joy to quiet sadness to fierce defiance",
        },
        "state_variants": {
            "ballet": {
                "state_tag": "ballet",
                "description": "Ballet leotard, leg warmers, hair in tight bun, ballet shoes, powder on hands",
                "derived_from": "base",
                "trigger_frame": "f_005",
                "active_through": "f_007",
            },
            "work": {
                "state_tag": "work",
                "description": "Modest professional dress or blouse, hair down or loosely styled, flats. Plastic ring on finger (after proposal).",
                "derived_from": "base",
                "trigger_frame": "f_012",
                "active_through": "f_024",
            },
            "home_evening": {
                "state_tag": "home_evening",
                "description": "Casual pajamas/loungewear, hair down, bare feet. Plastic ring on finger. Popcorn bowl.",
                "derived_from": "base",
                "trigger_frame": "f_033",
                "active_through": "f_053",
            },
            "confrontation": {
                "state_tag": "confrontation",
                "description": "Same pajamas, tear-streaked face, swollen eyes, pale, shaking. Ring removed (thrown at Greg).",
                "derived_from": "home_evening",
                "trigger_frame": "f_058",
                "active_through": "f_062",
            },
            "work_escape": {
                "state_tag": "work_escape",
                "description": "Professional bridal shop attire (same as work). Adds backpack slung over one shoulder, wedding dress draped over arm on hanger.",
                "derived_from": "work",
                "trigger_frame": "f_075",
                "active_through": "f_085",
            },
        },
        "relationships": [
            {"target": "cast_001_drew", "type": "romance", "detail": "Accepts proposal, deeply in love"},
            {"target": "cast_003_greg", "type": "kinship", "detail": "Father-daughter, becomes conflicted"},
            {"target": "cast_007_julie", "type": "kinship", "detail": "Mother-daughter, supportive"},
        ],
    },
    {
        "cast_id": "cast_003_greg",
        "name": "Greg",
        "personality": "Protective, fearful, rigid",
        "role": "antagonist",
        "arc_summary": "Worried parent -> grief-stricken man choosing control over trust",
        "voice_notes": "Authoritative voice that cracks under pressure. Starts commanding, ends hollow. Deep voice, measured until it erupts.",
        "scenes_present": ["scene_02"],
        "identity": {
            "age_descriptor": "50s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "average to stocky, dad build",
            "skin": "medium",
            "hair_length": "short",
            "hair_style": "thinning, slightly disheveled from bed",
            "hair_color": "grey-brown",
            "clothing": ["pajama pants", "t-shirt"],
            "footwear": "bare feet",
            "physical_description": "Man in his 50s, average build going soft, grey-brown thinning hair. Tired eyes, reading glasses. Bare feet throughout.",
            "wardrobe_description": "Sleepwear: pajama pants, t-shirt, bare feet. Reading glasses.",
        },
        "voice": {
            "voice_description": "Deep male voice, authoritative, cracks under emotion",
            "tone": "commanding, then raw",
            "pitch": "low-medium",
            "delivery_style": "pacing speech, builds to eruptions, then drops to hollow whisper",
            "tempo": "accelerates when agitated, slows when vulnerable",
            "emotional_range": "controlled authority to raw terror to hollow defeat",
        },
        "state_variants": {},
        "relationships": [
            {"target": "cast_002_molly", "type": "kinship", "detail": "Father — protective to the point of control"},
            {"target": "cast_007_julie", "type": "kinship", "detail": "Married — growing apart over Molly's future"},
        ],
    },
    {
        "cast_id": "cast_004_tyler",
        "name": "Tyler",
        "personality": "Laid-back, loyal, amused",
        "role": "supporting",
        "arc_summary": "Amused sibling -> helpless witness",
        "voice_notes": "Relaxed, bro energy. Casual slang. Voice rises in genuine excitement for Drew. Devastated shriek when car is gone.",
        "scenes_present": ["scene_02", "scene_03"],
        "identity": {
            "age_descriptor": "early 20s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "lean, athletic",
            "skin": "light",
            "hair_length": "medium",
            "hair_style": "casual, slightly tousled",
            "hair_color": "brown",
            "clothing": ["casual t-shirt", "jeans"],
            "physical_description": "Lean young man in early 20s, brown hair, relaxed posture. Drew's younger brother.",
            "wardrobe_description": "Home casual: t-shirt, jeans. Car wax scene: shirtless, shorts. Work: grease-stained mechanic uniform.",
        },
        "voice": {
            "voice_description": "Young male, relaxed, bro energy",
            "tone": "laid-back, amused",
            "pitch": "medium",
            "delivery_style": "casual, punctuated by bursts of real emotion",
            "tempo": "easy-going",
            "emotional_range": "amused to genuinely touched to devastated",
        },
        "state_variants": {
            "home_casual": {
                "state_tag": "home_casual",
                "description": "Casual t-shirt, jeans, sneakers. On couch with Katie.",
                "derived_from": "base",
                "trigger_frame": "f_027",
                "active_through": "f_032",
            },
            "car_wax": {
                "state_tag": "car_wax",
                "description": "Shirtless, shorts, microfiber cloth in hand, outdoors in sun, sneakers",
                "derived_from": "base",
                "trigger_frame": "f_066",
                "active_through": "f_068",
            },
            "work_morning": {
                "state_tag": "work_morning",
                "description": "Grease-stained mechanic uniform with name patch, work boots",
                "derived_from": "base",
                "trigger_frame": "f_077",
                "active_through": "f_080",
            },
        },
        "relationships": [
            {"target": "cast_001_drew", "type": "kinship", "detail": "Brothers — Tyler is younger"},
            {"target": "cast_005_katie", "type": "romance", "detail": "Girlfriend"},
            {"target": "cast_006_serena", "type": "kinship", "detail": "Mother and son"},
        ],
    },
    {
        "cast_id": "cast_005_katie",
        "name": "Katie",
        "personality": "Sweet, observant",
        "role": "background",
        "arc_summary": "Functional — no arc",
        "voice_notes": "Soft-spoken, warm, whisper-like delivery",
        "scenes_present": ["scene_02"],
        "identity": {
            "age_descriptor": "early 20s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "slim",
            "skin": "light",
            "hair_length": "long",
            "hair_style": "loose, casual",
            "hair_color": "blonde",
            "clothing": ["casual top", "jeans"],
            "physical_description": "Slim young woman in early 20s, blonde hair, sweet expression. Tyler's girlfriend.",
            "wardrobe_description": "Casual: comfortable top, jeans",
        },
        "voice": {
            "voice_description": "Soft young female voice, warm, observant",
            "tone": "sweet, intimate",
            "pitch": "medium-high",
            "delivery_style": "quiet, almost whispered",
            "tempo": "gentle",
            "emotional_range": "narrow — sweet observation, quiet delight",
        },
        "state_variants": {},
        "relationships": [
            {"target": "cast_004_tyler", "type": "romance", "detail": "Girlfriend"},
        ],
    },
    {
        "cast_id": "cast_006_serena",
        "name": "Serena",
        "personality": "Exhausted, caring, conflicted",
        "role": "supporting",
        "arc_summary": "Background caretaker -> the one who has to pick up the pieces",
        "voice_notes": "Tired voice, carries weight. Strained patience. Each word costs her something.",
        "scenes_present": ["scene_02"],
        "identity": {
            "age_descriptor": "40s-50s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "average",
            "skin": "medium",
            "hair_length": "medium",
            "hair_style": "wrapped in damp towel (initial), down later",
            "hair_color": "brown with grey streaks",
            "clothing": ["nurse scrubs"],
            "physical_description": "Woman in her 40s-50s, average build, showing fatigue from long shifts. Brown hair with grey streaks. Lines of exhaustion around eyes.",
            "wardrobe_description": "Nurse scrubs wrinkled from a long shift. Hair initially wrapped in damp towel, later down.",
        },
        "voice": {
            "voice_description": "Mature female, tired, strained patience",
            "tone": "weary, careful",
            "pitch": "medium-low",
            "delivery_style": "measured, each word deliberate, breaks under pressure",
            "tempo": "slow, weighted",
            "emotional_range": "alarm to forced calm to devastation",
        },
        "state_variants": {
            "home_towel": {
                "state_tag": "home_towel",
                "description": "Nurse scrubs wrinkled from long shift, hair wrapped in damp towel, frazzled expression",
                "derived_from": "base",
                "trigger_frame": "f_030",
                "active_through": "f_032",
            },
            "driving": {
                "state_tag": "driving",
                "description": "Same nurse scrubs, towel removed, hair down loose, exhausted expression",
                "derived_from": "home_towel",
                "trigger_frame": "f_048",
                "active_through": "f_052",
            },
        },
        "relationships": [
            {"target": "cast_001_drew", "type": "kinship", "detail": "Mother"},
            {"target": "cast_004_tyler", "type": "kinship", "detail": "Mother"},
        ],
    },
    {
        "cast_id": "cast_007_julie",
        "name": "Julie",
        "personality": "Patient, empathetic, grounded",
        "role": "supporting",
        "arc_summary": "Quiet supporter -> the moral compass who challenges Greg",
        "voice_notes": "Calm, steady voice. Doesn't raise volume — raises clarity. When she speaks, the room listens.",
        "scenes_present": ["scene_02"],
        "identity": {
            "age_descriptor": "50s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "average",
            "skin": "medium",
            "hair_length": "medium",
            "hair_style": "sleep-disheveled",
            "hair_color": "brown",
            "clothing": ["robe over sleepwear"],
            "physical_description": "Woman in her 50s, calm demeanor, brown hair disheveled from sleep. Steady eyes, patient posture.",
            "wardrobe_description": "Robe over sleepwear throughout. Bare feet or slippers.",
        },
        "voice": {
            "voice_description": "Mature female, calm authority, steady",
            "tone": "patient, direct",
            "pitch": "medium",
            "delivery_style": "measured, builds force through clarity not volume",
            "tempo": "deliberate",
            "emotional_range": "calm steadiness to gentle force to contained grief",
        },
        "state_variants": {},
        "relationships": [
            {"target": "cast_003_greg", "type": "kinship", "detail": "Married, growing apart over Molly"},
            {"target": "cast_002_molly", "type": "kinship", "detail": "Mother — supportive, empathetic"},
        ],
    },
    {
        "cast_id": "cast_008_shift_supervisor",
        "name": "Shift Supervisor",
        "personality": "Encouraging, efficient",
        "role": "background",
        "arc_summary": "Functional — no arc",
        "voice_notes": "Professional, warm, diner energy",
        "scenes_present": ["scene_01"],
        "identity": {
            "age_descriptor": "30s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "medium",
            "skin": "medium",
            "hair_length": "short",
            "hair_style": "neat",
            "hair_color": "dark brown",
            "clothing": ["diner uniform", "apron"],
            "physical_description": "Man in his 30s, diner uniform and apron, efficient movements.",
            "wardrobe_description": "Snow White Drive-In uniform: work shirt, apron, name tag",
        },
        "voice": {
            "voice_description": "Adult male, professional warmth, diner energy",
            "tone": "encouraging, matter-of-fact",
            "pitch": "medium",
            "delivery_style": "efficient, supportive",
            "tempo": "brisk",
            "emotional_range": "narrow — encouraging to amused",
        },
        "state_variants": {},
        "relationships": [],
    },
    {
        "cast_id": "cast_009_sales_lady",
        "name": "Sales Lady",
        "personality": "Professional, smooth",
        "role": "background",
        "arc_summary": "Functional — no arc",
        "voice_notes": "Polished, professional warmth",
        "scenes_present": ["scene_01"],
        "identity": {
            "age_descriptor": "30s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "slim",
            "skin": "light",
            "hair_length": "medium",
            "hair_style": "professional updo",
            "hair_color": "dark",
            "clothing": ["professional dress", "heels"],
            "physical_description": "Polished woman in her 30s, professional appearance for bridal shop.",
            "wardrobe_description": "Professional bridal shop attire: tasteful dress, heels",
        },
        "voice": {
            "voice_description": "Professional female, polished",
            "tone": "smooth, warm",
            "pitch": "medium",
            "delivery_style": "polished",
            "tempo": "moderate",
            "emotional_range": "narrow — professional warmth",
        },
        "state_variants": {},
        "relationships": [],
    },
]

for c in cast_data:
    identity_data = c.pop("identity", {})
    voice_data = c.pop("voice", {})
    sv_data = c.pop("state_variants", {})
    rels = c.pop("relationships", [])
    scenes = c.pop("scenes_present", [])

    cast_node = CastNode(
        cast_id=c["cast_id"],
        name=c["name"],
        personality=c.get("personality", ""),
        role=c.get("role", "supporting"),
        arc_summary=c.get("arc_summary", ""),
        voice_notes=c.get("voice_notes", ""),
        identity=schema.CastIdentity(**identity_data),
        voice=schema.CastVoice(**voice_data),
        relationships=rels,
        scenes_present=scenes,
        scene_count=len(scenes),
        first_appearance=scenes[0] if scenes else None,
        state_variants={k: schema.CastStateVariant(**v) for k, v in sv_data.items()},
        provenance=prov(f"Character roster: {c['name']}"),
    )
    graph.cast[cast_node.cast_id] = cast_node
    print(f"  Seeded cast: {cast_node.name} ({cast_node.cast_id})")

print(f"Total cast: {len(graph.cast)}")

# ══════════════════════════════════════════════════════════════════════════════
# LOCATIONS
# ══════════════════════════════════════════════════════════════════════════════

locations_data = [
    {
        "location_id": "loc_001_snow_white_ext",
        "name": "Snow White Drive-In (EXT)",
        "parent_location_id": None,
        "description": "Bustling drive-in restaurant exterior. Cherry-red neon sign towers above. Picnic tables, families with milkshakes and fries. Asphalt parking lot baking in the sun.",
        "atmosphere": "Warm sunlight, cheerful bustle, sizzle and clatter from within",
        "narrative_purpose": "Drew's work world — establishes his energy and joy",
        "material_palette": ["asphalt", "painted metal", "neon glass", "weathered wood picnic tables", "chrome"],
        "architecture_keywords": ["American drive-in", "retro", "neon sign", "outdoor dining"],
        "directions": {"north": "Parking lot, cars lined up", "south": "Road and passing traffic", "east": "Kitchen entrance and counter window", "west": "Neon sign tower, picnic area"},
        "mood_per_scene": {"scene_01": "lively, warm, bustling"},
        "time_of_day_variants": ["afternoon", "night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_002_snow_white_int",
        "name": "Snow White Drive-In (INT Kitchen)",
        "parent_location_id": "loc_001_snow_white_ext",
        "description": "Commercial diner kitchen. Grease-slick steel surfaces, clattering pans, fryer baskets hissing. Flat-top grill center stage. Tickets streaming in on spinning wheel. Fluorescent strip lighting.",
        "atmosphere": "Smoke, sizzle, steam. Overlapping voices. Frantic energy under fluorescent glare.",
        "narrative_purpose": "Drew's battlefield — where he excels and shines",
        "material_palette": ["stainless steel", "grease-slick surfaces", "chrome", "linoleum floor", "fluorescent tubes"],
        "architecture_keywords": ["commercial kitchen", "flat-top grill", "pickup window", "ticket wheel"],
        "directions": {"north": "Pickup window to front counter", "south": "Walk-in cooler, meat drawer", "east": "Fryer station, fry bowls", "west": "Prep counter, bun racks"},
        "mood_per_scene": {"scene_01": "frenetic, hot, energized"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_003_ballet_studio",
        "name": "Ballet Studio",
        "description": "Sunlit dance studio with tall windows. Hardwood floors glowing warm. Full-wall mirrors doubling the room into infinity. Barre along one wall. Powder motes drifting in light beams.",
        "atmosphere": "Soft piano score, powder motes like slow snow, warm sunlight through tall windows",
        "narrative_purpose": "Molly's sanctuary — where she's fully herself",
        "material_palette": ["polished hardwood", "glass mirrors", "wooden barre", "natural light"],
        "architecture_keywords": ["dance studio", "barre", "full mirrors", "tall windows"],
        "directions": {"north": "Full wall of mirrors", "south": "Tall windows letting in sunlight", "east": "Barre along wall", "west": "Entrance, piano in corner"},
        "mood_per_scene": {"scene_01": "lyrical, graceful, radiant"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_004_arcade_corner",
        "name": "Snow White Arcade Corner",
        "parent_location_id": "loc_001_snow_white_ext",
        "description": "Dim corner of the shuttered diner. Single claw machine glowing electric blue and pink. Pile of empty plastic capsules on linoleum floor. Everything else dark and closed.",
        "atmosphere": "Dim, neon glow from claw machine, dead silence except machine hum",
        "narrative_purpose": "Drew's quest for the ring — intimate, focused, triumphant",
        "material_palette": ["linoleum floor", "glass claw machine", "neon tubes", "plastic capsules"],
        "architecture_keywords": ["arcade corner", "claw machine", "dim interior"],
        "directions": {"north": "Dark shuttered dining area", "east": "Claw machine glowing in corner", "west": "Exit to parking lot"},
        "mood_per_scene": {"scene_01": "tense, focused, then euphoric"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_005_white_room",
        "name": "The White Room (Bridal Shop)",
        "description": "Bright bridal shop. White gowns on padded hangers, lace veils on mannequin heads, glass jewelry cases catching window light. Three-panel mirror. Bell over the door. Soft music plays.",
        "atmosphere": "Soft white light, gentle music, fabric rustling, bell chimes",
        "narrative_purpose": "Where Drew and Molly's worlds converge — proposal site and later escape rendezvous",
        "material_palette": ["white satin", "lace", "tulle", "glass display cases", "mirrors", "plush carpet"],
        "architecture_keywords": ["bridal shop", "dress racks", "three-panel mirror", "jewelry counter", "door bell"],
        "directions": {"north": "Entrance with door bell, front desk, jewelry counter", "south": "Clothing racks, dense dress displays", "east": "Three-panel mirror, posing area", "west": "Side door to parking lot"},
        "mood_per_scene": {"scene_01": "soft, dreamy, culminating in joy", "scene_03": "secretive urgency beneath professional surface"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_01", "scene_03"],
    },
    {
        "location_id": "loc_005b_white_room_ext",
        "name": "The White Room (EXT / Parking Lot)",
        "parent_location_id": "loc_005_white_room",
        "description": "Bridal shop exterior and parking lot. Glass door, bright sunlight. Side door for staff. Parking spaces with a gleaming black Dodge Charger.",
        "atmosphere": "Full sun, heat shimmer on asphalt, chrome reflections",
        "narrative_purpose": "Drew arrives for proposal; escape departure point",
        "material_palette": ["asphalt", "glass storefront", "chrome", "car paint"],
        "directions": {"north": "Shop glass entrance", "south": "Parking lot, street beyond", "east": "Side of building, staff door", "west": "Adjacent shops"},
        "mood_per_scene": {"scene_01": "anticipation, Drew arriving", "scene_03": "triumphant departure"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_01", "scene_03"],
    },
    {
        "location_id": "loc_006_neighborhood_street",
        "name": "Neighborhood Street",
        "description": "Suburban street with long afternoon shadows. Sprinklers ticking on corner lawns. Sidewalks, driveways, a dog on a porch.",
        "atmosphere": "Golden hour suburban warmth, sprinkler sounds, distant neighborhood noises",
        "narrative_purpose": "Drew's triumphant bike ride announcing his engagement",
        "material_palette": ["asphalt road", "concrete sidewalk", "green lawns", "vinyl siding"],
        "architecture_keywords": ["suburban houses", "driveways", "mailboxes"],
        "directions": {"north": "Drew's house at end of street", "south": "Street stretching toward town", "east": "Row of houses, lawns", "west": "More houses, sprinklers"},
        "mood_per_scene": {"scene_02": "golden, exuberant, carefree"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_007_drew_house_living",
        "name": "Drew's House — Living Room",
        "description": "Lived-in living room. Mismatched pillows, blanket bunched on armrest. Light filtering through half-closed blinds. Couch, TV playing.",
        "atmosphere": "Warm, casual, comfortable clutter",
        "narrative_purpose": "Drew's celebration announcement — family hub",
        "material_palette": ["fabric couch", "carpet", "wood furniture", "window blinds"],
        "architecture_keywords": ["suburban living room", "couch", "TV", "hallway door"],
        "directions": {"north": "Front door, small foyer", "south": "Hallway to bedrooms and kitchen", "east": "Windows with half-closed blinds", "west": "TV on stand, couch facing it"},
        "mood_per_scene": {"scene_02": "joyful chaos, then group hug with undercurrent"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_008_molly_room",
        "name": "Molly's Room",
        "description": "Pastel walls, stuffed animal collection on shelf, fairy lights along headboard. Princess tent in corner. Second-story window overlooking backyard. TV for movie watching.",
        "atmosphere": "Warm fairy lights, soft colors, intimate and personal",
        "narrative_purpose": "Molly's private world — movie watching, tent scene, confrontation departure",
        "material_palette": ["pastel painted walls", "plush carpet", "fairy lights", "fabric tent", "stuffed animals"],
        "architecture_keywords": ["second-floor bedroom", "window overlooking backyard", "princess tent", "fairy lights"],
        "directions": {"north": "Door to hallway", "south": "Window overlooking backyard/shed", "east": "Bed with fairy lights, stuffed animals", "west": "Princess tent in corner, TV"},
        "mood_per_scene": {"scene_02": "dreamy warmth -> violated sanctuary -> prison"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_009_molly_backyard",
        "name": "Molly's House — Backyard",
        "description": "Moonlit backyard. Garden shed to the right with a ladder leaning against it. Coiled hose. Second-story window glowing warm above.",
        "atmosphere": "Blue-silver moonlight, quiet night, crickets",
        "narrative_purpose": "Romeo & Juliet balcony scene — Drew below, Molly above",
        "material_palette": ["grass", "wooden shed", "aluminum ladder", "moonlight"],
        "directions": {"north": "Back of Molly's house, second-story window above", "south": "Garden shed, ladder, fence", "east": "Side yard", "west": "Side yard"},
        "mood_per_scene": {"scene_02": "romantic, classic, moonlit intimacy"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_010_greg_julie_bedroom",
        "name": "Greg & Julie's Bedroom",
        "description": "Master bedroom in muted darkness. Laptop glow on Greg's lap. Julie curled asleep beside him. Pillows, bedcovers, nightstand with lamp.",
        "atmosphere": "Laptop screen glow, sleeping wife, quiet domestic night",
        "narrative_purpose": "Greg's vigilance point — hears disturbances, leads to discovery",
        "material_palette": ["cotton bedding", "wood nightstand", "laptop screen glow"],
        "directions": {"north": "Door to hallway/stairs", "east": "Window, curtains drawn", "west": "Closet"},
        "mood_per_scene": {"scene_02": "quiet routine, then suspicion building"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_011_molly_hallway",
        "name": "Molly's House — Upstairs Hallway",
        "description": "Dark narrow hallway. Family photos on walls barely visible. Light leaking from under Molly's door at far end. Carpet muffling footsteps.",
        "atmosphere": "Dark, tense, faint light and giggling from behind a door",
        "narrative_purpose": "Greg's approach — building dread before the bust",
        "material_palette": ["carpet", "framed photos", "painted walls", "door frame"],
        "directions": {"north": "Stairs down to living room/master bedroom", "south": "Molly's bedroom door with light underneath"},
        "mood_per_scene": {"scene_02": "creeping dread, investigative tension"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_012_serena_car",
        "name": "Serena's Car (INT)",
        "description": "Dark car interior. Dashboard glow catching bottom of two faces. Street is dead quiet outside. Single porch light buzzing through windshield.",
        "atmosphere": "Claustrophobic silence, dashboard glow, moth on windshield",
        "narrative_purpose": "Serena confronts Drew — crushing silence and heartbreak",
        "material_palette": ["car upholstery", "dashboard plastic", "glass windshield", "dome light"],
        "directions": {"north": "Windshield view of dark driveway/porch light"},
        "mood_per_scene": {"scene_02": "suffocating, heartbreaking silence"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_013_molly_living_room",
        "name": "Molly's House — Living Room",
        "description": "Dim living room with single lamp on. Staircase rises along back wall to second-floor balcony overlooking the room. Family photos climb the wall alongside the steps. Hardwood floor.",
        "atmosphere": "Dim lamplight, echoing space, staircase creating vertical drama",
        "narrative_purpose": "The argument arena — Greg/Julie fight, Molly's balcony confrontation",
        "material_palette": ["hardwood floor", "wood staircase railing", "lamp light", "family photos"],
        "architecture_keywords": ["open staircase to second floor", "balcony overlook", "living room with lamp"],
        "directions": {"north": "Staircase to second floor balcony", "south": "Dark window, sofa", "east": "Hallway to bedrooms", "west": "Dining area, chair"},
        "mood_per_scene": {"scene_02": "escalating argument -> explosive confrontation -> hollow aftermath"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_014_drew_bedroom",
        "name": "Drew's Bedroom",
        "description": "Part gym, part sanctuary. Bench press in one corner, weights racked unevenly. Power Rangers poster above headboard. Nightstand with phone. Closet with clothes. Morning light through blinds.",
        "atmosphere": "Grey morning seeping in, personal space, determination",
        "narrative_purpose": "Drew's phone desperation, then the idea, then packing for Vegas",
        "material_palette": ["weights", "metal rack", "poster", "bedding", "closet"],
        "directions": {"north": "Door to hallway", "south": "Window with blinds", "east": "Bench press, weights, poster", "west": "Closet, dresser with mirror"},
        "mood_per_scene": {"scene_03": "frustration -> determination -> quiet purpose"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_015_drew_driveway",
        "name": "Drew's House — Driveway",
        "description": "Suburban driveway. Tyler's Dodge Charger under fitted cover. Trash can at curb. Side door to house. Morning light.",
        "atmosphere": "Pre-dawn blue silence -> morning sunlight",
        "narrative_purpose": "Tyler waxes car (setup), Drew steals car (heist), Tyler discovers empty driveway (devastation)",
        "material_palette": ["asphalt driveway", "car cover fabric", "chrome trim", "plastic trash can"],
        "directions": {"north": "House, side door", "south": "Street, curb, trash can", "east": "Side yard", "west": "Garage area"},
        "mood_per_scene": {"scene_03": "peaceful setup -> pre-dawn heist tension -> morning shock"},
        "time_of_day_variants": ["dawn", "morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_016_drew_kitchen",
        "name": "Drew's House — Kitchen",
        "description": "Small clean kitchen. Magnets on fridge, chore chart on wall. Coffee pot, toaster. Key rack by door.",
        "atmosphere": "Bright morning, domestic routine",
        "narrative_purpose": "Tyler reaches for missing keys — discovery begins",
        "material_palette": ["kitchen tile", "fridge magnets", "coffee pot", "toaster"],
        "directions": {"north": "Door to hallway", "east": "Window over sink", "west": "Key rack by back door"},
        "mood_per_scene": {"scene_03": "routine normalcy -> dawning horror"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"],
    },
]

for loc in locations_data:
    dirs_data = loc.pop("directions", {})
    loc_node = LocationNode(
        location_id=loc["location_id"],
        name=loc["name"],
        parent_location_id=loc.get("parent_location_id"),
        description=loc.get("description", ""),
        atmosphere=loc.get("atmosphere", ""),
        narrative_purpose=loc.get("narrative_purpose", ""),
        material_palette=loc.get("material_palette", []),
        architecture_keywords=loc.get("architecture_keywords", []),
        directions=schema.LocationDirections(**dirs_data),
        mood_per_scene=loc.get("mood_per_scene", {}),
        time_of_day_variants=loc.get("time_of_day_variants", []),
        scenes_used=loc.get("scenes_used", []),
        provenance=prov(f"Location roster: {loc['name']}"),
    )
    graph.locations[loc_node.location_id] = loc_node
    print(f"  Seeded location: {loc_node.name}")

print(f"Total locations: {len(graph.locations)}")

# ══════════════════════════════════════════════════════════════════════════════
# PROPS
# ══════════════════════════════════════════════════════════════════════════════

props_data = [
    {
        "prop_id": "prop_001_plastic_ring",
        "name": "Plastic Diamond Ring",
        "description": "Cheap plastic diamond ring from claw machine. Tiny, weightless, glinting under light. Held like a priceless gem.",
        "narrative_significance": "The symbol of Drew and Molly's love. Won from claw machine, used in proposal, thrown at Greg in defiance. Its absence in Scene 3 marks the loss and the choice.",
        "material_context": ["plastic", "fake diamond", "clear capsule"],
        "associated_cast": ["cast_001_drew", "cast_002_molly", "cast_003_greg"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_010",
    },
    {
        "prop_id": "prop_002_fanny_pack",
        "name": "Drew's Fanny Pack",
        "description": "Well-worn fanny pack strapped to Drew's hip. Contains quarters, then the ring, then cash for the escape.",
        "narrative_significance": "Drew's constant companion — tracks his journey. Holds quarters (hope), ring (love), cash (escape).",
        "material_context": ["nylon", "zipper", "buckle"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "introduction_frame": "f_008",
    },
    {
        "prop_id": "prop_003_drews_bike",
        "name": "Drew's Bike",
        "description": "Drew's bicycle with helmet. His transportation until he steals the car.",
        "narrative_significance": "Freedom and independence within his current world. Replaced by the Charger when he exceeds his old boundaries.",
        "material_context": ["metal frame", "rubber tires", "helmet"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "introduction_frame": "f_012",
    },
    {
        "prop_id": "prop_004_bouquet",
        "name": "Bouquet of Flowers",
        "description": "Slightly wild bouquet — grocery-store daisies and something purple. Bought by Drew for Molly.",
        "narrative_significance": "Drew's romantic gesture alongside the proposal",
        "material_context": ["fresh flowers", "paper/cellophane wrap"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_01"],
        "introduction_frame": "f_012",
    },
    {
        "prop_id": "prop_005_dodge_charger",
        "name": "Tyler's Dodge Charger",
        "description": "Black Dodge Charger with chrome wheels. Tyler's pride and joy. Gleaming paint, pine air freshener, leather conditioner smell.",
        "narrative_significance": "The getaway vehicle. Tyler lovingly maintains it; Drew steals it. Tyler's devastation is the cost of Drew's freedom.",
        "material_context": ["black car paint", "chrome", "leather interior", "asphalt"],
        "associated_cast": ["cast_004_tyler", "cast_001_drew"],
        "scenes_used": ["scene_03"],
        "introduction_frame": "f_066",
    },
    {
        "prop_id": "prop_006_toy_karaoke_mic",
        "name": "Toy Karaoke Microphone",
        "description": "Toy microphone that plays music. Drew grips it like a real mic, performs Elvis.",
        "narrative_significance": "The vehicle for Drew's Elvis performance — pure joy before the bust",
        "material_context": ["plastic", "toy speaker"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_042",
    },
    {
        "prop_id": "prop_007_princess_tent",
        "name": "Princess Tent",
        "description": "Fabric princess tent in Molly's room corner. Pink and purple fabric walls filter darkness. Flashlight creates warm glow inside.",
        "narrative_significance": "The private world Drew and Molly build together — small, magical, shattered by Greg's entrance",
        "material_context": ["fabric walls", "pink/purple tent material"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_039",
    },
    {
        "prop_id": "prop_008_wedding_dress",
        "name": "Wedding Dress",
        "description": "White wedding dress on padded hanger. Molly takes it from the shop for her escape to Vegas.",
        "narrative_significance": "Symbol of the fairy tale made real — she's going to her own wedding",
        "material_context": ["white satin", "lace", "padded hanger"],
        "associated_cast": ["cast_002_molly"],
        "scenes_used": ["scene_03"],
        "introduction_frame": "f_081",
    },
    {
        "prop_id": "prop_009_work_money_envelope",
        "name": "Work Money Envelope",
        "description": "Envelope propped against dresser mirror, written in Drew's handwriting: WORK MONEY. Contains cash bills.",
        "narrative_significance": "Drew's savings become the escape fund",
        "material_context": ["paper envelope", "cash bills"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"],
        "introduction_frame": "f_069",
    },
    {
        "prop_id": "prop_010_turkey_sandwich",
        "name": "Turkey Sandwich",
        "description": "Turkey sandwich in brown paper bag. Drew brings it as a peace offering to Molly's window.",
        "narrative_significance": "Drew's idea of a romantic gesture — endearingly practical",
        "material_context": ["brown paper bag", "sandwich"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_035",
    },
    {
        "prop_id": "prop_011_flashlight",
        "name": "Flashlight",
        "description": "Flashlight propped inside the princess tent, casting a warm circle of light.",
        "narrative_significance": "The only sun in the tent world — creates the intimate glow",
        "material_context": ["metal/plastic flashlight"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_039",
    },
]

for p in props_data:
    prop_node = PropNode(
        prop_id=p["prop_id"],
        name=p["name"],
        description=p["description"],
        narrative_significance=p["narrative_significance"],
        material_context=p.get("material_context", []),
        associated_cast=p.get("associated_cast", []),
        scenes_used=p.get("scenes_used", []),
        introduction_frame=p.get("introduction_frame"),
        provenance=prov(f"Continuity chain: {p['name']}"),
    )
    graph.props[prop_node.prop_id] = prop_node
    print(f"  Seeded prop: {prop_node.name}")

print(f"Total props: {len(graph.props)}")

# ══════════════════════════════════════════════════════════════════════════════
# SCENES
# ══════════════════════════════════════════════════════════════════════════════

scenes_data = [
    {
        "scene_id": "scene_01",
        "scene_number": 1,
        "title": "Two Worlds, One Ring",
        "scene_heading": "EXT/INT. SNOW WHITE DRIVE-IN / BALLET STUDIO / THE WHITE ROOM — DAY/NIGHT/DAY",
        "time_of_day": "afternoon",
        "int_ext": "INT/EXT",
        "mood_keywords": ["energetic", "lyrical", "romantic", "joyful"],
        "pacing": "high-tempo montage -> lyrical flow -> tense arcade -> building romantic crescendo",
        "emotional_arc": "Separate joy -> convergence -> proposal triumph",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_008_shift_supervisor", "cast_009_sales_lady"],
        "props_present": ["prop_001_plastic_ring", "prop_002_fanny_pack", "prop_003_drews_bike", "prop_004_bouquet"],
        "entry_conditions": "Drew mid-shift, energized. Molly in ballet class, focused. Separate worlds, no awareness of each other.",
        "exit_conditions": "Drew and Molly engaged with plastic ring. Pure triumph. No conflict awareness.",
        "continuity_notes": [
            "Plastic ring: introduced at claw machine, placed on Molly's finger at proposal",
            "Fanny pack: holds quarters, then ring. Drew's constant accessory.",
            "Drew's bike: parked outside White Room",
            "Bouquet: presented to Molly, referenced but not tracked further",
        ],
    },
    {
        "scene_id": "scene_02",
        "scene_number": 2,
        "title": "The World Breaks In",
        "scene_heading": "EXT/INT. NEIGHBORHOOD / DREW'S HOUSE / MOLLY'S HOUSE / SERENA'S CAR — AFTERNOON/NIGHT",
        "time_of_day": "afternoon",
        "int_ext": "INT/EXT",
        "mood_keywords": ["exuberant", "intimate", "tense", "devastating"],
        "pacing": "exuberant celebration -> dreamy intimacy -> creeping dread -> explosive confrontation -> crushing aftermath",
        "emotional_arc": "Euphoria -> warmth -> tension building -> explosion -> devastation",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_003_greg", "cast_004_tyler", "cast_005_katie", "cast_006_serena", "cast_007_julie"],
        "props_present": ["prop_001_plastic_ring", "prop_006_toy_karaoke_mic", "prop_007_princess_tent", "prop_010_turkey_sandwich", "prop_011_flashlight"],
        "entry_conditions": "Drew euphoric on bike. Molly at home dreamy. Tyler/Katie relaxed. Serena neutral. Greg/Julie in bed routine.",
        "exit_conditions": "Drew alone in dark car crushed. Molly crying in room, ring thrown. Greg holding ring, sterilization decision made. Julie alone in grief.",
        "continuity_notes": [
            "Plastic ring: thrown by Molly at Greg. Now in Greg's possession.",
            "Molly's phone: confiscated by Greg (referenced in Scene 3)",
            "Drew's emotional state: confused heartbreak -> determination in Scene 3",
            "Tyler's Dodge Charger: Tyler waxes it lovingly in Scene 3 setup",
        ],
    },
    {
        "scene_id": "scene_03",
        "scene_number": 3,
        "title": "The Great Escape",
        "scene_heading": "INT/EXT. DREW'S HOUSE / THE WHITE ROOM / PARKING LOT — MORNING/DAY",
        "time_of_day": "morning",
        "int_ext": "INT/EXT",
        "mood_keywords": ["frustrated", "determined", "secretive", "triumphant", "cinematic"],
        "pacing": "tense frustration -> building determination -> heist tension with comedy -> secretive urgency -> triumphant departure",
        "emotional_arc": "Desperation -> resolve -> planning -> heist -> triumph",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_004_tyler"],
        "props_present": ["prop_002_fanny_pack", "prop_003_drews_bike", "prop_005_dodge_charger", "prop_008_wedding_dress", "prop_009_work_money_envelope"],
        "entry_conditions": "Drew in bedroom, can't reach Molly. Molly at work, phone confiscated, sad. Tyler relaxed waxing car.",
        "exit_conditions": "Drew and Molly peeling out in Charger toward Vegas. Tyler devastated in empty driveway.",
        "continuity_notes": [
            "Fanny pack: now contains cash from work money envelope",
            "Hawaiian shirt + aviators: Drew's escape outfit from beat 15",
            "Wedding dress: Molly brings from shop, in back seat",
            "Dodge Charger: stolen from Tyler, the getaway vehicle",
            "Plastic ring: absent — Molly's finger is bare",
        ],
    },
]

for s in scenes_data:
    scene_node = SceneNode(
        scene_id=s["scene_id"],
        scene_number=s["scene_number"],
        title=s["title"],
        scene_heading=s.get("scene_heading", ""),
        time_of_day=s.get("time_of_day"),
        int_ext=s.get("int_ext", ""),
        mood_keywords=s.get("mood_keywords", []),
        pacing=s.get("pacing"),
        emotional_arc=s.get("emotional_arc"),
        cast_present=s.get("cast_present", []),
        props_present=s.get("props_present", []),
        entry_conditions=s.get("entry_conditions"),
        exit_conditions=s.get("exit_conditions"),
        continuity_notes=s.get("continuity_notes", []),
        provenance=prov(f"Scene spec: {s['title']}"),
    )
    graph.scenes[scene_node.scene_id] = scene_node
    graph.scene_order.append(scene_node.scene_id)
    print(f"  Seeded scene: {scene_node.title}")

print(f"Total scenes: {len(graph.scenes)}")

# Mark seeded domains
graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True
graph.seeded_domains["cast_identity"] = True
graph.seeded_domains["cast_voice"] = True
graph.seeded_domains["locations"] = True
graph.seeded_domains["props"] = True
graph.seeded_domains["scenes"] = True

# Create relationship edges
edges_data = [
    ("cast_001_drew", "cast_002_molly", "alliance", "Drew and Molly: romantic partners, deeply in love"),
    ("cast_001_drew", "cast_004_tyler", "kinship", "Brothers — Drew is older, Tyler is younger"),
    ("cast_001_drew", "cast_006_serena", "kinship", "Mother (Serena) and son (Drew)"),
    ("cast_004_tyler", "cast_006_serena", "kinship", "Mother (Serena) and son (Tyler)"),
    ("cast_004_tyler", "cast_005_katie", "alliance", "Tyler and Katie: dating, affectionate"),
    ("cast_002_molly", "cast_003_greg", "kinship", "Father (Greg) and daughter (Molly) — protective to controlling"),
    ("cast_002_molly", "cast_007_julie", "kinship", "Mother (Julie) and daughter (Molly) — supportive"),
    ("cast_003_greg", "cast_007_julie", "kinship", "Married couple — growing apart over Molly's future"),
    ("cast_003_greg", "cast_001_drew", "conflict", "Greg opposes Drew's relationship with Molly"),
]

for src, tgt, etype, desc in edges_data:
    edge = GraphEdge(
        source_id=src,
        target_id=tgt,
        edge_type=etype,
        evidence=[desc],
        provenance=prov(desc),
    )
    graph.edges.append(edge)

graph.seeded_domains["edges_relationships"] = True
print(f"  Seeded {len(edges_data)} relationship edges")

print("\n=== Stage A+B Complete ===")
print(f"Cast: {len(graph.cast)}, Locations: {len(graph.locations)}, Props: {len(graph.props)}, Scenes: {len(graph.scenes)}")
