#!/usr/bin/env python3
"""
Morpheus Graph Builder — Complete narrative graph construction
===============================================================

Reads the skeleton and creative output, builds the full narrative graph
with all entities, frames, states, dialogue, environments, and compositions.
"""

import json
import os
import sys
from datetime import datetime, timezone

# Add parent dir for graph imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from graph.store import GraphStore
from graph.api import (
    upsert_node, upsert_frame_state, create_edge,
    propagate_cast_state, propagate_prop_state, propagate_location_state,
    check_continuity,
)
from graph.schema import (
    NarrativeGraph, Provenance, CastFrameState, PropFrameState,
    LocationFrameState, FormulaTag, EdgeType,
)

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
NOW = datetime.now(timezone.utc).isoformat()

store = GraphStore(PROJECT_DIR)

# Fresh initialization — clear any stale data from previous runs
graph = store.initialize("sw_lg_001_mei_and_the_florist")
store.save(graph)

def prov(chunk, conf=1.0):
    return {"source_prose_chunk": chunk, "generated_by": "morpheus", "confidence": conf, "created_at": NOW}

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE A — Update ProjectNode
# ═══════════════════════════════════════════════════════════════════════════════

print("=== STAGE A: Project & Visual Direction ===")

graph.project.title = "Mei and the Florist"
graph.project.pipeline = "pitch_idea"
graph.project.stickiness_level = 3
graph.project.stickiness_permission = "Follow the original direction; you may add transitional scenes, flesh out environments, and apply full literary craft."
graph.project.output_size = "short"
graph.project.aspect_ratio = "16:9"

# World Context
w = graph.project.world
w.era = "Imperial China, late dynastic period (Ming/Qing-era aesthetic)"
w.current_period = "Pre-modern merchant quarter society"
w.culture = "Chinese classical culture — calligraphy, Go, silk trade, courtesanship as refined art, flower cultivation"
w.clothing_norms = "Silk kimono/hanfu for courtesans, cotton garments for tradespeople, plum silk with gold embroidery for wealthy merchants"
w.traditions = "Go as intellectual pursuit, sealed letters with red wax, lantern-lighting at dusk, tea ceremony as social art"
w.social_norms = "Courtesans contracted to brothel houses, freedom purchasable through matching sums; merchant class holds economic power"
w.social_structure = "Hierarchical: merchants at top, courtesans indentured but culturally elevated, artisans independent"
w.governance = "Madame Chou runs Lu Xian brothel; merchants negotiate contracts"
w.biome = "Temperate East Asian lowland, merchant quarter"
w.climate = "Warm evenings, gentle wind, jasmine-scented air"
w.central_conflict = "Mei's captivity vs her desire for freedom and love — resolved through cunning and courage"
w.conflict_factions = "Mei (individual agency) vs the system of indentured courtesanship (Min Zhu as its embodiment)"
w.conflict_stakes = "Mei's freedom, dignity, and chance at love"
w.genre = "Romance, Period Drama"
w.mood = "Intimate, bittersweet, hopeful"
w.themes = "Agency through vulnerability; love as witness; the gamble of selfhood"
w.species = "Human"
w.architecture_style = "Traditional Chinese: carved wooden balustrades, lattice screens, polished mahogany, paper windows, tiled roofs"
w.color_palette = "Warm amber, golden hour gold, deep blue silk, jade green accents, plum silk, crimson wax"
w.lighting_style = "Oil lamps, candles, paper lanterns — warm golden motivated light, deep shadows"
w.flora_desc = "Peonies, orchids, chrysanthemums, jasmine, dried lavender, hanging herb baskets"
w.principles = "Beauty in restraint; every gesture carries weight; silence speaks louder than words"
w.provenance = Provenance(source_prose_chunk="Story set in historical China — period drama with warm, intimate cinematography", generated_by="morpheus", confidence=0.95, created_at=NOW)

# Visual Direction
v = graph.project.visual
v.media_type = "live_action"
v.style_direction = ["cinematic", "period_drama"]
v.genre_influence = ["romance", "drama"]
v.mood_palette = ["intimate", "bittersweet", "hopeful"]
v.visual_tone_per_act = {
    "act_1": "Golden hour warmth, contemplative stillness, yearning distance",
    "act_2": "Amber lamplight intimacy, building tension, sensual haze, sharp decisive moments",
    "act_3": "Warm lantern glow contrasted with cool night, kinetic urgency, luminous doorway climax"
}
v.style_prefix = "Photorealistic cinematic still, professional lighting, shallow depth of field, "
v.provenance = Provenance(source_prose_chunk="mediaType: live_action, style: cinematic period_drama, genre: romance drama, mood: intimate bittersweet hopeful", generated_by="morpheus", confidence=1.0, created_at=NOW)

graph.seeded_domains["world_context"] = True
graph.seeded_domains["visual_direction"] = True
print("  ProjectNode updated with config + world + visual direction")

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE B — Skeleton Pre-Seed: Cast, Locations, Props, Scenes
# ═══════════════════════════════════════════════════════════════════════════════

print("=== STAGE B: Skeleton Pre-Seed ===")

# ─── Cast ───────────────────────────────────────────────────────────────────

cast_data = [
    {
        "cast_id": "cast_001_mei",
        "name": "Mei",
        "identity": {
            "age_descriptor": "early 20s",
            "gender": "female",
            "ethnicity": "Chinese",
            "build": "slender, graceful",
            "skin": "fair, luminous",
            "hair_length": "long",
            "hair_style": "pinned high in elaborate coil (Scenes 1-2), loose and wild (Scene 3)",
            "hair_color": "dark black",
            "clothing": ["pale blue silk kimono"],
            "clothing_style": "elegant courtesan formal",
            "clothing_fabric": "silk",
            "clothing_fit": "flowing, form-fitting at waist",
            "footwear": "silk slippers (removed by Scene 3 — barefoot)",
            "accessories": ["jade comb", "blue hair ribbon"],
            "physical_description": "A young Chinese woman in her early twenties with luminous fair skin and long dark hair. Slender and graceful with the practiced poise of a trained courtesan. Her face is delicate — high cheekbones, dark expressive eyes that carry both yearning and steel.",
            "wardrobe_description": "Pale blue silk kimono that catches light in ripples, flowing around her with each movement. Jade comb anchors her elaborate coiled hair, threaded with a blue ribbon like a river through stone."
        },
        "personality": "Calculated, yearning, courageous",
        "role": "protagonist",
        "arc_summary": "Captive jewel to free woman choosing love. Transforms from a composed courtesan watching from above to a barefoot woman running toward love.",
        "voice_notes": "Whispered and intimate with the servant girl; formal and measured presenting the wager; low and warm during seduction; steady and controlled in victory; silent at the door — her smile speaks.",
        "relationships": [
            {"target": "cast_003_lin", "type": "love_interest", "description": "Has watched Lin from her terrace daily, fallen in love through observation of his tenderness with flowers. Never spoken to him."},
            {"target": "cast_002_min_zhu", "type": "adversary", "description": "Min Zhu intends to purchase her. She sees him as the obstacle between herself and freedom."},
            {"target": "cast_004_servant_girl", "type": "trusted_ally", "description": "Loyal servant who carries the letter — silent understanding between them."}
        ],
        "importance_score": 1.0,
        "dialogue_line_count": 5,
        "scene_count": 3,
        "first_appearance": "scene_01",
        "scenes_present": ["scene_01", "scene_02", "scene_03"],
        "provenance": prov("Mei — Early 20s/F — Protagonist courtesan at Lu Xian — Calculated, yearning, courageous — Captive jewel to free woman choosing love")
    },
    {
        "cast_id": "cast_002_min_zhu",
        "name": "Min Zhu",
        "identity": {
            "age_descriptor": "50s",
            "gender": "male",
            "ethnicity": "Chinese",
            "build": "broad-shouldered, thick through the middle",
            "skin": "weathered",
            "hair_length": "short",
            "hair_style": "trimmed close",
            "hair_color": "silver-streaked dark",
            "clothing": ["dark plum silk robes with gold thread embroidery at cuffs and collar"],
            "clothing_style": "wealthy merchant formal",
            "clothing_fabric": "silk with gold thread",
            "clothing_fit": "voluminous, authoritative",
            "footwear": "fine leather boots",
            "accessories": ["silver-streaked beard"],
            "physical_description": "A broad-shouldered man in his fifties, thick through the middle, with a silver-streaked beard trimmed close. Sharp merchant's eyes trained to appraise everything. Smells faintly of rice wine and sandalwood.",
            "wardrobe_description": "Dark plum silk robes embroidered with gold thread at cuffs and collar. Dressed with the weight and authority of a man who owns rooms."
        },
        "personality": "Shrewd, indulgent, overconfident",
        "role": "antagonist",
        "arc_summary": "Confident buyer to outmaneuvered loser. Arrives expecting to purchase Mei, leaves having been outplayed at a game he did not know he was playing.",
        "voice_notes": "Amused and intrigued when he sees the Go board; broad smile when accepting the wager; dry with grudging admiration after losing; over his shoulder, almost to himself, at the door.",
        "relationships": [
            {"target": "cast_001_mei", "type": "adversary", "description": "Intends to purchase Mei. Views her as entertainment and investment. Eventually respects her cunning."}
        ],
        "importance_score": 0.8,
        "dialogue_line_count": 5,
        "scene_count": 1,
        "first_appearance": "scene_02",
        "scenes_present": ["scene_02"],
        "provenance": prov("Min Zhu — 50s/M — Antagonist grand merchant — Shrewd, indulgent, overconfident — Confident buyer to outmaneuvered loser")
    },
    {
        "cast_id": "cast_003_lin",
        "name": "Lin",
        "identity": {
            "age_descriptor": "late 20s",
            "gender": "male",
            "ethnicity": "Chinese",
            "build": "lean, wiry — a man who works with his hands and forgets to eat",
            "skin": "sun-touched",
            "hair_length": "medium",
            "hair_style": "simple, natural",
            "hair_color": "dark",
            "clothing": ["plain cotton shirt", "leather apron (work hours)"],
            "clothing_style": "simple tradesman",
            "clothing_fabric": "cotton, leather",
            "clothing_fit": "practical, worn",
            "footwear": "simple cloth shoes",
            "accessories": [],
            "physical_description": "A lean young man in his late twenties with the frame of someone who works with his hands and forgets to eat. Soil darkens his fingers to the second knuckle. His brow is soft, focused, tender.",
            "wardrobe_description": "Plain cotton shirt stained with soil at the cuffs, leather apron over it during work hours. Simple, honest clothing of an artisan."
        },
        "personality": "Gentle, dedicated, unassuming",
        "role": "supporting",
        "arc_summary": "Unknowing stranger to man confronted by love. Goes from tending flowers in blissful ignorance to opening his door to find the world has changed.",
        "voice_notes": "Reads the letter aloud — quiet, careful at first, voice growing warmer and more invested, catching on emotion, breaking on Mei's name. Speaks to his flowers in whispers.",
        "relationships": [
            {"target": "cast_001_mei", "type": "love_interest", "description": "Does not know Mei exists until the letter. His tenderness with flowers is what made her fall in love."}
        ],
        "importance_score": 0.9,
        "dialogue_line_count": 6,
        "scene_count": 2,
        "first_appearance": "scene_01",
        "scenes_present": ["scene_01", "scene_03"],
        "provenance": prov("Lin — Late 20s/M — Love interest florist — Gentle, dedicated, unassuming — Unknowing stranger to man confronted by love")
    },
    {
        "cast_id": "cast_004_servant_girl",
        "name": "Servant Girl",
        "identity": {
            "age_descriptor": "teens, perhaps fifteen",
            "gender": "female",
            "ethnicity": "Chinese",
            "build": "slight, petite",
            "skin": "fair",
            "hair_length": "medium",
            "hair_style": "simple braid",
            "hair_color": "dark",
            "clothing": ["plain grey cotton dress"],
            "clothing_style": "servant modest",
            "clothing_fabric": "cotton",
            "clothing_fit": "simple, unadorned",
            "footwear": "barefoot",
            "accessories": [],
            "physical_description": "A slight figure, perhaps fifteen, in plain grey cotton. Silent as a shadow with bare feet on wooden floors. Loyalty visible in her quick, precise movements.",
            "wardrobe_description": "Plain grey cotton dress, unadorned. Barefoot — silent on the wooden floors."
        },
        "personality": "Loyal, quiet, swift",
        "role": "supporting",
        "arc_summary": "Messenger dispatched — mission complete. Takes the letter that changes everything.",
        "voice_notes": "No dialogue. Communicates through gesture and eyes.",
        "relationships": [
            {"target": "cast_001_mei", "type": "alliance", "description": "Mei's trusted servant. Silent understanding between them."}
        ],
        "importance_score": 0.3,
        "dialogue_line_count": 0,
        "scene_count": 1,
        "first_appearance": "scene_01",
        "scenes_present": ["scene_01"],
        "provenance": prov("Servant Girl — Teens/F — Minor, Mei's trusted servant — Loyal, quiet, swift — Messenger dispatched to mission complete")
    }
]

