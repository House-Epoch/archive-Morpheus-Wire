"""
Seed World & Entities — Stage A + B
Seeds: ProjectNode, WorldContext, VisualDirection, all Cast, Locations, Props, Scenes, Edges
"""

from datetime import datetime, timezone
CastStateVariant = schema.CastStateVariant
LocationDirections = schema.LocationDirections

prov = lambda text, conf=1.0: {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf}
now = datetime.now(timezone.utc).isoformat()

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE A — Project, World Context, Visual Direction
# ═══════════════════════════════════════════════════════════════════════════════

graph.project.title = "Molly and Drew"
graph.project.pipeline = "story_upload"
graph.project.stickiness_level = 2
graph.project.stickiness_permission = "Preserve all original content. Smoothed transitions, tightened phrasing, minor stage directions permitted."
graph.project.output_size = "auto"
graph.project.aspect_ratio = "16:9"

# World Context
graph.project.world.era = "Contemporary / Present day"
graph.project.world.current_period = "Modern day, small-town suburban America"
graph.project.world.culture = "American suburban working-class culture"
graph.project.world.clothing_norms = "Casual American — work uniforms, loungewear, everyday clothes"
graph.project.world.social_norms = "Traditional family values, protective parenting of children with disabilities, societal assumptions about capacity and autonomy"
graph.project.world.social_structure = "Nuclear families, working-class service industry, close sibling bonds"
graph.project.world.climate = "Temperate, warm — outdoor scenes in daylight suggest summer or late spring"
graph.project.world.central_conflict = "Two young adults with intellectual disabilities fight for their right to love, marry, and have a family against the fear-driven protectionism of their parents"
graph.project.world.conflict_factions = "Drew & Molly (love, autonomy) vs. Greg (protection, control) with Julie and Serena as conflicted intermediaries"
graph.project.world.conflict_stakes = "Molly's bodily autonomy (sterilization threat), the couple's right to marry, family relationships"
graph.project.world.genre = "Romance, Drama, Slice of Life"
graph.project.world.mood = "Warm, nostalgic, intimate — shifting to tense and heartbreaking in Act 2, then triumphant in Act 3"
graph.project.world.themes = "The right to love regardless of disability; protection vs. control; fairy-tale faith as courage"
graph.project.world.architecture_style = "American suburban — small commercial strip, tract homes, small businesses"
graph.project.world.color_palette = "Warm tungsten and neon for diner, soft whites for bridal shop, golden daylight for exteriors, cool blue for night scenes"
graph.project.world.lighting_style = "Naturalistic with motivated sources — neon signs, fluorescent strips, window light, flashlights, laptop glow, dashboard light"
graph.project.world.provenance = Provenance(
    source_prose_chunk="Small-town diner setting with ballet studio and night market locations. Focus on chemistry between Molly and Drew.",
    generated_by="morpheus", confidence=1.0
)

# Visual Direction
graph.project.visual.media_type = "live_action"
graph.project.visual.style_direction = ["cinematic", "naturalistic", "emotionally intimate"]
graph.project.visual.genre_influence = ["romance", "drama", "slice_of_life"]
graph.project.visual.mood_palette = ["warm", "nostalgic", "intimate"]
graph.project.visual.visual_tone_per_act = {
    "act_1": "Warm golden — fairy-tale romantic, high energy in diner, lyrical in ballet, soft white in bridal shop",
    "act_2": "Cooling — blue-hour night exteriors, warm flashlight tent, harsh overhead bust, cold dashboard, harsh living room lamp",
    "act_3": "Brightening — grey dawn to full sun, triumphant golden departure"
}
graph.project.visual.style_prefix = "Cinematic live-action film still, 35mm film grain, shallow depth of field, natural lighting"
graph.project.visual.provenance = Provenance(
    source_prose_chunk="Live action cinematic style. Cinematic. Romance, drama, slice of life.",
    generated_by="morpheus", confidence=1.0
)

graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True

print("Stage A: Project, World, Visual seeded.")

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Cast
# ═══════════════════════════════════════════════════════════════════════════════

