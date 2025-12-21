"""
Lucid Lines AI - Symbol Registry
Defines all symbolic notation for the Context Engine.
Symbols are string constants for token optimization in LLM communication.
NEVER exposed to users - internal optimization only.
"""

from typing import Dict, Tuple

# Element Type Symbols
ELEMENT_TYPES: Dict[str, str] = {
    "char_major": "◉",      # Protagonist, antagonist, major character
    "char_support": "◎",    # Supporting character
    "char_minor": "○",      # Minor/background character
    "loc_major": "▣",       # Major location
    "loc_minor": "▢",       # Minor location
    "plot_critical": "◆",   # Critical plot point
    "plot_minor": "◇",      # Minor plot point
    "arc_main": "★",        # Main narrative arc
    "arc_sub": "☆",         # Subplot / character arc
    "prop_major": "⬢",      # Significant prop
    "prop_minor": "⬡",      # Common prop
    "scene": "▶",           # Scene marker
    "faction": "⬟",         # Faction / organization
}

# Relationship Symbols with weights
# Format: (symbol, weight)
RELATIONSHIPS: Dict[str, Tuple[str, float]] = {
    "rel_acts": ("→", 1.0),         # Acts upon / causes
    "rel_receives": ("←", 1.0),     # Receives / affected by
    "rel_mutual": ("↔", 2.0),       # Mutual relationship (bidirectional)
    "rel_contains": ("⊃", 0.5),     # Contains
    "rel_within": ("⊂", 0.5),       # Contained within
    "rel_member": ("∈", 0.8),       # Member of
    "rel_conflict": ("⊗", -1.0),    # Conflict with (negative weight)
    "rel_ally": ("⊕", 1.5),         # Alliance with
    "rel_owns": ("⊛", 0.7),         # Possesses / owns
    "rel_knows": ("⊙", 0.3),        # Knows / aware of
}

# State Symbols
STATES: Dict[str, str] = {
    "state_open": "⟨",
    "state_close": "⟩",
    "tension_up": "↑",
    "tension_down": "↓",
    "critical": "⚡",
    "absent": "∅",
    "unknown": "?",
}

# Tension Categories
TENSION_CATEGORIES = [
    "mortal",       # Life/death stakes
    "social",       # Reputation, relationships
    "psychological", # Internal conflict, mental
    "resource",     # Material, financial
    "mystery",      # Unknown, discovery
    "stakes",       # General high stakes
]

# Relief Flavors
RELIEF_FLAVORS = [
    "relief",       # Simple relief
    "triumph",      # Victory
    "grief",        # Loss processed
    "peace",        # Calm resolution
    "joy",          # Happiness
    "bittersweet",  # Mixed emotions
    "hollow",       # Empty victory
]

# Relief Costs
RELIEF_COSTS = [
    "free",         # No cost
    "fair",         # Reasonable cost
    "costly",       # Significant sacrifice
    "pyrrhic",      # Victory at great loss
]

# Build reverse lookup for parsing
SYMBOL_TO_KEY: Dict[str, str] = {}

# Add element types
for key, symbol in ELEMENT_TYPES.items():
    SYMBOL_TO_KEY[symbol] = key

# Add relationship symbols
for key, (symbol, _) in RELATIONSHIPS.items():
    SYMBOL_TO_KEY[symbol] = key

# Add state symbols
for key, symbol in STATES.items():
    SYMBOL_TO_KEY[symbol] = key


def get_element_symbol(element_type: str) -> str:
    """Get the symbol for an element type."""
    return ELEMENT_TYPES.get(element_type, "?")


def get_relationship_symbol(relation_type: str) -> str:
    """Get the symbol for a relationship type."""
    rel = RELATIONSHIPS.get(relation_type)
    return rel[0] if rel else "?"


def get_relationship_weight(relation_type: str) -> float:
    """Get the weight for a relationship type."""
    rel = RELATIONSHIPS.get(relation_type)
    return rel[1] if rel else 0.0


def get_state_symbol(state_type: str) -> str:
    """Get the symbol for a state type."""
    return STATES.get(state_type, "?")


def parse_symbol(symbol: str) -> str:
    """Parse a symbol back to its key."""
    return SYMBOL_TO_KEY.get(symbol, "unknown")


def is_element_symbol(symbol: str) -> bool:
    """Check if a symbol represents an element type."""
    return symbol in ELEMENT_TYPES.values()


def is_relationship_symbol(symbol: str) -> bool:
    """Check if a symbol represents a relationship."""
    return symbol in [s for s, _ in RELATIONSHIPS.values()]


def is_state_symbol(symbol: str) -> bool:
    """Check if a symbol represents a state."""
    return symbol in STATES.values()