for cd in cast_data:
    p = cd.pop("provenance")
    upsert_node(graph, "cast", cd, p)
    print(f"  Cast seeded: {cd['cast_id']} ({cd['name']})")

graph.seeded_domains["cast_identity"] = True

# ─── Locations ──────────────────────────────────────────────────────────────

locations_data = [
    {
        "location_id": "loc_001_mei_terrace",
        "name": "Mei's Terrace at Lu Xian",
        "description": "Upper floor terrace of the Lu Xian brothel, with carved wooden balustrade draped in translucent silk curtains. Overlooks narrow merchant street below. Hanging baskets of dried herbs, view down to Lin's flower shop. Evening jasmine scent carried on the wind.",
        "atmosphere": "Golden hour light filtering through bamboo slats, silk curtains lifting and falling with the afternoon breeze. Intimate, elevated vantage point.",
        "narrative_purpose": "Mei's watching post — the physical manifestation of the distance between her and Lin.",
        "material_palette": ["carved wood", "bamboo", "silk curtain", "polished railing", "tile roof"],
        "architecture_keywords": ["Chinese traditional", "balustrade", "screen doors", "upper floor"],
        "flora": "Hanging baskets of dried herbs, jasmine scent",
        "location_type": "exterior_elevated",
        "mood_per_scene": {"scene_01": "yearning, golden, contemplative"},
        "time_of_day_variants": ["late_afternoon", "dusk"],
        "scenes_used": ["scene_01"],
        "provenance": prov("Upper floor of Lu Xian brothel, carved wooden balustrade draped in translucent silk curtains that lift and fall with the breath of the afternoon wind.")
    },
    {
        "location_id": "loc_002_mei_chamber",
        "name": "Mei's Chamber at Lu Xian",
        "description": "Room of quiet refinement inside the Lu Xian brothel. Polished mahogany surfaces catch lamplight. Silk screen painted with cranes divides sleeping area from receiving space. Low writing table of dark wood worn smooth. Mahogany table with lotus-stem carved legs at center. Air of sandalwood and jasmine.",
        "atmosphere": "Warm amber lantern light, rich textures. Shadows pool in silk screen folds.",
        "narrative_purpose": "Mei's arena — where she writes the letter, prepares the board, plays the game, wins her freedom.",
        "material_palette": ["polished mahogany", "silk screen", "bamboo mat", "lacquered wood", "porcelain", "rice paper", "red wax", "oil lamp glass"],
        "architecture_keywords": ["Chinese traditional interior", "silk screen divider", "low furniture"],
        "location_type": "interior",
        "mood_per_scene": {"scene_01": "contemplative, resolute", "scene_02": "tense, intimate, sensual, then raw release"},
        "time_of_day_variants": ["late_afternoon", "evening", "night"],
        "scenes_used": ["scene_01", "scene_02"],
        "provenance": prov("A room of quiet refinement. Polished mahogany surfaces catch the lamplight. A silk screen painted with cranes divides the sleeping area from the receiving space.")
    },
    {
        "location_id": "loc_003_lin_shop",
        "name": "Lin's Flower Shop",
        "description": "Ground-floor shop on the narrow merchant street. Clay pots of peonies crowd the threshold. Orchids hang from wooden beams in woven baskets. Scarred wooden worktable. Pruning shears, twine, watering can with long brass spout arranged with unconscious neatness.",
        "atmosphere": "Warm lantern glow on wood and flowers. Earthy-floral scent — damp earth, cut stems, sleeping flowers.",
        "narrative_purpose": "Lin's world — everything here is evidence of the man he is.",
        "material_palette": ["scarred wood", "clay pots", "woven baskets", "brass lantern glass", "stone floor", "iron ring handle"],
        "architecture_keywords": ["Chinese shopfront", "wooden beams", "paper windows", "rough wood door"],
        "flora": "Peonies, orchids, chrysanthemums, dried lavender",
        "location_type": "interior_shopfront",
        "mood_per_scene": {"scene_01": "distant warmth, seen from above", "scene_03": "intimate revelation, warm sanctuary"},
        "time_of_day_variants": ["late_afternoon", "evening", "night"],
        "scenes_used": ["scene_01", "scene_03"],
        "provenance": prov("Lin's flower shop spills color onto the pressed dirt. Clay pots of peonies crowd the threshold. Orchids hang from a wooden beam in woven baskets.")
    },
    {
        "location_id": "loc_004_dirt_road",
        "name": "The Dirt Road Between",
        "description": "Narrow merchant street of packed earth. Paper lanterns strung between buildings cast pools of warm orange light separated by stretches of blue dark. Evening dust hangs in the air.",
        "atmosphere": "Night, paper lanterns creating rhythmic pools of warm light and cool shadow.",
        "narrative_purpose": "The distance between captivity and love made physical.",
        "material_palette": ["packed dirt", "paper lanterns", "wood storefronts", "cooking smoke"],
        "architecture_keywords": ["narrow street", "merchant quarter", "lantern-strung"],
        "location_type": "exterior_street",
        "mood_per_scene": {"scene_03": "urgent, kinetic, liberating"},
        "time_of_day_variants": ["evening", "night"],
        "scenes_used": ["scene_03"],
        "provenance": prov("The street is narrow and empty. Paper lanterns strung between the buildings cast pools of warm orange light on the packed earth.")
    },
    {
        "location_id": "loc_005_shop_doorway",
        "name": "Lin's Flower Shop Doorway",
        "parent_location_id": "loc_003_lin_shop",
        "description": "Rough wooden door with iron ring handle. Crack of warm light at threshold. Frame-within-frame composition — flowers on either side, warm interior behind Lin, cool night behind Mei.",
        "atmosphere": "The liminal space between two worlds — warm sanctuary interior and cool night exterior.",
        "narrative_purpose": "The threshold. The final image. Where two worlds meet and the distance becomes nothing.",
        "material_palette": ["rough wood door", "iron ring handle", "packed earth threshold", "warm lamplight on wood"],
        "architecture_keywords": ["doorway", "threshold", "frame-within-frame"],
        "location_type": "threshold",
        "mood_per_scene": {"scene_03": "luminous, climactic, transcendent"},
        "time_of_day_variants": ["night"],
        "scenes_used": ["scene_03"],
        "provenance": prov("The door opens inward, carrying with it the evening air. The lantern light from inside spills forward through the opening.")
    }
]

for ld in locations_data:
    p = ld.pop("provenance")
    upsert_node(graph, "location", ld, p)
    print(f"  Location seeded: {ld['location_id']}")

graph.seeded_domains["locations"] = True

# ─── Props ──────────────────────────────────────────────────────────────────

props_data = [
    {"prop_id": "prop_001_coin_pouch", "name": "Coin Pouch (Mei's Savings)", "description": "Small cloth pouch, size of two fists, heavy with coins. Drawstring pulled tight.", "narrative_significance": "The weight of Mei's years of captivity made tangible. Wagered for freedom.", "material_context": ["cloth", "metal coins"], "associated_cast": ["cast_001_mei", "cast_002_min_zhu"], "scenes_used": ["scene_01", "scene_02"], "introduction_frame": "f_010", "provenance": prov("A small cloth pouch slides out — heavy, the weight settling in her palm with a soft clink of coin against coin.")},
    {"prop_id": "prop_002_letter", "name": "Sealed Letter", "description": "Folded rice paper letter with precise brush calligraphy, sealed with red wax.", "narrative_significance": "Mei's heart made physical — the bridge between her world and Lin's.", "material_context": ["rice paper", "black ink", "red wax seal"], "associated_cast": ["cast_001_mei", "cast_004_servant_girl", "cast_003_lin"], "scenes_used": ["scene_01", "scene_03"], "introduction_frame": "f_007", "provenance": prov("She folds the paper once, twice, three times and seals it with a drop of red wax.")},
    {"prop_id": "prop_003_go_board", "name": "Go Board and Stones", "description": "Thick wooden slab with grid of lines burned into surface. Two wooden bowls of stones.", "narrative_significance": "The visible arena of Mei's gamble.", "material_context": ["wood board", "polished stones", "wooden bowls"], "associated_cast": ["cast_001_mei", "cast_002_min_zhu"], "scenes_used": ["scene_01", "scene_02"], "introduction_frame": "f_011", "provenance": prov("She retrieves the Go board — a thick wooden slab, its grid of lines burned into the surface.")},
    {"prop_id": "prop_004_blue_ribbon", "name": "Blue Hair Ribbon", "description": "Blue silk ribbon threaded through Mei's dark hair like a river through stone.", "narrative_significance": "Symbol of constructed identity. Pulled free during seduction = shedding persona.", "material_context": ["blue silk"], "associated_cast": ["cast_001_mei"], "scenes_used": ["scene_01", "scene_02"], "introduction_frame": "f_003", "provenance": prov("a blue ribbon threaded through the dark strands like a river through stone")},
    {"prop_id": "prop_005_jade_comb", "name": "Jade Comb", "description": "Jade hair comb anchoring Mei's elaborate coiled hair.", "narrative_significance": "Part of formal appearance. Dislodged when hair falls in Scene 2.", "material_context": ["jade"], "associated_cast": ["cast_001_mei"], "scenes_used": ["scene_01", "scene_02"], "introduction_frame": "f_003", "provenance": prov("a jade comb anchoring the coil")},
    {"prop_id": "prop_006_tea_service", "name": "Tea Service", "description": "Lacquered tray with clay teapot and two small cups. Steam from the pot's lid.", "narrative_significance": "Mei's weapon of seduction — pretext for the decisive maneuver.", "material_context": ["clay teapot", "ceramic cups", "lacquered tray"], "associated_cast": ["cast_001_mei"], "scenes_used": ["scene_02"], "introduction_frame": "f_014", "provenance": prov("The tea service rests on a lacquered tray — a clay teapot glazed the color of river stone.")},
    {"prop_id": "prop_007_writing_implements", "name": "Writing Implements", "description": "Low writing table with porcelain inkstone, brush in cradle, rice paper.", "narrative_significance": "Tools of Mei's declaration — she writes the letter that changes everything.", "material_context": ["dark wood", "porcelain", "ink", "brush", "rice paper"], "associated_cast": ["cast_001_mei"], "scenes_used": ["scene_01"], "introduction_frame": "f_007", "provenance": prov("A low desk of dark wood. A porcelain inkstone. A brush resting in its cradle.")},
    {"prop_id": "prop_008_lantern_lin", "name": "Lin's Brass Lantern", "description": "Brass frame with glass panes, steady flame, circle of warm gold on worktable.", "narrative_significance": "The warm center of Lin's world. Its light reaches toward Mei in the final frame.", "material_context": ["brass", "glass"], "associated_cast": ["cast_003_lin"], "scenes_used": ["scene_01", "scene_03"], "introduction_frame": "f_013", "provenance": prov("A single lantern — brass frame with glass panes, flame steady, throwing warm gold across the scarred wooden surface.")}
]

for pd_item in props_data:
    p = pd_item.pop("provenance")
    upsert_node(graph, "prop", pd_item, p)
    print(f"  Prop seeded: {pd_item['prop_id']}")

graph.seeded_domains["props"] = True

# ─── Scenes ─────────────────────────────────────────────────────────────────

scenes_data = [
    {"scene_id": "scene_01", "scene_number": 1, "title": "The Terrace and the Letter", "location_id": "loc_001_mei_terrace", "time_of_day": "dusk", "int_ext": "EXT/INT", "scene_heading": "EXT./INT. MEI'S CHAMBERS AND PATIO TERRACE, LU XIAN BROTHEL — LATE AFTERNOON", "mood_keywords": ["yearning", "contemplative", "resolute", "golden", "slow-burn"], "pacing": "slow-burn, contemplative", "emotional_arc": "Quiet yearning to decisive resolve to solitary commitment", "cast_present": ["cast_001_mei", "cast_003_lin", "cast_004_servant_girl"], "props_present": ["prop_002_letter", "prop_001_coin_pouch", "prop_003_go_board", "prop_004_blue_ribbon", "prop_005_jade_comb", "prop_007_writing_implements"], "entry_conditions": "Mei at terrace railing in blue silk kimono, hair pinned. Servant Girl attending. Lin tending flowers below, unaware.", "exit_conditions": "Mei kneeling alone at Go table. Hair pinned. Single black stone on board. Letter dispatched. Lin closing shop, unaware.", "continuity_notes": ["Coin pouch introduced", "Letter written and dispatched", "Blue kimono established", "Go board set up with single stone"], "provenance": prov("SCENE 1 — THE TERRACE AND THE LETTER")},
    {"scene_id": "scene_02", "scene_number": 2, "title": "The Game of Go", "location_id": "loc_002_mei_chamber", "time_of_day": "night", "int_ext": "INT", "scene_heading": "INT. MEI'S CHAMBERS, LU XIAN BROTHEL — EVENING", "mood_keywords": ["tense", "intimate", "sensual", "sharp", "raw"], "pacing": "measured to building tension to seduction to sharp decisive click to raw aftermath", "emotional_arc": "Composed intensity to sensual gambit to sharp victory to raw relief", "cast_present": ["cast_001_mei", "cast_002_min_zhu"], "props_present": ["prop_001_coin_pouch", "prop_003_go_board", "prop_004_blue_ribbon", "prop_005_jade_comb", "prop_006_tea_service"], "entry_conditions": "Mei kneeling at Go table, pristine. Min Zhu entering confident.", "exit_conditions": "Mei alone, hair loose, trembling, barefoot. Min Zhu departed with coin pouch.", "continuity_notes": ["Coin pouch passed to Min Zhu", "Blue ribbon removed", "Mei's freedom achieved", "Letter still unread by Lin"], "provenance": prov("SCENE 2 — THE GAME OF GO")},
    {"scene_id": "scene_03", "scene_number": 3, "title": "The Letter and the Door", "location_id": "loc_003_lin_shop", "time_of_day": "night", "int_ext": "INT/EXT", "scene_heading": "INT. LIN'S FLOWER SHOP — EVENING / EXT. ROAD / INT. CONTINUOUS", "mood_keywords": ["contemplative", "building", "kinetic", "luminous", "climactic"], "pacing": "contemplative to intercut builds to kinetic running to sharp knock to slow door to HOLD", "emotional_arc": "Gentle curiosity to stunned wonder to kinetic urgency to luminous resolution", "cast_present": ["cast_001_mei", "cast_003_lin"], "props_present": ["prop_002_letter", "prop_008_lantern_lin"], "entry_conditions": "Lin at worktable with letter. Mei in chamber, hair loose, barefoot.", "exit_conditions": "Mei barefoot in doorway, smiling. Lin awestruck. The distance is nothing.", "continuity_notes": ["Letter read aloud", "Blue ribbon absent", "Bare feet", "Blue kimono dusty"], "provenance": prov("SCENE 3 — THE LETTER AND THE DOOR")}
]