cast_data = [
    {
        "cast_id": "cast_001_drew",
        "name": "Drew",
        "personality": "Earnest, explosive, romantic",
        "role": "protagonist",
        "arc_summary": "Carefree diner worker to determined lover fighting for his future",
        "voice_notes": "Loud, exuberant, shouting energy. Drops to tender softness for romantic moments. Quotes Shakespeare and Elvis imperfectly. Military-style affirmatives (Ten-four, Captain!)",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "first_appearance": "scene_01",
        "relationships": [
            {"target": "cast_002_molly", "type": "romantic", "detail": "Fiancee — proposes with plastic ring"},
            {"target": "cast_005_tyler", "type": "kinship", "detail": "Older brother"},
            {"target": "cast_006_serena", "type": "kinship", "detail": "Son"},
            {"target": "cast_003_greg", "type": "conflict", "detail": "Molly's father, opposes relationship"}
        ],
        "identity": {
            "age_descriptor": "late 20s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "athletic, stocky",
            "skin": "light, flushed from kitchen heat",
            "hair_length": "short",
            "hair_style": "messy, tousled",
            "hair_color": "brown",
            "clothing": ["work shirt", "jeans", "sweatband", "grease-streaked apron", "fanny pack"],
            "footwear": "work boots",
            "accessories": ["fanny pack", "sweatband"],
            "physical_description": "Late 20s male, athletic stocky build, short messy brown hair, flushed light skin, energetic physical presence",
            "wardrobe_description": "Work shirt under grease-streaked apron, jeans, sweatband on forehead, fanny pack always on hip"
        },
        "state_variants": {
            "work": {
                "state_tag": "work",
                "description": "Sweatband on forehead, grease-streaked apron over work shirt, jeans, work boots",
                "derived_from": "base"
            },
            "arcade": {
                "state_tag": "arcade",
                "description": "Work shirt (apron/vest removed), jeans, fanny pack on hip, work boots",
                "derived_from": "work"
            },
            "casual": {
                "state_tag": "casual",
                "description": "Clean work shirt, jeans, fanny pack on hip, work boots",
                "derived_from": "arcade"
            },
            "escape": {
                "state_tag": "escape",
                "description": "Loud yellow Hawaiian shirt with tropical flowers (unbuttoned over undershirt), jeans, fanny pack stuffed with cash, aviator sunglasses pushed up on forehead, duffel bag slung over shoulder",
                "derived_from": "base"
            }
        }
    },
    {
        "cast_id": "cast_002_molly",
        "name": "Molly",
        "personality": "Warm, dreamy, resilient",
        "role": "protagonist",
        "arc_summary": "Sheltered dancer to woman claiming her own life",
        "voice_notes": "Warm, gentle, genuine. Giggles easily. Professional and welcoming at the bridal shop. Voice cracks with heartbreak and defiance in confrontation.",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "first_appearance": "scene_01",
        "relationships": [
            {"target": "cast_001_drew", "type": "romantic", "detail": "Fiance — accepts plastic ring proposal"},
            {"target": "cast_003_greg", "type": "kinship", "detail": "Daughter"},
            {"target": "cast_004_julie", "type": "kinship", "detail": "Daughter"}
        ],
        "identity": {
            "age_descriptor": "27",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "petite",
            "skin": "light, fair",
            "hair_length": "medium-long",
            "hair_style": "down or loosely styled",
            "hair_color": "brown",
            "clothing": ["professional bridal shop attire", "modest dress or blouse"],
            "footwear": "flats",
            "accessories": [],
            "physical_description": "27-year-old woman with Down syndrome, petite build, medium-long brown hair, fair light skin, expressive warm face",
            "wardrobe_description": "Professional bridal shop attire — modest dress or blouse, practical flats"
        },
        "state_variants": {
            "ballet": {
                "state_tag": "ballet",
                "description": "Ballet leotard, leg warmers, hair in tight bun, ballet shoes, powder on skin",
                "derived_from": "base"
            },
            "work": {
                "state_tag": "work",
                "description": "Professional bridal shop attire — modest dress or blouse, hair down or loosely styled, flats",
                "derived_from": "base"
            },
            "home_evening": {
                "state_tag": "home_evening",
                "description": "Casual pajamas/loungewear, hair down, bare feet, plastic ring on finger",
                "derived_from": "base"
            },
            "confrontation": {
                "state_tag": "confrontation",
                "description": "Same casual pajamas, tear-streaked face, swollen red eyes, pale complexion, shaking, bare feet",
                "derived_from": "home_evening"
            },
            "work_escape": {
                "state_tag": "work_escape",
                "description": "Professional bridal shop attire — modest dress or blouse, hair loosely styled, with backpack slung over shoulder and wedding dress draped over arm",
                "derived_from": "work"
            }
        }
    },
    {
        "cast_id": "cast_003_greg",
        "name": "Greg",
        "personality": "Protective, fearful, rigid",
        "role": "antagonist",
        "arc_summary": "Worried parent to grief-stricken man choosing control over trust",
        "voice_notes": "Measured authority that breaks into raw fear and anger. Voice cracks when vulnerable. Drops to hollow whisper for the sterilization line.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_002_molly", "type": "kinship", "detail": "Father"},
            {"target": "cast_004_julie", "type": "kinship", "detail": "Husband"}
        ],
        "identity": {
            "age_descriptor": "50s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "average, slightly heavy",
            "skin": "medium",
            "hair_length": "short",
            "hair_style": "receding",
            "hair_color": "grey-brown",
            "clothing": ["pajamas", "sleepwear"],
            "footwear": "bare feet",
            "accessories": ["reading glasses"],
            "physical_description": "50s male, average slightly heavy build, short receding grey-brown hair, reading glasses",
            "wardrobe_description": "Pajamas/sleepwear throughout — in bed, walking upstairs, living room argument. Bare feet."
        },
        "state_variants": {}
    },
    {
        "cast_id": "cast_004_julie",
        "name": "Julie",
        "personality": "Patient, empathetic, grounded",
        "role": "supporting",
        "arc_summary": "Quiet supporter to the moral compass who challenges Greg",
        "voice_notes": "Steady, direct, quiet strength. Does not raise her voice to match Greg — speaks like placing each word on a scale.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_002_molly", "type": "kinship", "detail": "Mother"},
            {"target": "cast_003_greg", "type": "kinship", "detail": "Wife"}
        ],
        "identity": {
            "age_descriptor": "50s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "average",
            "skin": "medium",
            "hair_length": "medium",
            "hair_style": "natural, bed-tousled",
            "hair_color": "brown with grey",
            "clothing": ["sleepwear", "robe"],
            "footwear": "bare feet or slippers",
            "accessories": [],
            "physical_description": "50s female, average build, medium brown hair with grey, calm composed face",
            "wardrobe_description": "Sleepwear/robe throughout Scene 2."
        },
        "state_variants": {}
    },
    {
        "cast_id": "cast_005_tyler",
        "name": "Tyler",
        "personality": "Laid-back, loyal, amused",
        "role": "supporting",
        "arc_summary": "Amused sibling to helpless witness",
        "voice_notes": "Casual, bro-energy, supportive. Genuine affection for Drew. Devastation when car is stolen.",
        "scenes_present": ["scene_02", "scene_03"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_001_drew", "type": "kinship", "detail": "Younger brother"},
            {"target": "cast_007_katie", "type": "romantic", "detail": "Girlfriend"}
        ],
        "identity": {
            "age_descriptor": "early 20s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "lean, fit",
            "skin": "light",
            "hair_length": "medium",
            "hair_style": "casual, messy",
            "hair_color": "brown",
            "clothing": ["casual clothes"],
            "footwear": "sneakers",
            "accessories": [],
            "physical_description": "Early 20s male, lean fit build, medium messy brown hair, light skin",
            "wardrobe_description": "Casual clothes in Scene 2. Shirtless for car waxing Scene 3. Grease-stained mechanic uniform for work morning."
        },
        "state_variants": {
            "home_casual": {
                "state_tag": "home_casual",
                "description": "Casual clothes — t-shirt, shorts or jeans, sneakers, on couch with Katie",
                "derived_from": "base"
            },
            "car_wax": {
                "state_tag": "car_wax",
                "description": "Shirtless, shorts, sneakers, outdoors in sun, microfiber cloth in hand",
                "derived_from": "base"
            },
            "mechanic": {
                "state_tag": "mechanic",
                "description": "Grease-stained mechanic uniform with name patch over breast pocket, work boots",
                "derived_from": "base"
            }
        }
    },
    {
        "cast_id": "cast_006_serena",
        "name": "Serena",
        "personality": "Exhausted, caring, conflicted",
        "role": "supporting",
        "arc_summary": "Background caretaker to the one who picks up the pieces",
        "voice_notes": "Strained, quiet intensity. Nurse fatigue in voice. The scoff-laugh that is not a laugh. Final line delivered flat and devastating.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_001_drew", "type": "kinship", "detail": "Mother"},
            {"target": "cast_005_tyler", "type": "kinship", "detail": "Mother"}
        ],
        "identity": {
            "age_descriptor": "40s-50s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "average",
            "skin": "medium, tired",
            "hair_length": "medium-long",
            "hair_style": "wrapped in damp towel (first appearance), then down",
            "hair_color": "brown",
            "clothing": ["nurse scrubs"],
            "footwear": "nursing shoes",
            "accessories": ["towel on hair"],
            "physical_description": "40s-50s female, average build, medium-long brown hair, tired expression, nurse scrubs",
            "wardrobe_description": "Nurse scrubs wrinkled from long shift, hair wrapped in damp towel on first entrance. Towel removed for driving scene."
        },
        "state_variants": {
            "home_towel": {
                "state_tag": "home_towel",
                "description": "Nurse scrubs wrinkled from long shift, hair wrapped in damp towel, frazzled expression, nursing shoes",
                "derived_from": "base"
            },
            "driving": {
                "state_tag": "driving",
                "description": "Same nurse scrubs, towel removed, hair down and damp, tired strained expression",
                "derived_from": "home_towel"
            }
        }
    },
    {
        "cast_id": "cast_007_katie",
        "name": "Katie",
        "personality": "Sweet, observant",
        "role": "supporting",
        "arc_summary": "Functional — no arc",
        "voice_notes": "Soft, warm, an almost-whisper.",
        "scenes_present": ["scene_02"],
        "first_appearance": "scene_02",
        "relationships": [
            {"target": "cast_005_tyler", "type": "romantic", "detail": "Girlfriend"}
        ],
        "identity": {
            "age_descriptor": "early 20s",
            "gender": "female",
            "ethnicity": "Caucasian",
            "build": "petite",
            "skin": "light",
            "hair_length": "long",
            "hair_style": "casual, loose",
            "hair_color": "blonde",
            "clothing": ["casual clothes"],
            "footwear": "casual",
            "accessories": [],
            "physical_description": "Early 20s female, petite, long loose blonde hair, light skin",
            "wardrobe_description": "Casual clothes on couch — single scene appearance."
        },
        "state_variants": {}
    },
    {
        "cast_id": "cast_008_shift_supervisor",
        "name": "Shift Supervisor",
        "personality": "Encouraging, efficient",
        "role": "background",
        "arc_summary": "Functional — no arc",
        "voice_notes": "Approving, matter-of-fact. Amused by Drew energy.",
        "scenes_present": ["scene_01"],
        "first_appearance": "scene_01",
        "relationships": [
            {"target": "cast_001_drew", "type": "authority", "detail": "Boss at Snow White"}
        ],
        "identity": {
            "age_descriptor": "30s",
            "gender": "male",
            "ethnicity": "Caucasian",
            "build": "average",
            "skin": "medium",
            "hair_length": "short",
            "hair_style": "neat",
            "hair_color": "dark",
            "clothing": ["diner uniform", "apron"],
            "footwear": "work shoes",
            "accessories": [],
            "physical_description": "30s male, average build, short neat dark hair, diner uniform",
            "wardrobe_description": "Diner uniform with apron, work clothes throughout Scene 1."
        },
        "state_variants": {}
    },
    {
        "cast_id": "cast_009_sales_lady",
        "name": "Sales Lady",
        "personality": "Professional, smooth",
        "role": "background",
        "arc_summary": "Functional — no arc",
        "voice_notes": "Professional warmth, guiding.",
        "scenes_present": ["scene_01"],
        "first_appearance": "scene_01",
        "identity": {
            "age_descriptor": "30s",
            "gender": "female",
            "ethnicity": "unspecified",
            "build": "average",
            "skin": "medium",
            "hair_length": "medium",
            "hair_style": "professional",
            "hair_color": "dark",
            "clothing": ["professional bridal shop attire"],
            "footwear": "heels",
            "accessories": [],
            "physical_description": "30s female, professional appearance, bridal shop attire",
            "wardrobe_description": "Professional bridal shop attire — single appearance Scene 1."
        },
        "state_variants": {}
    },
]

