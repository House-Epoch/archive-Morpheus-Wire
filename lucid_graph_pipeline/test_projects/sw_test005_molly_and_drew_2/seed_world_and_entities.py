# seed_world_and_entities.py — Stage A + B: Project config + Skeleton pre-seed
# Seeds: ProjectNode, WorldContext, VisualDirection, all Cast, Locations, Props, Scenes, Edges

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()
LocationDirections = schema.LocationDirections

prov = lambda text, conf=1.0: Provenance(
    source_prose_chunk=text,
    generated_by="morpheus",
    confidence=conf,
    created_at=now,
)

# ======================================================================
# STAGE A — Project Node + World + Visual Direction
# ======================================================================

graph.project.title = "Molly and Drew"
graph.project.pipeline = "story_upload"
graph.project.stickiness_level = 3
graph.project.stickiness_permission = "Follow the original direction; you may add transitional scenes, flesh out environments, and apply full literary craft."
graph.project.output_size = "auto"
graph.project.aspect_ratio = "16:9"

# World Context
w = graph.project.world
w.era = "Contemporary / Present Day"
w.current_period = "Modern American small town"
w.culture = "Working-class American, diverse community"
w.clothing_norms = "Casual American workwear — aprons, nurse scrubs, mechanic uniforms, ballet attire, Hawaiian shirts"
w.social_norms = "Family-centric, protective of disabled family members, traditional expectations around marriage and parenthood"
w.social_structure = "Nuclear families, service-industry workers, blue-collar community"
w.biome = "Temperate suburban"
w.climate = "Warm — outdoor scenes comfortable in light clothing"
w.technology_level = "Modern — smartphones, laptops, cars, arcade machines"
w.infrastructure = "Small-town American — drive-in diners, strip-mall bridal shops, residential neighborhoods"
w.central_conflict = "Two young adults with intellectual disabilities fight for autonomy and love against family fear"
w.conflict_factions = "Drew & Molly (freedom, love) vs. Greg (protection through control) with Julie and Serena caught between"
w.conflict_stakes = "The right to love, marry, have children — bodily autonomy vs. parental protection"
w.genre = "Romance, Drama, Slice of Life"
w.mood = "Warm, nostalgic, intimate — swings between euphoric joy and devastating heartbreak"
w.themes = "Autonomy and dignity, fear disguised as protection, innocence as strength"
w.architecture_style = "American small-town — retro diners, cozy houses, strip-mall shops, residential neighborhoods"
w.color_palette = "Warm ambers and golds (joy scenes), cool blues and greens (night/conflict), harsh whites (bridal shop), neon pink/blue (arcade)"
w.lighting_style = "Naturalistic with motivated sources — grill glow, neon, moonlight, flashlights, harsh overheads"
w.principles = "Render these characters with full dignity and warmth. Their intellectual disabilities inform but do not define them. Every shot should honor their humanity."
w.provenance = prov("Screenplay by Dustin Marcellino — contemporary American small-town romance/drama")

# Visual Direction
v = graph.project.visual
v.media_type = "3d_animation"
v.style_direction = ["cinematic", "3d_animation", "Pixar-quality rendering"]
v.genre_influence = ["romance", "drama", "slice_of_life"]
v.mood_palette = ["warm", "nostalgic", "intimate"]
v.visual_tone_per_act = {
    "scene_01": "Warm, golden, euphoric — building to the proposal crescendo",
    "scene_02": "Shifts from warm celebration to cold, harsh confrontation",
    "scene_03": "Tense morning light to blazing triumphant noon sun",
}
v.style_prefix = "3D animated, Pixar-quality rendering, expressive character animation, cinematic lighting"
v.provenance = prov("3D animation style — Pixar-quality rendering with expressive character animation")

print("[OK] Project, World, Visual Direction seeded")

# =================================================================��====
# STAGE B — Cast Nodes
# ======================================================================