for sd in scenes_data:
    p = sd.pop("provenance")
    upsert_node(graph, "scene", sd, p)
    print(f"  Scene seeded: {sd['scene_id']}")

graph.seeded_domains["scenes"] = True

# ═══════════════════════════════════════════════════════════════════════════════
# STAGE C — Frame Segmentation + All Data
# ═══════════════════════════════════════════════════════════════════════════════

print("=== STAGE C: Prose Processing — Frames ===")

# Helper to build frame dicts compactly
def F(fid, scene, seq, tag, beat, src, loc, chain=True, is_dlg=False, earc="static", vflow="action",
      env=None, comp=None, casts=None, props=None, dlgs=None):
    return {
        "frame_id": fid, "scene_id": scene, "sequence_index": seq,
        "formula_tag": tag, "narrative_beat": beat, "source_text": src,
        "location_id": loc, "continuity_chain": chain, "is_dialogue": is_dlg,
        "emotional_arc": earc, "visual_flow_element": vflow,
        "environment": env or {}, "composition": comp or {},
        "cast_states": casts or [], "prop_states": props or [], "dialogue": dlgs or []
    }

def ENV(direction, quality, color_temp, source, shadow, particles=None, weather="clear", motion=None, temp_feel="warm", materials=None, fg=None, mg=None, bg=None):
    return {
        "lighting": {"direction": direction, "quality": quality, "color_temp": color_temp, "motivated_source": source, "shadow_behavior": shadow},
        "atmosphere": {"particles": particles, "weather": weather, "ambient_motion": motion, "temperature_feel": temp_feel},
        "materials_present": materials or [],
        "foreground_objects": fg or [],
        "midground_detail": mg,
        "background_depth": bg
    }

def COMP(shot, angle="eye_level", lens="50mm T2.0", movement="static", focus="character", transition=None, rule=None):
    return {"shot": shot, "angle": angle, "lens": lens, "movement": movement, "focus": focus, "transition": transition, "rule": rule}

def CS(cast_id, frame_id, role="subject", action=None, posture=None, facing=None, spatial=None, eyes=None, emotion=None, intensity=0.5, cstate="base", hair=None, held=None, inter=None, deltas=None, clothing=None):
    d = {"cast_id": cast_id, "frame_id": frame_id, "frame_role": role, "action": action, "posture": posture, "facing_direction": facing, "spatial_position": spatial, "eye_direction": eyes, "emotion": emotion, "emotion_intensity": intensity, "clothing_state": cstate, "hair_state": hair, "props_held": held or [], "props_interacted": inter or [], "delta_fields": deltas or []}
    if clothing:
        d["clothing_current"] = clothing
    return d

def PS(pid, fid, cond="intact", holder=None, spatial="on_table", vis="visible", role="passive_present", deltas=None):
    return {"prop_id": pid, "frame_id": fid, "condition": cond, "holder_cast_id": holder, "spatial_position": spatial, "visibility": vis, "frame_role": role, "delta_fields": deltas or []}

def DL(did, scene, order, speaker, cast_id, line, raw, perf, env_tags, env_loc="indoor", env_dist="close", env_int="normal"):
    return {"dialogue_id": did, "scene_id": scene, "order": order, "speaker": speaker, "cast_id": cast_id, "line": line, "raw_line": raw, "performance_direction": perf, "env_tags": env_tags, "env_location": env_loc, "env_distance": env_dist, "env_intensity": env_int}

# ═════════ SCENE 1 FRAMES ═════════