for c in cast_data:
    identity_data = c.pop("identity", {})
    variants_data = c.pop("state_variants", {})
    rels = c.get("relationships", [])

    identity = CastIdentity(**identity_data)
    variants = {}
    for tag, vdata in variants_data.items():
        variants[tag] = CastStateVariant(**vdata)

    cast_node = CastNode(
        cast_id=c["cast_id"],
        name=c["name"],
        personality=c.get("personality", ""),
        role=c.get("role", "supporting"),
        arc_summary=c.get("arc_summary", ""),
        voice_notes=c.get("voice_notes", ""),
        scenes_present=c.get("scenes_present", []),
        first_appearance=c.get("first_appearance"),
        relationships=rels,
        identity=identity,
        state_variants=variants,
        provenance=Provenance(
            source_prose_chunk=f"Character roster: {c['name']} — {c.get('personality', '')}",
            generated_by="morpheus", confidence=1.0
        ),
    )
    graph.cast[cast_node.cast_id] = cast_node
    print(f"  Seeded cast: {cast_node.name}")

graph.seeded_domains["cast_identity"] = True
print(f"Total cast: {len(graph.cast)}")

# ═══════════════════════════════════════════════════════════════════════════════
# LOCATIONS
# ═══════════════════════════════════════════════════════════════════════════════

