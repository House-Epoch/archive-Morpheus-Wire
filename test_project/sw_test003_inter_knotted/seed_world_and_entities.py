# Stage A+B: Seed world context, visual direction, cast, locations, props, scenes
# graph, api, schema, store, and all types/functions are pre-loaded

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()

# Import types not in pre-loaded namespace
WorldContext = schema.WorldContext
VisualDirection = schema.VisualDirection
NarrativeRole = schema.NarrativeRole
LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

prov = lambda text, conf=1.0: Provenance(
    source_prose_chunk=text,
    generated_by="morpheus",
    confidence=conf,
    created_at=now,
)

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE A: Project Node + World Context + Visual Direction
# ═══════════════════════════════════════════════════════════════════════════════

graph.project.title = "Inter Knotted - Episode 1: The Signal"
graph.project.pipeline = "story_upload"
graph.project.stickiness_level = 2
graph.project.stickiness_permission = "Preserve all original content. Smoothed transitions, tightened phrasing, minor stage directions permitted."
graph.project.output_size = "short"
graph.project.aspect_ratio = "16:9"

# World Context
graph.project.world = WorldContext(
    era="Near-future (3 years after first contact)",
    current_period="Post-signal era — humanity has confirmed alien contact and awaits delegation",
    culture="Japanese rural/urban mix; Lyran alien culture (plains-runner species, pack-oriented, ancient coalition)",
    clothing_norms="Contemporary Japanese casual/formal; Lyran replicated Earth fashion; ceremonial alien robes",
    traditions="Japanese shrine visits, evening walks, food culture (takoyaki, sushi); Lyran offering last piece of meal as affection",
    social_norms="Japanese courtesy and formality; Lyran directness and physicality; consent-forward interpersonal norms",
    governance="Earth government coordinating with Magla Coalition; Lyran military hierarchy with Commander titles",
    social_structure="Lyran pack hierarchy (commander, security officer, pilot); Japanese artisan craft tradition",
    biome="Hokkaidō temperate forest, Japanese small-town, deep space",
    climate="Temperate Japanese — cherry blossom season past, warm evenings, cool nights",
    technology_level="Near-future Earth (smartphones, TV news); Advanced alien (force-field hangars, dark matter drives, holographic windows, translator implants)",
    technology_items="Oscilloscope, escape pod (Emergency Atmosphere Diver), gyro core, force-field hangars, translator implant, ceiling projector",
    central_conflict="First contact — cosmic-scale event distilled through intimate human-alien connection; Lyra's confinement vs freedom; being seen as spectacle vs person",
    conflict_stakes="Lyra must announce delegation at press conference; needs dress that celebrates her form; emotional stakes of acceptance and belonging",
    genre="sci-fi, drama, slice_of_life",
    mood="wonder, contemplative, intimate",
    themes="Being seen for who you truly are; intimacy of craft vs vastness of space; confinement and freedom",
    species="Human, Lyran (golden-furred feline humanoid with tail and 4 ears), Nmeemba (purple-skinned, 4-armed)",
    species_traits="Lyrans: plains-runners, sky-chasers, biological claustrophobia in confinement, dense calf musculature, natural high-heel ankle stance, tail as expressive/emotional indicator. Nmeemba: fluid multi-limbed dexterity, multifaceted eyes.",
    architecture_style="Japanese traditional wooden (shrine, old district, tailor shop); sterile modern (mall); alien ship (gleaming metal, ambient lighting)",
    color_palette="warm golden (Petey's shop, lanterns), green phosphorescent (observatory), crimson (silk/dress), cool blue-white (alien ship), lavender-rose (dusk)",
    lighting_style="Warm practical light (lanterns, afternoon sun, worklamp); cold institutional (observatory green glow, mall fluorescent); dramatic (storm lightning, escape pod heat shields)",
    flora_desc="Cherry tree (past bloom, green leaves), forest canopy, market produce, sakura hologram",
    provenance=prov("Story foundation from skeleton and onboarding config"),
)

# Visual Direction
graph.project.visual = VisualDirection(
    media_type="live_action",
    style_direction=["cinematic", "sci-fi"],
    genre_influence=["sci-fi", "drama", "slice_of_life"],
    mood_palette=["wonder", "contemplative", "intimate"],
    visual_tone_per_act={
        "act_1": "Slow-burn contemplative (Watanabe), warm intimate (Petey), escalating tense-frenetic (Lyra escape)",
        "act_2": "Kinetic joyful (crash), humiliating cold (mall), warm sanctuary (tailor shop)",
        "act_3": "Playful joyful (market), comedic peak (fish), tender deepening (otoro), melancholy turn (empty room), determined montage (dress), quiet resolution (dawn)",
    },
    style_prefix="cinematic live-action, anamorphic lens, shallow depth of field, natural lighting",
    provenance=prov("Onboarding config: live_action, cinematic sci-fi"),
)

print("Project node updated with world context and visual direction")

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B: CAST
# ═══════════════════════════════════════════════════════════════════════════════

