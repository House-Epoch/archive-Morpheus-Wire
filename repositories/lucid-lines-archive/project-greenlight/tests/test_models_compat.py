"""
Tests for backward compatibility of evolved Pydantic models.

Ensures old-format JSON (from existing projects) deserializes correctly
into the new v2 models and round-trips back.
"""

import json
import pytest
from greenlight.core.models import (
    WorldContext,
    Character,
    CharacterAppearance,
    Location,
    Prop,
    WorldConfig,
)


# =============================================================================
# WorldContext — old keys → new keys
# =============================================================================

class TestWorldContextCompat:
    """WorldContext should accept both old and new field names."""

    def test_old_format_deserializes(self):
        old_json = {
            "time_period": "Tang Dynasty, 8th century",
            "technology_level": "Pre-industrial craftsmanship",
            "cultural_context": "Confucian hierarchy",
            "social_structure": "Rigid class system",
            "clothing_norms": "Hanfu, silk robes",
            "architecture_style": "Curved tile roofs",
            "color_palette": "Vermilion red, jade green",
            "lighting_style": "Candlelight, lanterns",
            "mood": "Romantic tension",
            "setting_rules": ["No modern items"],
        }
        wc = WorldContext(**old_json)
        assert wc.era == "Tang Dynasty, 8th century"
        assert wc.advancements == "Pre-industrial craftsmanship"
        assert wc.cultures == "Confucian hierarchy"
        assert wc.social_structure == "Rigid class system"
        assert wc.clothing_norms == "Hanfu, silk robes"
        assert wc.mood == "Romantic tension"
        # New fields default empty
        assert wc.principles == ""
        assert wc.lore == ""

    def test_new_format_deserializes(self):
        new_json = {
            "principles": "Honor above all",
            "era": "Victorian England",
            "advancements": "Steam power, early electricity",
            "lore": "Ancient prophecy",
            "cultures": "British Empire stratification",
            "social_structure": "Class system",
            "clothing_norms": "Top hats, corsets",
            "architecture_style": "Gothic revival",
            "color_palette": "Muted grays, gas-lamp amber",
            "lighting_style": "Gas lamps, fog-diffused daylight",
            "mood": "Mystery, unease",
        }
        wc = WorldContext(**new_json)
        assert wc.principles == "Honor above all"
        assert wc.era == "Victorian England"
        assert wc.advancements == "Steam power, early electricity"
        assert wc.lore == "Ancient prophecy"
        assert wc.cultures == "British Empire stratification"

    def test_round_trip(self):
        old_json = {
            "time_period": "1920s Chicago",
            "technology_level": "Early automobiles",
            "cultural_context": "Jazz age",
        }
        wc = WorldContext(**old_json)
        dumped = json.loads(wc.model_dump_json())
        wc2 = WorldContext(**dumped)
        assert wc2.era == "1920s Chicago"
        assert wc2.advancements == "Early automobiles"
        assert wc2.cultures == "Jazz age"


# =============================================================================
# Character — flat appearance → nested CharacterAppearance
# =============================================================================

class TestCharacterCompat:
    """Character should accept old flat and new nested formats."""

    def test_old_flat_appearance(self):
        old_json = {
            "tag": "CHAR_MEI",
            "name": "Mei",
            "role": "protagonist",
            "appearance": "Chinese woman, early 20s, slender build",
            "clothing": "Red silk hanfu",
            "personality": "Fiery, determined",
            "summary": "A courtesan with hidden talents",
        }
        char = Character(**old_json)
        assert isinstance(char.appearance, CharacterAppearance)
        assert char.appearance.body == "Chinese woman, early 20s, slender build"
        assert char.appearance.clothing == "Red silk hanfu"
        assert char.psychology == "Fiery, determined"
        assert char.summary == "A courtesan with hidden talents"

    def test_new_nested_appearance(self):
        new_json = {
            "tag": "CHAR_WANG",
            "name": "Wang",
            "role": "antagonist",
            "summary": "Corrupt magistrate",
            "appearance": {
                "body": "Stocky Chinese man, 50s",
                "head_face": "Round face, thin mustache",
                "voice": "Deep, commanding",
                "clothing": "Official robes",
            },
            "psychology": "Cunning, paranoid",
        }
        char = Character(**new_json)
        assert char.appearance.body == "Stocky Chinese man, 50s"
        assert char.appearance.head_face == "Round face, thin mustache"
        assert char.appearance.voice == "Deep, commanding"
        assert char.appearance.clothing == "Official robes"
        assert char.psychology == "Cunning, paranoid"

    def test_round_trip(self):
        old_json = {
            "tag": "CHAR_LI",
            "name": "Li",
            "appearance": "Tall warrior",
            "clothing": "Leather armor",
            "personality": "Stoic",
            "summary": "The silent protector",
        }
        char = Character(**old_json)
        dumped = json.loads(char.model_dump_json())
        char2 = Character(**dumped)
        assert char2.appearance.body == "Tall warrior"
        assert char2.appearance.clothing == "Leather armor"
        assert char2.psychology == "Stoic"