frames = [
    F("f_001", "scene_01", 1, "F07",
      "Golden hour light presses amber warmth into merchant quarter rooftops. Camera drifts down from pale sky to find the upper floor of Lu Xian brothel — carved wooden balustrade draped in translucent silk curtains lifting and falling with afternoon wind. Below, the narrow street hums with quiet commerce.",
      "The camera drifts down from a pale sky streaked with amber — golden hour pressing its last warmth into the rooftops of the merchant quarter.",
      "loc_001_mei_terrace", chain=False, earc="static", vflow="establishment",
      env=ENV("side_right","soft","warm_golden","setting_sun_through_bamboo","long_golden_shadows",particles="dust_motes_in_golden_light",motion="silk_curtains_billowing",materials=["carved wood balustrade","translucent silk curtains","tile rooftops"],fg=["silk curtains","carved railing"],mg="terrace floor",bg="merchant street below"),
      comp=COMP("wide","high_descending","24mm T5.6","slow_drift_down","environment",transition="fade_in")),

    F("f_002", "scene_01", 2, "F07",
      "Beyond the terrace railing, past hanging herb baskets and tea house awning, Lin's flower shop spills color onto pressed dirt. Clay pots of peonies, orchids in woven baskets, fading hand-painted sign: Lin — Flowers.",
      "Below — past the hanging baskets of dried herbs — Lin's flower shop spills color onto the pressed dirt.",
      "loc_001_mei_terrace", earc="rising", vflow="establishment",
      env=ENV("side_right","soft","warm_golden","setting_sun","long_golden_shadows",particles="pollen_and_dust",motion="flower_petals_swaying",materials=["pressed dirt","clay pots","woven baskets","painted sign"],fg=["hanging herb baskets"],mg="Lin's shop frontage",bg="narrow merchant street")),

    F("f_003", "scene_01", 3, "F01",
      "Warm golden light ripples across pale blue silk as Mei sits at the railing's edge, chin on hand. Hair pinned high — jade comb anchoring coil, blue ribbon through dark strands. Still. Only her eyes move, looking down toward the flower shop.",
      "Mei sits at the railing's edge, her chin resting on the heel of her hand. She wears a pale blue silk kimono.",
      "loc_001_mei_terrace", earc="rising", vflow="weight",
      env=ENV("side_right","soft","warm_golden","setting_sun_through_bamboo_slats","striped_light_through_lattice",particles="dust_motes",motion="silk_curtains_behind",materials=["blue silk kimono","jade comb","carved wood railing"],fg=["Mei's sleeve on railing"],mg="Mei at railing",bg="merchant street and flower shop below"),
      comp=COMP("medium_close_up","eye_level","75mm T2.0"),
      casts=[CS("cast_001_mei","f_003",action="sitting_watching_below",posture="sitting",facing="profile_left_looking_down",spatial="center_frame",eyes="downward_toward_street",emotion="quiet_yearning",intensity=0.6,hair="pinned_elaborate")],
      props=[PS("prop_004_blue_ribbon","f_003",holder="cast_001_mei",spatial="in_hair"), PS("prop_005_jade_comb","f_003",holder="cast_001_mei",spatial="in_hair")]),

    F("f_004", "scene_01", 4, "F08",
      "Close-up: Lin kneels among orchids. Soil-stained fingers hold a stem, tilt it toward last sunlight. Other hand ties cloth strip, guiding upward. His lips move — whispering to the flower. Brow soft, focused, tender. Leather apron over cotton, soil to second knuckle.",
      "Lin kneels among his orchids. Soil darkens his fingers to the second knuckle. He holds a stem between his thumb and forefinger.",
      "loc_003_lin_shop", chain=False, earc="static", vflow="reaction",
      env=ENV("side_left","soft","warm_golden","last_sunlight_through_shop_front","soft_shadows_on_soil",particles="pollen",materials=["soil","clay pots","cloth strip","leather apron"],fg=["Lin's hands","orchid stem"],mg="orchids in clay pots",bg="shop interior"),
      comp=COMP("close_up","slight_high","100mm macro T2.8",focus="character_hands"),
      casts=[CS("cast_003_lin","f_004",action="tending_orchid_tying_cloth",posture="kneeling",facing="profile_right",spatial="center_frame",eyes="at_flower",emotion="gentle_absorption",intensity=0.5)]),

    F("f_005", "scene_01", 5, "F18",
      "ECU: Mei's eyes wet though not crying. Micro-smile she's unaware of. Her fingers on the railing move — thumb and forefinger pressing together, ghostly echo of Lin's pruning gesture. Bamboo shadow stripes across her face.",
      "Her eyes are wet, though she is not crying. The corner of her mouth lifts — a micro-smile. Her fingers move unconsciously — thumb and forefinger pressing together.",
      "loc_001_mei_terrace", earc="peak", vflow="weight",
      env=ENV("side_right","soft","warm_golden","setting_sun_through_bamboo","striped_bamboo_shadows_on_face",particles="dust_motes",materials=["carved wood railing","blue silk","jade comb"],fg=["Mei's fingers on railing"],mg="Mei's face in golden light",bg="silk curtains"),
      comp=COMP("extreme_close_up","eye_level","85mm T1.8","subtle_drift"),
      casts=[CS("cast_001_mei","f_005",action="watching_lin_fingers_mirroring",posture="sitting",facing="profile_left",spatial="center_frame",eyes="downward",emotion="tender_yearning_unconscious_devotion",intensity=0.8,hair="pinned_elaborate")]),

    F("f_006", "scene_01", 6, "F01",
      "Light shifts to deeper amber. Mei's softness contracts — jaw sets with the stillness of an irreversible decision. She rises in a single fluid motion, silk whispering against bamboo. Camera follows through screen doors into the chamber — lamplight catching mahogany and silk screen painted with cranes.",
      "Then something shifts behind her eyes. Her jaw sets. Mei rises from the railing in a single fluid motion.",
      "loc_001_mei_terrace", earc="rising", vflow="action",
      env=ENV("side_right","soft","amber_transitioning","setting_sun_deepening","longer_shadows",motion="silk_curtains_parting",materials=["blue silk","bamboo mat","screen doors","mahogany"],fg=["silk curtains parting"],mg="Mei's silhouette through doors",bg="chamber interior"),
      comp=COMP("medium_shot","eye_level","50mm T2.0","tracking_follow"),
      casts=[CS("cast_001_mei","f_006",action="rising_moving_to_chamber",posture="standing",facing="away_from_camera",spatial="center_moving",eyes="forward",emotion="steely_resolve",intensity=0.7,hair="pinned_elaborate")]),

    F("f_007", "scene_01", 7, "F11",
      "Amber lamplight on dark wood as Mei kneels at writing table. Grinds ink — stone against stone, rhythmic. Black ink pools glossy. She writes in precise vertical strokes. Camera on her hand: 'I have seen you every day...' Each stroke a commitment.",
      "She moves to her writing table. Mei kneels. She grinds the ink. The sound is deliberate.",
      "loc_002_mei_chamber", chain=False, earc="rising", vflow="action",
      env=ENV("side_left","soft","warm_amber","oil_lamp_on_table","soft_pools_on_dark_wood",particles="incense_smoke_wisps",motion="candle_flicker",temp_feel="warm_enclosed",materials=["dark polished wood","porcelain inkstone","bamboo brush","rice paper","black ink"],fg=["Mei's hand with brush"],mg="writing table worn smooth",bg="silk screen with cranes"),
      comp=COMP("medium_close_up","slight_high","50mm T2.0","push_into_detail","prop_interaction"),
      casts=[CS("cast_001_mei","f_007",action="writing_letter",posture="kneeling",facing="downward_at_paper",spatial="center_frame",eyes="at_paper",emotion="deliberate_commitment",intensity=0.7,hair="pinned_elaborate",held=["prop_007_writing_implements"],inter=["prop_002_letter","prop_007_writing_implements"])],
      props=[PS("prop_002_letter","f_007",cond="being_written",spatial="on_writing_table",role="active_focal"), PS("prop_007_writing_implements","f_007",cond="in_use",holder="cast_001_mei",spatial="in_hand",role="active_held")]),

    F("f_008", "scene_01", 8, "F04",
      "Red wax catches lamplight as Mei folds the paper — once, twice, three times — seals with red wax. She turns to speak over her shoulder. The Servant Girl stands in the doorway — slight, grey cotton, silent as shadow.",
      "She seals it with a drop of red wax. The Servant Girl stands just inside the doorway.",
      "loc_002_mei_chamber", is_dlg=True, earc="rising", vflow="dialogue",
      env=ENV("side_left","soft","warm_amber","oil_lamp_and_candle","soft_pools",particles="incense_smoke",materials=["rice paper","red wax","candle","dark wood"],fg=["sealed letter","red wax"],mg="writing table",bg="Servant Girl in doorway"),
      comp=COMP("medium_close_up","eye_level","85mm T1.8","subtle_drift"),
      casts=[CS("cast_001_mei","f_008",action="sealing_letter_turning_to_speak",posture="kneeling",facing="turning_over_shoulder",spatial="center_frame",eyes="at_servant_girl",emotion="quiet_urgency",intensity=0.6,hair="pinned_elaborate",held=["prop_002_letter"],inter=["prop_002_letter"]),
             CS("cast_004_servant_girl","f_008",role="background",action="standing_waiting",posture="standing",facing="toward_mei",spatial="background_right",eyes="at_mei",emotion="attentive_loyalty",intensity=0.5)],
      props=[PS("prop_002_letter","f_008",cond="sealed_with_red_wax",holder="cast_001_mei",spatial="in_hand",role="active_focal")],
      dlgs=[DL("d_001","scene_01",1,"Mei","cast_001_mei","[whispered, intimate | ENV: indoor, intimate, quiet] Take this to the florist on the corner. Tell him not to open it until the lanterns are lit.","Take this to the florist on the corner. Tell him not to open it until the lanterns are lit.","whispered, intimate","indoor, intimate, quiet","indoor","intimate","quiet")]),

    F("f_009", "scene_01", 9, "F10",
      "Servant Girl takes letter with both hands, bows deeply. Their eyes meet: loyalty made visible. She slips through corridor, bare feet silent on wood. Camera holds on empty doorway.",
      "She steps forward, takes the letter with both hands, and bows. Then she turns and slips out.",
      "loc_002_mei_chamber", earc="falling", vflow="action",
      env=ENV("side_left","soft","warm_amber","oil_lamp","corridor_shadows",materials=["wooden floor","grey cotton"],fg=["Servant Girl bowing"],mg="doorway frame",bg="corridor receding"),
      comp=COMP("medium_shot","eye_level","50mm T2.8","static_then_hold"),
      casts=[CS("cast_004_servant_girl","f_009",action="bowing_taking_letter_departing",posture="standing",facing="away_departing",spatial="center_moving_away",eyes="forward",emotion="determined_loyalty",intensity=0.6,held=["prop_002_letter"],inter=["prop_002_letter"]),
             CS("cast_001_mei","f_009",role="background",action="watching_servant_depart",posture="kneeling",facing="toward_doorway",spatial="background_left",eyes="at_servant",emotion="anxious_hope",intensity=0.5,hair="pinned_elaborate")],
      props=[PS("prop_002_letter","f_009",cond="sealed",holder="cast_004_servant_girl",spatial="in_hand",role="transferred")]),

    F("f_010", "scene_01", 10, "F11",
      "Mei kneels before carved vanity — lacquered, cracked, beautiful. Fingers find hidden compartment. Cloth pouch slides out — heavy, coins clinking. She holds it in both hands, thumbs pressing into fabric. Years of work cupped in her palms.",
      "She kneels before the vanity and reaches beneath. A small cloth pouch slides out — heavy.",
      "loc_002_mei_chamber", earc="rising", vflow="weight",
      env=ENV("side_left","soft","warm_amber","oil_lamp","deep_pools_under_vanity",materials=["lacquered wood vanity","cloth pouch","metal coins"],fg=["coin pouch in hands"],mg="carved vanity",bg="chamber wall"),
      comp=COMP("medium_close_up","slight_high","50mm T2.0","push_into_detail","prop_interaction"),
      casts=[CS("cast_001_mei","f_010",action="retrieving_coin_pouch",posture="kneeling",facing="toward_vanity",spatial="center_frame",eyes="at_pouch",emotion="solemn_weight_of_years",intensity=0.7,hair="pinned_elaborate",held=["prop_001_coin_pouch"],inter=["prop_001_coin_pouch"])],
      props=[PS("prop_001_coin_pouch","f_010",holder="cast_001_mei",spatial="in_hands",role="introduced")],
      dlgs=[DL("d_002","scene_01",2,"Mei","cast_001_mei","[internal, barely voiced | ENV: indoor, intimate, whisper] One game. That is all I need.","One game. That is all I need.","internal, barely voiced","indoor, intimate, whisper","indoor","intimate","whisper")]),

    F("f_011", "scene_01", 11, "F11",
      "Mahogany table at center — lotus-stem legs. Mei places Go board precisely: thick wooden slab, grid burned in. Black and white stone bowls at north and south. Hands smooth bamboo mat beneath — automatic habit of immaculate presentation.",
      "She retrieves the Go board — a thick wooden slab, its grid of lines burned into the surface.",
      "loc_002_mei_chamber", earc="rising", vflow="action",
      env=ENV("ambient","soft","warm_amber","oil_lamps_at_corners","soft_shadows_on_mahogany",particles="incense_wisps",materials=["mahogany table","wooden Go board","polished stones","bamboo mat"],fg=["Go board on table"],mg="mahogany table with lotus legs",bg="silk screen, shelf"),
      comp=COMP("medium_shot","slight_high","50mm T2.0","push_into_detail","prop_interaction"),
      casts=[CS("cast_001_mei","f_011",action="placing_go_board",posture="kneeling",facing="toward_table",spatial="center_frame",eyes="at_board",emotion="focused_preparation",intensity=0.6,hair="pinned_elaborate",inter=["prop_003_go_board"])],
      props=[PS("prop_003_go_board","f_011",spatial="on_table_center",role="introduced"), PS("prop_001_coin_pouch","f_011",spatial="beside_table_edge")]),

    F("f_012", "scene_01", 12, "F18",
      "Mei kneels at south edge, framed by silk screen, lantern catching jade comb. Lifts black stone between fingers — proper grip. Holds it suspended above the board. Then places it at center intersection. CLICK. Clean sound cuts silence like blade through silk. The stone sits alone on the vast grid — deliberate, irreversible.",
      "She holds it above the board for a long moment. Then she places it at the center intersection. Click.",
      "loc_002_mei_chamber", earc="peak", vflow="weight",
      env=ENV("side_right","soft","warm_amber","oil_lamp_and_terrace_light","deep_shadows_beyond_lamplight",particles="dust_motes_in_lamplight",materials=["polished black stone","wooden Go board","silk screen"],fg=["black stone between fingers"],mg="Go board empty grid",bg="silk screen with cranes"),
      comp=COMP("close_up_to_medium","eye_level","50mm T2.0","slow_push"),
      casts=[CS("cast_001_mei","f_012",action="placing_first_stone_at_center",posture="kneeling",facing="toward_board",spatial="center_south",eyes="at_board_center",emotion="absolute_commitment",intensity=0.9,hair="pinned_elaborate",inter=["prop_003_go_board"])],
      props=[PS("prop_003_go_board","f_012",cond="single_black_stone_at_center",spatial="on_table_center",role="active_focal")]),

    F("f_013", "scene_01", 13, "F07",
      "Camera pulls back — past Mei kneeling, past Go board with single stone, past coin pouch, through screen doors to terrace. Silk curtains lift. Last light bleeds gold to amber to deep blue. Below, Lin's lantern flickers to life. He does not look up.",
      "The camera pulls back slowly. Below, in the flower shop, a lantern flickers to life. He does not look up.",
      "loc_001_mei_terrace", chain=False, earc="falling", vflow="establishment",
      env=ENV("ambient","soft","amber_to_blue_transition","last_daylight_plus_first_lanterns","deepening_dusk_shadows",particles="dust_motes_fading",motion="silk_curtains_lifting",temp_feel="cooling_evening",materials=["silk curtains","railing","mahogany table","Go board"],fg=["Mei kneeling","Go board","coin pouch"],mg="terrace in dusk light",bg="flower shop lantern flickering below"),
      comp=COMP("wide_pullback","eye_level","24mm T5.6","slow_pullback","environment"),
      casts=[CS("cast_001_mei","f_013",action="kneeling_waiting_alone",posture="kneeling",facing="toward_board",spatial="center_receding",eyes="at_board",emotion="calm_before_storm",intensity=0.6,hair="pinned_elaborate"),
             CS("cast_003_lin","f_013",role="background",action="closing_shop_below",posture="standing",facing="away",spatial="deep_background_below",eyes="at_flowers",emotion="content_absorbed",intensity=0.3)],
      props=[PS("prop_003_go_board","f_013",cond="single_black_stone_at_center"), PS("prop_001_coin_pouch","f_013",spatial="beside_table_edge")]),

    # ═════════ SCENE 2 FRAMES ═════════

    F("f_014", "scene_02", 14, "F07",
      "Chamber transformed with the hour. Oil lamps burn at four corners, steady flames behind glass throwing warm honeyed light. Shadows pool in silk screen folds. Go board centered, single black stone holding. Tea service on lacquered tray — clay teapot, two cups, steam threading upward.",
      "Oil lamps burn at the four corners, throwing warm, honeyed light across polished wood surfaces.",
      "loc_002_mei_chamber", chain=False, earc="rising", vflow="establishment",
      env=ENV("ambient","flickering","warm_honey","oil_lamps_at_four_corners","deep_pools_in_silk_folds",particles="steam_from_teapot",motion="flame_flicker_behind_glass",materials=["polished mahogany","glass lamp screens","silk screen","clay teapot","lacquered tray"],fg=["tea service"],mg="Go board with stone",bg="silk screen, lamps at corners"),
      comp=COMP("wide","eye_level","24mm T5.6","slow_pan","environment"),
      props=[PS("prop_003_go_board","f_014",cond="single_black_stone_at_center"), PS("prop_006_tea_service","f_014",spatial="on_tray_left",role="introduced"), PS("prop_001_coin_pouch","f_014",spatial="beside_mei")]),

    F("f_015", "scene_02", 15, "F01",
      "Warm honeyed lamplight catches blue silk pooling on bamboo mat. Mei kneels — spine straight, hands on thighs, chin lifted. Jade comb catches light. Blue ribbon threaded through hair. She is composed, ready. Beneath: her heart pounds.",
      "Mei kneels at the south side of the table, her posture exact.",
      "loc_002_mei_chamber", earc="rising", vflow="weight",
      env=ENV("side_left","soft","warm_honey","oil_lamps","soft_on_blue_silk",particles="steam_wisps",materials=["blue silk","bamboo mat","jade comb"],fg=["Mei's silk pooling"],mg="Mei kneeling composed",bg="Go board and table"),
      comp=COMP("medium_close_up","eye_level","75mm T2.0"),
      casts=[CS("cast_001_mei","f_015",action="kneeling_composed_waiting",posture="kneeling",facing="toward_camera_slightly_lifted",spatial="center_frame",eyes="forward_level",emotion="composed_intensity_masking_fear",intensity=0.7,hair="pinned_elaborate")]),

    F("f_016", "scene_02", 16, "F10",
      "Heavy footsteps on floorboards. Min Zhu ducks through doorway, straightens to full height. Broad-shouldered, plum silk with gold thread, silver-streaked beard. Merchant's eyes sweep the room and land on the Go board. Eyebrows rise. A slow genuine smile.",
      "Min Zhu ducks through the doorway, one hand steadying the frame, and straightens to his full height.",
      "loc_002_mei_chamber", earc="rising", vflow="action", is_dlg=True,
      env=ENV("side_right","flickering","warm_honey","oil_lamps","min_zhu_shadow_cast_large",particles="steam_from_tea",motion="flames_flicker_from_draft",materials=["plum silk","gold thread","wooden doorframe"],fg=["Min Zhu filling doorway"],mg="chamber with Go board",bg="corridor shadows"),
      comp=COMP("medium_shot","slight_low","35mm T3.2"),
      casts=[CS("cast_002_min_zhu","f_016",action="entering_ducking_through_doorway",posture="standing",facing="toward_camera",spatial="foreground_center",eyes="sweeping_room_landing_on_board",emotion="amused_intrigued",intensity=0.5),
             CS("cast_001_mei","f_016",role="background",action="kneeling_at_table",posture="kneeling",facing="toward_min_zhu",spatial="background_center",eyes="at_min_zhu",emotion="composed_intensity",intensity=0.6,hair="pinned_elaborate")],
      dlgs=[DL("d_003","scene_02",3,"Min Zhu","cast_002_min_zhu","[amused, intrigued | ENV: indoor, medium, normal] You play Go?","You play Go?","amused, intrigued","indoor, medium, normal","indoor","medium","normal")]),

    F("f_017", "scene_02", 17, "F02",
      "Mei bows deeply — forehead nearly touching mat. Rises: gracious, warm, impenetrable. Gestures to cushion at north. Min Zhu crosses with easy confidence, sits cross-legged, studies the board and the single black stone.",
      "Mei bows from her kneeling position — a deep, formal bow. She indicates the cushion.",
      "loc_002_mei_chamber", is_dlg=True, earc="static", vflow="dialogue",
      env=ENV("ambient","soft","warm_honey","oil_lamps","two_shadows_crossing",particles="steam_wisps",materials=["bamboo mat","mahogany table","cushion"],fg=["Go board between them"],mg="two figures at table",bg="silk screen, lamps"),
      comp=COMP("medium_two_shot","eye_level","50mm T2.8"),
      casts=[CS("cast_001_mei","f_017",action="bowing_then_gesturing",posture="kneeling",facing="toward_min_zhu",spatial="south_of_table",eyes="at_min_zhu",emotion="composed_mask",intensity=0.6,hair="pinned_elaborate"),
             CS("cast_002_min_zhu","f_017",action="crossing_room_sitting",posture="sitting",facing="toward_mei",spatial="north_of_table",eyes="at_board_then_mei",emotion="confident_amused",intensity=0.5)],
      dlgs=[DL("d_004","scene_02",4,"Mei","cast_001_mei","[formal, measured | ENV: indoor, close, quiet] Please. Sit.","Please. Sit.","formal, measured","indoor, close, quiet","indoor","close","quiet")]),

    F("f_018", "scene_02", 18, "F05",
      "Over Min Zhu's shoulder: Mei lifts the coin pouch. Places it on the table deliberately — coins shift with muffled clink. Her eyes hold his, steady and direct, across the board.",
      "Mei reaches beside her and lifts the coin pouch. She places it on the table between them — deliberately.",
      "loc_002_mei_chamber", is_dlg=True, earc="rising", vflow="dialogue",
      env=ENV("ambient","soft","warm_honey","oil_lamps","soft_on_table",materials=["cloth pouch","mahogany","Go board"],fg=["Min Zhu's shoulder"],mg="coin pouch on table",bg="Mei's face steady"),
      comp=COMP("over_shoulder","eye_level","65mm T2.5"),
      casts=[CS("cast_001_mei","f_018",action="placing_coin_pouch",posture="kneeling",facing="toward_min_zhu",spatial="background_center",eyes="at_min_zhu_direct",emotion="controlled_steel",intensity=0.8,hair="pinned_elaborate",inter=["prop_001_coin_pouch"]),
             CS("cast_002_min_zhu","f_018",role="partial",action="watching_pouch",posture="sitting",facing="toward_mei",spatial="foreground_left",eyes="at_pouch",emotion="intrigued",intensity=0.6)],
      props=[PS("prop_001_coin_pouch","f_018",spatial="on_table_between_players",role="active_focal")],
      dlgs=[DL("d_005","scene_02",5,"Mei","cast_001_mei","[steady, direct | ENV: indoor, close, normal] I have saved everything I have earned. If I defeat you, you match my sum and I purchase my contract. If you win, I am yours at half the price.","I have saved everything I have earned. If I defeat you, you match my sum and I purchase my contract. If you win, I am yours at half the price.","steady, direct","indoor, close, normal","indoor","close","normal")]),

    F("f_019", "scene_02", 19, "F04",
      "ECU: Min Zhu's thick fingers reach for the pouch. Bounces it in palm — eyebrows rise higher. Thumb rubs lower lip. Merchant's calculus visible. Then: broad smile, slapping knee.",
      "His hand reaches out — slowly — and picks it up. He bounces it once, feeling the weight.",
      "loc_002_mei_chamber", is_dlg=True, earc="rising", vflow="dialogue",
      env=ENV("side_left","soft","warm_honey","oil_lamps","shadows_on_thick_fingers",materials=["cloth pouch","plum silk","gold thread"],fg=["coin pouch in palm"],mg="Min Zhu's face calculating",bg="blurred board"),
      comp=COMP("extreme_close_up","eye_level","85mm T1.8","subtle_drift"),
      casts=[CS("cast_002_min_zhu","f_019",action="weighing_pouch_considering",posture="sitting",facing="toward_camera",spatial="center_frame",eyes="at_pouch_then_mei",emotion="merchant_calculus_then_excitement",intensity=0.7,held=["prop_001_coin_pouch"],inter=["prop_001_coin_pouch"])],
      props=[PS("prop_001_coin_pouch","f_019",holder="cast_002_min_zhu",spatial="in_palm",role="active_held")],
      dlgs=[DL("d_006","scene_02",6,"Min Zhu","cast_002_min_zhu","[broad smile, slapping knee | ENV: indoor, close, normal] You have a gambling spirit, Mei. I accept.","You have a gambling spirit, Mei. I accept.","broad smile, slapping knee","indoor, close, normal","indoor","close","normal")]),

    F("f_020", "scene_02", 20, "F08",
      "TOP-DOWN: board fills frame. Hands enter from opposite edges. Black. White. Click. Click. Stones accumulate in corners, then edges. Time compresses. Two people who understand the language.",
      "The camera rises to a TOP-DOWN SHOT — the board filling the frame. Click. Click.",
      "loc_002_mei_chamber", earc="rising", vflow="action",
      env=ENV("top","soft","warm_honey","oil_lamps_reflecting","hands_casting_shadows_on_board",materials=["wooden Go board","polished stones","wooden bowls"],fg=["board grid filling"],mg="hands from opposite sides",bg="table edges"),
      comp=COMP("top_down","birds_eye","35mm T4.0","static_top_down","prop_interaction"),
      casts=[CS("cast_001_mei","f_020",role="partial",action="playing_black_stones",posture="kneeling",spatial="south_edge_hands_only",eyes="at_board",emotion="focused_defensive",intensity=0.7,hair="pinned_elaborate",inter=["prop_003_go_board"]),
             CS("cast_002_min_zhu","f_020",role="partial",action="playing_white_aggressive",posture="sitting",spatial="north_edge_hands_only",eyes="at_board",emotion="confident_aggressive",intensity=0.7,inter=["prop_003_go_board"])],
      props=[PS("prop_003_go_board","f_020",cond="game_in_progress",role="active_focal")]),

    F("f_021", "scene_02", 21, "F01",
      "Close on board: white stones commanding upper quadrants, black clustering defensively. Mei's face — jaw tight, eyes scanning, calculating. Her hand hovers over stones, touches one, does not pick up. Eyes drift to tea service.",
      "Mei's black stones cluster in defensive pockets — alive, but shrinking. A tightness at her jaw.",
      "loc_002_mei_chamber", earc="peak", vflow="weight",
      env=ENV("side_left","flickering","warm_honey","oil_lamps","tense_shadows_on_face",particles="steam_from_tea",materials=["polished stones","wooden board","clay teapot"],fg=["Mei's hand hovering"],mg="Mei's tight face",bg="dominant white formation"),
      comp=COMP("close_up","eye_level","75mm T2.0","subtle_drift"),
      casts=[CS("cast_001_mei","f_021",action="hesitating_eyes_drift_to_tea",posture="kneeling",facing="toward_board_then_tea",spatial="center_frame",eyes="scanning_board_then_tea",emotion="controlled_desperation",intensity=0.85,hair="pinned_elaborate")],
      props=[PS("prop_003_go_board","f_021",cond="mid_game_mei_losing",role="active_focal")]),

    F("f_022", "scene_02", 22, "F10",
      "Mei rises — fluid, unhurried. Kimono whispers against mat. She lifts the clay teapot, moves around the table — each step placed with deliberation. Min Zhu watches, stone poised, brow furrowing.",
      "Mei rises. The motion is fluid. She unfolds from her kneeling position and stands.",
      "loc_002_mei_chamber", is_dlg=True, earc="rising", vflow="action",
      env=ENV("ambient","soft","warm_honey","oil_lamps","mei_shadow_moves",particles="steam",motion="silk_whispering",materials=["blue silk","bamboo mat","clay teapot"],fg=["Mei rising, teapot in hand"],mg="Go board and Min Zhu watching",bg="silk screen"),
      comp=COMP("medium_shot","eye_level","50mm T2.0","tracking_follow"),
      casts=[CS("cast_001_mei","f_022",action="rising_lifting_teapot",posture="standing",facing="away_moving_around_table",spatial="center_moving",eyes="forward_deliberate",emotion="calculated_seduction",intensity=0.8,hair="pinned_elaborate",held=["prop_006_tea_service"],inter=["prop_006_tea_service"]),
             CS("cast_002_min_zhu","f_022",role="object",action="watching_mei_rise",posture="sitting",facing="following_with_eyes",spatial="north_of_table",eyes="tracking_mei",emotion="curious_confused",intensity=0.5)],
      props=[PS("prop_006_tea_service","f_022",cond="in_use",holder="cast_001_mei",spatial="in_hand",role="active_held")],
      dlgs=[DL("d_007","scene_02",7,"Mei","cast_001_mei","[low, warm, murmur | ENV: indoor, intimate, quiet] You must be tired from the evening. Let me pour you something warm.","You must be tired from the evening. Let me pour you something warm.","low, warm, almost a murmur","indoor, intimate, quiet","indoor","intimate","quiet")]),

    F("f_023", "scene_02", 23, "F18",
      "LOW ANGLE from Min Zhu's POV: Mei behind him, framed by lamplight. She leans over his shoulder, pours tea — amber stream, intimate sound near his ear. Her left hand finds the blue ribbon. Pulls slowly. Hair unravels — cascades in stages, dark curtain swinging close to his face. A strand brushes his cheek. Jasmine. Warm skin.",
      "Her fingers find the blue ribbon. She pulls — slowly. Her hair unravels. It cascades. Her scent crosses him. Jasmine.",
      "loc_002_mei_chamber", earc="peak", vflow="weight",
      env=ENV("back","soft","warm_golden","oil_lamps_behind_rim_light","rim_light_on_hair",particles="jasmine_scent_implied",motion="hair_cascading",temp_feel="warm_intimate",materials=["blue silk ribbon","dark hair","clay teapot","amber tea"],fg=["Min Zhu's shoulder","tea cup"],mg="hair cascading, ribbon sliding",bg="lamplight golden rim"),
      comp=COMP("close_up","low_angle_from_below","50mm T2.0","slow_push"),
      casts=[CS("cast_001_mei","f_023",action="pouring_tea_pulling_ribbon_hair_cascading",posture="standing",facing="leaning_over_shoulder",spatial="behind_above_min_zhu",eyes="downward_at_cup",emotion="controlled_seduction_weaponized_beauty",intensity=0.9,hair="falling_loose_cascading",held=["prop_006_tea_service"],inter=["prop_004_blue_ribbon","prop_006_tea_service"]),
             CS("cast_002_min_zhu","f_023",role="object",action="receiving_tea_scent_crossing",posture="sitting",facing="forward_frozen",spatial="center_seated",eyes="forward_unfocused",emotion="arousal_senses_overwhelmed",intensity=0.8)],
      props=[PS("prop_004_blue_ribbon","f_023",cond="removed_from_hair",spatial="falling_aside",role="active_focal"), PS("prop_005_jade_comb","f_023",cond="dislodged",spatial="loose_in_hair",vis="partially_hidden"), PS("prop_006_tea_service","f_023",cond="pouring",holder="cast_001_mei",spatial="in_hand_pouring",role="active_held")]),

    F("f_024", "scene_02", 24, "F02",
      "Mei's body presses against his shoulder — held one beat longer than necessary. Then withdraws. Returns to seat. Kneels. Hair now loose around shoulders. Reaches for black stone. Plays.",
      "She leans further forward. The contact is measured, unhurried, held one beat longer. Then she withdraws.",
      "loc_002_mei_chamber", earc="falling", vflow="action",
      env=ENV("ambient","soft","warm_honey","oil_lamps","intermingling_shadows",particles="jasmine_lingering",materials=["blue silk","dark hair","bamboo mat"],fg=["Mei's hand reaching for stone"],mg="two figures at table",bg="silk screen"),
      comp=COMP("medium_two_shot","eye_level","50mm T2.8"),
      casts=[CS("cast_001_mei","f_024",action="returning_to_seat_playing_stone",posture="kneeling",facing="toward_board",spatial="south_of_table",eyes="at_board",emotion="calculated_composure_restored",intensity=0.7,hair="loose_around_shoulders",inter=["prop_003_go_board"]),
             CS("cast_002_min_zhu","f_024",role="object",action="sitting_dazed",posture="sitting",facing="forward",spatial="north_of_table",eyes="unfocused",emotion="intoxicated_disoriented",intensity=0.8)]),

    F("f_025", "scene_02", 25, "F13",
      "FANTASY — Min Zhu's perspective. Warm haze at edges. Color deepens to red. He imagines hands on her shoulders, blue kimono parting, her on red silken bedding, hair like ink on crimson.",
      "The warm haze begins at the edges of the frame. The lamplight turns golden, then amber, then the deep red of silk bedding.",
      "loc_002_mei_chamber", earc="peak", vflow="weight",
      env=ENV("ambient","soft","deep_red_golden","fantasy_warmth","soft_diffused_dreamlike",particles="warm_haze",motion="slow_motion_dreamlike",temp_feel="warm_intoxicating",materials=["red silk bedding","blue kimono","dark hair on crimson"],fg=["imagined hands"],mg="Mei imagined on red bedding",bg="deep red haze"),
      comp=COMP("close_up","eye_level","85mm T1.4","dreamlike_drift"),
      casts=[CS("cast_001_mei","f_025",role="object",action="imagined_on_red_silk",posture="lying",facing="upward",spatial="center_frame",eyes="half_closed",emotion="fantasy_projection",intensity=0.9,hair="spread_on_pillow"),
             CS("cast_002_min_zhu","f_025",action="fantasizing",posture="sitting",facing="forward_seeing_fantasy",spatial="pov_perspective",eyes="at_fantasy",emotion="lust_consuming",intensity=0.95)]),

    F("f_026", "scene_02", 26, "F18",
      "CLICK. Sharp, absolute — black stone on wood with the finality of a door shut. Fantasy shatters. Color snaps to warm yellow. Sound rushes in. Min Zhu blinks. Mei's stone cuts his largest formation in two.",
      "CLICK. The sound is sharp, clean, and absolute. The fantasy shatters. Color snaps back.",
      "loc_002_mei_chamber", earc="peak", vflow="action",
      env=ENV("ambient","flickering","warm_yellow_snap_back","oil_lamps","sharp_shadows_return",materials=["black stone","wooden board"],fg=["decisive stone on board"],mg="board showing fatal cut",bg="Min Zhu's face in shock"),
      comp=COMP("close_up","slight_high","50mm T2.0","sharp_cut_static","prop_then_character"),
      casts=[CS("cast_001_mei","f_026",action="placing_decisive_stone",posture="kneeling",facing="toward_board",spatial="south_of_table",eyes="at_board_steady",emotion="ice_cold_precision",intensity=0.9,hair="loose_around_shoulders",inter=["prop_003_go_board"]),
             CS("cast_002_min_zhu","f_026",role="object",action="blinking_seeing_disaster",posture="sitting",facing="toward_board",spatial="north_of_table",eyes="tracing_board",emotion="shock_dawning_horror",intensity=0.9)],
      props=[PS("prop_003_go_board","f_026",cond="decisive_stone_white_formation_cut",role="active_focal")]),

    F("f_027", "scene_02", 27, "F04",
      "ECU: Min Zhu's face. Defeat and recognition. He sets stones down. Hands flatten on table. Does not look up. When he does — defeat mixed with grudging admiration.",
      "His hands flatten on the table. His expression is complex — defeat, but recognition.",
      "loc_002_mei_chamber", is_dlg=True, earc="release", vflow="reaction",
      env=ENV("side_left","flickering","warm_honey","oil_lamps","deep_shadows_on_face",materials=["mahogany","Go stones","plum silk"],fg=["hands flat on table"],mg="Go board final constellation",bg="blurred lamplight"),
      comp=COMP("extreme_close_up","eye_level","85mm T1.8"),
      casts=[CS("cast_002_min_zhu","f_027",action="conceding_hands_flat",posture="sitting",facing="downward_then_up",spatial="center_frame",eyes="at_board_then_mei",emotion="defeat_with_recognition",intensity=0.8)],
      props=[PS("prop_003_go_board","f_027",cond="game_complete")],
      dlgs=[DL("d_008","scene_02",8,"Min Zhu","cast_002_min_zhu","[dry, grudging admiration | ENV: indoor, close, quiet] You play more than one game at once, Mei.","You play more than one game at once, Mei.","dry, grudging admiration","indoor, close, quiet","indoor","close","quiet")]),

    F("f_028", "scene_02", 28, "F11",
      "Close on Mei's hand sliding coin pouch across polished mahogany toward Min Zhu — soft scraping sound of everything she has. Pull to MCU: her face steady, controlled.",
      "Her hand reaches for the coin pouch and slides it across the polished table toward him.",
      "loc_002_mei_chamber", is_dlg=True, earc="release", vflow="action",
      env=ENV("side_left","soft","warm_honey","oil_lamps","soft_on_table",materials=["cloth pouch","polished mahogany"],fg=["pouch sliding"],mg="Mei's hand",bg="Mei's face unwavering"),
      comp=COMP("close_up_to_mcu","eye_level","50mm T2.0","push_into_detail"),
      casts=[CS("cast_001_mei","f_028",action="sliding_pouch_across_table",posture="kneeling",facing="toward_min_zhu",spatial="south_of_table",eyes="at_min_zhu_unwavering",emotion="controlled_steady",intensity=0.7,hair="loose_around_shoulders",inter=["prop_001_coin_pouch"])],
      props=[PS("prop_001_coin_pouch","f_028",spatial="sliding_across_table",role="transferred")],
      dlgs=[DL("d_009","scene_02",9,"Mei","cast_001_mei","[steady, controlled | ENV: indoor, close, quiet] Our agreement, Master Min Zhu.","Our agreement, Master Min Zhu.","steady, controlled","indoor, close, quiet","indoor","close","quiet")]),

    F("f_029", "scene_02", 29, "F06",
      "Wide from Mei's POV: Min Zhu takes pouch, stands heavy. Bows — player to player. Walks to door, footsteps slower. Pauses at threshold, hand on frame. Does not look back.",
      "Min Zhu takes the pouch. He stands. He bows — one player to another. He turns and walks to the door.",
      "loc_002_mei_chamber", is_dlg=True, earc="falling", vflow="action",
      env=ENV("side_right","flickering","warm_honey","oil_lamps","retreating_shadow",materials=["plum silk","wooden doorframe"],fg=["Mei kneeling"],mg="Min Zhu bowing and walking",bg="doorway and corridor"),
      comp=COMP("wide","eye_level","40mm T3.2"),
      casts=[CS("cast_002_min_zhu","f_029",action="taking_pouch_bowing_leaving",posture="standing",facing="away_toward_door",spatial="center_to_doorway",eyes="at_mei_then_away",emotion="stung_but_honorable",intensity=0.6,held=["prop_001_coin_pouch"]),
             CS("cast_001_mei","f_029",role="background",action="kneeling_watching",posture="kneeling",facing="toward_min_zhu",spatial="south_foreground",eyes="at_min_zhu",emotion="composure_holding",intensity=0.5,hair="loose_around_shoulders")],
      props=[PS("prop_001_coin_pouch","f_029",holder="cast_002_min_zhu",spatial="in_hand",role="active_held")],
      dlgs=[DL("d_010","scene_02",10,"Min Zhu","cast_002_min_zhu","[over shoulder, almost to himself | ENV: indoor, far, quiet] She would have been worth twice the price.","She would have been worth twice the price.","over shoulder, almost to himself","indoor, far, quiet","indoor","far","quiet")]),

    F("f_030", "scene_02", 30, "F01",
      "Close-up, steady. Mei's face. Three seconds stillness. Lamplight flickers. Then composure breaks — it folds. Shoulders drop. A nameless sound. Hands grip table edge, knuckles white. Fine continuous tremor wrists to shoulders. She is free.",
      "Then her composure breaks. It folds. Her hands grip the edge of the table. Her knuckles whiten.",
      "loc_002_mei_chamber", earc="release", vflow="weight",
      env=ENV("side_left","flickering","warm_honey","oil_lamps","shadow_on_silk_screen",materials=["mahogany table edge","blue silk"],fg=["whitening knuckles on table"],mg="Mei's face breaking",bg="silk screen, shadows"),
      comp=COMP("close_up","eye_level","75mm T2.0","static_holding"),
      casts=[CS("cast_001_mei","f_030",action="composure_breaking_gripping_trembling",posture="kneeling",facing="downward",spatial="center_frame",eyes="closed_then_swimming",emotion="overwhelming_relief_terror_joy",intensity=1.0,hair="loose_around_shoulders")]),

    F("f_031", "scene_02", 31, "F18",
      "Mei presses forehead to table edge — cool wood against fevered skin. One breath. Two. Three. The word arrives as terror: free. The vast open terror of a woman who has stepped off the only ground she has known.",
      "She presses her forehead against the table's edge — the cool wood against her skin.",
      "loc_002_mei_chamber", earc="release", vflow="weight",
      env=ENV("side_left","flickering","warm_honey","oil_lamps","deep_shadows",materials=["mahogany table","skin against wood"],fg=["forehead on wood"],mg="trembling shoulders, loose hair",bg="dark chamber"),
      comp=COMP("close_up","eye_level","50mm T2.0","slow_push"),
      casts=[CS("cast_001_mei","f_031",action="forehead_pressed_to_table",posture="kneeling",facing="downward_on_table",spatial="center_frame",eyes="closed",emotion="raw_freedom_as_terror",intensity=1.0,hair="loose_wild")]),

    F("f_032", "scene_02", 32, "F01",
      "Mei lifts head. Eyes find terrace doors — open, night air moving curtains. Beyond, below in dark, a lantern glows in a flower shop window. Lin. The terror sharpens into purpose.",
      "Then she lifts her head. Her eyes find the terrace doors. Beyond, a lantern glows in a flower shop window. Lin.",
      "loc_002_mei_chamber", earc="rising", vflow="weight",
      env=ENV("side_right","soft","warm_honey_and_cool_blue","oil_lamps_plus_night","split_warm_cool",motion="silk_curtains_slow",temp_feel="cool_breeze",materials=["silk curtains","terrace railing","distant lantern"],fg=["Mei's face lifting"],mg="terrace doors open",bg="distant flower shop lantern"),
      comp=COMP("medium_close_up","eye_level","75mm T2.0"),
      casts=[CS("cast_001_mei","f_032",action="lifting_head_finding_lins_lantern",posture="kneeling",facing="toward_terrace",spatial="center_frame",eyes="toward_distant_lantern",emotion="purpose_crystallizing",intensity=0.9,hair="loose_wild")]),

    F("f_033", "scene_02", 33, "F09",
      "Mei rises — unsteady but holding. Does not fix hair. Does not find shoes. Moves to door, stops, turns back — one last look at Go board with its final constellation. Turns. Walks through. Bare feet silent on corridor wood.",
      "Mei rises. She does not fix her hair. She does not find her shoes. She moves toward the door.",
      "loc_002_mei_chamber", earc="rising", vflow="motion",
      env=ENV("ambient","flickering","warm_honey","oil_lamps","elongated_shadow",materials=["wooden floor","Go board","mahogany"],fg=["bare feet on wood"],mg="Go board, final position",bg="dark corridor ahead"),
      comp=COMP("medium_shot","eye_level","35mm T3.2","tracking"),
      casts=[CS("cast_001_mei","f_033",action="rising_looking_back_leaving_barefoot",posture="standing",facing="away_toward_door",spatial="center_to_exit",eyes="backward_glance_then_forward",emotion="resolute_wild_purpose",intensity=0.8,hair="loose_wild")],
      props=[PS("prop_003_go_board","f_033",cond="game_complete_final_constellation")]),

    # ═════════ SCENE 3 FRAMES ═════════

    F("f_034", "scene_03", 34, "F07",
      "Lin's flower shop at night — door closed, lantern glow from within. Brass-and-glass lantern on worktable: circle of warm gold on scarred wood. Beyond: orchids on shelves, dried lavender, pruning shears. Peonies closed for the night — petals folded like hands in prayer. Orchid catches light, translucent, veined violet.",
      "The shop is closed but not dark. A single lantern throws warm gold across the scarred surface.",
      "loc_003_lin_shop", chain=False, earc="static", vflow="establishment",
      env=ENV("ambient","soft","warm_gold","brass_lantern_on_worktable","circle_of_gold_fading_to_shadow",temp_feel="cool_night_warm_lantern",materials=["scarred wood","brass lantern","glass panes","clay pots","dried lavender","pruning shears"],fg=["lantern on worktable"],mg="orchids on shelves",bg="closed door, peonies folded"),
      comp=COMP("wide","eye_level","24mm T5.6","slow_pan","environment"),
      props=[PS("prop_008_lantern_lin","f_034",cond="lit_steady",spatial="on_worktable")]),

    F("f_035", "scene_03", 35, "F01",
      "Lin at worktable — leather apron removed, cotton shirt soil-stained at cuffs. Scrubbed hands on either side of unfolded paper. The letter. Red wax seal broken, fragments scattered like petals. He picks it up, holds to lantern. Paper glows amber at edges.",
      "Lin sits at the worktable. His hands rest on either side of an unfolded piece of paper. The letter.",
      "loc_003_lin_shop", earc="rising", vflow="weight",
      env=ENV("side_right","soft","warm_gold","brass_lantern","half_face_gold_half_shadow",materials=["scarred wood","rice paper letter","broken red wax","soil-stained cotton"],fg=["letter on table","wax fragments"],mg="Lin in lantern light",bg="dark shop, orchid shadows"),
      comp=COMP("medium_close_up","eye_level","75mm T2.0"),
      casts=[CS("cast_003_lin","f_035",action="holding_letter_to_lantern",posture="sitting",facing="toward_letter",spatial="center_frame",eyes="at_letter",emotion="curious_gentle_uncertain",intensity=0.5,held=["prop_002_letter"],inter=["prop_002_letter"])],
      props=[PS("prop_002_letter","f_035",cond="unfolded_seal_broken",holder="cast_003_lin",spatial="in_hands",role="active_focal")]),

    F("f_036", "scene_03", 36, "F04",
      "ECU: Lin's face — lantern warm on one side, shadow on the other. Voice quiet, careful. 'I have seen you every day... and yet I know you have never seen me.' Brow creases. He looks up — a sentence landing somewhere unexpected.",
      "LIN reads aloud: I have seen you every day...",
      "loc_003_lin_shop", is_dlg=True, earc="rising", vflow="dialogue",
      env=ENV("side_right","soft","warm_gold","brass_lantern","split_light",materials=["rice paper","brass lantern","scarred wood"],fg=["Lin's face in split light"],mg="letter near lantern",bg="dark shop"),
      comp=COMP("extreme_close_up","eye_level","85mm T1.8","subtle_drift"),
      casts=[CS("cast_003_lin","f_036",action="reading_letter_aloud",posture="sitting",facing="toward_letter_then_up",spatial="center_frame",eyes="at_letter_then_up",emotion="quiet_wonder",intensity=0.6,held=["prop_002_letter"],inter=["prop_002_letter"])],
      dlgs=[DL("d_011","scene_03",11,"Lin","cast_003_lin","[quiet, careful | ENV: indoor, intimate, quiet] I have seen you every day... and yet I know you have never seen me.","I have seen you every day... and yet I know you have never seen me.","quiet, careful, reading with uncertainty","indoor, intimate, quiet","indoor","intimate","quiet")]),

    F("f_037", "scene_03", 37, "F13",
      "INTERCUT: Visual echo — Mei behind Min Zhu. Ribbon sliding free. Hair cascading. Tea pouring. Body pressing against shoulder. Scent crossing like a ghost. Lin's voice carries over: 'I have watched you love your flowers...'",
      "INTERCUT: Mei standing behind Min Zhu. The ribbon sliding free. Her hair cascading.",
      "loc_002_mei_chamber", chain=False, is_dlg=True, earc="rising", vflow="weight",
      env=ENV("back","soft","warm_golden","oil_lamps_rim_light","rim_light_on_hair",particles="jasmine_implied",motion="hair_cascading",materials=["blue silk ribbon","dark hair","amber tea"],fg=["Min Zhu's shoulder"],mg="hair cascading, ribbon sliding",bg="warm lamplight"),
      comp=COMP("close_up","low_angle","85mm T1.4","dreamlike_drift"),
      casts=[CS("cast_001_mei","f_037",action="intercut_seduction_echo",posture="standing",facing="leaning_over",spatial="behind_above",eyes="downward",emotion="controlled_seduction_echo",intensity=0.8,hair="cascading_loose"),
             CS("cast_003_lin","f_037",role="referenced",action="voiceover_reading_letter",posture="sitting",facing="at_letter",spatial="off_screen",eyes="at_letter",emotion="growing_wonder",intensity=0.6)],
      dlgs=[DL("d_012","scene_03",12,"Lin","cast_003_lin","[voiceover, warmer | ENV: indoor, intimate, quiet] I have watched you love your flowers in every way, and I have come to know my love through you.","I have watched you love your flowers in every way, and I have come to know my love through you.","voiceover, growing warmer","indoor, intimate, quiet","indoor","intimate","quiet")]),

    F("f_038", "scene_03", 38, "F04",
      "Lin's shop. He reads on, hand gripping table edge. Tremor in voice. Letter lowering as eyes lose focus. 'I do not know what my future brings...'",
      "He reads on. His free hand has drifted to the edge of the table.",
      "loc_003_lin_shop", chain=False, is_dlg=True, earc="rising", vflow="dialogue",
      env=ENV("side_right","soft","warm_gold","brass_lantern","half_face_golden",materials=["scarred wood","rice paper","brass lantern"],fg=["letter in hand","hand gripping table"],mg="Lin's face losing focus",bg="dark shop"),
      comp=COMP("medium_close_up","eye_level","85mm T1.8","subtle_drift"),
      casts=[CS("cast_003_lin","f_038",action="reading_hand_gripping_table",posture="sitting",facing="toward_letter",spatial="center_frame",eyes="at_letter_losing_focus",emotion="deepening_wonder",intensity=0.7,held=["prop_002_letter"],inter=["prop_002_letter"])],
      dlgs=[DL("d_013","scene_03",13,"Lin","cast_003_lin","[tremor in voice | ENV: indoor, intimate, quiet] I do not know what my future brings to me... or if you will ever meet me.","I do not know what my future brings to me... or if you will ever meet me.","tremor in voice","indoor, intimate, quiet","indoor","intimate","quiet")]),

    F("f_039", "scene_03", 39, "F13",
      "INTERCUT: Decisive stone — CLICK. Min Zhu's face cracking. Hands flat. Mei sliding pouch across table. His bow. Door sliding shut.",
      "INTERCUT: The decisive stone. Click. Min Zhu's face transforming. His hands going flat.",
      "loc_002_mei_chamber", chain=False, is_dlg=True, earc="peak", vflow="action",
      env=ENV("ambient","flickering","warm_yellow","oil_lamps","sharp_dramatic",materials=["black stone","wooden board","cloth pouch"],fg=["decisive stone"],mg="Min Zhu's face cracking",bg="chamber lamplight"),
      comp=COMP("close_up","eye_level","50mm T2.0","sharp_cut"),
      casts=[CS("cast_001_mei","f_039",action="intercut_decisive_stone",posture="kneeling",facing="toward_board",spatial="south_of_table",eyes="at_board",emotion="ice_precision_echo",intensity=0.9,hair="loose",inter=["prop_003_go_board"]),
             CS("cast_003_lin","f_039",role="referenced",action="voiceover_reading_letter",posture="sitting",facing="at_letter",spatial="off_screen",eyes="at_letter",emotion="voice_catching",intensity=0.7)],
      dlgs=[DL("d_014","scene_03",14,"Lin","cast_003_lin","[voice catching | ENV: indoor, intimate, quiet] But I cannot wait to have my chance for you to see me.","But I cannot wait to have my chance for you to see me.","voice catching","indoor, intimate, quiet","indoor","intimate","quiet")]),

    F("f_040", "scene_03", 40, "F13",
      "INTERCUT: Mei alone. Composure broken. Forehead on table. Trembling. Then lifting head. Then standing — unsteady, wild, resolute.",
      "Mei alone. Her composure breaking. Forehead pressed to table. The trembling.",
      "loc_002_mei_chamber", chain=False, earc="release", vflow="weight",
      env=ENV("side_left","flickering","warm_honey","oil_lamps","deep_shadows",materials=["mahogany table","blue silk","dark hair"],fg=["Mei's trembling form"],mg="table edge, scattered stones",bg="dark chamber"),
      comp=COMP("medium_close_up","eye_level","75mm T2.0"),
      casts=[CS("cast_001_mei","f_040",action="intercut_trembling_then_standing",posture="kneeling",facing="downward_then_rising",spatial="center_frame",eyes="closed_then_open",emotion="raw_release_then_resolve",intensity=1.0,hair="loose_wild")]),

    F("f_041", "scene_03", 41, "F04",
      "ECU, holding. Lin reads final words — barely a whisper. 'I ask that you accept me... and treat me like your flowers...' He swallows audibly. Voice breaks on: 'From the terrace over your shop — Mei.' Looks up toward ceiling. Lips shape the name silently: Mei.",
      "LIN whispering: I ask that you accept me... From the terrace over your shop — Mei.",
      "loc_003_lin_shop", chain=False, is_dlg=True, earc="peak", vflow="dialogue",
      env=ENV("side_right","soft","warm_gold","brass_lantern","flame_reflected_in_wet_eyes",motion="flame_guttering",materials=["rice paper","brass lantern","scarred wood"],fg=["letter lowering"],mg="Lin's face, moisture in eyes",bg="ceiling above"),
      comp=COMP("extreme_close_up_to_medium","eye_level","85mm T1.8","slow_pullback"),
      casts=[CS("cast_003_lin","f_041",action="reading_final_words_voice_breaking",posture="sitting",facing="at_letter_then_up",spatial="center_frame",eyes="at_letter_then_ceiling",emotion="reverent_stunned_wonder",intensity=0.95,held=["prop_002_letter"],inter=["prop_002_letter"])],
      dlgs=[DL("d_015","scene_03",15,"Lin","cast_003_lin","[whispering, voice breaks | ENV: indoor, intimate, whisper] I ask that you accept me... and treat me like your flowers every day... and teach me how you love. From the terrace over your shop — Mei.","I ask that you accept me... and treat me like your flowers every day... and teach me how you love. From the terrace over your shop — Mei.","whispering, reverent, voice breaks on name","indoor, intimate, whisper","indoor","intimate","whisper")]),

    F("f_042", "scene_03", 42, "F10",
      "Pressed dirt road. Evening. Paper lanterns cast pools of warm orange on packed earth, separated by blue dark. Mei runs — camera tracks waist-height. Barefoot, dust clouds behind like ghosts. Blue kimono flowing, hem darkened. Hair streams wild.",
      "Paper lanterns cast pools of warm orange light. Mei runs. Barefoot. Hair streaming.",
      "loc_004_dirt_road", chain=False, earc="rising", vflow="motion",
      env=ENV("side_raking","dappled","warm_orange_and_cool_blue","paper_lanterns","alternating_light_shadow",particles="dust_clouds",motion="lanterns_swaying",temp_feel="cool_evening",materials=["packed dirt","paper lanterns","wood storefronts"],fg=["bare feet kicking dust"],mg="Mei running, kimono flowing",bg="narrow street with lanterns"),
      comp=COMP("medium_tracking","low_waist_height","28mm T2.8","tracking_alongside"),
      casts=[CS("cast_001_mei","f_042",action="running_barefoot",posture="running",facing="forward",spatial="center_moving",eyes="forward",emotion="reckless_joy_terror_hope",intensity=0.95,hair="streaming_wild",clothing=["blue silk kimono, hem darkened"])]),

    F("f_043", "scene_03", 43, "F01",
      "Camera rises to Mei's face — everything at once. Terror. Joy. Reckless wide-eyed. Lips parted, breath visible in cool air. She passes through lantern light — golden moment — then shadow — then light. Each pool a heartbeat.",
      "Her face is a landscape of everything at once. Terror. Joy.",
      "loc_004_dirt_road", earc="peak", vflow="weight",
      env=ENV("side_raking","dappled","alternating_golden_cool_blue","paper_lanterns","alternating_on_face",particles="visible_breath",temp_feel="cool",materials=["blue silk","dark hair","lantern light"],fg=["Mei's face alternating light"],mg="lantern pools passing",bg="narrow street"),
      comp=COMP("close_up","eye_level_rising","75mm T2.0","tracking"),
      casts=[CS("cast_001_mei","f_043",action="running_face_in_light",posture="running",facing="forward",spatial="center_frame",eyes="forward_wide",emotion="everything_at_once",intensity=1.0,hair="streaming_wild")]),

    F("f_044", "scene_03", 44, "F01",
      "Mei slows. Run to jog to walk to stillness. Before the door — chest heaving, hair in wild tangles across face. Dust on kimono hem. Bare toes curl against cold earth. She pushes hair from face. Other hand trembles. She looks at the door — rough wood, iron ring, crack of warm light.",
      "Mei slows. She stands before the door, chest heaving, hair in wild tangles.",
      "loc_005_shop_doorway", chain=False, earc="peak", vflow="weight",
      env=ENV("rim","soft","warm_gold_crack","lantern_through_door_crack","mei_backlit",particles="dust_settling",temp_feel="cool_night",materials=["rough wood door","iron ring","packed earth","dusty silk"],fg=["bare feet on cold earth","door with light crack"],mg="Mei standing, heaving",bg="dark street, distant lanterns"),
      comp=COMP("medium_close_up","eye_level","75mm T2.0"),
      casts=[CS("cast_001_mei","f_044",action="standing_before_door_trembling",posture="standing",facing="toward_door",spatial="center_frame",eyes="at_door",emotion="everything_given_vulnerable",intensity=1.0,hair="wild_tangled",clothing=["blue silk kimono, dusty hem"])]),

    F("f_045", "scene_03", 45, "F08",
      "Close on Mei's fist. KNOCK — sharp against wood. KNOCK — louder, knuckles white. KNOCK — deliberate, final. Each cuts the night silence.",
      "KNOCK. Sharp against wood. KNOCK. Louder. KNOCK. Deliberate. Final.",
      "loc_005_shop_doorway", earc="peak", vflow="action",
      env=ENV("rim","soft","warm_crack_cool_night","door_crack_light","fist_silhouetted",materials=["rough wood","skin on wood"],fg=["Mei's white-knuckled fist"],mg="rough wood grain",bg="dark night"),
      comp=COMP("close_up","eye_level","100mm macro T2.8",focus="prop_interaction"),
      casts=[CS("cast_001_mei","f_045",action="knocking_three_times",posture="standing",facing="toward_door",spatial="center_frame",eyes="at_door",emotion="desperate_deliberate_final",intensity=1.0,hair="wild")]),

    F("f_046", "scene_03", 46, "F01",
      "Inside: Lin startles. Letter flutters to table face up. He stares at door. Grips table edge. Stands — stool scrapes stone floor, too loud.",
      "Lin startles. The letter slips from his fingers. He stares at the door.",
      "loc_003_lin_shop", chain=False, earc="rising", vflow="reaction",
      env=ENV("side_right","soft","warm_gold","brass_lantern","shadows_jump",materials=["scarred wood","stone floor","rice paper","wooden stool"],fg=["letter fluttering to table"],mg="Lin startling",bg="door with knock echo"),
      comp=COMP("medium_close_up","eye_level","75mm T2.0"),
      casts=[CS("cast_003_lin","f_046",action="startling_standing",posture="standing",facing="toward_door",spatial="center_frame",eyes="at_door_wide",emotion="startled_alert",intensity=0.7)],
      props=[PS("prop_002_letter","f_046",cond="on_table_face_up",spatial="on_table")]),

    F("f_047", "scene_03", 47, "F09",
      "Lin crosses the room — past orchids trembling from footsteps, past closed peonies, past pruning shears on hook, coil of twine, brass watering can. Every object evidence of the man he is, arranged between table and door.",
      "He crosses the room — past orchids, past peonies, past pruning shears.",
      "loc_003_lin_shop", earc="rising", vflow="motion",
      env=ENV("back","soft","warm_gold","brass_lantern_behind","long_shadow_toward_door",particles="petals_trembling",materials=["orchids","clay pots","pruning shears","twine","brass watering can"],fg=["orchids trembling","shears on hook"],mg="Lin walking",bg="door ahead"),
      comp=COMP("medium_tracking","eye_level","35mm T3.2","tracking_alongside","character_and_environment"),
      casts=[CS("cast_003_lin","f_047",action="crossing_shop_toward_door",posture="walking",facing="toward_door",spatial="center_moving",eyes="at_door",emotion="anticipation_trepidation",intensity=0.8)]),

    F("f_048", "scene_03", 48, "F11",
      "Lin's hand finds iron ring — cool metal. He pulls. Door opens inward carrying evening air — dust, cooking smoke, flower sweetness. Lantern light spills forward: golden wedge across threshold into night.",
      "His hand finds the iron ring. He grips it. He pulls. The door opens inward.",
      "loc_005_shop_doorway", chain=False, earc="rising", vflow="action",
      env=ENV("back","soft","warm_gold_into_cool_night","brass_lantern_behind","golden_wedge_across_threshold",particles="dust_and_flower_scent",motion="air_rushing_in",temp_feel="cool_night_meets_warm",materials=["iron ring","rough wood door","packed earth"],fg=["Lin's hand on iron ring"],mg="door opening, golden light spilling",bg="night beyond"),
      comp=COMP("medium_close_up","eye_level","50mm T2.0","slow_with_door"),
      casts=[CS("cast_003_lin","f_048",action="gripping_pulling_door_open",posture="standing",facing="toward_door",spatial="center_frame",eyes="at_opening",emotion="suspended_breath",intensity=0.9)]),

    F("f_049", "scene_03", 49, "F18",
      "She stands there. The most beautiful woman he has ever seen. Barefoot, blue kimono dusty, hair wild in lantern light like black silk caught in honey. Eyes bright with hope stripped to bone. She looks up. She smiles — not practiced, not measured. The smile of nothing left to perform, crooked and trembling, breaking across her face like dawn across water.",
      "The most beautiful woman he has ever seen. Barefoot. Hair wild. She looks up. She smiles.",
      "loc_005_shop_doorway", earc="peak", vflow="weight",
      env=ENV("side_left","soft","warm_golden_from_interior","lantern_from_inside","golden_light_on_hair_face_half_lit",motion="hair_blown_by_wind",temp_feel="cool_night_warm_light",materials=["dusty blue silk","wild dark hair","packed dirt","lantern light"],fg=["Mei's face, wild hair catching light"],mg="doorway frame, flowers flanking",bg="night behind her"),
      comp=COMP("mcu_rising_to_ecu","eye_level","85mm T1.8","slow_push_in"),
      casts=[CS("cast_001_mei","f_049",action="standing_looking_up_smiling",posture="standing",facing="toward_lin_looking_up",spatial="center_in_doorway",eyes="up_at_lin",emotion="radiant_vulnerable_nothing_left_to_perform",intensity=1.0,hair="wild_blown_catching_light",clothing=["blue silk kimono, dusty, wind-blown"])]),

    F("f_050", "scene_03", 50, "F07",
      "WIDE from inside shop — Lin foreground, back to us, door frame around him. Mei in doorway, framed by night, lit by lantern. Flowers on either side. Warm gold inside, cool dark behind her. The lantern flame leans toward the open door. Behind him: flowers, tools, his quiet life. Behind her: the night, the road. Between them: the width of a single step. The distance is nothing. HOLD. The most beautiful frame in the film.",
      "WIDE SHOT from inside the shop — Lin in foreground, Mei in the doorway, framed by night. HOLD.",
      "loc_005_shop_doorway", earc="peak", vflow="weight",
      env=ENV("back","soft","warm_golden_against_cool_night","brass_lantern_spilling_forward","golden_wedge_framing_both",particles="flame_leaning_toward_door",motion="flame_reaching",temp_feel="threshold_warm_meets_cool",materials=["rough wood door frame","flowers in pots","lantern light","packed dirt","night sky"],fg=["Lin's back and shoulders","door frame"],mg="Mei in doorway, flowers flanking",bg="night sky and dark street behind Mei"),
      comp=COMP("wide","eye_level","24mm T5.6","static_hold","composition_golden_ratio",rule="golden_ratio_frame_within_frame"),
      casts=[CS("cast_003_lin","f_050",action="standing_hand_on_door",posture="standing",facing="toward_mei_back_to_camera",spatial="foreground_center",eyes="at_mei",emotion="awestruck_world_changed",intensity=1.0),
             CS("cast_001_mei","f_050",action="standing_smiling_upward",posture="standing",facing="toward_lin",spatial="midground_doorway",eyes="up_at_lin",emotion="radiant_dawn_breaking",intensity=1.0,hair="wild_catching_light",clothing=["blue silk kimono, dusty, wind-blown"])],
      props=[PS("prop_008_lantern_lin","f_050",cond="flame_leaning_toward_door",spatial="behind_lin")])
]