cast_data = [
    {
        "cast_id": "cast_001_drew",
        "name": "Drew",
        "personality": "Exuberant, earnest, fearless",
        "role": "protagonist",
        "arc_summary": "Joyful innocent → defiant romantic hero",
        "voice_notes": "Loud, enthusiastic, childlike sincerity. Shouts with joy, whispers with awe. Quotes movies and Shakespeare badly. Says 'baby bro', 'ten-four Captain'.",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "first_appearance": "scene_01",
        "relationships": [
            {"target": "cast_002_molly", "type": "romantic_partner", "detail": "Fiancée — proposed with plastic ring"},
            {"target": "cast_006_tyler", "type": "brothers", "detail": "Older brother, calls Tyler 'baby bro'"},
            {"target": "cast_005_serena", "type": "mother_son", "detail": "Son of Serena, she's worried about him"},
        ],
        "identity": {
            "age_descriptor": "mid-20s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "stocky, strong from physical labor",
            "skin": "light, flushed from kitchen work",
            "hair_length": "short",
            "hair_style": "casual, slightly messy",
            "hair_color": "brown",
            "clothing": ["sweatband", "grease-streaked apron", "work shirt", "jeans", "fanny pack"],
            "clothing_style": "Working-class casual",
            "accessories": ["fanny pack (signature)"],
            "physical_description": "Stocky young man in his mid-20s with a broad face, short brown hair, and an ever-present grin. Strong from kitchen work. Expressive face that shows every emotion at full volume.",
            "wardrobe_description": "Dark sweatband, grease-streaked apron over work shirt and jeans. Signature fanny pack strapped tight at the waist.",
        },
        "voice": {
            "voice_description": "Young adult male with intellectual disability. Enthusiastic, loud, expressive. Voice cracks with sincerity.",
            "tone": "warm, earnest",
            "pitch": "medium-high",
            "delivery_style": "exclamatory, emphatic",
            "tempo": "fast when excited, slow when serious",
            "emotional_range": "joy to confusion to fierce determination",
        },
    },
    {
        "cast_id": "cast_002_molly",
        "name": "Molly",
        "personality": "Warm, dreamy, resilient",
        "role": "protagonist",
        "arc_summary": "Sheltered romantic → courageous rebel",
        "voice_notes": "Sweet, giggly, warm. Earnest and direct. Can shift to devastating defiance when pushed. Hums to herself.",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "first_appearance": "scene_01",
        "relationships": [
            {"target": "cast_001_drew", "type": "romantic_partner", "detail": "Fiancé — accepted proposal, wears plastic ring"},
            {"target": "cast_003_greg", "type": "father_daughter", "detail": "Daughter of Greg, he's trying to control her life"},
            {"target": "cast_004_julie", "type": "mother_daughter", "detail": "Daughter of Julie, who supports her more quietly"},
        ],
        "identity": {
            "age_descriptor": "late 20s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "petite, dancer's frame",
            "skin": "light, soft complexion",
            "hair_length": "long",
            "hair_style": "loose and flowing",
            "hair_color": "light brown / auburn",
            "clothing": ["ballet attire (studio)", "casual dress/blouse (work)", "pajama shorts and oversized t-shirt (home)"],
            "clothing_style": "Soft, feminine, practical",
            "accessories": ["plastic toy ring (from Drew)"],
            "physical_description": "Petite young woman in her late 20s with long light-brown hair and a face that radiates warmth. Dancer's grace even in everyday movement. Eyes that show every feeling.",
            "wardrobe_description": "Varies by location: ballet leotard and tights at the studio, soft blouse and skirt at the bridal shop, cozy pajamas at home.",
        },
        "voice": {
            "voice_description": "Young adult female with intellectual disability. Sweet, warm, sometimes giggly. Can turn fierce and defiant.",
            "tone": "warm, sweet",
            "pitch": "medium-high",
            "delivery_style": "gentle with moments of fierce intensity",
            "tempo": "measured, sometimes breathless with excitement",
            "emotional_range": "dreamy warmth to devastating defiance",
        },
    },
    {
        "cast_id": "cast_003_greg",
        "name": "Greg",
        "personality": "Protective, rigid, fearful",
        "role": "antagonist",
        "arc_summary": "Controlling patriarch → shattered by own cruelty",
        "voice_notes": "Deep, authoritative. Controlled rage that can crack into vulnerability. His cruelty comes from fear, not malice.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_002_molly", "type": "father_daughter", "detail": "Father of Molly, tries to control her future"},
            {"target": "cast_004_julie", "type": "married", "detail": "Husband of Julie, they clash over Molly's autonomy"},
        ],
        "identity": {
            "age_descriptor": "mid-50s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "tall, broad-shouldered",
            "skin": "weathered, middle-aged",
            "hair_length": "short",
            "hair_style": "neat, graying",
            "hair_color": "gray / salt-and-pepper",
            "clothing": ["pajamas/loungewear (night scenes)"],
            "clothing_style": "Suburban dad casual",
            "physical_description": "Tall, broad-shouldered man in his mid-50s. Graying hair, strong jaw, hands that clench when he's angry. A father's face that hardens to hide fear.",
            "wardrobe_description": "Pajama pants and a t-shirt — caught in nightclothes during the confrontation scenes.",
        },
        "voice": {
            "voice_description": "Older male, deep authoritative voice. Controlled anger masking deep fear.",
            "tone": "authoritative, strained",
            "pitch": "low-medium",
            "delivery_style": "controlled eruptions, measured then explosive",
            "tempo": "deliberate",
            "emotional_range": "calm authority to volcanic rage to hollow defeat",
        },
    },
    {
        "cast_id": "cast_004_julie",
        "name": "Julie",
        "personality": "Gentle, empathetic, grounded",
        "role": "supporting",
        "arc_summary": "Peacekeeper → moral challenger",
        "voice_notes": "Steady, quiet authority. Doesn't raise her voice — she sharpens it. Years of patience made into a weapon of truth.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_002_molly", "type": "mother_daughter", "detail": "Mother of Molly"},
            {"target": "cast_003_greg", "type": "married", "detail": "Wife of Greg"},
        ],
        "identity": {
            "age_descriptor": "early 50s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "medium, composed posture",
            "skin": "light, tired but gentle features",
            "hair_length": "medium",
            "hair_style": "practical, slightly tousled from sleep",
            "hair_color": "brown with hints of gray",
            "clothing": ["nightgown/robe (night scenes)"],
            "clothing_style": "Comfortable, maternal",
            "physical_description": "A composed woman in her early 50s with kind eyes and tired features. Holds herself with quiet dignity even when the room shakes around her.",
            "wardrobe_description": "Simple nightgown and robe — woken by the crisis, never had time to change.",
        },
        "voice": {
            "voice_description": "Mature female voice. Steady, quiet authority that sharpens under pressure.",
            "tone": "steady, warm but cutting when needed",
            "pitch": "medium",
            "delivery_style": "measured, deliberate — doesn't raise voice, sharpens it",
            "tempo": "slow, purposeful",
            "emotional_range": "patient calm to steely moral conviction to heartbreak",
        },
    },
    {
        "cast_id": "cast_005_serena",
        "name": "Serena",
        "personality": "Worried, loving, conflicted",
        "role": "supporting",
        "arc_summary": "Supportive → overwhelmed by consequences",
        "voice_notes": "Caring but strained. A nurse's practiced calm barely containing maternal terror. Her voice breaks before her face does.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_001_drew", "type": "mother_son", "detail": "Mother of Drew"},
            {"target": "cast_006_tyler", "type": "mother_son", "detail": "Mother of Tyler"},
        ],
        "identity": {
            "age_descriptor": "mid-40s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "medium, tired from long shifts",
            "skin": "light, showing fatigue",
            "hair_length": "medium",
            "hair_style": "wrapped in damp towel (intro), practical",
            "hair_color": "dark brown",
            "clothing": ["nurse scrubs"],
            "clothing_style": "Practical workwear",
            "accessories": ["damp towel wrapped around hair"],
            "physical_description": "A tired woman in her mid-40s, still in nurse scrubs from a 12-hour shift. Face shows exhaustion and deep love in equal measure.",
            "wardrobe_description": "Blue nurse scrubs, still on from work. Hair wrapped in a damp towel. Frazzled, running on fumes.",
        },
        "voice": {
            "voice_description": "Middle-aged female. Caring but strained, practiced calm breaking under pressure.",
            "tone": "measured, conflicted",
            "pitch": "medium",
            "delivery_style": "careful, measured — then raw and breaking",
            "tempo": "controlled, deliberate",
            "emotional_range": "practiced calm to grief to slamming-door fury",
        },
    },
    {
        "cast_id": "cast_006_tyler",
        "name": "Tyler",
        "personality": "Laid-back, supportive, loyal",
        "role": "supporting",
        "arc_summary": "Bystander → unwitting accomplice",
        "voice_notes": "Chill bro energy. Genuine warmth and support for Drew. His devastation over the stolen car is both comedic and heartbreaking.",
        "scenes_present": ["scene_02", "scene_03"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_001_drew", "type": "brothers", "detail": "Younger brother of Drew, calls him 'big brother'"},
            {"target": "cast_005_serena", "type": "mother_son", "detail": "Son of Serena"},
        ],
        "identity": {
            "age_descriptor": "early 20s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "lean, athletic",
            "skin": "light, tanned from outdoor work",
            "hair_length": "medium",
            "hair_style": "slightly messy, relaxed",
            "hair_color": "brown",
            "clothing": ["casual — t-shirt/tank top", "mechanic's uniform (Scene 3 kitchen)"],
            "clothing_style": "Relaxed, young-male casual",
            "physical_description": "Lean, athletic young man in his early 20s. Easy grin, relaxed posture. The kind of guy who treats his car like a cathedral.",
            "wardrobe_description": "Scene 2: shirtless on couch with Katie. Scene 3 driveway: shirtless, waxing car. Scene 3 kitchen: grease-stained mechanic's uniform.",
        },
        "voice": {
            "voice_description": "Young male, relaxed bro energy. Genuine and supportive.",
            "tone": "laid-back, warm",
            "pitch": "medium",
            "delivery_style": "casual, encouraging",
            "tempo": "relaxed, speeds up with excitement or horror",
            "emotional_range": "chill support to shocked devastation",
        },
    },
]

