"""Category schema definitions for entity types.

CANONICAL PREFIXES (from morpheus-notation-bible.md):
CHAR_, LOC_, PROP_, POLITICAL_, SPECIES_, BIOME_, CELESTIAL_, TECH_, STYLE_, CULTURE_
"""

from typing import Dict, Any, List, Optional


# Tab structure for each category - using CANONICAL prefixes
CATEGORY_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "CHAR_": {
        "name": "Character",
        "tabs": {
            1: {
                "name": "Essence",
                "fields": ["concept", "archetype", "core_trait", "role", "motivation"]
            },
            2: {
                "name": "History",
                "fields": ["backstory", "origin", "key_events", "relationships"]
            },
            3: {
                "name": "External",
                "fields": ["physical_description", "clothing_style", "distinguishing_features", "mannerisms"]
            },
            4: {
                "name": "Voice",
                "fields": ["speech_patterns", "vocabulary", "tone", "catchphrases"]
            },
            5: {
                "name": "Psyche",
                "fields": ["fears", "desires", "internal_conflict", "worldview"]
            },
            6: {
                "name": "Emotional",
                "fields": ["emotional_range", "triggers", "coping_mechanisms", "growth_areas"]
            }
        }
    },
    "LOC_": {
        "name": "Location",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "type", "significance", "atmosphere"]
            },
            2: {
                "name": "Physical",
                "fields": ["geography", "climate", "landmarks", "resources"]
            },
            3: {
                "name": "Sensory",
                "fields": ["sights", "sounds", "smells", "textures"]
            },
            4: {
                "name": "Atmosphere",
                "fields": ["mood", "lighting", "time_of_day", "weather"]
            },
            5: {
                "name": "Directional",
                "fields": ["entrances", "exits", "connections", "hidden_areas"]
            },
            6: {
                "name": "Associations",
                "fields": ["inhabitants", "history", "events", "secrets"]
            }
        }
    },
    "PROP_": {
        "name": "Prop",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "type", "significance", "origin"]
            },
            2: {
                "name": "Physical",
                "fields": ["appearance", "materials", "size", "condition"]
            },
            3: {
                "name": "Function",
                "fields": ["purpose", "usage", "powers", "limitations"]
            },
            4: {
                "name": "History",
                "fields": ["creation", "previous_owners", "notable_events"]
            },
            5: {
                "name": "Production",
                "fields": ["prop_notes", "vfx_notes", "reference_images"]
            }
        }
    },
    "POLITICAL_": {
        "name": "Political",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "type", "purpose", "founding"]
            },
            2: {
                "name": "Structure",
                "fields": ["hierarchy", "leadership", "membership", "ranks"]
            },
            3: {
                "name": "Territory",
                "fields": ["domain", "reach", "influence", "resources"]
            },
            4: {
                "name": "Culture",
                "fields": ["values", "practices", "aesthetics", "symbols"]
            },
            5: {
                "name": "Relations",
                "fields": ["allies", "enemies", "treaties", "conflicts"]
            },
            6: {
                "name": "History",
                "fields": ["origin", "key_events", "evolution", "current_state"]
            }
        }
    },
    "SPECIES_": {
        "name": "Species",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "classification", "rarity", "sentience"]
            },
            2: {
                "name": "Physical",
                "fields": ["appearance", "biology", "lifespan", "reproduction"]
            },
            3: {
                "name": "Behavior",
                "fields": ["traits", "instincts", "communication", "social_structure"]
            },
            4: {
                "name": "Culture",
                "fields": ["society", "customs", "beliefs", "technology"]
            },
            5: {
                "name": "Ecology",
                "fields": ["habitat", "diet", "predators", "role_in_ecosystem"]
            }
        }
    },
    "BIOME_": {
        "name": "Biome",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "type", "region", "climate"]
            },
            2: {
                "name": "Environment",
                "fields": ["terrain", "weather", "seasons", "features"]
            },
            3: {
                "name": "Flora",
                "fields": ["plants", "vegetation", "unique_species", "resources"]
            },
            4: {
                "name": "Fauna",
                "fields": ["animals", "creatures", "predators", "prey"]
            },
            5: {
                "name": "Hazards",
                "fields": ["dangers", "challenges", "survival_tips", "mysteries"]
            }
        }
    },
    "CELESTIAL_": {
        "name": "Celestial",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "type", "position", "visibility"]
            },
            2: {
                "name": "Physical",
                "fields": ["appearance", "properties", "size", "composition"]
            },
            3: {
                "name": "Influence",
                "fields": ["effects_on_world", "tides", "seasons", "magic"]
            },
            4: {
                "name": "Mythology",
                "fields": ["cultural_significance", "legends", "worship", "prophecies"]
            }
        }
    },
    "TECH_": {
        "name": "Tech/Magic",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "type", "domain", "origin"]
            },
            2: {
                "name": "Mechanics",
                "fields": ["how_it_works", "rules", "principles", "sources"]
            },
            3: {
                "name": "Costs",
                "fields": ["requirements", "limitations", "side_effects", "risks"]
            },
            4: {
                "name": "Applications",
                "fields": ["uses", "manifestations", "techniques", "artifacts"]
            },
            5: {
                "name": "Society",
                "fields": ["impact", "practitioners", "institutions", "regulations"]
            }
        }
    },
    "STYLE_": {
        "name": "Style",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "era", "origin", "influences"]
            },
            2: {
                "name": "Visual",
                "fields": ["colors", "shapes", "motifs", "patterns"]
            },
            3: {
                "name": "Materials",
                "fields": ["textures", "substances", "techniques", "craftsmanship"]
            },
            4: {
                "name": "Philosophy",
                "fields": ["principles", "values", "symbolism", "meaning"]
            }
        }
    },
    "CULTURE_": {
        "name": "Culture",
        "tabs": {
            1: {
                "name": "Identity",
                "fields": ["concept", "type", "practitioners", "region"]
            },
            2: {
                "name": "Practices",
                "fields": ["rituals", "customs", "ceremonies", "taboos"]
            },
            3: {
                "name": "Beliefs",
                "fields": ["values", "cosmology", "deities", "afterlife"]
            },
            4: {
                "name": "Expression",
                "fields": ["art", "music", "dress", "architecture"]
            },
            5: {
                "name": "Transmission",
                "fields": ["education", "oral_tradition", "texts", "initiation"]
            }
        }
    }
}


def get_schema_for_category(category_prefix: str) -> Optional[Dict[str, Any]]:
    """Get the schema for a category prefix."""
    return CATEGORY_SCHEMAS.get(category_prefix)


def get_fields_for_tab(category_prefix: str, tab_number: int) -> List[str]:
    """Get field names for a specific tab."""
    schema = CATEGORY_SCHEMAS.get(category_prefix)
    if not schema:
        return []
    tab = schema.get("tabs", {}).get(tab_number)
    if not tab:
        return []
    return tab.get("fields", [])


def get_all_fields(category_prefix: str) -> List[str]:
    """Get all field names for a category."""
    schema = CATEGORY_SCHEMAS.get(category_prefix)
    if not schema:
        return []
    fields = []
    for tab in schema.get("tabs", {}).values():
        fields.extend(tab.get("fields", []))
    return fields