# ─── Insert all frames ──────────────────────────────────────────────────────

prev_frame_id = None

for f in frames:
    frame_id = f["frame_id"]
    f["previous_frame_id"] = prev_frame_id
    if prev_frame_id and prev_frame_id in graph.frames:
        graph.frames[prev_frame_id].next_frame_id = frame_id

    cast_states_data = f.pop("cast_states", [])
    prop_states_data = f.pop("prop_states", [])
    dialogue_data = f.pop("dialogue", [])
    env_data = f.pop("environment", {})
    comp_data = f.pop("composition", {})

    frame_payload = {
        "frame_id": frame_id, "scene_id": f["scene_id"],
        "sequence_index": f["sequence_index"], "formula_tag": f.get("formula_tag"),
        "narrative_beat": f.get("narrative_beat", ""), "source_text": f.get("source_text", ""),
        "location_id": f.get("location_id"), "is_dialogue": f.get("is_dialogue", False),
        "emotional_arc": f.get("emotional_arc"), "visual_flow_element": f.get("visual_flow_element"),
        "continuity_chain": f.get("continuity_chain", False),
        "previous_frame_id": f.get("previous_frame_id"), "next_frame_id": None,
        "environment": env_data, "composition": comp_data,
    }

    frame_prov = prov(f.get("source_text", "")[:200] or f.get("narrative_beat", "")[:200])
    upsert_node(graph, "frame", frame_payload, frame_prov)

    scene = graph.scenes.get(f["scene_id"])
    if scene and frame_id not in scene.frame_ids:
        scene.frame_ids.append(frame_id)
        scene.frame_count = len(scene.frame_ids)

    frame_obj = graph.frames[frame_id]
    for cs in cast_states_data:
        cs_prov = prov(f.get("source_text", "")[:120] or "frame state")
        upsert_frame_state(graph, "cast_frame_state", cs, cs_prov)
        frame_obj.cast_states.append(CastFrameState.model_validate({**cs, "provenance": {"source_prose_chunk": "auto", "generated_by": "morpheus"}}))

    for ps in prop_states_data:
        ps_prov = prov(f.get("source_text", "")[:120] or "prop state")
        upsert_frame_state(graph, "prop_frame_state", ps, ps_prov)
        frame_obj.prop_states.append(PropFrameState.model_validate({**ps, "provenance": {"source_prose_chunk": "auto", "generated_by": "morpheus"}}))

    for dl in dialogue_data:
        dl["start_frame"] = frame_id
        dl["end_frame"] = frame_id
        dl["primary_visual_frame"] = frame_id
        dl["reaction_frame_ids"] = []
        dl_prov = prov(dl.get("raw_line", "")[:200])
        upsert_node(graph, "dialogue", dl, dl_prov)
        if dl["dialogue_id"] not in frame_obj.dialogue_ids:
            frame_obj.dialogue_ids.append(dl["dialogue_id"])

    prev_frame_id = frame_id
    print(f"  {frame_id}: {f.get('formula_tag')} [{f.get('scene_id')}]")