for c in cast_data:
    identity_data = c.pop("identity", {})
    voice_data = c.pop("voice", {})
    cast_node = CastNode(
        cast_id=c["cast_id"],
        name=c["name"],
        personality=c.get("personality", ""),
        role=c.get("role", "supporting"),
        arc_summary=c.get("arc_summary", ""),
        voice_notes=c.get("voice_notes", ""),
        relationships=c.get("relationships", []),
        scenes_present=c.get("scenes_present", []),
        first_appearance=c.get("first_appearance"),
        identity=CastIdentity(**identity_data),
        voice=CastVoice(**voice_data),
        provenance=prov(f"Character roster: {c['name']} — {c.get('personality', '')}"),
    )
    graph.cast[cast_node.cast_id] = cast_node
    print(f"  [OK] Cast: {cast_node.name} ({cast_node.cast_id})")

# Background characters (no full identity needed — just names for reference)
bg_chars = [
    {"cast_id": "cast_007_katie", "name": "Katie", "role": "background",
     "personality": "Tyler's girlfriend, warm", "scenes_present": ["scene_02"],
     "identity": {"gender": "female", "age_descriptor": "early 20s", "hair_color": "blonde",
                  "physical_description": "Young woman, Tyler's girlfriend, warm and sweet",
                  "wardrobe_description": "Casual loungewear — on the couch with Tyler"}},
    {"cast_id": "cast_008_shift_supervisor", "name": "Shift Supervisor", "role": "background",
     "personality": "Experienced, approving, professional", "scenes_present": ["scene_01"],
     "identity": {"gender": "male", "age_descriptor": "40s", "build": "weathered, experienced",
                  "physical_description": "Weathered kitchen veteran with a creased grin",
                  "wardrobe_description": "Kitchen uniform, apron"}},
    {"cast_id": "cast_009_sales_lady", "name": "Sales Lady", "role": "background",
     "personality": "Professional, sweet", "scenes_present": ["scene_01"],
     "identity": {"gender": "female", "age_descriptor": "30s",
                  "physical_description": "Professional woman who works at The White Room bridal shop",
                  "wardrobe_description": "Professional blouse and slacks"}},
]

for c in bg_chars:
    identity_data = c.pop("identity", {})
    cast_node = CastNode(
        cast_id=c["cast_id"],
        name=c["name"],
        personality=c.get("personality", ""),
        role=c.get("role", "background"),
        scenes_present=c.get("scenes_present", []),
        identity=CastIdentity(**identity_data),
        provenance=prov(f"Background character: {c['name']}"),
    )
    graph.cast[cast_node.cast_id] = cast_node
    print(f"  [OK] Cast (bg): {cast_node.name}")

print(f"Total cast: {len(graph.cast)}")

# ======================================================================
# LOCATIONS
# ======================================================================