locations_data = [
    {
        "location_id": "loc_001_snow_white_ext",
        "name": "Snow White Drive-In (EXT)",
        "description": "Small-town drive-in restaurant exterior. Cherry-red neon sign towers above. Picnic tables, families, paper boats of fries, sweating milkshake cups. Asphalt parking lot baking in afternoon sun.",
        "atmosphere": "Bustling American comfort food energy, sizzling sounds, grease smoke, neon glow at night",
        "narrative_purpose": "Drew's world — his kingdom, his stage",
        "material_palette": ["painted wood", "neon glass tubing", "asphalt", "chrome", "formica"],
        "architecture_keywords": ["1950s diner", "drive-in", "neon signage", "outdoor seating"],
        "mood_per_scene": {"scene_01": "bustling, warm, energetic"},
        "time_of_day_variants": ["afternoon", "night"],
        "scenes_used": ["scene_01"],
        "directions": {"north": "Parking lot, family cars, suburban road beyond", "south": "Drive-in building entrance, screen door, counter visible through windows", "east": "Picnic table area, families eating, kids running", "west": "Neon Snow White sign tower, power lines, sky"}
    },
    {
        "location_id": "loc_002_snow_white_int",
        "name": "Snow White Drive-In (INT Kitchen)",
        "parent_location_id": "loc_001_snow_white_ext",
        "description": "Commercial diner kitchen. Fluorescent strip lighting. Grease-slick steel surfaces, flat-top grill center stage, fryer baskets, ticket wheel spinning, pickup window to the front. Steam and smoke rising constantly.",
        "atmosphere": "Intense kitchen energy — clattering pans, hissing fryers, shouted orders, sizzling meat",
        "narrative_purpose": "Drew in his element — explosive energy, competence, joy",
        "material_palette": ["stainless steel", "grease", "fluorescent tubes", "tile floor", "chrome"],
        "architecture_keywords": ["commercial kitchen", "flat-top grill", "pickup window", "ticket wheel"],
        "mood_per_scene": {"scene_01": "frenetic, warm, high-energy"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
        "directions": {"north": "Pickup window to customer counter, tickets hanging", "south": "Meat storage, cold drawers", "east": "Fryer station, fry baskets", "west": "Flat-top grill, hood vents, smoke rising"}
    },
    {
        "location_id": "loc_003_ballet_studio",
        "name": "Ballet Studio",
        "description": "Sunlit dance studio. Tall windows streaming natural light. Hardwood floors glowing warm. Full-length mirrors doubling the room. Barre along mirror wall. Powder motes drifting in light beams.",
        "atmosphere": "Soft piano score, graceful movement, powder motes floating like slow snow",
        "narrative_purpose": "Molly's world — grace, beauty, pure expression",
        "material_palette": ["hardwood floor", "mirror glass", "wooden barre", "natural light"],
        "architecture_keywords": ["dance studio", "floor-to-ceiling mirrors", "ballet barre", "tall windows"],
        "mood_per_scene": {"scene_01": "lyrical, flowing, radiant"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_01"],
        "directions": {"north": "Tall studio windows, afternoon sunlight, powder motes", "east": "Full-length mirrors, barre mounted below", "west": "Open dance floor, dancers"}
    },
    {
        "location_id": "loc_004_arcade_corner",
        "name": "Snow White Arcade Corner",
        "parent_location_id": "loc_001_snow_white_ext",
        "description": "Dim corner of shuttered diner. Claw machine glowing electric blue and pink — the only light. Pile of empty plastic capsules on linoleum floor.",
        "atmosphere": "Dim, focused, electric neon glow, quiet determination punctuated by machine sounds",
        "narrative_purpose": "Drew's quest for the ring — determination, persistence, triumph",
        "material_palette": ["linoleum floor", "plastic capsules", "glass machine front", "neon tubing", "chrome joystick"],
        "architecture_keywords": ["arcade corner", "claw machine", "shuttered restaurant"],
        "mood_per_scene": {"scene_01": "tense determination to euphoric triumph"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
        "directions": {"east": "Claw machine — electric blue and pink glow", "west": "Doorway to main restaurant"}
    },
    {
        "location_id": "loc_005_white_room",
        "name": "The White Room (Bridal Shop INT)",
        "description": "Bright, soft-lit bridal shop. White everywhere — gowns on padded hangers, lace veils on mannequin heads, glass jewelry cases catching light. Bell over door. Three-panel mirror. Dense clothing racks of white satin, tulle, lace.",
        "atmosphere": "Soft, dreamy, white light, gentle humming, bell chimes, fabric rustling",
        "narrative_purpose": "Where Drew proposes, where Molly works, where they plot escape — the fairy-tale space",
        "material_palette": ["white satin", "tulle", "lace", "glass cases", "padded hangers", "carpet", "mirror glass"],
        "architecture_keywords": ["bridal shop", "dress racks", "three-panel mirror", "jewelry counter", "door bell"],
        "mood_per_scene": {"scene_01": "tender, romantic, fairy-tale", "scene_03": "secretive, desperate, hopeful"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_01", "scene_03"],
        "directions": {"north": "Front door with bell, glass storefront, street", "south": "Back room, side door to parking lot", "east": "Jewelry counter, front desk", "west": "Dense clothing racks, three-panel mirror, mannequins"}
    },
    {
        "location_id": "loc_006_white_room_ext",
        "name": "The White Room (EXT)",
        "parent_location_id": "loc_005_white_room",
        "description": "Exterior of bridal shop. Glass door entrance. Bike rack. Sidewalk.",
        "atmosphere": "Daylight, quiet commercial strip",
        "narrative_purpose": "Drew arrives by bike with flowers",
        "material_palette": ["glass door", "concrete sidewalk", "brick facade"],
        "scenes_used": ["scene_01"]
    },
    {
        "location_id": "loc_007_neighborhood_street",
        "name": "Neighborhood Street",
        "description": "Suburban sidewalk past tract homes. Late-afternoon sun casting long shadows. Sprinklers ticking. Dogs on porches.",
        "atmosphere": "Golden hour warmth, suburban quiet punctuated by Drew shouting",
        "narrative_purpose": "Drew's victory ride home",
        "material_palette": ["asphalt", "concrete sidewalk", "grass lawns", "painted siding"],
        "architecture_keywords": ["suburban tract homes", "driveways", "front porches"],
        "mood_per_scene": {"scene_02": "exuberant, golden, fast"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_02"]
    },
    {
        "location_id": "loc_008_drew_house_living",
        "name": "Drew's House (Living Room)",
        "description": "Lived-in suburban living room. Mismatched pillows, blanket on armrest, half-closed blinds. TV playing. Couch central.",
        "atmosphere": "Warm, casual, comfortable home energy",
        "narrative_purpose": "Family celebration and Serena's conflicted reaction",
        "material_palette": ["fabric couch", "carpet", "blinds", "TV glow", "mismatched pillows"],
        "architecture_keywords": ["suburban living room", "couch", "TV", "hallway door"],
        "mood_per_scene": {"scene_02": "joyful celebration to concern"},
        "time_of_day_variants": ["afternoon"],
        "scenes_used": ["scene_02"],
        "directions": {"north": "Front door", "south": "Hallway door (Serena enters)", "east": "TV, couch", "west": "Window with blinds"}
    },
    {
        "location_id": "loc_009_molly_room",
        "name": "Molly's Room",
        "description": "Pastel-walled bedroom. Stuffed animals on shelf. Fairy lights along headboard. Princess tent in corner. Bed, TV. Second-story window overlooking backyard.",
        "atmosphere": "Soft, magical fairy-light glow. Becomes prison-like after the bust.",
        "narrative_purpose": "Molly's safe world, tent scene, post-bust heartbreak",
        "material_palette": ["pastel paint", "fabric tent", "fairy lights", "stuffed animals", "bedding"],
        "architecture_keywords": ["second-story bedroom", "window overlooking backyard", "princess tent"],
        "mood_per_scene": {"scene_02": "dreamy to intimate to shattered"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
        "directions": {"north": "Bed with fairy-light headboard", "south": "Bedroom door to hallway", "east": "Window overlooking backyard", "west": "Princess tent, TV"}
    },
    {
        "location_id": "loc_010_molly_backyard",
        "name": "Molly's House Backyard",
        "description": "Moonlit backyard below second-story window. Garden shed to right with ladder. Silver-blue moonlight.",
        "atmosphere": "Romantic moonlight, quiet night, Romeo and Juliet quality",
        "narrative_purpose": "Drew as Romeo — the balcony scene",
        "material_palette": ["grass", "garden shed wood", "aluminum ladder", "moonlight"],
        "architecture_keywords": ["backyard", "second-story window above", "garden shed"],
        "mood_per_scene": {"scene_02": "romantic, hushed, playful"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
        "directions": {"north": "Back of house, Molly window above with warm glow", "south": "Garden shed, ladder, fence"}
    },
    {
        "location_id": "loc_011_greg_julie_bedroom",
        "name": "Greg and Julie's Bedroom",
        "description": "Master bedroom in muted darkness. Laptop glowing on Greg's lap. Julie sleeping beside him. Nightstand.",
        "atmosphere": "Quiet, muted, laptop blue glow, domestic routine",
        "narrative_purpose": "Greg's suspicion builds",
        "material_palette": ["bedding", "laptop glow", "carpet", "nightstand wood"],
        "architecture_keywords": ["master bedroom", "bed", "nightstand"],
        "mood_per_scene": {"scene_02": "routine to suspicion"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"]
    },
    {
        "location_id": "loc_012_hallway",
        "name": "Upstairs Hallway",
        "description": "Dark, narrow upstairs hallway. Family photos on walls. Sliver of light under Molly's door at far end. Carpet.",
        "atmosphere": "Dark, tense, faint giggling and Elvis music drifting from behind closed door",
        "narrative_purpose": "Greg's slow approach — building dread",
        "material_palette": ["carpet", "framed photos", "painted walls", "door frame"],
        "architecture_keywords": ["upstairs hallway", "bedroom door at end"],
        "mood_per_scene": {"scene_02": "creeping tension, dread"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"]
    },
    {
        "location_id": "loc_013_serena_car",
        "name": "Serena's Car (INT)",
        "description": "Dark car interior. Dashboard glow on faces. Steering wheel gripped. Claustrophobic.",
        "atmosphere": "Suffocating silence with weight and edges. Porch light buzzing. Moth on windshield.",
        "narrative_purpose": "Devastating confrontation — Drew cannot understand the severity",
        "material_palette": ["dashboard plastic", "vinyl seats", "glass windshield", "dome light"],
        "architecture_keywords": ["car interior", "dashboard", "windshield"],
        "mood_per_scene": {"scene_02": "heavy, suffocating, heartbreaking"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"]
    },
    {
        "location_id": "loc_014_molly_living_room",
        "name": "Molly's House (Living Room)",
        "description": "Dim living room, single lamp. Staircase to second-floor balcony along back wall. Family photos on wall. Hardwood floor. Sofa. Dining chair.",
        "atmosphere": "Lamp-lit tension, shadows, echoing voices. Balcony makes it a theater stage.",
        "narrative_purpose": "Greg/Julie argument + Molly balcony confrontation — the climax",
        "material_palette": ["hardwood floor", "lamp light", "sofa fabric", "wooden chair", "staircase wood", "balcony railing"],
        "architecture_keywords": ["two-story living room", "staircase to balcony", "family photos"],
        "mood_per_scene": {"scene_02": "escalating tension to explosive confrontation to devastating silence"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_02"],
        "directions": {"north": "Front windows, dark night", "south": "Staircase to balcony with railing", "east": "Sofa, single lamp", "west": "Dining area, chair, hallway exit"}
    },
    {
        "location_id": "loc_015_drew_bedroom",
        "name": "Drew's Bedroom",
        "description": "Part gym, part sanctuary. Bench press, unevenly racked weights. Power Rangers poster above headboard. Dresser with mirror and WORK MONEY envelope. Window with blinds.",
        "atmosphere": "Grey morning light through blinds. Personal, boyish, determined.",
        "narrative_purpose": "Drew's frustration, decision moment, and escape packing",
        "material_palette": ["weight bench steel", "poster paper", "carpet", "dresser wood", "blinds"],
        "architecture_keywords": ["suburban bedroom", "bench press", "closet", "dresser mirror"],
        "mood_per_scene": {"scene_03": "frustrated to determined to mission-ready"},
        "time_of_day_variants": ["morning", "dawn"],
        "scenes_used": ["scene_03"],
        "directions": {"north": "Window with blinds, morning light", "south": "Bedroom door", "east": "Bench press, weights, Power Rangers poster", "west": "Closet, dresser with mirror and envelope"}
    },
    {
        "location_id": "loc_016_drew_driveway",
        "name": "Drew's House Driveway",
        "description": "Suburban driveway. Charger under fitted cover. Trash cans at curb. Side door. Speaker on ground.",
        "atmosphere": "Pre-dawn blue silence (theft), sun-drenched morning (waxing).",
        "narrative_purpose": "Charger showcase, heist, Tyler devastation",
        "material_palette": ["concrete", "car paint/chrome", "car cover fabric", "plastic trash cans"],
        "architecture_keywords": ["suburban driveway", "garage", "side door"],
        "mood_per_scene": {"scene_03": "relaxed to heist tension to shock"},
        "time_of_day_variants": ["dawn", "morning"],
        "scenes_used": ["scene_03"],
        "directions": {"north": "Street, neighbors", "south": "Side door to house", "east": "Driveway with Charger, trash cans"}
    },
    {
        "location_id": "loc_017_drew_kitchen",
        "name": "Drew's House Kitchen",
        "description": "Small clean kitchen. Magnets on fridge, chore chart. Toaster. Coffee pot. Key rack by door — empty hook.",
        "atmosphere": "Bright morning routine, normalcy about to shatter",
        "narrative_purpose": "Tyler discovers keys missing",
        "material_palette": ["kitchen tile", "appliance chrome", "fridge magnets", "laminate counter"],
        "architecture_keywords": ["suburban kitchen", "key rack", "fridge"],
        "mood_per_scene": {"scene_03": "routine normalcy to dawning horror"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"]
    },
    {
        "location_id": "loc_018_white_room_parking",
        "name": "The White Room Parking Lot",
        "parent_location_id": "loc_005_white_room",
        "description": "Bridal shop parking lot in full sun. Heat shimmer. Charger gleaming dead center. Side door to shop.",
        "atmosphere": "Full sun, triumphant, heat, gleaming chrome",
        "narrative_purpose": "Drew's grand pose, Molly exit, departure — the final triumph",
        "material_palette": ["asphalt", "car paint/chrome", "parking lines", "glass side door"],
        "architecture_keywords": ["parking lot", "side entrance"],
        "mood_per_scene": {"scene_03": "triumphant, cinematic, joyful"},
        "time_of_day_variants": ["morning"],
        "scenes_used": ["scene_03"],
        "directions": {"south": "Bridal shop side door", "west": "Road out — departure direction"}
    },
]

for loc in locations_data:
    dirs_data = loc.pop("directions", {})
    dirs = LocationDirections(**dirs_data) if dirs_data else LocationDirections()

    loc_node = LocationNode(
        location_id=loc["location_id"],
        name=loc["name"],
        parent_location_id=loc.get("parent_location_id"),
        description=loc.get("description", ""),
        atmosphere=loc.get("atmosphere", ""),
        narrative_purpose=loc.get("narrative_purpose", ""),
        material_palette=loc.get("material_palette", []),
        architecture_keywords=loc.get("architecture_keywords", []),
        mood_per_scene=loc.get("mood_per_scene", {}),
        time_of_day_variants=loc.get("time_of_day_variants", []),
        scenes_used=loc.get("scenes_used", []),
        directions=dirs,
        provenance=Provenance(
            source_prose_chunk=f"Location roster: {loc['name']}",
            generated_by="morpheus", confidence=1.0
        ),
    )
    graph.locations[loc_node.location_id] = loc_node
    print(f"  Seeded location: {loc_node.name}")

graph.seeded_domains["locations"] = True
print(f"Total locations: {len(graph.locations)}")

# ═══════════════════════════════════════════════════════════════════════════════
# PROPS
# ═══════════════════════════════════════════════════════════════════════════════

props_data = [
    {
        "prop_id": "prop_001_plastic_ring",
        "name": "Plastic Diamond Ring",
        "description": "Cheap plastic diamond ring from claw machine capsule. Tiny translucent faux diamond, metallic-painted band. Catches light like a real gem.",
        "narrative_significance": "Central symbol — won at claw machine, used to propose, worn by Molly, thrown at Greg, absent in escape. Tracks entire emotional arc.",
        "material_context": ["plastic", "faux diamond", "metallic paint"],
        "associated_cast": ["cast_001_drew", "cast_002_molly", "cast_003_greg"],
        "scenes_used": ["scene_01", "scene_02"]
    },
    {
        "prop_id": "prop_002_fanny_pack",
        "name": "Drew's Fanny Pack",
        "description": "Practical fanny pack on Drew's hip. Contains quarters, then ring capsule, then cash.",
        "narrative_significance": "Drew's utility belt — tracks resources and intentions across all scenes",
        "material_context": ["nylon", "zipper", "plastic buckle"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"]
    },
    {
        "prop_id": "prop_003_drew_bike",
        "name": "Drew's Bike",
        "description": "Bicycle with helmet. Primary transportation. Kickstand slammed in driveway.",
        "narrative_significance": "Drew's mobility — limited range, youthful. Abandoned when he steals the car.",
        "material_context": ["metal frame", "rubber tires", "plastic helmet"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"]
    },
    {
        "prop_id": "prop_004_bouquet",
        "name": "Bouquet of Flowers",
        "description": "Slightly wild bouquet — grocery-store daisies and something purple. Held at angle in fist.",
        "narrative_significance": "Romantic gesture. Given to Molly at the bridal shop.",
        "material_context": ["fresh flowers", "daisies", "purple blooms"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_01"]
    },
    {
        "prop_id": "prop_005_tyler_charger",
        "name": "Tyler's Dodge Charger",
        "description": "Tyler's prized black Dodge Charger. Chrome wheels, spotless paint, pine air freshener. Fitted cover. Key left in ignition.",
        "narrative_significance": "The getaway vehicle. Escalation from bike to car, from dreaming to doing.",
        "material_context": ["black car paint", "chrome wheels", "leather interior", "fitted cover"],
        "associated_cast": ["cast_005_tyler", "cast_001_drew"],
        "scenes_used": ["scene_03"]
    },
    {
        "prop_id": "prop_006_karaoke_mic",
        "name": "Toy Karaoke Microphone",
        "description": "Toy karaoke mic. Drew grips it like a real mic, performing Elvis.",
        "narrative_significance": "The Elvis serenade instrument. Clatters to floor when Greg bursts in.",
        "material_context": ["plastic", "cheap speaker"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_02"]
    },
    {
        "prop_id": "prop_007_princess_tent",
        "name": "Princess Tent",
        "description": "Small fabric tent in Molly's room corner. Filters darkness into soft pinks/purples. Flashlight glow inside.",
        "narrative_significance": "Sacred space of intimacy. Sags after Greg intrusion — magic deflated.",
        "material_context": ["fabric walls", "tent poles"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_02"]
    },
    {
        "prop_id": "prop_008_wedding_dress",
        "name": "Wedding Dress",
        "description": "White wedding dress on padded hanger. Taken from shop for elopement.",
        "narrative_significance": "Fairy-tale made real — going to her own wedding with dress in hand.",
        "material_context": ["white satin", "padded hanger", "tulle"],
        "associated_cast": ["cast_002_molly"],
        "scenes_used": ["scene_03"]
    },
    {
        "prop_id": "prop_009_work_money_envelope",
        "name": "Work Money Envelope",
        "description": "Envelope propped against dresser mirror, Drew's handwriting: WORK MONEY. Contains cash.",
        "narrative_significance": "Financial preparation for escape. Cash transferred to fanny pack.",
        "material_context": ["paper envelope", "cash bills"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"]
    },
    {
        "prop_id": "prop_010_turkey_sandwich",
        "name": "Turkey Sandwich",
        "description": "Turkey sandwich in brown paper bag. Drew's peace offering to midnight Romeo visit.",
        "narrative_significance": "Innocent charming gesture — food for a balcony scene.",
        "material_context": ["brown paper bag", "sandwich"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_02"]
    },
    {
        "prop_id": "prop_011_laptop",
        "name": "Greg's Laptop",
        "description": "Laptop glowing blue on Greg's lap in bed.",
        "narrative_significance": "Greg's routine disturbed — normalcy that shatters.",
        "material_context": ["laptop screen glow", "keyboard"],
        "associated_cast": ["cast_003_greg"],
        "scenes_used": ["scene_02"]
    },
    {
        "prop_id": "prop_012_phone",
        "name": "Drew's Phone",
        "description": "Smartphone. Used to text/FaceTime Molly. Thrown at wall. Falls behind bed.",
        "narrative_significance": "Failed connection — triggers the escape plan.",
        "material_context": ["glass screen", "phone body"],
        "associated_cast": ["cast_001_drew"],
        "scenes_used": ["scene_03"]
    },
    {
        "prop_id": "prop_013_flashlight",
        "name": "Flashlight",
        "description": "Flashlight inside princess tent casting warm circle between two faces.",
        "narrative_significance": "Creates intimate tent glow. Drops and rolls when Greg bursts in.",
        "material_context": ["metal body", "warm light beam"],
        "associated_cast": ["cast_001_drew", "cast_002_molly"],
        "scenes_used": ["scene_02"]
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
        provenance=Provenance(
            source_prose_chunk=f"Continuity chain: {p['name']}",
            generated_by="morpheus", confidence=1.0
        ),
    )
    graph.props[prop_node.prop_id] = prop_node
    print(f"  Seeded prop: {prop_node.name}")

graph.seeded_domains["props"] = True
print(f"Total props: {len(graph.props)}")

# ═══════════════════════════════════════════════════════════════════════════════
# SCENES
# ═══════════════════════════════════════════════════════════════════════════════

scenes_data = [
    {
        "scene_id": "scene_01",
        "scene_number": 1,
        "title": "Two Worlds, One Ring",
        "location_id": "loc_001_snow_white_ext",
        "time_of_day": "afternoon",
        "int_ext": "INT/EXT",
        "scene_heading": "Scene 1 — Two Worlds, One Ring",
        "mood_keywords": ["energetic", "lyrical", "romantic", "fairy-tale", "joyful"],
        "pacing": "high-energy diner to lyrical ballet to tense arcade to tender proposal to explosive joy",
        "emotional_arc": "rising joy",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_008_shift_supervisor", "cast_009_sales_lady"],
        "props_present": ["prop_001_plastic_ring", "prop_002_fanny_pack", "prop_003_drew_bike", "prop_004_bouquet"],
        "entry_conditions": "Drew: mid-shift, energized. Molly: in ballet class, focused. They do not know each other yet.",
        "exit_conditions": "Drew: flowers given, ring on Molly finger, soaring triumph. Molly: ring on finger, tear-streaked, overwhelmed joy.",
        "continuity_notes": ["Plastic ring: claw machine to Molly finger. Will be thrown at Greg in Scene 2.", "Fanny pack: quarters then ring then cash.", "Drew bike: parked outside White Room."]
    },
    {
        "scene_id": "scene_02",
        "scene_number": 2,
        "title": "The World Breaks In",
        "location_id": "loc_007_neighborhood_street",
        "time_of_day": "afternoon",
        "int_ext": "INT/EXT",
        "scene_heading": "Scene 2 — The World Breaks In",
        "mood_keywords": ["euphoric", "romantic", "tense", "heartbreaking", "devastating"],
        "pacing": "exuberant to playful to intimate to shocking to suffocating to explosive to still",
        "emotional_arc": "joy to devastation",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_003_greg", "cast_004_julie", "cast_005_tyler", "cast_006_serena", "cast_007_katie"],
        "props_present": ["prop_001_plastic_ring", "prop_002_fanny_pack", "prop_003_drew_bike", "prop_006_karaoke_mic", "prop_007_princess_tent", "prop_010_turkey_sandwich", "prop_011_laptop", "prop_013_flashlight"],
        "entry_conditions": "Drew: on bike, euphoric. Molly: at home, dreamy, ring on finger. Tyler: couch, relaxed. Serena: scrubs, neutral. Greg: bed, laptop. Julie: asleep.",
        "exit_conditions": "Drew: alone in car, crushed. Molly: room crying, ring thrown. Greg: holding ring, hollow. Julie: alone, grieving.",
        "continuity_notes": ["Plastic ring now with Greg.", "Molly phone confiscated.", "Tyler Charger foreshadowed for Scene 3."]
    },
    {
        "scene_id": "scene_03",
        "scene_number": 3,
        "title": "The Great Escape",
        "location_id": "loc_015_drew_bedroom",
        "time_of_day": "morning",
        "int_ext": "INT/EXT",
        "scene_heading": "Scene 3 — The Great Escape",
        "mood_keywords": ["frustrated", "determined", "secretive", "triumphant", "cinematic"],
        "pacing": "tense frustration to determined to heist to secretive to triumphant departure",
        "emotional_arc": "frustration to triumph",
        "cast_present": ["cast_001_drew", "cast_002_molly", "cast_005_tyler", "cast_006_serena"],
        "props_present": ["prop_002_fanny_pack", "prop_003_drew_bike", "prop_005_tyler_charger", "prop_008_wedding_dress", "prop_009_work_money_envelope", "prop_012_phone"],
        "entry_conditions": "Drew: bedroom, frustrated, cannot reach Molly. Molly: at work, sad, phone confiscated. Tyler: shirtless waxing car.",
        "exit_conditions": "Drew: driving Charger, Hawaiian shirt, aviators, triumphant. Molly: passenger, backpack and dress, glowing. Tyler: empty driveway, devastated.",
        "continuity_notes": ["Fanny pack now has cash.", "Hawaiian shirt + aviators = escape outfit.", "Wedding dress = symbolic.", "Charger stolen.", "Plastic ring absent."]
    },
]

for s in scenes_data:
    scene_node = SceneNode(
        scene_id=s["scene_id"],
        scene_number=s["scene_number"],
        title=s["title"],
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
        provenance=Provenance(
            source_prose_chunk=f"Scene {s['scene_number']}: {s['title']}",
            generated_by="morpheus", confidence=1.0
        ),
    )
    graph.scenes[scene_node.scene_id] = scene_node
    graph.scene_order.append(scene_node.scene_id)
    print(f"  Seeded scene: {scene_node.title}")

graph.seeded_domains["scenes"] = True
print(f"Total scenes: {len(graph.scenes)}")

# ═══════════════════════════════════════════════════════════════════════════════
# RELATIONSHIP EDGES
# ═══════════════════════════════════════════════════════════════════════════════

relationship_edges = [
    ("cast_001_drew", "cast_002_molly", "alliance", "Drew and Molly are engaged, romantic partners"),
    ("cast_001_drew", "cast_005_tyler", "kinship", "Brothers — Drew older, Tyler younger"),
    ("cast_001_drew", "cast_006_serena", "kinship", "Mother and son"),
    ("cast_005_tyler", "cast_006_serena", "kinship", "Mother and son"),
    ("cast_005_tyler", "cast_007_katie", "alliance", "Boyfriend and girlfriend"),
    ("cast_002_molly", "cast_003_greg", "kinship", "Father and daughter"),
    ("cast_002_molly", "cast_004_julie", "kinship", "Mother and daughter"),
    ("cast_003_greg", "cast_004_julie", "kinship", "Married couple"),
    ("cast_003_greg", "cast_001_drew", "conflict", "Greg opposes Drew relationship with Molly"),
    ("cast_008_shift_supervisor", "cast_001_drew", "authority", "Drew's boss at Snow White"),
]

for src, tgt, etype, desc in relationship_edges:
    create_edge(graph, src, tgt, etype, prov(desc))

graph.seeded_domains["edges_relationships"] = True
print(f"Total edges: {len(graph.edges)}")

print("\n=== SEED COMPLETE ===")
print(f"Cast: {len(graph.cast)}, Locations: {len(graph.locations)}, Props: {len(graph.props)}, Scenes: {len(graph.scenes)}")