graph.seeded_domains["frames"] = True
graph.seeded_domains["dialogue"] = True
graph.seeded_domains["cast_frame_states"] = True
graph.seeded_domains["prop_frame_states"] = True
graph.seeded_domains["frame_environments"] = True
graph.seeded_domains["frame_compositions"] = True

# Fix voiceover dialogues — primary_visual_frame should be where Lin is on-camera
# d_012 is voiceover on flashback f_037, Lin is visually at f_036
# d_014 is voiceover on flashback f_039, Lin is visually at f_038
if "d_012" in graph.dialogue:
    graph.dialogue["d_012"].primary_visual_frame = "f_036"
if "d_014" in graph.dialogue:
    graph.dialogue["d_014"].primary_visual_frame = "f_038"

# ═══════════════════════════════════════════════════════════════════════════════
# EDGES
# ═══════════════════════════════════════════════════════════════════════════════

print("=== Relationship Edges ===")
edges = [
    ("cast_001_mei","cast_003_lin","alliance","Mei watches Lin from terrace, fallen in love through observation"),
    ("cast_001_mei","cast_002_min_zhu","conflict","Mei wagers freedom against Min Zhu in Go"),
    ("cast_001_mei","cast_004_servant_girl","alliance","Trusted servant carries the letter"),
    ("cast_002_min_zhu","cast_001_mei","authority","Min Zhu intends to purchase Mei"),
    ("cast_001_mei","scene_01","appears_in","Mei present Scene 1"),
    ("cast_001_mei","scene_02","appears_in","Mei present Scene 2"),
    ("cast_001_mei","scene_03","appears_in","Mei present Scene 3"),
    ("cast_003_lin","scene_01","appears_in","Lin seen from distance Scene 1"),
    ("cast_003_lin","scene_03","appears_in","Lin reads letter Scene 3"),
    ("cast_002_min_zhu","scene_02","appears_in","Min Zhu plays Go Scene 2"),
    ("cast_004_servant_girl","scene_01","appears_in","Servant Girl takes letter"),
    ("cast_001_mei","prop_001_coin_pouch","possession","Mei holds coin pouch"),
    ("cast_001_mei","prop_002_letter","possession","Mei writes and seals letter"),
    ("cast_003_lin","prop_002_letter","possession","Lin reads letter"),
]
for s,t,et,pr in edges:
    create_edge(graph, s, t, et, prov(pr))