cast_data = [
    {
        "cast_id": "cast_001_watanabe",
        "name": "Dr. Watanabe",
        "personality": "Reverent, dedicated, solitary",
        "role": "supporting",
        "arc_summary": "Solitary scientist -> Witness to history, humanity's ambassador",
        "voice_notes": "Hushed, reverent delivery; precise Japanese; voice breaks with emotion at the signal; measured calm when meeting Lyra",
        "scenes_present": ["scene_01", "scene_02"],
        "first_appearance": "scene_01",
        "identity": CastIdentity(
            age_descriptor="60s",
            gender="male",
            ethnicity="Japanese",
            build="slim, hunched from years at workstation",
            skin="weathered, age-lined",
            hair_length="short",
            hair_style="thinning, unkempt",
            hair_color="grey",
            clothing=["rumpled button-down shirt", "cardigan", "wire-frame glasses"],
            clothing_style="academic casual, slightly disheveled",
            footwear="worn leather shoes",
            accessories=["wire-frame glasses", "digital recorder"],
            physical_description="Elderly Japanese man in his 60s, slim and slightly hunched, wire-frame glasses reflecting green oscilloscope light, thinning grey hair, weathered face lined with years of solitary dedication",
            wardrobe_description="Rumpled button-down shirt under a cardigan, the clothes of a man who forgets to take care of himself while chasing signals from the cosmos",
        ),
        "voice": CastVoice(
            voice_description="Elderly male, measured Japanese cadence, breaks with emotion",
            tone="reverent, measured",
            pitch="low-medium",
            accent="Japanese",
            delivery_style="precise, hushed",
        ),
        "relationships": [
            {"target": "cast_003_lyra", "type": "authority", "description": "Entrusted by Lyron to care for Lyra on Earth"},
            {"target": "cast_004_lyron", "type": "alliance", "description": "Diplomatic contact with Lyran commander"},
        ],
        "provenance_text": "Dr. Watanabe Watanabe, 60s/M, Astrophysicist, first contact discoverer. Reverent, dedicated, solitary.",
    },
    {
        "cast_id": "cast_002_petey",
        "name": "Petey",
        "personality": "Meticulous, kind, introspective",
        "role": "protagonist",
        "arc_summary": "Content craftsman in ordered life -> Opened to cosmic wonder and human connection",
        "voice_notes": "Warm, gentle, measured speech; clears throat when flustered; spontaneous warmth when moved",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "first_appearance": "scene_01",
        "identity": CastIdentity(
            age_descriptor="late 20s",
            gender="male",
            ethnicity="Japanese",
            build="average, lean",
            skin="fair",
            hair_length="medium",
            hair_style="neat, parted",
            hair_color="dark brown",
            clothing=["button-down shirt", "vest", "pressed trousers", "cardigan"],
            clothing_style="smart casual artisan, precise and tidy",
            footwear="leather shoes",
            accessories=["wire-rimmed glasses", "soft measuring tape", "charcoal pencil"],
            physical_description="Late 20s Japanese man, lean build, wire-rimmed glasses catching afternoon light, neat dark brown hair, warm intelligent eyes, hands of a craftsman — precise and gentle",
            wardrobe_description="Neat button-down shirt under a vest, pressed trousers, cardigan grabbed from hook when going out — the uniform of a meticulous artisan",
        ),
        "voice": CastVoice(
            voice_description="Young adult male, warm and gentle, measured pace",
            tone="warm, gentle",
            pitch="medium",
            accent="Japanese",
            delivery_style="measured, kind",
        ),
        "relationships": [
            {"target": "cast_003_lyra", "type": "alliance", "description": "Growing from professional to personal connection, mutual recognition and affection"},
        ],
        "provenance_text": "Petey, Late 20s/M, Master tailor, protagonist. Meticulous, kind, introspective.",
    },
    {
        "cast_id": "cast_003_lyra",
        "name": "Lyra",
        "personality": "Impulsive, passionate, vulnerable",
        "role": "protagonist",
        "arc_summary": "Eager outsider yearning for Earth -> Found, seen, accepted by a kind stranger",
        "voice_notes": "Melodic voice with alien resonance; rapid excited speech when enthused; cracks with vulnerability; translator renders Japanese",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "first_appearance": "scene_01",
        "identity": CastIdentity(
            age_descriptor="adolescent (alien equivalent)",
            gender="female",
            ethnicity="Lyran (alien)",
            build="tall, long-limbed, dense calf musculature, natural high-heel ankle stance",
            skin="golden fur covering entire body",
            hair_length="n/a (fur)",
            hair_style="golden fur, four large pointed feline ears",
            hair_color="golden",
            clothing=["black shorts", "white crop t-shirt"],
            clothing_style="replicated Earth fashion from magazines, casual",
            footwear="barefoot (natural high-heel ankle stance)",
            accessories=["translator implant (internal)"],
            physical_description="Adolescent Lyran alien — tall, long-limbed with golden fur, four large pointed feline ears, long expressive tail, luminous amethyst eyes, dense calf musculature, elongated ankles creating natural high-heel stance, wider shoulders with avian clavicle curve",
            wardrobe_description="Black shorts and white crop t-shirt, painstakingly replicated from an Earth fashion magazine — rumpled and stained from a month in space and atmospheric entry",
        ),
        "voice": CastVoice(
            voice_description="Young female, melodic with slight alien resonance, expressive emotional range",
            tone="bright, passionate",
            pitch="medium-high",
            delivery_style="rapid when excited, soft when vulnerable",
        ),
        "relationships": [
            {"target": "cast_004_lyron", "type": "kinship", "description": "Father-daughter; loving but tension over her impulsiveness"},
            {"target": "cast_002_petey", "type": "alliance", "description": "Growing from stranger to deep personal connection, offers otoro as sign of affection"},
            {"target": "cast_005_masles", "type": "alliance", "description": "Pack bond, mentor in combat forms"},
            {"target": "cast_006_ssiwo", "type": "alliance", "description": "Mentor-student, piloting lessons"},
        ],
        "provenance_text": "Lyra, Adolescent/F, Lyran alien, Commander's daughter. Impulsive, passionate, vulnerable.",
    },
    {
        "cast_id": "cast_004_lyron",
        "name": "Commander Lyron",
        "personality": "Imposing, paternal, commanding",
        "role": "supporting",
        "arc_summary": "Protective father -> Reluctant accepter of daughter's independence",
        "voice_notes": "Deep resonant rumble; formal diplomatic register; softens with paternal affection; firm command voice",
        "scenes_present": ["scene_01"],
        "first_appearance": "scene_01",
        "identity": CastIdentity(
            age_descriptor="adult (alien equivalent)",
            gender="male",
            ethnicity="Lyran (alien)",
            build="massive, imposing frame",
            skin="golden fur (darker than Lyra's)",
            hair_style="larger ears, more pronounced features",
            clothing=["ceremonial robes with large draping sleeves"],
            clothing_style="formal military/diplomatic",
            physical_description="Massive adult Lyran male, imposing frame fills doorways, golden fur darker than Lyra's, large four-fingered hands, ceremonial robes with large draping sleeves, regal bearing",
            wardrobe_description="Ceremonial robes with large draping sleeves — formal military-diplomatic attire befitting a Lyran commander",
        ),
        "voice": CastVoice(
            voice_description="Deep bass rumble, commanding presence, formal register softening for daughter",
            tone="commanding, paternal",
            pitch="very low",
            delivery_style="measured, resonant",
        ),
        "relationships": [
            {"target": "cast_003_lyra", "type": "kinship", "description": "Father to Lyra; protective, eventually yielding to her determination"},
        ],
        "provenance_text": "Commander Lyron Alsire, Adult/M, Lyra's father, Lyran diplomat. Imposing, paternal, commanding.",
    },
    {
        "cast_id": "cast_005_masles",
        "name": "Masles",
        "personality": "Disciplined, gruff, empathetic",
        "role": "supporting",
        "arc_summary": "Distant authority -> Supportive pack member",
        "voice_notes": "Low gravelly purr; gruff solidarity; simple warm declarations",
        "scenes_present": ["scene_01"],
        "first_appearance": "scene_01",
        "identity": CastIdentity(
            age_descriptor="adult (alien equivalent)",
            gender="female",
            ethnicity="Lyran (alien)",
            build="athletic, military bearing",
            skin="black fur, grey skin visible at muzzle/hands",
            hair_style="black fur, pointed ears",
            hair_color="black",
            clothing=["military uniform/duty attire"],
            clothing_style="practical military",
            accessories=["silver eyes"],
            physical_description="Adult Lyran female with black fur and grey skin, silver eyes sharp and alert, athletic military bearing, co-pilot of the Starlight Weaver",
            wardrobe_description="Practical military duty attire, functional and understated",
        ),
        "voice": CastVoice(
            voice_description="Female, low gravelly purr, gruff but warm",
            tone="gruff, warm",
            pitch="low",
            delivery_style="direct, solidarity",
        ),
        "provenance_text": "Masles, Adult/F, Lyran security officer. Disciplined, gruff, empathetic.",
    },
    {
        "cast_id": "cast_006_ssiwo",
        "name": "Ssiwo",
        "personality": "Calm, melodic, professional",
        "role": "supporting",
        "arc_summary": "Detached professional -> Encouraging mentor to Lyra",
        "voice_notes": "Calm melodic delivery; professional precision; knowing observation",
        "scenes_present": ["scene_01"],
        "first_appearance": "scene_01",
        "identity": CastIdentity(
            age_descriptor="adult (alien equivalent)",
            gender="male",
            ethnicity="Nmeemba (alien)",
            build="tall, four-armed, fluid movement",
            skin="smooth purple skin that shimmers",
            hair_style="hairless, smooth purple head",
            clothing=["pilot uniform"],
            clothing_style="functional pilot attire",
            physical_description="Nmeemba alien — tall with smooth shimmering purple skin, four arms that move with hypnotic fluidity across control panels, multifaceted eyes, long stretched purple hands",
            wardrobe_description="Pilot uniform suited for a four-armed Nmeemba, functional and fitted",
        ),
        "voice": CastVoice(
            voice_description="Male, calm melodic voice, professional and observant",
            tone="calm, knowing",
            pitch="medium",
            delivery_style="melodic, measured",
        ),
        "provenance_text": "Ssiwo, Adult/M, Nmeemba pilot (purple-skinned, 4-armed). Calm, melodic, professional.",
    },
    {
        "cast_id": "cast_007_sushi_chef",
        "name": "Sushi Chef",
        "personality": "Stern, passionate, warm",
        "role": "supporting",
        "arc_summary": "Stern authority -> Delighted by Lyra's enthusiasm",
        "voice_notes": "Initially stern, cracks into warmth; passionate about craft",
        "scenes_present": ["scene_03"],
        "first_appearance": "scene_03",
        "identity": CastIdentity(
            age_descriptor="50s",
            gender="male",
            ethnicity="Japanese",
            build="stocky, strong hands",
            skin="weathered",
            hair_length="short",
            hair_color="silver",
            clothing=["pristine white chef uniform", "chef headband"],
            clothing_style="traditional sushi chef",
            physical_description="50s Japanese man, silver hair, stern weathered face that cracks into a warm grin, stocky build with strong precise hands, pristine white chef uniform",
            wardrobe_description="Pristine white sushi chef uniform with traditional headband — the mark of a dedicated craftsman",
        ),
        "voice": CastVoice(
            voice_description="Mature male, stern then warm, passionate",
            tone="stern shifting to warm",
            pitch="medium-low",
            delivery_style="authoritative, then delighted",
        ),
        "provenance_text": "Sushi Chef, 50s/M, Head chef at sushi restaurant. Stern, passionate, warm.",
    },
]

