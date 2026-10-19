# seed_world_and_entities.py — Stage A + B: Project config, world context, cast, locations, props, scenes, edges
# graph, api, schema, and all types/functions are pre-loaded

# Import types not in default namespace
WorldContext = schema.WorldContext
VisualDirection = schema.VisualDirection
NarrativeRole = schema.NarrativeRole
EntityType = schema.EntityType
LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()
prov = lambda text, conf=1.0: Provenance(source_prose_chunk=text, generated_by="morpheus", confidence=conf, created_at=now)

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE A — Project Node & Visual Direction
# ═══════════════════════════════════════════════════════════════════════════════

graph.project.title = "Molly and Drew"
graph.project.pipeline = "story_upload"
graph.project.stickiness_level = 2
graph.project.stickiness_permission = "Preserve all original content. Smoothed transitions, tightened phrasing, minor stage directions permitted. No new plot elements, characters, or changed endings."
graph.project.output_size = "short"
graph.project.aspect_ratio = "16:9"

# World Context
graph.project.world = WorldContext(
    era="Contemporary",
    current_period="Present day",
    culture="American small-town, working-class",
    clothing_norms="Modern casual American — work uniforms (apron, scrubs, mechanic coveralls), casual home clothes, special occasion dress-up",
    social_norms="Traditional family structure, protective parents of adult children with disabilities, siblings as allies",
    social_structure="Nuclear family units, close-knit community, workplace as second family. Power dynamic: parents retain authority over adult children with intellectual disabilities.",
    biome="Suburban American town",
    climate="Warm — summer or late spring, golden light",
    technology_level="Modern — smartphones, FaceTime, cars",
    technology_items="Smartphone, Dodge Charger, claw machine, toy karaoke mic, laptop",
    central_conflict="Two young adults with intellectual disabilities fight for their right to love, marry, and have children against parental opposition driven by fear.",
    conflict_factions="Drew & Molly (autonomy) vs. Greg (protection/control). Serena and Julie caught between.",
    conflict_stakes="Bodily autonomy, reproductive rights, the right to define one's own future.",
    genre="Romance, Drama, Slice of Life",
    mood="Warm, nostalgic, intimate — building to devastating confrontation, then defiant escape",
    themes="The right to love; protection vs. autonomy; innocence as strength",
    species="Human",
    architecture_style="American suburban: split-level homes, commercial strip (diner, dress shop), practical interiors",
    color_palette="Warm golds, neon reds (diner), soft pinks (ballet/tent), cool blues (night/moonlight), harsh whites (overhead light intrusion)",
    lighting_style="Naturalistic with motivated sources: sunlight, neon, grill-steam glow, fluorescent, moonlight, flashlight, laptop glow, headlights, dashboard green",
    principles="Earnestness over cynicism; every character's motivation is rooted in love; no villains, only fear",
    provenance=prov("Story foundation from skeleton + onboarding config"),
)

# Visual Direction
graph.project.visual = VisualDirection(
    media_type="live_action",
    style_direction=["cinematic", "indie_film"],
    genre_influence=["romance", "drama", "slice_of_life"],
    mood_palette=["warm", "nostalgic", "intimate"],
    visual_tone_per_act={
        "act_1": "Bright, kinetic, joyful Americana — golden daylight, steam and sizzle, graceful ballet light, warm shop glow",
        "act_2": "Golden celebration to moonlit romance to harsh overhead discovery to cold dark devastation",
        "act_3": "Gray morning desperation to bright determined action to golden triumphant escape",
    },
    style_prefix="Cinematic indie film, handheld naturalism, 35mm film grain, shallow depth of field, motivated lighting, ",
    provenance=prov("Onboarding config: live_action, cinematic, indie_film"),
)

graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True
print("Stage A complete: Project + World + Visual Direction seeded")

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Cast
# ═══════════════════════════════════════════════════════════════════════════════

