"""
CineProAgent Image Prompter - Test Input Data
Scene graph and registries extracted from "The Virtuous Courtesan" script.
"""

import json

# =============================================================================
# CHARACTER REGISTRY
# =============================================================================

CHARACTER_REGISTRY = [
    {
        "handle": "MEI",
        "name": "Mei",
        "tag": "<mei>",
        "visual": {
            "age": "early 20s",
            "ethnicity": "Han Chinese",
            "build": "slender, graceful",
            "hair": "long black hair, sometimes elaborately styled with jade pins",
            "face": "delicate oval face, expressive dark eyes, full lips",
            "skin": "porcelain complexion"
        },
        "wardrobe": {
            "default": "silk sleeping robes in pale colors",
            "formal": "midnight blue kimono with silver cherry blossoms",
            "day": "pale blue silk day dress",
            "final": "simple cotton robes the color of morning mist"
        },
        "persona": "Virtuous Courtesan",
        "persona_cues": {
            "posture": "trained grace, elegant movements",
            "expression": "composed mask hiding inner turmoil",
            "gestures": "deliberate, choreographed poetry"
        }
    },
    {
        "handle": "LIN",
        "name": "Lin",
        "tag": "<lin>",
        "visual": {
            "age": "late 20s",
            "ethnicity": "Han Chinese",
            "build": "lean, capable hands",
            "hair": "simple tied back",
            "face": "honest features, calm steady gaze",
            "skin": "weathered from outdoor work"
        },
        "wardrobe": {
            "default": "worn cotton robes the color of river stones",
            "work": "simple cotton with soil stains"
        },
        "persona": "Humble Florist",
        "persona_cues": {
            "posture": "methodical, unhurried",
            "expression": "quiet attention, patient",
            "gestures": "gentle, tender with plants"
        }
    },
    {
        "handle": "GENERAL_ZHOA",
        "name": "General Zhoa",
        "tag": "<general>",
        "visual": {
            "age": "mid 40s",
            "ethnicity": "Han Chinese",
            "build": "military bearing, broad shoulders",
            "hair": "greying at temples, topknot",
            "face": "hard features, calculating eyes",
            "skin": "weathered, battle-scarred"
        },
        "wardrobe": {
            "default": "deep crimson silk robes",
            "formal": "military dress with rank insignia"
        },
        "persona": "Conquering General",
        "persona_cues": {
            "posture": "commanding, territorial",
            "expression": "tactical assessment",
            "gestures": "measured stride, authoritative"
        }
    }
]


# =============================================================================
# ENVIRONMENT REGISTRY
# =============================================================================

ENVIRONMENT_REGISTRY = [
    {
        "handle": "MEI_CHAMBER",
        "name": "Mei's Private Chamber",
        "layers": {
            "foreground": "lacquered low table, silk cushions, jade comb on vanity",
            "midground": "ornate bronze mirrors, Go board with black/white stones",
            "background": "silk tapestries, latticed windows, painted ceiling with golden dragons"
        },
        "lighting": "filtered dawn light through lattice, candlelight in evening",
        "ambient": "jasmine incense smoke curling"
    },
    {
        "handle": "FLOWER_SHOP",
        "name": "Lin's Flower Shop",
        "layers": {
            "foreground": "ceramic pots with orchids, moisture droplets on leaves",
            "midground": "wooden shelves, bamboo screens, watering vessels",
            "background": "filtered sunlight through bamboo, stone doorway"
        },
        "lighting": "humid filtered light through bamboo screens",
        "ambient": "greenhouse warmth, earthy moisture"
    },
    {
        "handle": "BROTHEL_ENTRANCE",
        "name": "Li Xuan Brothel Entrance Hall",
        "layers": {
            "foreground": "polished marble floors reflecting light",
            "midground": "carved doorway, lacquered staircase",
            "background": "ornate windows, scattered coin-like light patterns"
        },
        "lighting": "morning light through ornate windows",
        "ambient": "opulent, echoing space"
    },
    {
        "handle": "GARDEN_COURTYARD",
        "name": "Garden Courtyard Behind Shop",
        "layers": {
            "foreground": "newly planted orchid seedlings, rich soil",
            "midground": "ceramic pots, stone pathways",
            "background": "bamboo lattice overhead, dappled shadows"
        },
        "lighting": "afternoon sun filtered through bamboo lattice",
        "ambient": "peaceful cultivation space"
    }
]


