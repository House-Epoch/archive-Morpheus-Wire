"""Glyph notation system for Morpheus Script v2."""
from enum import Enum
from typing import Dict


class TabGlyph(Enum):
    """Tab section markers."""
    ESSENCE = ('①', 1)
    HISTORY = ('②', 2)
    EXTERNAL = ('③', 3)
    VOICE = ('④', 4)
    PSYCHE = ('⑤', 5)
    EMOTIONAL = ('⑥', 6)
    
    def __init__(self, glyph: str, number: int):
        self.glyph = glyph
        self.number = number


class FieldGlyph(Enum):
    """Field type classification glyphs."""
    CORE = ('◉', 1.0)
    STANDARD = ('○', 0.8)
    DERIVED = ('◇', 0.6)
    REFERENCE = ('□', 0.7)
    AGGREGATE = ('△', 0.5)
    INHERITED = ('▽', 0.4)
    
    def __init__(self, glyph: str, weight: float):
        self.glyph = glyph
        self.weight = weight


class DependencyGlyph(Enum):
    """Relationship operator glyphs."""
    CAUSES = '⇒'
    REFERENCES = '→'
    TENSION = '⇄'
    INHERITS = '⊳'
    INHERITED_BY = '⊲'


class StatusGlyph(Enum):
    """Completion state glyphs."""
    COMPLETE = '✓'
    FAILED = '✗'
    HALF_LEFT = '◐'
    HALF_RIGHT = '◑'
    FULL = '●'


# Tab definitions by category
CATEGORY_TABS: Dict[str, list] = {
    "CHAR_": ["essence", "history", "external", "voice", "psyche", "emotional"],
    "LOC_": ["essence", "history", "external", "atmosphere", "function", "secrets"],
    "PROP_": ["essence", "history", "physical", "power", "ownership"],
    "POLITICAL_": ["essence", "history", "structure", "goals", "methods", "relationships"],
    "SPECIES_": ["essence", "biology", "culture", "abilities", "weaknesses"],
    "BIOME_": ["essence", "geography", "flora", "fauna", "hazards"],
    "CELESTIAL_": ["essence", "properties", "influence", "mythology"],
    "TECH_": ["essence", "mechanics", "requirements", "applications", "limitations"],
    "STYLE_": ["essence", "visual", "materials", "motifs"],
    "CULTURE_": ["essence", "beliefs", "practices", "taboos", "artifacts"],
}

# Cascade action thresholds
CASCADE_THRESHOLDS = {
    'auto_reinfer': 0.8,
    'suggest_reinfer': 0.6,
    'flag_review': 0.4,
    'note_only': 0.2,
}

# Entity symbol pools
ENTITY_SYMBOL_POOLS = {
    "character": [
        "◆", "◇", "■", "□", "▲", "△", "▼", "▽", "●", "○",
        "◈", "◉", "◊", "◐", "◑", "◒", "◓", "◔", "◕", "◖",
        "★", "☆", "✦", "✧", "✩", "✪", "✫", "✬", "✭"
    ],
    "location": [
        "⬡", "⬢", "⬣", "⬤", "⬥", "⬦", "⬧", "⬨", "⬩", "⬪",
        "⌂", "⌘", "⌬", "⏣", "⏥"
    ],
    "political": [
        "⚑", "⚐", "⛳", "☭", "☮", "☯", "⚖", "⚔", "⚕", "⚗"
    ],
    "relationship": [
        "⟷", "⟺", "⇄", "⇆", "⇋", "⇌", "↔", "↭"
    ]
}


def get_symbol_for_entity(entity_type: str, index: int) -> str:
    """Get a unique symbol for an entity based on type and index."""
    pool = ENTITY_SYMBOL_POOLS.get(entity_type, ENTITY_SYMBOL_POOLS["character"])
    return pool[index % len(pool)]