cast_data = [
    {
        "cast_id": "cast_001_drew", "name": "Drew",
        "personality": "Exuberant, devoted, fearless",
        "role": "protagonist",
        "arc_summary": "Joyful innocence to determined defiance — from beloved diner cook to fearless eloper who steals a car for love",
        "voice_notes": "Loud, energetic, projects from the chest. Speaks with total sincerity and zero irony. Quotes Shakespeare and Power Rangers with equal reverence.",
        "relationships": [
            {"target": "cast_002_molly", "type": "romantic", "description": "Fiancee — pure, devoted love"},
            {"target": "cast_005_tyler", "type": "kinship", "description": "Younger brother — playful, supportive"},
            {"target": "cast_006_serena", "type": "kinship", "description": "Mother — loving but conflicted"},
        ],
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "identity": CastIdentity(
            age_descriptor="early 20s", gender="male", ethnicity="Caucasian",
            build="stocky, energetic", skin="light, flushed from exertion",
            hair_length="short", hair_style="messy, sweatband-pressed", hair_color="brown",
            clothing=["work apron", "sweatband", "t-shirt", "jeans"],
            clothing_style="casual workwear", footwear="sneakers",
            accessories=["fanny pack", "sweatband"],
            physical_description="Stocky young man in his early 20s with brown hair, energetic build, expressive face that shows every emotion without filter. Flushed cheeks from constant motion.",
            wardrobe_description="Dark work apron streaked with grease over a plain t-shirt, dark sweatband across forehead, fanny pack strapped at waist, jeans and sneakers.",
        ),
    },
    {
        "cast_id": "cast_002_molly", "name": "Molly",
        "personality": "Warm, dreamy, resilient",
        "role": "protagonist",
        "arc_summary": "Gentle contentment to fierce self-advocacy — from graceful dancer and warm shopkeeper to defiant woman who chooses her own future",
        "voice_notes": "Warm, genuine, slightly breathy. Giggles easily. Voice cracks when emotional. Can shift from sweet greeting to fierce declaration.",
        "relationships": [
            {"target": "cast_001_drew", "type": "romantic", "description": "Fiance — pure, devoted love"},
            {"target": "cast_003_greg", "type": "kinship", "description": "Father — loves him but defies his control"},
            {"target": "cast_004_julie", "type": "kinship", "description": "Mother — ally and protector"},
        ],
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "identity": CastIdentity(
            age_descriptor="27", gender="female", ethnicity="Caucasian",
            build="slender, graceful", skin="fair",
            hair_length="medium-long", hair_style="loose and flowing", hair_color="light brown",
            clothing=["ballet leotard", "tights"],
            clothing_style="first ballet attire, then shop work clothes", footwear="ballet shoes / flats",
            accessories=[],
            physical_description="Slender young woman of 27 with light brown hair, graceful bearing from ballet training, warm open face with shining eyes. Moves with heart-filled gestures.",
            wardrobe_description="Scene 1 ballet: pink leotard and tights. Scene 1 shop: neat work blouse and skirt. Scene 2: pajamas/comfortable home clothes. Scene 3: work clothes then escape outfit with backpack.",
        ),
    },
    {
        "cast_id": "cast_003_greg", "name": "Greg",
        "personality": "Protective, fearful, controlling",
        "role": "antagonist",
        "arc_summary": "Worried authority to cold ultimatum — driven by genuine fear for his daughter's future, not cruelty",
        "voice_notes": "Deep, measured when calm. Escalates to sharp, jabbing delivery when arguing. Cracks into raw vulnerability when fear surfaces. Quiet devastation at the end.",
        "relationships": [
            {"target": "cast_002_molly", "type": "kinship", "description": "Father — fiercely protective"},
            {"target": "cast_004_julie", "type": "kinship", "description": "Wife — challenged by her defense of Molly"},
        ],
        "scenes_present": ["scene_02"],
        "identity": CastIdentity(
            age_descriptor="mid 50s", gender="male", ethnicity="Caucasian",
            build="solid, slightly heavy", skin="weathered",
            hair_length="short", hair_style="receding, practical", hair_color="graying brown",
            clothing=["t-shirt", "pajama pants"],
            clothing_style="bedtime casual", footwear="barefoot",
            accessories=["reading glasses"],
            physical_description="Solid man in his mid-50s, graying brown hair, weathered face showing years of worry. Carries himself with paternal authority that crumbles under emotional pressure.",
            wardrobe_description="Plain t-shirt and pajama pants. Reading glasses perched on nose or removed during argument. Barefoot.",
        ),
    },
    {
        "cast_id": "cast_004_julie", "name": "Julie",
        "personality": "Compassionate, patient, torn",
        "role": "supporting",
        "arc_summary": "Quiet support to vocal confrontation — defends Molly's autonomy against Greg's fear",
        "voice_notes": "Measured, calm, with underlying steel. Voice breaks when most passionate. Uses silence as a weapon.",
        "relationships": [
            {"target": "cast_002_molly", "type": "kinship", "description": "Mother — Molly's advocate"},
            {"target": "cast_003_greg", "type": "kinship", "description": "Husband — loves him but challenges his fear"},
        ],
        "scenes_present": ["scene_02"],
        "identity": CastIdentity(
            age_descriptor="mid 50s", gender="female", ethnicity="Caucasian",
            build="medium", skin="fair",
            hair_length="medium", hair_style="sleep-tousled", hair_color="dark blonde",
            clothing=["nightgown", "robe"],
            clothing_style="sleepwear", footwear="bare feet",
            accessories=[],
            physical_description="Woman in her mid-50s with dark blonde hair, composed face that shows 27 years of patient parenting. Eyes that have been watching Greg pace for decades.",
            wardrobe_description="Nightgown and robe, hair sleep-tousled. Bare feet.",
        ),
    },
    {
        "cast_id": "cast_005_tyler", "name": "Tyler",
        "personality": "Laid-back, loyal, amused",
        "role": "supporting",
        "arc_summary": "Casual bystander to supportive brother to horrified car-theft victim",
        "voice_notes": "Relaxed bro energy, speaks with easy grin. Can shift to genuine encouragement. Detonates into horror when his car is stolen.",
        "relationships": [
            {"target": "cast_001_drew", "type": "kinship", "description": "Younger brother — supports Drew's dreams"},
            {"target": "cast_007_katie", "type": "romantic", "description": "Girlfriend"},
        ],
        "scenes_present": ["scene_02", "scene_03"],
        "identity": CastIdentity(
            age_descriptor="early 20s", gender="male", ethnicity="Caucasian",
            build="athletic, lean", skin="tanned",
            hair_length="medium", hair_style="casual, messy", hair_color="brown",
            clothing=["t-shirt", "shorts"],
            clothing_style="casual bro", footwear="sneakers",
            accessories=[],
            physical_description="Athletic young man in his early 20s, tanned, easy grin. The cool younger brother who waxes his car like it's sacred.",
            wardrobe_description="Scene 2: casual t-shirt and shorts on couch. Scene 3 morning: shirtless waxing car. Scene 3 later: grease-stained mechanic uniform.",
        ),
    },
    {
        "cast_id": "cast_006_serena", "name": "Serena",
        "personality": "Worried, practical, conflicted",
        "role": "supporting",
        "arc_summary": "Unaware to overwhelmed and conflicted — her love for Drew wars with her fear for his future",
        "voice_notes": "Practical, nurse's efficiency in speech. Careful word choice hiding turmoil. Voice drops to devastating whisper in the car scene.",
        "relationships": [
            {"target": "cast_001_drew", "type": "kinship", "description": "Mother"},
            {"target": "cast_005_tyler", "type": "kinship", "description": "Mother"},
        ],
        "scenes_present": ["scene_02", "scene_03"],
        "identity": CastIdentity(
            age_descriptor="early 40s", gender="female", ethnicity="Caucasian",
            build="medium", skin="fair, flushed from shower",
            hair_length="medium", hair_style="wrapped in damp towel (scene 2)", hair_color="dark brown",
            clothing=["nurse scrubs"],
            clothing_style="work uniform", footwear="nursing shoes",
            accessories=[],
            physical_description="Woman in her early 40s in nurse scrubs, hair in damp towel, face flushed from shower. Eyes that carry a complicated arithmetic of love and fear.",
            wardrobe_description="Rumpled nurse scrubs, hair wrapped in damp towel. Scene 3: voice only.",
        ),
    },
    {
        "cast_id": "cast_007_katie", "name": "Katie",
        "personality": "Sweet, observant",
        "role": "background",
        "arc_summary": "Witness to celebration — sweet presence that anchors the joy",
        "voice_notes": "Sweet, genuine. One memorable line: 'That is so sweet!'",
        "relationships": [
            {"target": "cast_005_tyler", "type": "romantic", "description": "Girlfriend"},
        ],
        "scenes_present": ["scene_02"],
        "identity": CastIdentity(
            age_descriptor="early 20s", gender="female", ethnicity="Caucasian",
            build="petite", skin="fair",
            hair_length="long", hair_style="slightly mussed from makeout", hair_color="blonde",
            clothing=["casual top", "jeans"],
            clothing_style="casual date night", footwear="sandals",
            accessories=[],
            physical_description="Petite young woman with blonde hair, sweet face, slightly mussed from interrupted makeout session.",
            wardrobe_description="Casual top and jeans. Hair slightly mussed.",
        ),
    },
    {
        "cast_id": "cast_008_shift_supervisor", "name": "Shift Supervisor",
        "personality": "Brisk, encouraging",
        "role": "background",
        "arc_summary": "Kitchen authority — establishes Drew's workplace competence and camaraderie",
        "voice_notes": "Brisk kitchen-boss energy. Encouraging but efficient.",
        "relationships": [
            {"target": "cast_001_drew", "type": "authority", "description": "Drew's boss at the diner"},
        ],
        "scenes_present": ["scene_01"],
        "identity": CastIdentity(
            age_descriptor="early 30s", gender="male", ethnicity="unspecified",
            build="medium", skin="medium",
            hair_length="short", hair_style="practical", hair_color="dark",
            clothing=["kitchen uniform", "apron"],
            clothing_style="diner kitchen uniform", footwear="non-slip kitchen shoes",
            accessories=["keys"],
            physical_description="Diner shift supervisor in his 30s, practical and efficient. Kitchen uniform.",
            wardrobe_description="Kitchen uniform with apron, keys on belt.",
        ),
    },
]