for cd in cast_data:
    identity = cd.pop("identity")
    voice = cd.pop("voice", CastVoice())
    relationships = cd.pop("relationships", [])
    prov_text = cd.pop("provenance_text")

    node = CastNode(
        cast_id=cd["cast_id"],
        name=cd["name"],
        personality=cd.get("personality", ""),
        role=NarrativeRole(cd.get("role", "supporting")),
        arc_summary=cd.get("arc_summary", ""),
        voice_notes=cd.get("voice_notes", ""),
        scenes_present=cd.get("scenes_present", []),
        first_appearance=cd.get("first_appearance"),
        identity=identity,
        voice=voice,
        relationships=relationships,
        provenance=prov(prov_text),
    )
    graph.cast[node.cast_id] = node
    print(f"  Seeded cast: {node.name} ({node.cast_id})")

graph.seeded_domains["cast_identity"] = True
graph.seeded_domains["cast_voice"] = True
print(f"Total cast: {len(graph.cast)}")

# ═══════════════════════════════════════════════════════════════════════════════
# LOCATIONS
# ═══════════════════════════════════════════════════════════════════════════════

locations_data = [
    {
        "location_id": "loc_001_observatory",
        "name": "Mikasa Radio Observatory",
        "description": "Remote radio observatory nestled at the base of primeval mountains in Hokkaidō. Cavernous control room with banks of equipment, green phosphorescent oscilloscope displays, recycled air thick with ozone and old paper scent.",
        "atmosphere": "Isolated, dim, humming with electronics. Green glow from oscilloscopes casting the only light. Storm raging outside, rain hammering reinforced windows.",
        "narrative_purpose": "Site of first contact — where humanity's solitude in the cosmos ends",
        "material_palette": ["reinforced glass", "metal consoles", "electronic equipment", "cold tea ceramic", "paper printouts"],
        "architecture_keywords": ["observatory dome", "antenna array", "control room", "reinforced windows"],
        "location_type": "institutional/scientific",
        "mood_per_scene": {"scene_01": "isolated, reverential, cosmically significant"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_002_petey_shop",
        "name": "Petey's Tailor Shop",
        "description": "Elegant tailor shop nestled between a noodle bar and tea house in the old district. Large display window with mannequins in understated elegance. Interior: warm wood, cutting table scarred by generations of tailors, bolts of fabric standing sentinel along one wall — a rainbow from rough tweed to liquid charmeuse. Arched windows letting in afternoon light.",
        "atmosphere": "Warm, comforting — raw silk scent, crisp linen, aged wool, old paper and clean linen. Dust motes drifting in slanted golden light. Sanctuary of quiet order.",
        "narrative_purpose": "Petey's world — ordered, warm, intimate. The space where Lyra is first truly seen. Site of the overnight dress creation.",
        "material_palette": ["warm wood", "aged cutting table", "silk", "linen", "wool", "tweed", "charmeuse", "velvet", "cedar", "lavender"],
        "architecture_keywords": ["arched windows", "display window", "old district", "traditional wooden building"],
        "flora": "None interior; noodle bar and tea house flanking",
        "location_type": "artisan workshop",
        "mood_per_scene": {
            "scene_01": "warm, ordered, routine — dusk light fading",
            "scene_02": "warm sanctuary, golden hour — hope and acceptance",
            "scene_03": "midnight determination, warm lamplight — devotion and craft",
        },
        "time_of_day_variants": ["afternoon", "dusk", "night", "dawn"],
        "scenes_used": ["scene_01", "scene_02", "scene_03"],
    },
    {
        "location_id": "loc_003_park_bench",
        "name": "Park Bench Under Cherry Tree",
        "description": "Simple wooden bench beneath a sprawling cherry tree in a small manicured park. Blossoms past — lush green leaves rustling in evening breeze. Tended hedges and artful flowerbeds. View opens to starfield above soft town lights.",
        "atmosphere": "Contemplative, quiet night sounds — crickets, breeze. Stars emerging as pinpricks then brilliant diamonds. Cool smooth wood of bench.",
        "narrative_purpose": "Petey's contemplative space — where the cosmos feels personal for the first time",
        "material_palette": ["worn wood bench", "stone path", "leaves", "grass"],
        "architecture_keywords": ["park", "cherry tree", "residential area", "town lights"],
        "flora": "Cherry tree (green leaves, past bloom), hedges, flowerbeds",
        "location_type": "outdoor park",
        "mood_per_scene": {"scene_01": "contemplative, wonder, stars feeling closer"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_004_armada_space",
        "name": "Magna Armada (Exterior)",
        "description": "Fleet of massive U-Class cruisers drifting through void like luminous whales in synchronized formation. Gaping frontal hangars shielded by shimmering iridescent force fields. Stacked living quarters rising like stepped pyramids crowned by ring-shaped command decks. Smaller seed-like patrol ships darting between vessels.",
        "atmosphere": "Epic scale, silent void, choreographed ballet of interstellar commerce. Bioluminescent quality to the ships.",
        "narrative_purpose": "Establishing the alien civilization's scale and technological advancement",
        "material_palette": ["gleaming hull metal", "iridescent force fields", "soft rhythmic light"],
        "architecture_keywords": ["U-Class cruiser", "force-field hangar", "stepped pyramids", "ring command deck"],
        "location_type": "space exterior",
        "mood_per_scene": {"scene_01": "epic, awe-inspiring, alien majesty"},
        "time_of_day_variants": ["space (constant)"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_005_lyra_quarters",
        "name": "Lyra's Quarters (Starlight Weaver)",
        "description": "Small cramped quarters aboard the Starlight Weaver. False window displaying looping sakura-lined road. Half-moon cushion, ceiling projector playing Earth novella. Earth magazines scattered messily across floor. Cold metal floor, monotonous engine drone.",
        "atmosphere": "Cramped, restless energy. False comfort of holographic Earth imagery. Increasingly claustrophobic.",
        "narrative_purpose": "Lyra's confinement — the tension between her need for open space and the reality of deep-space travel",
        "material_palette": ["cold metal floor", "cushion fabric", "magazine paper", "viewport glass"],
        "architecture_keywords": ["ship quarters", "false window", "ceiling projector", "cramped space"],
        "location_type": "spacecraft interior",
        "mood_per_scene": {"scene_01": "restless, confined, yearning for freedom"},
        "time_of_day_variants": ["artificial ship lighting"],
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_006_flight_deck",
        "name": "Starlight Weaver Flight Deck",
        "description": "Ship's bridge humming with quiet efficiency. Every surface gleams under cool ambient light. Multiple control panels, ceiling-mounted handles, pilot and co-pilot chairs. Display panels with video feeds.",
        "atmosphere": "Efficient, gleaming, professional. Cool ambient lighting on metal surfaces.",
        "narrative_purpose": "Introduction of Ssiwo and Masles; discovery of Lyra blocking departure",
        "material_palette": ["gleaming metal", "glass displays", "control panels", "ambient lighting"],
        "architecture_keywords": ["flight deck", "pilot chairs", "control panels", "display screens"],
        "location_type": "spacecraft bridge",
        "mood_per_scene": {"scene_01": "professional efficiency, hint of amusement at Lyra's defiance"},
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_007_docking_ramp",
        "name": "Starlight Weaver Docking Ramp",
        "description": "Industrial hangar with grated metal floor. Hydraulic ramp that hisses open/closed. Military hangar scale — dramatic low angles possible. The transition zone between ship and station.",
        "atmosphere": "Industrial, tense, dramatic. The stage for Lyra's confrontation with her father.",
        "narrative_purpose": "The dramatic confrontation — Lyra blocks the ship's departure to demand passage",
        "material_palette": ["grated metal", "hydraulic mechanisms", "industrial hangar walls"],
        "architecture_keywords": ["docking ramp", "hangar", "military vessel"],
        "location_type": "spacecraft hangar",
        "mood_per_scene": {"scene_01": "tense, dramatic, defiant"},
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_008_cargo_hold",
        "name": "Starlight Weaver Cargo Hold",
        "description": "Large utilitarian space within the ship. Metal floor, high ceilings, storage crates. Enough room for running laps and combat training.",
        "atmosphere": "Echoing, industrial. Lyra's makeshift gym and training ground.",
        "narrative_purpose": "Where Lyra channels her claustrophobia into physical activity; bonding with Masles",
        "material_palette": ["metal floor", "cargo crates", "industrial walls"],
        "location_type": "spacecraft cargo hold",
        "mood_per_scene": {"scene_01": "exhaustion, solidarity, pack bonding"},
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_009_ship_corridor",
        "name": "Starlight Weaver Corridor",
        "description": "Narrow metal corridor outside communications room. Functional, minimal. The walls feel close.",
        "atmosphere": "Claustrophobic, tense. The space where Lyra overhears the three-day delay and snaps.",
        "narrative_purpose": "The trigger point — Lyra overhears three more days of waiting and acts on impulse",
        "material_palette": ["metal walls", "corridor lighting", "panel markings"],
        "location_type": "spacecraft corridor",
        "mood_per_scene": {"scene_01": "crushing, desperate, decisive"},
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_010_escape_pod",
        "name": "Emergency Atmosphere Diver Pod",
        "description": "Cramped emergency pod with intuitive controls designed for emergency use. Red alarm lights. Heat shields that flare to life during atmospheric entry. Small viewport showing approaching planet.",
        "atmosphere": "Violent, kinetic. Alarms blaring, pod shaking and screaming, heat shields burning. Earth rushing up through viewport.",
        "narrative_purpose": "Lyra's liberation — the terrifying, exhilarating plunge to freedom",
        "material_palette": ["pod interior metal", "viewport glass", "control buttons", "heat shield glow"],
        "location_type": "escape pod",
        "mood_per_scene": {"scene_01": "defiant, terrifying, exhilarating, free"},
        "scenes_used": ["scene_01"],
    },
    {
        "location_id": "loc_011_crash_site",
        "name": "Forest Clearing Crash Site",
        "description": "Small clearing in towering verdant Hokkaidō forest. Emergency pod half-buried in shallow crater, heat shields glowing dull angry red, smoke curling from ruptured seams. Scorched earth in dark star pattern. Sunlight pouring through canopy in dappled green and gold.",
        "atmosphere": "Profound ringing silence after metallic shriek of impact. Thick with scent of rich soil, blooming flowers, clean living green. Cool humid air. Insect chirping, leaves rustling, distant water murmuring.",
        "narrative_purpose": "Lyra's first contact with Earth — sensory overwhelm, pure joy, freedom",
        "material_palette": ["scorched earth", "grass", "soil", "tree bark", "pod metal"],
        "architecture_keywords": ["forest clearing", "crater", "canopy"],
        "flora": "Towering verdant trees, grass, blooming flowers",
        "location_type": "natural exterior",
        "mood_per_scene": {"scene_02": "ecstatic, sensory overwhelm, liberation"},
        "time_of_day_variants": ["day"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_012_hotel_room",
        "name": "Lyra's Hotel Room",
        "description": "Modest room. Single bed, stark white walls, small lamp. Functional. Empty. No personal items, no warmth, no sense of home.",
        "atmosphere": "Sterile, cold, empty. A temporary cage for a stranger in a strange land.",
        "narrative_purpose": "Visual embodiment of Lyra's isolation — the barrenness that motivates Petey's overnight work",
        "material_palette": ["white walls", "bed linen", "lamp metal", "bare floor"],
        "architecture_keywords": ["hotel room", "minimal", "stark"],
        "location_type": "hotel room",
        "mood_per_scene": {
            "scene_02": "functional, empty",
            "scene_03": "stark contrast to warmth of the evening — Lyra's aloneness",
        },
        "time_of_day_variants": ["day", "night"],
        "scenes_used": ["scene_02", "scene_03"],
    },
    {
        "location_id": "loc_013_mall",
        "name": "Mall Clothing Store",
        "description": "Harsh fluorescent light. Bright sterile racks overflowing with garments in every style and color. Modern retail space.",
        "atmosphere": "Harsh, sterile, impersonal. The antithesis of Petey's warm shop. Where standard clothing fails Lyra's unique form.",
        "narrative_purpose": "Establishes that Lyra doesn't fit the human world literally — clothes won't fit. Bridge to Petey.",
        "material_palette": ["fluorescent lighting", "metal racks", "plastic hangers", "synthetic fabrics"],
        "architecture_keywords": ["modern mall", "clothing store", "fluorescent lit"],
        "location_type": "retail",
        "mood_per_scene": {"scene_02": "frustrating, humiliating, sterile"},
        "time_of_day_variants": ["day (interior, artificial light)"],
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_014_street",
        "name": "Mall Street / City Street",
        "description": "Crowded street outside mall. Phone cameras, whispers, staring crowds. Lyra feels every gaze as a weight.",
        "atmosphere": "Hostile, exposed, isolating despite the crowd. Each stare a small cut.",
        "narrative_purpose": "The gauntlet of mockery — Lyra's humiliation before finding Petey's sanctuary",
        "material_palette": ["concrete", "glass storefronts", "phone screens"],
        "location_type": "urban exterior",
        "mood_per_scene": {"scene_02": "cruel, isolating, painful"},
        "scenes_used": ["scene_02"],
    },
    {
        "location_id": "loc_015_evening_market",
        "name": "Old District Evening Market",
        "description": "Paper lanterns casting warm pools of golden light across narrow walkways. Vendors calling wares, grills sizzling, chatter filling the air. Traditional wooden rooftops against lavender and rose dusk sky. Fresh produce in pyramids, handmade pottery, food stalls.",
        "atmosphere": "Warm, alive, sensory symphony. Dusk colors, lantern glow, sizzle and aroma. The opposite of the sterile mall.",
        "narrative_purpose": "Lyra experiences Earth's intimate beauty through food and craft — the sensory poetry of the ordinary",
        "material_palette": ["paper lanterns", "wooden stalls", "ceramic pottery", "grilling metal"],
        "architecture_keywords": ["old district", "narrow walkways", "traditional rooftops"],
        "flora": "Market produce — oranges, eggplants, green onions",
        "location_type": "market/outdoor",
        "mood_per_scene": {"scene_03": "joyful, warm, sensory wonder"},
        "time_of_day_variants": ["dusk", "evening", "night"],
        "scenes_used": ["scene_03"],
    },
    {
        "location_id": "loc_016_sushi_restaurant",
        "name": "Sushi Restaurant",
        "description": "Small traditional establishment. Low wooden counter, serene atmosphere. Live fish tank built into wall, scales catching ambient light. Cushioned stools. Polished wood surfaces.",
        "atmosphere": "Serene, intimate, polished. The quiet temple of culinary craft — a kindred spirit to Petey's shop.",
        "narrative_purpose": "The fish grab comedy and the otoro moment — from slapstick to the most intimate gesture of affection",
        "material_palette": ["polished wood counter", "glass fish tank", "ceramic dishes", "chopsticks"],
        "architecture_keywords": ["sushi counter", "fish tank", "traditional Japanese restaurant"],
        "location_type": "restaurant",
        "mood_per_scene": {"scene_03": "serene then comedic then deeply intimate"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_03"],
    },
]

for ld in locations_data:
    loc_id = ld["location_id"]
    node = LocationNode(
        location_id=loc_id,
        name=ld["name"],
        description=ld.get("description", ""),
        atmosphere=ld.get("atmosphere", ""),
        narrative_purpose=ld.get("narrative_purpose", ""),
        material_palette=ld.get("material_palette", []),
        architecture_keywords=ld.get("architecture_keywords", []),
        flora=ld.get("flora"),
        location_type=ld.get("location_type"),
        mood_per_scene=ld.get("mood_per_scene", {}),
        time_of_day_variants=ld.get("time_of_day_variants", []),
        scenes_used=ld.get("scenes_used", []),
        provenance=prov(ld["name"] + " from skeleton location roster"),
    )
    graph.locations[loc_id] = node
    print(f"  Seeded location: {node.name}")

graph.seeded_domains["locations"] = True
print(f"Total locations: {len(graph.locations)}")

# ═══════════════════════════════════════════════════════════════════════════════
# PROPS
# ═══════════════════════════════════════════════════════════════════════════════

props_data = [
    {"prop_id": "prop_001_oscilloscope", "name": "Oscilloscope Console", "description": "Green phosphorescent oscilloscope display showing waveforms. Banks of equipment in dim control room. The instrument that captures the alien signal.", "narrative_significance": "The instrument of first contact — where the prime number sequence appears", "material_context": ["metal console", "glass display", "green phosphor"], "associated_cast": ["cast_001_watanabe"], "scenes_used": ["scene_01"], "introduction_frame": "f_002"},
    {"prop_id": "prop_002_recorder", "name": "Digital Recorder", "description": "Small, antiquated digital recorder on desk. Watanabe's instrument for documenting the historic moment.", "narrative_significance": "Watanabe's tool for recording the discovery — his personal testimony to history", "material_context": ["plastic casing", "metal buttons"], "associated_cast": ["cast_001_watanabe"], "scenes_used": ["scene_01"], "introduction_frame": "f_006"},
    {"prop_id": "prop_003_cold_tea", "name": "Cold Cup of Tea", "description": "Cup of tea beside keyboard. Steam surrendered hours ago. Symbol of Watanabe's forgotten human needs while pursuing cosmic ones.", "narrative_significance": "Visual shorthand for obsessive dedication — he forgot to drink it", "material_context": ["ceramic cup", "cold liquid"], "associated_cast": ["cast_001_watanabe"], "scenes_used": ["scene_01"], "introduction_frame": "f_002"},
    {"prop_id": "prop_004_tv", "name": "Shop Television", "description": "Small antique TV perched on shelf in Petey's shop. Murmurs distant news broadcast about delegation.", "narrative_significance": "The bridge between cosmic events and Petey's quiet world", "material_context": ["old television casing"], "associated_cast": ["cast_002_petey"], "scenes_used": ["scene_01"], "introduction_frame": "f_008"},
    {"prop_id": "prop_005_lyra_outfit", "name": "Lyra's Earth Outfit", "description": "Black shorts and white crop t-shirt, replicated from Earth fashion magazine. Progressively rumpled and stained from month in space and atmospheric entry.", "narrative_significance": "The inadequate outfit that can't be replaced until Petey's dress — symbol of not fitting in", "material_context": ["cotton/synthetic fabric"], "associated_cast": ["cast_003_lyra"], "scenes_used": ["scene_01", "scene_02", "scene_03"], "introduction_frame": "f_013"},
    {"prop_id": "prop_006_earth_magazines", "name": "Earth Magazines", "description": "Scattered messily across Lyra's quarters floor. Source of her Earth fashion knowledge and cultural obsession.", "narrative_significance": "Lyra's connection to Earth before arrival — her study materials", "material_context": ["glossy paper", "magazine print"], "associated_cast": ["cast_003_lyra"], "scenes_used": ["scene_01"], "introduction_frame": "f_013"},
    {"prop_id": "prop_007_escape_pod", "name": "Emergency Atmosphere Diver Pod", "description": "Emergency escape pod with intuitive controls, heat shields, small viewport. Marked with EMERGENCY ATMOSPHERE DIVER panel.", "narrative_significance": "Lyra's vehicle of liberation — the impulsive leap to freedom that changes everything", "material_context": ["pod metal", "heat shield ceramic", "viewport glass"], "associated_cast": ["cast_003_lyra"], "scenes_used": ["scene_01", "scene_02"], "introduction_frame": "f_019"},
    {"prop_id": "prop_008_credit_card_phone", "name": "Credit Card and Phone", "description": "Sleek black credit card, smartphone, and handwritten note in package. From Watanabe/Lyron, providing Lyra resources and the press conference directive.", "narrative_significance": "Lyra's lifeline on Earth — resources and the mission that drives her to need a dress", "material_context": ["metal card", "glass phone screen", "paper note"], "associated_cast": ["cast_003_lyra", "cast_001_watanabe"], "scenes_used": ["scene_02", "scene_03"], "introduction_frame": "f_024"},
    {"prop_id": "prop_009_measuring_tape", "name": "Petey's Measuring Tape", "description": "Soft measuring tape, a tool as familiar as Petey's own hands. Whisper-light against skin during measurements.", "narrative_significance": "The instrument of intimate connection — measuring is seeing, understanding, accepting", "material_context": ["soft fabric tape", "metal end clips"], "associated_cast": ["cast_002_petey"], "scenes_used": ["scene_02"], "introduction_frame": "f_032"},
    {"prop_id": "prop_010_sketchbook", "name": "Petey's Sketchbook", "description": "Sketchbook and charcoal pencil on corner of cutting table. Contains Petey's drawings of Lyra — graceful back line, unique leg curve, coiling tail.", "narrative_significance": "Petey's creative process — he draws her before he designs for her, seeing her form as art", "material_context": ["paper", "charcoal", "leather binding"], "associated_cast": ["cast_002_petey"], "scenes_used": ["scene_02"], "introduction_frame": "f_030"},
    {"prop_id": "prop_011_crimson_silk", "name": "Crimson Silk Bolt", "description": "Deep crimson dupioni silk bolt on the wall rack. Challenging material, prone to fraying, demanding care. Rich deep color spreading like spilled sunset.", "narrative_significance": "Lyra's choice — 'It feels like courage.' Becomes the dress.", "material_context": ["dupioni silk", "crimson dye"], "associated_cast": ["cast_003_lyra", "cast_002_petey"], "scenes_used": ["scene_02", "scene_03"], "introduction_frame": "f_031"},
    {"prop_id": "prop_012_crimson_dress", "name": "Completed Crimson Dress", "description": "Crimson dupioni silk dress: bias-cut for movement, hidden tail gusset, collar framing four ears, boning for structure without restriction, invisible zipper. A second skin celebrating Lyra's unique form.", "narrative_significance": "The physical embodiment of acceptance and love — Petey seeing Lyra and crafting beauty from her uniqueness", "material_context": ["crimson dupioni silk", "boning", "invisible zipper", "thread"], "associated_cast": ["cast_002_petey", "cast_003_lyra"], "scenes_used": ["scene_03"], "introduction_frame": "f_055"},
    {"prop_id": "prop_013_chopsticks", "name": "Chopsticks (Otoro Moment)", "description": "Two pairs of chopsticks meeting in the space between two worlds — Lyra offering otoro to Petey.", "narrative_significance": "The gesture of affection — Lyran custom of offering the last piece; intimate precision of two pairs meeting", "material_context": ["bamboo/wood chopsticks"], "associated_cast": ["cast_003_lyra", "cast_002_petey"], "scenes_used": ["scene_03"], "introduction_frame": "f_048"},
    {"prop_id": "prop_014_petey_glasses", "name": "Petey's Wire-Rimmed Glasses", "description": "Wire-rimmed glasses that catch the light. Petey's habitual gesture: removing and polishing them when the world presents a puzzle.", "narrative_significance": "Character signature — seeing clearly, adjusting focus, the artisan's precise vision", "material_context": ["wire metal", "glass lenses", "soft polishing cloth"], "associated_cast": ["cast_002_petey"], "scenes_used": ["scene_01", "scene_02", "scene_03"], "introduction_frame": "f_009"},
]

for pd_item in props_data:
    node = PropNode(
        prop_id=pd_item["prop_id"],
        name=pd_item["name"],
        description=pd_item.get("description", ""),
        narrative_significance=pd_item.get("narrative_significance", ""),
        material_context=pd_item.get("material_context", []),
        associated_cast=pd_item.get("associated_cast", []),
        scenes_used=pd_item.get("scenes_used", []),
        introduction_frame=pd_item.get("introduction_frame"),
        provenance=prov(pd_item["name"] + " from skeleton continuity chain"),
    )
    graph.props[node.prop_id] = node
    print(f"  Seeded prop: {node.name}")

graph.seeded_domains["props"] = True
print(f"Total props: {len(graph.props)}")

# ═══════════════════════════════════════════════════════════════════════════════
# SCENES
# ═══════════════════════════════════════════════════════════════════════════════

scenes_data = [
    {
        "scene_id": "scene_01",
        "scene_number": 1,
        "title": "The Signal and the Stars",
        "scene_heading": "Two worlds introduced in parallel — Watanabe discovers the signal, Petey gazes at stars, Lyra escapes to Earth",
        "mood_keywords": ["contemplative", "reverent", "warm", "tense", "defiant", "exhilarating"],
        "pacing": "Opens slow-burn/contemplative (Watanabe), shifts to warm/intimate (Petey), escalates to tense/frenetic (Lyra escape)",
        "emotional_arc": "Wonder -> Warmth -> Tension -> Defiance -> Liberation",
        "cast_present": ["cast_001_watanabe", "cast_002_petey", "cast_003_lyra", "cast_004_lyron", "cast_005_masles", "cast_006_ssiwo"],
        "props_present": ["prop_001_oscilloscope", "prop_002_recorder", "prop_003_cold_tea", "prop_004_tv", "prop_005_lyra_outfit", "prop_006_earth_magazines", "prop_007_escape_pod", "prop_014_petey_glasses"],
        "entry_conditions": "Watanabe: hunched at workstation, exhausted. Petey: in shop at close of day, content. Lyra: energetic, sprawled in quarters, eager. Lyron: imposing, in ceremonial robes.",
        "exit_conditions": "Watanabe: standing, tears, shattered with wonder. Petey: sitting on bench, faint smile, stars feel personal. Lyra: in escape pod plummeting, defiant and exhilarated. Lyron: off-screen, furious.",
        "continuity_notes": ["Watanabe established as first contact point", "Petey's ordered life established", "Lyra's Earth outfit now rumpled from journey + crash", "Lyra's claustrophobia drives escape", "30-day timeline", "Stars as connecting motif"],
    },
    {
        "scene_id": "scene_02",
        "scene_number": 2,
        "title": "First Threads",
        "scene_heading": "Lyra crash-lands, is humiliated, then finds Petey who sees her as beautiful and unique",
        "mood_keywords": ["ecstatic", "joyful", "humiliating", "cold", "warm", "intimate", "hopeful"],
        "pacing": "Opens kinetic/joyful (crash), dips to humiliating (mall/street), builds to warm/intimate (shop)",
        "emotional_arc": "Ecstasy -> Humiliation -> Hope -> Radiance",
        "cast_present": ["cast_003_lyra", "cast_001_watanabe", "cast_002_petey"],
        "props_present": ["prop_005_lyra_outfit", "prop_007_escape_pod", "prop_008_credit_card_phone", "prop_009_measuring_tape", "prop_010_sketchbook", "prop_011_crimson_silk", "prop_014_petey_glasses"],
        "entry_conditions": "Lyra: battered from crash, ecstatic on grass. Petey: in shop, routine. Watanabe: arriving in sedan, amused.",
        "exit_conditions": "Lyra: in shop, standing on rug, stomach growling, transformed by being called beautiful. Petey: notepad full, emotionally awakened. Watanabe: off-screen.",
        "continuity_notes": ["Crimson silk chosen - carries to dress", "Measurements taken", "Sketchbook with drawings", "Emotional arc: crash-joy to humiliation to hope", "Press conference tomorrow", "Stomach growl bridges to Scene 3"],
    },
    {
        "scene_id": "scene_03",
        "scene_number": 3,
        "title": "Courage in Crimson",
        "scene_heading": "Petey shows Lyra the market, they share food and stories, she offers otoro as affection, he sees her barren room and builds the dress overnight",
        "mood_keywords": ["playful", "joyful", "comedic", "tender", "intimate", "melancholy", "determined", "quiet"],
        "pacing": "Opens playful/joyful (market), peaks comedic (fish), deepens to tender (otoro), melancholy turn (empty room), determined montage (dress), quiet resolution (dawn/sleep)",
        "emotional_arc": "Joy -> Comedy -> Tenderness -> Heartbreak -> Determination -> Peace",
        "cast_present": ["cast_002_petey", "cast_003_lyra", "cast_007_sushi_chef"],
        "props_present": ["prop_005_lyra_outfit", "prop_011_crimson_silk", "prop_012_crimson_dress", "prop_013_chopsticks", "prop_014_petey_glasses"],
        "entry_conditions": "Lyra: hungry, buoyant from 'beautiful' moment. Petey: warm, spontaneous (uncharacteristic).",
        "exit_conditions": "Lyra: in barren hotel room, alone but full of warmth. Petey: slumped asleep, dress complete, transformed by devotion.",
        "continuity_notes": ["Dress complete - ready for press conference", "Connection deepened from professional to personal", "Lyra unaware of overnight work"],
    },
]

for sd in scenes_data:
    node = SceneNode(
        scene_id=sd["scene_id"],
        scene_number=sd["scene_number"],
        title=sd["title"],
        scene_heading=sd.get("scene_heading", ""),
        mood_keywords=sd.get("mood_keywords", []),
        pacing=sd.get("pacing"),
        emotional_arc=sd.get("emotional_arc"),
        cast_present=sd.get("cast_present", []),
        props_present=sd.get("props_present", []),
        entry_conditions=sd.get("entry_conditions"),
        exit_conditions=sd.get("exit_conditions"),
        continuity_notes=sd.get("continuity_notes", []),
        provenance=prov(f"Scene {sd['scene_number']}: {sd['title']} from skeleton"),
    )
    graph.scenes[node.scene_id] = node
    graph.scene_order.append(node.scene_id)
    print(f"  Seeded scene: {node.title}")

graph.seeded_domains["scenes"] = True
graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True
print(f"Total scenes: {len(graph.scenes)}")

# ═══════════════════════════════════════════════════════════════════════════════
# RELATIONSHIP EDGES
# ═══════════════════════════════════════════════════════════════════════════════

edges = [
    ("cast_003_lyra", "cast_004_lyron", "kinship", "Father-daughter; loving tension over impulsiveness"),
    ("cast_003_lyra", "cast_002_petey", "alliance", "Growing from stranger to deep personal connection"),
    ("cast_003_lyra", "cast_005_masles", "alliance", "Pack bond, combat training mentor"),
    ("cast_003_lyra", "cast_006_ssiwo", "alliance", "Mentor-student, piloting lessons"),
    ("cast_004_lyron", "cast_001_watanabe", "alliance", "Diplomatic contact, entrusted Lyra's care"),
    ("cast_001_watanabe", "cast_003_lyra", "authority", "Entrusted by Lyron to care for Lyra on Earth"),
    ("cast_004_lyron", "cast_005_masles", "authority", "Commander to security officer"),
    ("cast_004_lyron", "cast_006_ssiwo", "authority", "Commander to pilot"),
]

for src, tgt, etype, desc in edges:
    edge = GraphEdge(
        source_id=src,
        target_id=tgt,
        edge_type=EdgeType(etype),
        weight=1.0,
        evidence=[desc],
        provenance=prov(desc),
    )
    graph.edges.append(edge)

graph.seeded_domains["edges_relationships"] = True
print(f"Total edges: {len(graph.edges)}")

print("\n=== Stage A+B Complete ===")
print(f"Cast: {len(graph.cast)}, Locations: {len(graph.locations)}, Props: {len(graph.props)}, Scenes: {len(graph.scenes)}")