# =============================================================================
# SCENE GRAPH (Scenes 1-4 for testing)
# =============================================================================

SCENE_GRAPH = {
    "meta": {
        "title": "The Virtuous Courtesan",
        "genre": "Historical Romance Drama",
        "mood": "Melancholic hope, restrained passion",
        "style_profile": {
            "type": "cinematic_real",
            "tag": "cinematic still, feudal China, golden hour lighting, 35mm film grain"
        }
    },
    "scenes": [
        {
            "id": "S01",
            "title": "Dawn Watching",
            "environment": "MEI_CHAMBER",
            "frames": [
                {
                    "ref": "[S01.LF.MS-EL]",
                    "shot_type": "MS",
                    "angle": "EL",
                    "characters": ["MEI"],
                    "action": "Mei kneels at her vanity, her reflection caught in ornate bronze mirrors. She holds a jade comb, paused mid-stroke through her long black hair.",
                    "props": ["jade comb", "bronze mirrors"],
                    "duration": 3.0
                },
                {
                    "ref": "[S01.E01.WS-HA]",
                    "shot_type": "WS",
                    "angle": "HA",
                    "characters": ["MEI"],
                    "action": "Mei moves to the arched balcony doors, silk robes trailing across polished wood floors. Morning light streams through latticed windows.",
                    "props": ["silk tapestries", "latticed windows"],
                    "duration": 2.5
                },
                {
                    "ref": "[S01.E02.MCU-EL]",
                    "shot_type": "MCU",
                    "angle": "EL",
                    "characters": ["MEI"],
                    "action": "Mei gazes out through the window, her expression softening as she watches something below. Dawn light illuminates her porcelain features.",
                    "props": [],
                    "duration": 2.0
                }
            ]
        },
        {
            "id": "S02",
            "title": "The Florist's Morning",
            "environment": "FLOWER_SHOP",
            "frames": [
                {
                    "ref": "[S02.LF.WS-EL]",
                    "shot_type": "WS",
                    "angle": "EL",
                    "characters": ["LIN"],
                    "action": "Lin moves between rows of potted orchids, carrying a ceramic watering vessel. Filtered sunlight pierces through bamboo screens, illuminating moisture droplets on leaves.",
                    "props": ["ceramic watering vessel", "orchid pots", "bamboo screens"],
                    "duration": 3.5
                },
                {
                    "ref": "[S02.E01.CU-LA]",
                    "shot_type": "CU",
                    "angle": "LA",
                    "characters": ["LIN"],
                    "action": "Lin's calloused fingers gently trace the delicate petals of a white orchid, checking for health with practiced care.",
                    "props": ["white orchid"],
                    "duration": 2.0
                },
                {
                    "ref": "[S02.E02.MS-OTS]",
                    "shot_type": "MS",
                    "angle": "OTS",
                    "characters": ["LIN", "MEI"],
                    "action": "Lin looks up as Mei's shadow falls across the doorway. She stands at the entrance in a pale blue silk dress, hands clasped nervously before her.",
                    "props": ["stone doorway"],
                    "dialogue": [
                        {"speaker": "LIN", "line": "The morning orchids are blooming well.", "verbatim": False},
                        {"speaker": "MEI", "line": "I came to... I wanted to see them.", "verbatim": False}
                    ],
                    "duration": 2.5
                }
            ]
        },
        {
            "id": "S03",
            "title": "The Wager Proposed",
            "environment": "MEI_CHAMBER",
            "frames": [
                {
                    "ref": "[S03.LF.WS-HA]",
                    "shot_type": "WS",
                    "angle": "HA",
                    "characters": ["MEI"],
                    "action": "Mei arranges black and white Go stones on a lacquered board with meticulous precision. Afternoon sun casts geometric patterns through latticed windows. Jasmine incense curls toward the painted ceiling.",
                    "props": ["Go board", "black stones", "white stones", "incense burner"],
                    "duration": 3.0
                },
                {
                    "ref": "[S03.E01.MS-EL]",
                    "shot_type": "MS",
                    "angle": "EL",
                    "characters": ["GENERAL_ZHOA"],
                    "action": "General Zhoa enters with measured military stride, his crimson silk robes billowing. His eyes survey the room with tactical assessment.",
                    "props": [],
                    "duration": 2.5
                },
                {
                    "ref": "[S03.E02.MWS-EL]",
                    "shot_type": "MWS",
                    "angle": "EL",
                    "characters": ["MEI", "GENERAL_ZHOA"],
                    "action": "Mei kneels beside the Go board in midnight blue kimono with silver cherry blossoms. General Zhoa settles onto the cushion across from her. The game board lies between them like a battlefield.",
                    "props": ["Go board", "silk cushions"],
                    "dialogue": [
                        {"speaker": "GENERAL_ZHOA", "line": "They say you have never lost a game.", "verbatim": True},
                        {"speaker": "MEI", "line": "I have never played for stakes that mattered.", "verbatim": True},
                        {"speaker": "GENERAL_ZHOA", "line": "Then let us make this one matter.", "verbatim": True}
                    ],
                    "duration": 3.5
                }
            ]
        },
        {
            "id": "S04",
            "title": "The Game - Seduction",
            "environment": "MEI_CHAMBER",
            "frames": [
                {
                    "ref": "[S04.LF.CU-HA]",
                    "shot_type": "CU",
                    "angle": "HA",
                    "characters": [],
                    "action": "A black Go stone clicks onto the wooden board. The emerging pattern shows black territories beginning to encircle white positions.",
                    "props": ["Go board", "black stones", "white stones"],
                    "duration": 1.5
                },
                {
                    "ref": "[S04.E01.MCU-LA]",
                    "shot_type": "MCU",
                    "angle": "LA",
                    "characters": ["GENERAL_ZHOA"],
                    "action": "General Zhoa's thick fingers hover over the board, candlelight catching on his crimson sleeve. His face shows the concentration of a battlefield commander.",
                    "props": ["Go board"],
                    "duration": 2.0
                },
                {
                    "ref": "[S04.E02.MS-EL]",
                    "shot_type": "MS",
                    "angle": "EL",
                    "characters": ["MEI"],
                    "action": "Mei rises gracefully from her cushion, midnight blue kimono rustling. She moves toward the tea service, her movement designed to distract.",
                    "props": ["tea service", "porcelain teapot"],
                    "duration": 2.5
                },
                {
                    "ref": "[S04.E03.MCU-OTS]",
                    "shot_type": "MCU",
                    "angle": "OTS",
                    "characters": ["MEI", "GENERAL_ZHOA"],
                    "action": "Mei leans over General Zhoa's shoulder to pour tea, her silk sleeve brushing his arm. Her jasmine-scented hair falls near his face as she studies the board with desperate eyes.",
                    "props": ["porcelain teapot", "tea cup"],
                    "dialogue": [
                        {"speaker": "MEI", "line": "Your strategy is impressive, General. You corner without revealing your intent.", "verbatim": False},
                        {"speaker": "GENERAL_ZHOA", "line": "In war and in games, one must hide the blade until the moment of strike.", "verbatim": True},
                        {"speaker": "MEI", "line": "And in matters of the heart?", "verbatim": False}
                    ],
                    "duration": 3.0
                }
            ]
        }
    ]
}


# =============================================================================
# PREPARED INPUT FOR API CALLS
# =============================================================================

def get_test_input() -> dict:
    """Get the complete test input for image prompter."""
    return {
        "scene_graph": SCENE_GRAPH,
        "registries": {
            "characters": CHARACTER_REGISTRY,
            "environments": ENVIRONMENT_REGISTRY
        },
        "style_profile": SCENE_GRAPH["meta"]["style_profile"]
    }


def get_test_input_json() -> str:
    """Get test input as JSON string."""
    return json.dumps(get_test_input(), indent=2)