for c in cast_data:
    identity = c.pop("identity")
    rels = c.pop("relationships", [])
    scenes = c.pop("scenes_present", [])
    node = CastNode(
        cast_id=c["cast_id"], name=c["name"],
        identity=identity,
        personality=c.get("personality", ""),
        role=c.get("role", "supporting"),
        arc_summary=c.get("arc_summary", ""),
        voice_notes=c.get("voice_notes", ""),
        relationships=rels,
        scenes_present=scenes,
        first_appearance=scenes[0] if scenes else None,
        scene_count=len(scenes),
        provenance=prov(f"Character roster: {c['name']}"),
    )
    graph.cast[node.cast_id] = node
    print(f"  Cast: {node.name} ({node.cast_id})")

graph.seeded_domains["cast_identity"] = True
print(f"Cast seeded: {len(graph.cast)} characters")

# ═══════════════════════════════════════════════════════════════════════════════
# LOCATIONS
# ═══════════════════════════════════════════════════════════════════════════════

locations = [
    {
        "location_id": "loc_001_snow_white_ext", "name": "Snow White Drive-In (Exterior)",
        "parent_location_id": None,
        "description": "Bustling small-town drive-in diner. Red-and-white picnic tables crowd the patio. Families lean over paper-lined trays, kids chase between benches, milkshakes sweat in the heat. Neon sign glows at night.",
        "atmosphere": "Bright Americana daylight, lively, crowded, wholesome",
        "narrative_purpose": "Drew's workplace — establishes his energy and community",
        "material_palette": ["painted wood", "metal tables", "neon tubing", "concrete", "paper trays"],
        "architecture_keywords": ["drive-in", "americana", "picnic tables", "neon sign"],
        "mood_per_scene": {"scene_01": "bustling, joyful, kinetic"},
        "time_of_day_variants": ["day", "night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_002_snow_white_kitchen", "name": "Snow White Drive-In (Kitchen)",
        "parent_location_id": "loc_001_snow_white_ext",
        "description": "Hot commercial kitchen. Flat-top grill with smoke curling off in lazy ropes. Overhead fluorescents turn smoke blue. Grease pops. Fryer baskets rattle. Ticket rail thick with slips fluttering like paper birds.",
        "atmosphere": "Hot, smoky, chaotic, energetic — blue fluorescent light through grill smoke",
        "narrative_purpose": "Drew's domain — where he thrives and earns his identity as a worker",
        "material_palette": ["stainless steel", "cast iron grill", "grease", "chrome", "paper tickets"],
        "architecture_keywords": ["commercial kitchen", "flat-top grill", "ticket rail", "fryer baskets"],
        "mood_per_scene": {"scene_01": "frenetic, hot, alive"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_003_snow_white_arcade", "name": "Snow White Drive-In (Arcade)",
        "parent_location_id": "loc_001_snow_white_ext",
        "description": "Dim arcade room with vintage cabinets painting walls in shifting color. Toy capsule claw machine hums in corner, glass case glowing. Pile of empty capsules at Drew's feet.",
        "atmosphere": "Dim, colorful shifting light from arcade cabinets, quiet intensity",
        "narrative_purpose": "Where Drew wins the plastic ring — the catalyst for the entire story",
        "material_palette": ["glass", "plastic capsules", "painted metal cabinets", "worn carpet"],
        "architecture_keywords": ["arcade", "claw machine", "vintage cabinets"],
        "mood_per_scene": {"scene_01": "focused, anticipatory, quiet determination"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_004_ballet_studio", "name": "Ballet Studio",
        "description": "Sunlit dance studio. Floor-to-ceiling windows flood the space with light. Hardwood gleams. Brass barre runs the length of mirrored wall. Soft piano score carries the rhythm.",
        "atmosphere": "Sunlit, warm, graceful — light floods through windows, hardwood gleams",
        "narrative_purpose": "Molly's parallel world — her grace, joy, and determination",
        "material_palette": ["hardwood floor", "brass barre", "mirror glass", "cotton leotards"],
        "architecture_keywords": ["dance studio", "floor-to-ceiling windows", "mirrored wall", "barre"],
        "mood_per_scene": {"scene_01": "graceful, luminous, joyful"},
        "time_of_day_variants": ["day"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_005_white_room", "name": "The White Room (Wedding Dress Shop)",
        "description": "Soft light through frosted windows. Glass cases of jewelry catch and scatter light. Wedding dresses hang in rows like a forest of white and ivory. Bell over door jingles. Large mirrors multiply reflections.",
        "atmosphere": "Warm, soft, romantic — frosted light diffusing through white fabrics",
        "narrative_purpose": "Molly's workplace and the site of the proposal — white dresses as visual prophecy",
        "material_palette": ["frosted glass", "white satin", "ivory lace", "jewelry glass", "chrome fixtures"],
        "architecture_keywords": ["dress shop", "display cases", "full-length mirrors", "clothing racks"],
        "mood_per_scene": {"scene_01": "romantic, intimate, tender", "scene_03": "bittersweet, then hopeful"},
        "time_of_day_variants": ["day"],
        "scenes_used": ["scene_01", "scene_03"],
    },
    {
        "location_id": "loc_006_neighborhood_street", "name": "Neighborhood Street",
        "description": "Quiet suburban street. Trees lining both sides, lawns, garden hoses, dogs barking from yards. Late afternoon golden light.",
        "atmosphere": "Golden late-afternoon suburban peace — warm, quiet, trees blurring past",
        "narrative_purpose": "Drew's victory ride — pure joy in motion",
        "material_palette": ["asphalt", "concrete sidewalk", "grass", "tree bark"],
        "architecture_keywords": ["suburban street", "driveways", "front yards"],
        "mood_per_scene": {"scene_02": "euphoric, golden, kinetic"},
        "time_of_day_variants": ["late_afternoon"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_007_drew_house_living", "name": "Drew's House (Living Room)",
        "description": "Casual family living room. Couch with throw pillows, TV flickering unwatched, half-eaten chips on coffee table. Warm lived-in mess.",
        "atmosphere": "Warm, casual, lived-in — TV glow, scattered snacks",
        "narrative_purpose": "Family celebration hub — joy before the storm",
        "material_palette": ["fabric couch", "carpet", "wood coffee table", "glass TV screen"],
        "architecture_keywords": ["living room", "couch", "hallway entrance", "front door"],
        "mood_per_scene": {"scene_02": "joyful, chaotic celebration"},
        "time_of_day_variants": ["evening"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_008_molly_room", "name": "Molly's Room",
        "description": "Young woman's bedroom with pink comforter, TV for rom-coms, second-story window overlooking backyard. Princess tent pitched beside bed — dome of pink and purple fabric.",
        "atmosphere": "Cozy, girlish, warm — popcorn and rom-com comfort turning to flashlight intimacy",
        "narrative_purpose": "Molly's sanctuary — invaded by Drew's Romeo act, then shattered by Greg's discovery",
        "material_palette": ["cotton bedding", "pink fabric tent", "plastic flashlight", "glass window", "wood floor"],
        "architecture_keywords": ["bedroom", "princess tent", "second-story window", "bed"],
        "mood_per_scene": {"scene_02": "cozy romantic to shattered by discovery"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_009_greg_julie_bedroom", "name": "Greg and Julie's Bedroom",
        "description": "Quiet master bedroom. Laptop casts pale rectangle of light across Greg's face. Bedside clock glows. Julie asleep under covers.",
        "atmosphere": "Quiet, pale laptop glow, domestic stillness before suspicion",
        "narrative_purpose": "Greg's private space — where suspicion builds",
        "material_palette": ["cotton bedding", "laptop screen", "wood headboard", "carpet"],
        "architecture_keywords": ["master bedroom", "headboard", "bedside clock"],
        "mood_per_scene": {"scene_02": "quiet suspicion, building tension"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_010_molly_house_hallway", "name": "Molly's House (Hallway/Stairs)",
        "description": "Dim narrow hallway with staircase leading to second floor. Molly's closed door at the end. Faint giggling and music seeping through.",
        "atmosphere": "Dim, narrow, tense — creeping approach",
        "narrative_purpose": "Greg's approach to discovery — building dread",
        "material_palette": ["wood stairs", "carpet runner", "painted walls", "wood door"],
        "architecture_keywords": ["hallway", "staircase", "closed door"],
        "mood_per_scene": {"scene_02": "creeping tension, dread"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_011_serena_car", "name": "Serena's Car",
        "description": "Dark car interior. Dashboard glows faint green. Parked in driveway. Crickets outside. Heavy silence inside.",
        "atmosphere": "Dark, claustrophobic, heavy with unspoken words — green dashboard glow",
        "narrative_purpose": "The quiet devastation scene — Serena's heartbreak, Drew's confusion",
        "material_palette": ["vinyl seats", "dashboard plastic", "glass windshield", "metal"],
        "architecture_keywords": ["car interior", "passenger seat", "dashboard", "side window"],
        "mood_per_scene": {"scene_02": "devastating, heavy, silent"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_012_molly_house_living", "name": "Molly's House (Living Room)",
        "description": "Family living room with couch, balcony overlook from second floor, staircase visible. Space for pacing. Hallway exit.",
        "atmosphere": "Dim, charged with argument — the family battleground",
        "narrative_purpose": "The great argument — Greg vs. Julie, then Molly's balcony entrance",
        "material_palette": ["wood floor", "fabric couch", "wood railing", "carpet stairs"],
        "architecture_keywords": ["living room", "balcony overlook", "staircase", "hallway"],
        "mood_per_scene": {"scene_02": "escalating confrontation to devastating climax"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_013_molly_backyard", "name": "Molly's House (Backyard)",
        "description": "Backyard in blue moonlight wash. Grass, fence, shed with ladder leaning against it. Second-story window visible above.",
        "atmosphere": "Blue moonlight, romantic, quiet — Romeo and Juliet staging",
        "narrative_purpose": "Drew's romantic approach — Shakespeare in moonlight",
        "material_palette": ["grass", "wood fence", "aluminum ladder", "brick/siding"],
        "architecture_keywords": ["backyard", "second-story window", "shed", "fence"],
        "mood_per_scene": {"scene_02": "romantic, moonlit, playful"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_014_drew_bedroom", "name": "Drew's Bedroom",
        "description": "Spare room. Bench press in corner, dumbbells racked, posters of wrestlers and superheroes on walls. Gray morning light through blinds.",
        "atmosphere": "Spare, masculine, determined — gray pre-dawn pressing through blinds",
        "narrative_purpose": "Drew's desperation turning to determination — the idea is born here",
        "material_palette": ["iron weights", "poster paper", "cotton bedding", "blinds"],
        "architecture_keywords": ["bedroom", "bench press", "posters", "desk drawer"],
        "mood_per_scene": {"scene_03": "desperate tension to determined action"},
        "time_of_day_variants": ["morning", "early_morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_015_drew_driveway", "name": "Drew's Driveway",
        "description": "Suburban driveway. Dodge Charger under car cover. Portable speaker on hood. Trash can at curb. Bright morning sunlight.",
        "atmosphere": "Bright morning sun, music blasting, car-polishing ritual",
        "narrative_purpose": "Tyler's world disrupted — car waxing to car theft discovery",
        "material_palette": ["concrete driveway", "car paint", "canvas car cover", "plastic trash can"],
        "architecture_keywords": ["driveway", "garage", "curb", "suburban house front"],
        "mood_per_scene": {"scene_03": "casual morning to comic horror"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_016_white_room_parking", "name": "The White Room Parking Lot",
        "description": "Parking lot in late-morning sun. Dodge Charger gleaming, parked at angle taking up two spaces. Side door of dress shop visible.",
        "atmosphere": "Golden sunlight on chrome and paint — triumphant staging",
        "narrative_purpose": "The getaway — Drew as action hero, Molly emerging with wedding dress",
        "material_palette": ["asphalt", "car paint", "chrome", "glass"],
        "architecture_keywords": ["parking lot", "side door", "parked car"],
        "mood_per_scene": {"scene_03": "triumphant, cinematic, hopeful"},
        "time_of_day_variants": ["late_morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_017_drew_kitchen", "name": "Drew's House (Kitchen)",
        "description": "Family kitchen. Counter with toaster, coffee maker, key rack by door. Morning routine energy.",
        "atmosphere": "Mundane morning — coffee, Pop-Tarts, routine about to be shattered",
        "narrative_purpose": "Tyler discovers his keys are missing — comedic dread",
        "material_palette": ["laminate counter", "chrome appliances", "ceramic mug", "wood key rack"],
        "architecture_keywords": ["kitchen", "counter", "toaster", "key rack", "door to hallway"],
        "mood_per_scene": {"scene_03": "mundane routine to dawning horror"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_018_white_room_racks", "name": "The White Room (Clothing Rack Area)",
        "parent_location_id": "loc_005_white_room",
        "description": "Dense rows of wedding dresses on racks. White tulle and fabric forming curtain-like walls. Hidden alcove behind the racks.",
        "atmosphere": "Hushed, fabric-muffled whispers, white tulle filtering light",
        "narrative_purpose": "Drew and Molly's secret reunion — hidden in a forest of wedding gowns",
        "material_palette": ["white tulle", "satin", "chrome hangers", "garment bags"],
        "architecture_keywords": ["clothing racks", "dense rows", "hidden alcove"],
        "mood_per_scene": {"scene_03": "urgent, whispered, intimate"},
        "time_of_day_variants": ["day"],
        "scenes_used": ["scene_03"],
    },
]

for loc in locations:
    node = LocationNode(
        location_id=loc["location_id"], name=loc["name"],
        parent_location_id=loc.get("parent_location_id"),
        description=loc["description"],
        atmosphere=loc["atmosphere"],
        narrative_purpose=loc["narrative_purpose"],
        material_palette=loc.get("material_palette", []),
        architecture_keywords=loc.get("architecture_keywords", []),
        mood_per_scene=loc.get("mood_per_scene", {}),
        time_of_day_variants=loc.get("time_of_day_variants", []),
        scenes_used=loc.get("scenes_used", []),
        provenance=prov(f"Location roster: {loc['name']}"),
    )
    graph.locations[node.location_id] = node
    print(f"  Location: {node.name}")

graph.seeded_domains["locations"] = True
print(f"Locations seeded: {len(graph.locations)}")

# ═══════════════════════════════════════════════════════════════════════════════
# PROPS
# ═══════════════════════════════════════════════════════════════════════════════

props = [
    {
        "prop_id": "prop_001_plastic_ring", "name": "Plastic Toy Ring",
        "description": "Cheap plastic diamond ring from a claw machine capsule. Clear plastic 'diamond' that catches light. Tiny, weightless, worthless — and priceless.",
        "narrative_significance": "THE central symbol. Won from claw machine, used to propose, thrown in heartbreak, picked up by Greg. Represents the purity and validity of Drew and Molly's love.",
        "material_context": ["clear plastic", "chrome-painted band"],
        "associated_cast": ["cast_001_drew", "cast_002_molly", "cast_003_greg"],
        "scenes_used": ["scene_01", "scene_02"],
        "introduction_frame": "f_010",
    },
    {
        "prop_id": "prop_002_fanny_pack", "name": "Drew's Fanny Pack",
        "description": "Practical fanny pack strapped at Drew's waist. Holds quarters, then the ring capsule, then work money cash. Drew's signature accessory.",
        "narrative_significance": "Drew's utility belt — stores his most important items. Through-line across all scenes.",
        "material_context": ["nylon fabric", "plastic zipper"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "introduction_frame": "f_008",
    },
    {
        "prop_id": "prop_003_bouquet", "name": "Wild Bouquet",
        "description": "Hand-picked wildflower bouquet with uneven stems and riot of colors. Clearly not from a florist — gathered with love and no expertise.",
        "narrative_significance": "Drew's romantic gesture — imperfect and perfect",
        "material_context": ["fresh flowers", "green stems", "mixed colors"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_01"],
        "introduction_frame": "f_014",
    },
    {
        "prop_id": "prop_004_drews_bike", "name": "Drew's Bike",
        "description": "Drew's bicycle — his primary transportation. Has a kickstand. Gets a helmet buckled before riding.",
        "narrative_significance": "Drew's freedom vehicle before the Charger — links all his journeys",
        "material_context": ["metal frame", "rubber tires", "plastic helmet"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
        "introduction_frame": "f_014",
    },
    {
        "prop_id": "prop_005_dodge_charger", "name": "Tyler's Dodge Charger",
        "description": "Gleaming Dodge Charger — Tyler's prized possession. Dark paint, dangerous curves, throaty engine rumble. Sits under a car cover in the driveway.",
        "narrative_significance": "Transforms from Tyler's sacred object to Drew and Molly's escape vehicle. The stolen-car-for-love motif.",
        "material_context": ["dark automotive paint", "chrome trim", "leather interior", "canvas car cover"],
        "associated_cast": ["cast_005_tyler", "cast_001_drew"],
        "scenes_used": ["scene_03"],
        "introduction_frame": "f_041",
    },
    {
        "prop_id": "prop_006_karaoke_mic", "name": "Toy Karaoke Microphone",
        "description": "Bright red toy karaoke microphone, comically small. Drew uses it to sing Elvis.",
        "narrative_significance": "The instrument of the Elvis serenade — innocent play that triggers the crisis",
        "material_context": ["red plastic", "small speaker"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_029",
    },
    {
        "prop_id": "prop_007_turkey_sandwich", "name": "Turkey Sandwich",
        "description": "Turkey sandwich in a paper bag. Drew made it for Molly. Half-eaten in the tent.",
        "narrative_significance": "Drew's caring gesture — he thinks of feeding her, a small domestic act of love",
        "material_context": ["paper bag", "bread", "turkey"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_022",
    },
    {
        "prop_id": "prop_008_plastic_capsule", "name": "Plastic Capsule",
        "description": "Cheap plastic capsule from the claw machine that contained the ring. Drew holds it up before popping it open.",
        "narrative_significance": "Container for the ring — the reveal moment",
        "material_context": ["clear plastic"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01"],
        "introduction_frame": "f_010",
    },
    {
        "prop_id": "prop_009_work_money", "name": "Work Money Envelope",
        "description": "Envelope labeled 'work money' in Drew's handwriting. Contains a stack of small bills — Drew's savings.",
        "narrative_significance": "Their only financial resource for the Vegas escape",
        "material_context": ["paper envelope", "cash bills"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"],
        "introduction_frame": "f_054",
    },
    {
        "prop_id": "prop_010_wedding_dress", "name": "Wedding Dress (garment bag)",
        "description": "Wedding dress in a garment bag. Molly takes it from the shop. Symbol of her choosing her own future.",
        "narrative_significance": "Molly taking a wedding dress = taking her future into her own hands",
        "material_context": ["white satin", "plastic garment bag"],
        "associated_cast": ["cast_002_molly"],
        "scenes_used": ["scene_03"],
        "introduction_frame": "f_059",
    },
    {
        "prop_id": "prop_011_phone_drew", "name": "Drew's Phone",
        "description": "Drew's smartphone. Used for texting and FaceTime. Thrown at wall in frustration.",
        "narrative_significance": "Communication lifeline severed — Molly can't respond, Drew's desperation grows",
        "material_context": ["glass screen", "metal body"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"],
        "introduction_frame": "f_038",
    },
    {
        "prop_id": "prop_012_princess_tent", "name": "Princess Tent",
        "description": "Small dome tent of pink and purple fabric, pitched beside Molly's bed. Lit from within by flashlight — glows like a lantern.",
        "narrative_significance": "Molly and Drew's private world — innocent, childlike, sacred. Destroyed by Greg's intrusion.",
        "material_context": ["pink fabric", "purple fabric", "thin plastic frame"],
        "associated_cast": ["cast_002_molly", "cast_001_drew"],
        "scenes_used": ["scene_02"],
        "introduction_frame": "f_026",
    },
]

for p in props:
    node = PropNode(
        prop_id=p["prop_id"], name=p["name"],
        description=p["description"],
        narrative_significance=p["narrative_significance"],
        material_context=p.get("material_context", []),
        associated_cast=p.get("associated_cast", []),
        scenes_used=p.get("scenes_used", []),
        introduction_frame=p.get("introduction_frame"),
        provenance=prov(f"Prop extraction: {p['name']}"),
    )
    graph.props[node.prop_id] = node
    print(f"  Prop: {node.name}")

graph.seeded_domains["props"] = True
print(f"Props seeded: {len(graph.props)}")

# ═══════════════════════════════════════════════════════════════════════════════
# SCENES
# ═══════════════════════════════════════════════════════════════════════════════

scenes = [
    {
        "scene_id": "scene_01", "scene_number": 1, "title": "Love in Motion",
        "location_id": "loc_001_snow_white_ext",
        "time_of_day": "afternoon",
        "int_ext": "INT/EXT",
        "scene_heading": "EXT./INT. SNOW WHITE DRIVE-IN / BALLET STUDIO / THE WHITE ROOM — DAY to NIGHT",
        "mood_keywords": ["joyful", "kinetic", "graceful", "tender", "romantic"],
        "pacing": "frenetic kitchen -> graceful ballet -> quiet anticipation -> tender crescendo",
        "emotional_arc": "Building joy culminating in proposal euphoria",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_008_shift_supervisor"],
        "props_present": ["prop_001_plastic_ring", "prop_002_fanny_pack", "prop_003_bouquet", "prop_004_drews_bike", "prop_008_plastic_capsule"],
        "entry_conditions": "Drew in kitchen energy mode, Molly in ballet studio. No knowledge of each other's scenes until proposal.",
        "exit_conditions": "Drew euphoric, ring on Molly's finger, bouquet delivered. Molly glowing. Audience knows they're engaged.",
        "continuity_notes": ["Plastic ring on Molly's finger from beat 25 onward", "Drew's fanny pack established", "Drew arrived on bike", "Snow White = Drew's workplace", "White Room = Molly's workplace"],
    },
    {
        "scene_id": "scene_02", "scene_number": 2, "title": "The World Says No",
        "location_id": "loc_006_neighborhood_street",
        "time_of_day": "afternoon",
        "int_ext": "INT/EXT",
        "scene_heading": "EXT./INT. MULTIPLE LOCATIONS — LATE AFTERNOON to NIGHT",
        "mood_keywords": ["euphoric", "romantic", "intimate", "shattered", "devastating"],
        "pacing": "frenetic celebration -> warm romantic -> cozy intimate -> SUDDEN break -> heavy slow -> escalating confrontation -> devastating climax",
        "emotional_arc": "Peak joy crashing into devastating opposition",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_003_greg", "cast_004_julie", "cast_005_tyler", "cast_006_serena", "cast_007_katie"],
        "props_present": ["prop_001_plastic_ring", "prop_002_fanny_pack", "prop_004_drews_bike", "prop_006_karaoke_mic", "prop_007_turkey_sandwich", "prop_012_princess_tent"],
        "entry_conditions": "Drew on bike from proposal, peak euphoria. Molly at home, glowing. Tyler on couch with Katie. Greg working in bed. Serena in scrubs.",
        "exit_conditions": "Drew crushed in dark car. Molly sobbing, defiant, ring thrown. Greg hollow, demands sterilization. Julie alone. Ring in Greg's possession.",
        "continuity_notes": ["Ring thrown by Molly, picked up by Greg", "Phone confiscated from Molly", "Greg's ultimatum drives Scene 3", "Serena now aware, conflicted"],
    },
    {
        "scene_id": "scene_03", "scene_number": 3, "title": "Vegas, Baby",
        "location_id": "loc_014_drew_bedroom",
        "time_of_day": "morning",
        "int_ext": "INT/EXT",
        "scene_heading": "INT./EXT. DREW'S BEDROOM / DRIVEWAY / WHITE ROOM — MORNING to DAY",
        "mood_keywords": ["desperate", "determined", "tender", "comic", "triumphant"],
        "pacing": "tense stillness -> determined action -> urgent whispered reunion -> comic heist -> triumphant escape",
        "emotional_arc": "Desperation transforming into defiant triumph",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_005_tyler", "cast_006_serena"],
        "props_present": ["prop_002_fanny_pack", "prop_004_drews_bike", "prop_005_dodge_charger", "prop_009_work_money", "prop_010_wedding_dress", "prop_011_phone_drew"],
        "entry_conditions": "Drew desperate, can't reach Molly. Molly at work, phone confiscated. Tyler waxing car. Greg's ultimatum hanging over everything.",
        "exit_conditions": "Drew and Molly in stolen Charger headed to Vegas. Tyler discovering car gone. Wedding dress and fanny pack of cash as their only resources.",
        "continuity_notes": ["Drew takes Tyler's car", "Fanny pack now holds cash", "Wedding dress taken from shop", "Phone still confiscated", "Plastic ring still with Greg offscreen"],
    },
]

for s in scenes:
    tod_str = s.get("time_of_day", "afternoon")
    tod_map = {"dawn": TimeOfDay.DAWN, "morning": TimeOfDay.MORNING, "midday": TimeOfDay.MIDDAY,
               "afternoon": TimeOfDay.AFTERNOON, "dusk": TimeOfDay.DUSK, "night": TimeOfDay.NIGHT}
    node = SceneNode(
        scene_id=s["scene_id"], scene_number=s["scene_number"], title=s["title"],
        location_id=s.get("location_id"),
        time_of_day=tod_map.get(tod_str, TimeOfDay.AFTERNOON),
        int_ext=s.get("int_ext", ""),
        scene_heading=s.get("scene_heading", ""),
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
    graph.scenes[node.scene_id] = node
    graph.scene_order.append(node.scene_id)
    print(f"  Scene: {node.title}")

graph.seeded_domains["scenes"] = True
print(f"Scenes seeded: {len(graph.scenes)}")

# ═══════════════════════════════════════════════════════════════════════════════
# RELATIONSHIP EDGES
# ═══════════════════════════════════════════════════════════════════════════════

relationship_edges = [
    ("cast_001_drew", "cast_002_molly", EdgeType.ALLIANCE, "Romantic partners, engaged"),
    ("cast_002_molly", "cast_003_greg", EdgeType.KINSHIP, "Father-daughter"),
    ("cast_002_molly", "cast_004_julie", EdgeType.KINSHIP, "Mother-daughter"),
    ("cast_003_greg", "cast_004_julie", EdgeType.KINSHIP, "Married couple"),
    ("cast_001_drew", "cast_005_tyler", EdgeType.KINSHIP, "Brothers — Drew is older"),
    ("cast_001_drew", "cast_006_serena", EdgeType.KINSHIP, "Mother-son"),
    ("cast_005_tyler", "cast_006_serena", EdgeType.KINSHIP, "Mother-son"),
    ("cast_005_tyler", "cast_007_katie", EdgeType.ALLIANCE, "Dating"),
    ("cast_003_greg", "cast_001_drew", EdgeType.CONFLICT, "Greg opposes Drew and Molly's relationship"),
    ("cast_001_drew", "cast_008_shift_supervisor", EdgeType.AUTHORITY, "Supervisor at diner"),
]

for src, tgt, etype, desc in relationship_edges:
    edge = GraphEdge(
        source_id=src, target_id=tgt, edge_type=etype,
        evidence=[desc],
        provenance=prov(f"Relationship: {desc}"),
    )
    graph.edges.append(edge)

graph.seeded_domains["edges_relationships"] = True
print(f"Edges seeded: {len(graph.edges)} relationship edges")

print("\n=== STAGE B COMPLETE ===")
print(f"  Cast: {len(graph.cast)}, Locations: {len(graph.locations)}, Props: {len(graph.props)}, Scenes: {len(graph.scenes)}, Edges: {len(graph.edges)}")