graph.seeded_domains["edges_relationships"] = True
graph.seeded_domains["edges_continuity"] = True

# ═══════════════════════════════════════════════════════════════════════════════
# CONTINUITY AUDIT
# ═══════════════════════════════════════════════════════════════════════════════

print("=== Continuity Audit ===")
tc = 0
for fid in graph.frame_order:
    cc = check_continuity(graph, fid)
    if cc:
        tc += len(cc)
        for c in cc:
            d = c.to_dict()
            print(f"  [{d['severity']}] {fid}: {d['conflict_type']}: {d['reason']}")
print(f"  {'OK: All frames pass' if tc == 0 else f'{tc} conflicts found'} ({len(graph.frame_order)} frames)")

# ═══════════════════════════════════════════════════════════════════════════════
# SAVE
# ═══════════════════════════════════════════════════════════════════════════════

store.save(graph)
stats = {
    "cast": len(graph.cast), "locations": len(graph.locations), "props": len(graph.props),
    "scenes": len(graph.scenes), "frames": len(graph.frames), "dialogue": len(graph.dialogue),
    "edges": len(graph.edges), "cast_frame_states": len(graph.cast_frame_states),
    "prop_frame_states": len(graph.prop_frame_states)
}
print(f"\n=== Graph Stats ===")
for k,v in stats.items(): print(f"  {k}: {v}")
print(f"\nSUCCESS: Graph built.")