locations_data = [
    {
        "location_id": "loc_001_snow_white_kitchen",
        "name": "Snow White Drive-In — Kitchen",
        "description": "A bustling diner kitchen running at full tilt. Flat-top grill dominates the center station. Fryer baskets rattle, ticket printer chatters. Amber light from the grill, steam rising in lazy curls. Grease-streaked surfaces, steel bowls, dangling tickets.",
        "atmosphere": "Controlled chaos — hot, loud, energetic. The amber glow of the grill cuts through kitchen steam.",
        "narrative_purpose": "Drew's domain — where he's at his best, fully alive in purpose",
        "material_palette": ["stainless_steel", "chrome", "grease", "tile", "fluorescent_and_grill_light"],
        "architecture_keywords": ["commercial_kitchen", "flat_top_grill", "service_window", "ticket_rail"],
        "location_type": "INT",
        "directions": {"north": "Service window looking out to dining area, neon exterior glow beyond",
                       "south": "Dish pit, storage racks, back door to parking lot",
                       "east": "Fryer station, prep area, cold storage",
                       "west": "Grill station center, meat drawers below counter"},
        "mood_per_scene": {"scene_01": "Electric joy, frenetic energy, controlled chaos"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_002_snow_white_arcade",
        "name": "Snow White Drive-In — Arcade",
        "description": "The dim arcade section of the drive-in after closing. A single claw machine glows with blue and pink neon, washing over everything in soft colored light. Empty plastic capsules pile on the floor. The neon sign outside has powered off.",
        "atmosphere": "Quiet desperation turned to triumph. Neon glow in the dark, the hum of the machine the only sound.",
        "narrative_purpose": "Where Drew wins the ring — the inciting object of the entire story",
        "material_palette": ["neon_plastic", "glass", "cheap_metal", "linoleum_floor"],
        "architecture_keywords": ["claw_machine", "neon_signs", "arcade_cabinet"],
        "location_type": "INT",
        "parent_location_id": "loc_001_snow_white_kitchen",
        "directions": {"north": "Glass door to parking lot, neon sign dark above",
                       "south": "Back wall, other inactive arcade games",
                       "east": "Claw machine center, neon blue and pink glow",
                       "west": "Doorway to main diner area, dark"},
        "mood_per_scene": {"scene_01": "Focused tension building to explosive joy"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_003_ballet_studio",
        "name": "Ballet Studio",
        "description": "A sunlit dance studio with tall windows and hardwood floors. A wall of mirrors doubles every movement. Golden rectangles of light pool on the floor. A barre runs along one wall. Soft piano fills the space.",
        "atmosphere": "Serene, golden, graceful. The light is warm and the air is still except for movement.",
        "narrative_purpose": "Molly's domain — where she's most herself, alive in beauty and effort",
        "material_palette": ["hardwood_floor", "mirror_glass", "wooden_barre", "natural_sunlight"],
        "architecture_keywords": ["dance_studio", "wall_mirrors", "ballet_barre", "tall_windows"],
        "location_type": "INT",
        "directions": {"north": "Wall of mirrors reflecting the studio",
                       "south": "Tall windows, sunlight streaming in",
                       "east": "Ballet barre along the wall",
                       "west": "Entry door, cubbies for bags and shoes"},
        "mood_per_scene": {"scene_01": "Flowing grace, golden warmth, quiet determination"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_004_white_room",
        "name": "The White Room — Wedding Dress Shop",
        "description": "White everywhere. Wedding dresses hang from racks like sleeping ghosts — tulle, satin, lace — catching afternoon light from storefront windows. Air smells of gardenias and new fabric. Front desk with jewelry boxes. Large fitting mirror framed in white molding. Bell over the door.",
        "atmosphere": "Bright, airy, sacred. A place where dreams are tried on and taken home. White light suffusing everything.",
        "narrative_purpose": "The proposal site; the reunion site in Scene 3. Full-circle symbol — where they begin and where they choose to run.",
        "material_palette": ["tulle", "satin", "lace", "white_tile", "glass_mirror", "white_wood_molding"],
        "architecture_keywords": ["bridal_shop", "fitting_mirror", "dress_racks", "jewelry_counter", "storefront_windows"],
        "location_type": "INT",
        "directions": {"north": "Storefront windows, sunlight pouring in, glass door with bell",
                       "south": "Back of shop, more dress racks, storage",
                       "east": "Large fitting mirror framed in white molding, where brides pose",
                       "west": "Front counter with jewelry boxes, register"},
        "mood_per_scene": {"scene_01": "Bright, romantic, culminating in the proposal",
                          "scene_03": "Bittersweet — same space, now a place of secret reunion and escape plan"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_01", "scene_03"],
    },
    {
        "location_id": "loc_005_drew_house_living",
        "name": "Drew's House — Living Room",
        "description": "Warm, messy, lived-in family living room. Couch with throw pillows, TV casting blue light. Comfortable clutter. The kind of room where people pile on top of each other.",
        "atmosphere": "Cozy chaos. Warm lamplight, TV glow. A home that's loved, not curated.",
        "narrative_purpose": "Where Drew announces his engagement — joy that shifts to concern",
        "material_palette": ["fabric_couch", "carpet", "wood_furniture", "tv_glow"],
        "architecture_keywords": ["living_room", "couch", "tv", "hallway_door"],
        "location_type": "INT",
        "directions": {"north": "Front door, coat hooks",
                       "south": "Hallway to bedrooms and kitchen",
                       "east": "TV against the wall, couch facing it",
                       "west": "Hallway door where Serena enters from"},
        "mood_per_scene": {"scene_02": "Euphoric celebration → conflicted worry"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_006_molly_house_backyard",
        "name": "Molly's House — Backyard",
        "description": "Blue moonlight washes the backyard in silver and shadow. Second-story window visible above. A shed near the fence with a ladder leaning against it. Garden, grass, the quiet geometry of a suburban backyard at night.",
        "atmosphere": "Romantic, moonlit, Romeo-and-Juliet staging. Silver light and dark shadows.",
        "narrative_purpose": "The balcony scene — Drew as Romeo, Molly as Juliet",
        "material_palette": ["grass", "wood_fence", "aluminum_ladder", "stone_path"],
        "architecture_keywords": ["backyard", "second_story_window", "garden_shed", "fence"],
        "location_type": "EXT",
        "directions": {"north": "Back of house, second-story window above",
                       "south": "Fence, shed with ladder",
                       "east": "Neighbor's yard, trees",
                       "west": "Side of house, gate to driveway"},
        "mood_per_scene": {"scene_02": "Romantic moonlight, tender and hushed"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_007_molly_room",
        "name": "Molly's Room",
        "description": "A young woman's bedroom that bridges childhood and adulthood. A princess tent made of pink fabric and fairy lights sits in the corner. Laptop on the bed, popcorn bowl. Window overlooking the backyard. Warm and personal.",
        "atmosphere": "Private, warm, safe — until it's invaded. The tent is a sanctuary within a sanctuary.",
        "narrative_purpose": "Molly's safe space — the tent scene, then the violation of Greg's discovery",
        "material_palette": ["carpet", "fabric_tent", "fairy_lights", "bedding", "pink_fabric"],
        "architecture_keywords": ["bedroom", "princess_tent", "window_overlooking_yard", "bed"],
        "location_type": "INT",
        "directions": {"north": "Window overlooking the backyard",
                       "south": "Door to hallway",
                       "east": "Bed, laptop, beside table",
                       "west": "Princess tent with fairy lights, closet"},
        "mood_per_scene": {"scene_02": "Intimate warmth (tent) → harsh violation (discovery) → muffled despair (crying)"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_008_greg_julie_bedroom",
        "name": "Greg & Julie's Bedroom",
        "description": "Dim bedroom with a single reading lamp casting a warm cone of light. Greg propped in bed with laptop. Julie sleeping beside him. Quiet, domestic, the stillness before the storm.",
        "atmosphere": "Hushed, domestic calm about to be shattered by sounds from above.",
        "narrative_purpose": "Greg's mounting suspicion — the bridge to the discovery",
        "material_palette": ["bedding", "wood_furniture", "lamplight", "carpet"],
        "architecture_keywords": ["bedroom", "bed", "reading_lamp", "laptop"],
        "location_type": "INT",
        "directions": {"north": "Window with curtains drawn",
                       "south": "Door to hallway, stairs beyond",
                       "east": "Greg's side — nightstand, reading lamp",
                       "west": "Julie's side, dresser"},
        "mood_per_scene": {"scene_02": "Quiet tension, mounting suspicion"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_009_greg_julie_hallway",
        "name": "Greg & Julie's House — Hallway/Stairs",
        "description": "Dark hallway stretching up the staircase. A thin line of light (maybe) under Molly's door. The walls close in. Each step creaks under bare feet.",
        "atmosphere": "Tense, dark, approaching dread. The hallway is a passage from suspicion to discovery.",
        "narrative_purpose": "Greg's approach — tension building to the door burst",
        "material_palette": ["wood_stairs", "carpet_runner", "painted_walls"],
        "architecture_keywords": ["hallway", "staircase", "closed_doors"],
        "location_type": "INT",
        "mood_per_scene": {"scene_02": "Creeping dread, approaching discovery"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_010_serena_car",
        "name": "Serena's Car — Driveway",
        "description": "Parked car in a dark driveway. Engine off. Dashboard casting faint green glow. The interior is a confessional — claustrophobic, intimate, suffocating silence.",
        "atmosphere": "Heavy silence, dashboard green glow, two people trapped in a small space with a truth they can't share.",
        "narrative_purpose": "Drew's confusion meets Serena's grief — the emotional fallout scene",
        "material_palette": ["car_leather", "dashboard_plastic", "glass_windshield"],
        "architecture_keywords": ["car_interior", "dashboard", "windshield", "passenger_seat"],
        "location_type": "INT",
        "directions": {"north": "Windshield looking at dark house",
                       "south": "Rear window, dark street",
                       "east": "Passenger side — Drew's reflection in dark glass",
                       "west": "Driver side — Serena at the wheel"},
        "mood_per_scene": {"scene_02": "Suffocating silence, grief, confusion"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_011_greg_julie_living",
        "name": "Greg & Julie's House — Living Room",
        "description": "Living room with every lamp on — too bright, harsh, nowhere to hide. Greg paces the length of the room, his shadow sweeping like a pendulum. Julie sits in an armchair. Staircase balcony visible above where Molly will appear.",
        "atmosphere": "Over-lit, harsh, confrontational. The brightness is aggressive — a living room turned courtroom.",
        "narrative_purpose": "The argument — Greg and Julie clash over Molly's future. The balcony confrontation.",
        "material_palette": ["fabric_armchair", "carpet", "lamp_metal", "wood_staircase_railing"],
        "architecture_keywords": ["living_room", "armchair", "staircase_balcony", "lamps"],
        "location_type": "INT",
        "directions": {"north": "Staircase with balcony above — where Molly appears",
                       "south": "Front windows, drawn curtains",
                       "east": "Armchair where Julie sits",
                       "west": "Hallway Greg exits through"},
        "mood_per_scene": {"scene_02": "Harsh confrontation → devastating cruelty → hollow silence"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_012_drew_bedroom",
        "name": "Drew's Bedroom",
        "description": "A young man's bedroom. Bench press in the corner with modest weights. Posters on walls. Cheap blinds casting stripe shadows. Phone dent in the drywall. Duffel bag on the bed. Closet with the Hawaiian shirt.",
        "atmosphere": "Morning light through blinds, the aftermath of a sleepless night, then determination.",
        "narrative_purpose": "Drew's preparation montage — suiting up for the mission to rescue Molly",
        "material_palette": ["drywall", "cheap_blinds", "metal_bench_press", "carpet", "fabric"],
        "architecture_keywords": ["bedroom", "bench_press", "closet", "window_with_blinds"],
        "location_type": "INT",
        "mood_per_scene": {"scene_03": "Morning frustration → electric determination"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_013_drew_driveway",
        "name": "Drew's House — Driveway",
        "description": "Suburban driveway. Tyler's midnight-blue Dodge Charger sits covered. Trash can at the curb. Pre-dawn blue light. The neighborhood sleeps. Crickets. A distant dog.",
        "atmosphere": "Pre-dawn stillness, the quiet before the heist. Then golden morning light for Tyler's waxing scene.",
        "narrative_purpose": "Tyler waxing the car (establishing the stakes), Drew stealing it (point of no return), Tyler's discovery (comedy/heartbreak)",
        "material_palette": ["asphalt", "chrome", "car_paint", "canvas_car_cover", "plastic_trash_can"],
        "architecture_keywords": ["driveway", "suburban_house", "carport"],
        "location_type": "EXT",
        "mood_per_scene": {"scene_03": "Sacred ritual (waxing) → tense heist → comedic devastation (Tyler)"},
        "time_of_day_variants": ["dawn", "morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_014_drew_kitchen",
        "name": "Drew's House — Kitchen",
        "description": "Bright morning kitchen. Toaster, coffee maker, key rack by the door with an empty hook. The easy rhythms of a normal morning about to be shattered.",
        "atmosphere": "Bright, domestic, mundane — the calm before Tyler realizes his car is gone.",
        "narrative_purpose": "Tyler's normal morning → discovery of the empty hook → the run outside",
        "material_palette": ["kitchen_tile", "countertop", "appliances", "morning_light"],
        "architecture_keywords": ["kitchen", "key_rack", "toaster", "counter"],
        "location_type": "INT",
        "mood_per_scene": {"scene_03": "Mundane calm → creeping dread"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_015_white_room_parking",
        "name": "The White Room — Parking Lot",
        "description": "Full sun. Asphalt parking lot in front of the bridal shop. Tyler's Dodge Charger gleaming like a showroom model. The kind of light that makes everything look like a movie.",
        "atmosphere": "Triumphant, cinematic, sun-drenched. This is the movie moment — the hero picks up the girl.",
        "narrative_purpose": "The escape — Drew picks up Molly, they drive into the unknown",
        "material_palette": ["asphalt", "chrome", "car_paint", "concrete_sidewalk"],
        "architecture_keywords": ["parking_lot", "shop_entrance", "curb"],
        "location_type": "EXT",
        "directions": {"north": "The White Room storefront, glass door",
                       "south": "Street, open road, sky",
                       "east": "Other shops, trees",
                       "west": "More parking spaces, sidewalk"},
        "mood_per_scene": {"scene_03": "Triumphant joy, cinematic escape, open road ahead"},
        "time_of_day_variants": ["midday"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_016_charger_interior",
        "name": "Tyler's Dodge Charger — Interior",
        "description": "Midnight-blue muscle car interior. Leather seats, chrome-trimmed dashboard, powerful engine vibration. The steering wheel feels like possibility.",
        "atmosphere": "Powerful, intimate, the cockpit of their escape. Engine roar fills the space.",
        "narrative_purpose": "Drew and Molly's escape vehicle — freedom made physical",
        "material_palette": ["leather_seats", "chrome_trim", "dashboard_plastic", "glass_windshield"],
        "architecture_keywords": ["car_interior", "steering_wheel", "gear_shift", "rearview_mirror"],
        "location_type": "INT",
        "mood_per_scene": {"scene_03": "Tense focus (stealing) → triumphant joy (the drive)"},
        "time_of_day_variants": ["dawn", "midday"],
        "scenes_used": ["scene_03"],
    },
]

for loc_d in locations_data:
    dirs_data = loc_d.pop("directions", {})
    loc_node = LocationNode(
        location_id=loc_d["location_id"],
        name=loc_d["name"],
        description=loc_d.get("description", ""),
        atmosphere=loc_d.get("atmosphere", ""),
        narrative_purpose=loc_d.get("narrative_purpose", ""),
        material_palette=loc_d.get("material_palette", []),
        architecture_keywords=loc_d.get("architecture_keywords", []),
        location_type=loc_d.get("location_type"),
        parent_location_id=loc_d.get("parent_location_id"),
        directions=LocationDirections(**dirs_data) if dirs_data else LocationDirections(),
        mood_per_scene=loc_d.get("mood_per_scene", {}),
        time_of_day_variants=loc_d.get("time_of_day_variants", []),
        scenes_used=loc_d.get("scenes_used", []),
        provenance=prov(f"Location roster: {loc_d['name']}"),
    )
    graph.locations[loc_node.location_id] = loc_node
    print(f"  [OK] Location: {loc_node.name}")

print(f"Total locations: {len(graph.locations)}")

# ======================================================================
# PROPS
# ======================================================================

props_data = [
    {
        "prop_id": "prop_001_plastic_ring",
        "name": "Plastic Toy Ring",
        "description": "A cheap plastic diamond ring from a claw machine capsule. Tiny, translucent, catches light with an improbable sparkle. To Drew, it's priceless.",
        "narrative_significance": "THE symbol of their love. Won from claw machine, used to propose, thrown at Greg in defiance, picked up by Greg as evidence of what he's destroying.",
        "material_context": ["clear_plastic", "cheap_translucent_gem"],
        "associated_cast": ["cast_001_drew", "cast_002_molly", "cast_003_greg"],
        "scenes_used": ["scene_01", "scene_02"],
    },
    {
        "prop_id": "prop_002_fanny_pack",
        "name": "Drew's Fanny Pack",
        "description": "A well-worn fanny pack strapped tight at Drew's waist. Holds quarters, the ring capsule, later cash. His treasure chest.",
        "narrative_significance": "Drew's constant companion — carries his most important things (ring, then cash for Vegas). Symbol of his preparedness and earnestness.",
        "material_context": ["nylon", "plastic_zipper"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01", "scene_03"],
    },
    {
        "prop_id": "prop_003_wild_bouquet",
        "name": "Wild Bouquet",
        "description": "Slightly wild flowers, stems uneven, a few petals already falling. Assembled with more love than skill.",
        "narrative_significance": "Drew's romantic offering — imperfect and beautiful, just like their love.",
        "material_context": ["fresh_flowers", "green_stems"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_01"],
    },
    {
        "prop_id": "prop_004_princess_tent",
        "name": "Princess Tent",
        "description": "A princess tent made of pink fabric and fairy lights. The kind that belongs to a much younger girl, except it belongs to Molly. Flashlight inside throws warm amber on faces.",
        "narrative_significance": "Molly's sanctuary — the most private, magical space. Violated when Greg bursts in.",
        "material_context": ["pink_fabric", "fairy_lights", "flashlight_glow"],
        "associated_cast": ["cast_002_molly", "cast_001_drew"],
        "scenes_used": ["scene_02"],
    },
    {
        "prop_id": "prop_005_karaoke_mic",
        "name": "Toy Karaoke Microphone",
        "description": "A star-shaped toy karaoke microphone with a tinny built-in speaker. Drew holds it like Elvis held a real mic.",
        "narrative_significance": "The instrument of the Elvis serenade — pure joy right before the crash of discovery.",
        "material_context": ["plastic", "star_shaped"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_02"],
    },
    {
        "prop_id": "prop_006_dodge_charger",
        "name": "Tyler's Dodge Charger",
        "description": "Midnight-blue Dodge Charger. Gleaming chrome, muscular body, engine that ROARS. Tyler's cathedral, Drew's escape vehicle.",
        "narrative_significance": "Tyler's pride and joy becomes Drew and Molly's freedom chariot. The theft is the point of no return.",
        "material_context": ["midnight_blue_paint", "chrome", "leather_interior", "rubber_tires"],
        "associated_cast": ["cast_006_tyler", "cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_03"],
    },
    {
        "prop_id": "prop_007_hawaiian_shirt",
        "name": "Yellow Hawaiian Shirt",
        "description": "A loud yellow Hawaiian shirt screaming with palm trees and sunsets. Drew's hero costume for the Vegas mission.",
        "narrative_significance": "Drew's armor — his transformation into the hero of his own movie.",
        "material_context": ["bright_yellow_fabric", "tropical_print"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"],
    },
    {
        "prop_id": "prop_008_aviator_sunglasses",
        "name": "Aviator Sunglasses",
        "description": "Mirrored aviator sunglasses that throw back twin reflections of the world.",
        "narrative_significance": "Part of Drew's hero costume — transforms him into his movie-star alter ego.",
        "material_context": ["metal_frame", "mirrored_glass"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"],
    },
    {
        "prop_id": "prop_009_wedding_dress",
        "name": "Molly's Wedding Dress",
        "description": "A wedding dress taken from The White Room. White fabric that catches the sun and glows. Folded carefully over Molly's arm.",
        "narrative_significance": "Hope made physical — from the shop where they proposed, now their ticket to the future.",
        "material_context": ["white_fabric", "tulle", "lace"],
        "associated_cast": ["cast_002_molly"],
        "scenes_used": ["scene_03"],
    },
    {
        "prop_id": "prop_010_work_money",
        "name": "Work Money Envelope",
        "description": "An envelope with 'WORK MONEY' written in careful block letters. Contains Drew's savings — every shift, every smash burger.",
        "narrative_significance": "Drew's savings converted to escape fund. The cash goes into the fanny pack.",
        "material_context": ["paper_envelope", "cash_bills"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"],
    },
    {
        "prop_id": "prop_011_drews_phone",
        "name": "Drew's Phone",
        "description": "Smartphone showing 'My Angel Molly ❤️' contact. Hurled at the wall in frustration, leaving a dent in the drywall.",
        "narrative_significance": "The failed connection — Drew can't reach Molly, the phone becomes a projectile of frustration.",
        "material_context": ["glass_screen", "plastic_case"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"],
    },
    {
        "prop_id": "prop_012_plastic_capsule",
        "name": "Plastic Capsule",
        "description": "Clear plastic claw machine capsule. First holds a bouncy ball (wrong prize), then holds the ring (right prize).",
        "narrative_significance": "The vessel for the ring — Drew treats it like a ring box at a jeweler's.",
        "material_context": ["clear_plastic"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01"],
    },
]

for p in props_data:
    prop_node = PropNode(
        prop_id=p["prop_id"],
        name=p["name"],
        description=p.get("description", ""),
        narrative_significance=p.get("narrative_significance", ""),
        material_context=p.get("material_context", []),
        associated_cast=p.get("associated_cast", []),
        scenes_used=p.get("scenes_used", []),
        provenance=prov(f"Prop tracking: {p['name']}"),
    )
    graph.props[prop_node.prop_id] = prop_node
    print(f"  [OK] Prop: {prop_node.name}")

print(f"Total props: {len(graph.props)}")

# ===================================��=================================��
# SCENES
# =================================================��====================

scenes_data = [
    {
        "scene_id": "scene_01",
        "scene_number": 1,
        "title": "Love in Full Bloom",
        "location_id": "loc_001_snow_white_kitchen",
        "time_of_day": "night",
        "int_ext": "INT/EXT",
        "scene_heading": "INT. SNOW WHITE DRIVE-IN / BALLET STUDIO / THE WHITE ROOM — NIGHT/DAY",
        "mood_keywords": ["euphoric", "energetic", "graceful", "romantic", "joyful"],
        "pacing": "Frenetic kitchen energy → flowing ballet grace → tense arcade focus → slow-burn romantic crescendo",
        "emotional_arc": "Joy building to ecstatic peak at proposal",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_008_shift_supervisor", "cast_009_sales_lady"],
        "props_present": ["prop_001_plastic_ring", "prop_002_fanny_pack", "prop_003_wild_bouquet", "prop_012_plastic_capsule"],
        "entry_conditions": "Drew in kitchen mode. Molly in ballet mode. They have not yet met in this scene — montage structure.",
        "exit_conditions": "Drew kneeling, Molly wearing the ring, embracing. Staff applauding. Peak joy.",
        "continuity_notes": [
            "Plastic ring now on Molly's finger — carried to Scene 2",
            "Drew's fanny pack established as signature accessory",
            "Molly works at The White Room — she'll be there in Scene 3",
            "Drew rides a bicycle — established transport for Scene 3",
            "Drew mentions wanting babies — lightning rod for Greg's fear in Scene 2",
        ],
    },
    {
        "scene_id": "scene_02",
        "scene_number": 2,
        "title": "The Weight of the World",
        "location_id": "loc_005_drew_house_living",
        "time_of_day": "night",
        "int_ext": "INT/EXT",
        "scene_heading": "INT. DREW'S HOUSE / MOLLY'S HOUSE / SERENA'S CAR — NIGHT",
        "mood_keywords": ["euphoric_start", "tender", "tense", "devastating", "hollow"],
        "pacing": "Euphoric announcement → tender tent scene → SNAP to discovery → devastating argument → hollow cruelty",
        "emotional_arc": "Joy → tenderness → shock → rage → devastation → hollow cruelty",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_003_greg", "cast_004_julie", "cast_005_serena", "cast_006_tyler", "cast_007_katie"],
        "props_present": ["prop_001_plastic_ring", "prop_004_princess_tent", "prop_005_karaoke_mic"],
        "entry_conditions": "Drew bursting with engagement news. Molly in pajamas watching a movie. Tyler on couch with Katie. Greg in bed. All unaware of what's coming.",
        "exit_conditions": "Drew alone in dark car. Molly behind slammed door crying. Greg walking away with ring and sterilization plan. Julie alone, heartbroken. Serena overwhelmed.",
        "continuity_notes": [
            "Ring changes hands: Molly → thrown at Greg → Greg picks it up",
            "Drew separated from Molly, can't reach her (phone taken)",
            "Greg intends to talk to Serena — ticking clock for Scene 3",
            "Molly knows about sterilization — fuels willingness to run",
            "Tyler remains Drew's ally",
        ],
    },
    {
        "scene_id": "scene_03",
        "scene_number": 3,
        "title": "Vegas, Baby",
        "location_id": "loc_012_drew_bedroom",
        "time_of_day": "morning",
        "int_ext": "INT/EXT",
        "scene_heading": "INT. DREW'S BEDROOM / THE WHITE ROOM / EXT. PARKING LOT — MORNING/DAY",
        "mood_keywords": ["frustrated", "determined", "tense", "triumphant", "joyful", "defiant"],
        "pacing": "Tense stillness → building determination → heist energy → joyful triumphant escape",
        "emotional_arc": "Frustration → determination → cunning → triumph → open road freedom",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_006_tyler"],
        "props_present": ["prop_002_fanny_pack", "prop_006_dodge_charger", "prop_007_hawaiian_shirt", "prop_008_aviator_sunglasses", "prop_009_wedding_dress", "prop_010_work_money", "prop_011_drews_phone"],
        "entry_conditions": "Drew frantic, can't reach Molly. Molly at work, brave face. Tyler waxing his car. Morning after the disaster.",
        "exit_conditions": "Drew and Molly in the Charger, peeling out. Tyler in empty driveway. Open road ahead. FADE TO BLACK.",
        "continuity_notes": [
            "Story ends mid-flight — no resolution to family conflict",
            "The Charger is Tyler's — consequences hang in the air",
            "Wedding dress from the same shop where Drew proposed — full circle",
            "Fanny pack carried ring (Scene 1), now carries cash (Scene 3)",
        ],
    },
]

for s in scenes_data:
    scene_node = SceneNode(
        scene_id=s["scene_id"],
        scene_number=s["scene_number"],
        title=s.get("title", ""),
        location_id=s.get("location_id"),
        time_of_day=s.get("time_of_day"),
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
        provenance=prov(f"Scene {s['scene_number']}: {s.get('title', '')}"),
    )
    graph.scenes[scene_node.scene_id] = scene_node
    graph.scene_order.append(scene_node.scene_id)
    print(f"  [OK] Scene: {scene_node.title}")

print(f"Total scenes: {len(graph.scenes)}")

# ==========================================���===========================
# RELATIONSHIP EDGES
# ======================================================================

relationship_edges = [
    ("cast_001_drew", "cast_002_molly", "alliance", "Romantic partners, engaged with plastic ring"),
    ("cast_002_molly", "cast_003_greg", "kinship", "Father-daughter — he controls, she rebels"),
    ("cast_002_molly", "cast_004_julie", "kinship", "Mother-daughter — Julie supports Molly quietly"),
    ("cast_003_greg", "cast_004_julie", "kinship", "Married couple — clash over Molly's autonomy"),
    ("cast_001_drew", "cast_005_serena", "kinship", "Mother-son — Serena worried about Drew"),
    ("cast_001_drew", "cast_006_tyler", "kinship", "Brothers — Tyler is Drew's supportive baby bro"),
    ("cast_005_serena", "cast_006_tyler", "kinship", "Mother-son"),
    ("cast_003_greg", "cast_001_drew", "conflict", "Greg opposes Drew and Molly's relationship"),
    ("cast_006_tyler", "cast_007_katie", "alliance", "Dating, on the couch together"),
]

for src, tgt, etype, desc in relationship_edges:
    edge = GraphEdge(
        source_id=src,
        target_id=tgt,
        edge_type=etype,
        evidence=[desc],
        provenance=prov(desc),
    )
    graph.edges.append(edge)
    print(f"  [OK] Edge: {src} --{etype}--> {tgt}")

# Mark seeded domains
graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True
graph.seeded_domains["cast_identity"] = True
graph.seeded_domains["cast_voice"] = True
graph.seeded_domains["locations"] = True
graph.seeded_domains["props"] = True
graph.seeded_domains["scenes"] = True
graph.seeded_domains["edges_relationships"] = True

print("\n=======================================")
print(f"SEED COMPLETE: {len(graph.cast)} cast, {len(graph.locations)} locations, {len(graph.props)} props, {len(graph.scenes)} scenes, {len(graph.edges)} edges")
print("=======================================")