# =============================================================================
# Location — description→summary, view_north→north
# =============================================================================

class TestLocationCompat:
    """Location should accept old and new field names."""

    def test_old_format(self):
        old_json = {
            "tag": "LOC_PALACE",
            "name": "Imperial Palace",
            "description": "Grand stone palace",
            "view_north": "Throne room entrance",
            "view_east": "Courtyard gardens",
            "view_south": "Main gates",
            "view_west": "Servant quarters",
        }
        loc = Location(**old_json)
        assert loc.summary == "Grand stone palace"
        assert loc.north == "Throne room entrance"
        assert loc.east == "Courtyard gardens"
        assert loc.south == "Main gates"
        assert loc.west == "Servant quarters"

    def test_new_format(self):
        new_json = {
            "tag": "LOC_MARKET",
            "name": "Night Market",
            "summary": "Bustling market square",
            "structures": "Wooden stalls, hanging lanterns",
            "north": "Food vendors",
            "east": "Silk merchant row",
            "south": "City gate",
            "west": "Tea house",
        }
        loc = Location(**new_json)
        assert loc.summary == "Bustling market square"
        assert loc.structures == "Wooden stalls, hanging lanterns"
        assert loc.north == "Food vendors"

    def test_round_trip(self):
        old_json = {
            "tag": "LOC_RIVER",
            "name": "River",
            "description": "Misty river",
            "view_north": "Bridge",
        }
        loc = Location(**old_json)
        dumped = json.loads(loc.model_dump_json())
        loc2 = Location(**dumped)
        assert loc2.summary == "Misty river"
        assert loc2.north == "Bridge"


# =============================================================================
# Prop — description→summary
# =============================================================================

class TestPropCompat:
    """Prop should accept old description and new summary."""

    def test_old_format(self):
        old_json = {
            "tag": "PROP_SWORD",
            "name": "Dragon Sword",
            "description": "Ancient jade-hilted blade",
        }
        prop = Prop(**old_json)
        assert prop.summary == "Ancient jade-hilted blade"
        assert prop.appearance == ""

    def test_new_format(self):
        new_json = {
            "tag": "PROP_SCROLL",
            "name": "Secret Scroll",
            "summary": "Contains forbidden knowledge",
            "appearance": "Yellowed parchment, red wax seal",
        }
        prop = Prop(**new_json)
        assert prop.summary == "Contains forbidden knowledge"
        assert prop.appearance == "Yellowed parchment, red wax seal"

    def test_round_trip(self):
        old_json = {"tag": "PROP_RING", "name": "Ring", "description": "Gold band"}
        prop = Prop(**old_json)
        dumped = json.loads(prop.model_dump_json())
        prop2 = Prop(**dumped)
        assert prop2.summary == "Gold band"


# =============================================================================
# WorldConfig — full old-format config
# =============================================================================

class TestWorldConfigCompat:
    """Full WorldConfig with old-format entities should deserialize."""

    def test_full_old_config(self):
        old_config = {
            "title": "The Courtesan's Tale",
            "genre": "Drama",
            "visual_style": "live_action",
            "world_context": {
                "time_period": "Tang Dynasty",
                "technology_level": "Pre-industrial",
                "cultural_context": "Confucian",
                "social_structure": "Imperial",
                "clothing_norms": "Hanfu",
                "architecture_style": "Chinese pavilions",
                "color_palette": "Red and gold",
                "lighting_style": "Lanterns",
                "mood": "Romantic",
            },
            "characters": [
                {
                    "tag": "CHAR_MEI",
                    "name": "Mei",
                    "role": "protagonist",
                    "appearance": "Young Chinese woman",
                    "clothing": "Silk robes",
                    "personality": "Bold",
                    "summary": "A gifted courtesan",
                },
            ],
            "locations": [
                {
                    "tag": "LOC_GARDEN",
                    "name": "Garden",
                    "description": "Peaceful courtyard garden",
                    "view_north": "Bamboo grove",
                    "view_east": "Koi pond",
                    "view_south": "Stone path",
                    "view_west": "Pavilion",
                },
            ],
            "props": [
                {"tag": "PROP_FAN", "name": "Jade Fan", "description": "Carved jade fan"},
            ],
            "all_tags": ["CHAR_MEI", "LOC_GARDEN", "PROP_FAN"],
            "status": "draft",
        }
        config = WorldConfig(**old_config)
        assert config.world_context.era == "Tang Dynasty"
        assert config.world_context.advancements == "Pre-industrial"
        assert config.world_context.cultures == "Confucian"
        assert config.characters[0].appearance.body == "Young Chinese woman"
        assert config.characters[0].appearance.clothing == "Silk robes"
        assert config.characters[0].psychology == "Bold"
        assert config.locations[0].summary == "Peaceful courtyard garden"
        assert config.locations[0].north == "Bamboo grove"
        assert config.props[0].summary == "Carved jade fan"
