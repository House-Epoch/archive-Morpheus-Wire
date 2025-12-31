# Morpheus Script - Core Notation Bible

## Overview

This document defines the **authoritative notation systems** used throughout Morpheus Script. All code, agents, prompts, and data structures MUST conform to these specifications.

```
NOTATION SYSTEMS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. CANONICAL TAGS      [PREFIX_NAME] entity references
2. TAB GLYPHS          ①②③④⑤⑥ section markers
3. FIELD TYPE GLYPHS   ◉○◇□△▽ field classification
4. DEPENDENCY GLYPHS   ⇒→⇄⊳⊲ relationship operators
5. STATUS GLYPHS       ✓✗◐◑● completion states
6. SEMANTIC GLYPHS     Unicode concept compression
```

---

# 1. CANONICAL TAG SYSTEM

## 1.1 Format Specification

```
PATTERN: [PREFIX_NAME]

RULES:
├── Wrapped in square brackets [ ]
├── Prefix + underscore + name
├── ALL UPPERCASE
├── Underscores separate words (no spaces, hyphens, special chars)
├── Name is simplified/normalized
└── Globally unique within project scope
```

## 1.2 Entity Category Prefixes

| Prefix | Category | Description | Tab Count |
|--------|----------|-------------|-----------|
| `CHAR_` | Characters | Named persons, figures, entities with agency | 6 |
| `LOC_` | Locations | Places, spaces, named areas | 6 |
| `PROP_` | Props | Objects, items, artifacts of significance | 5 |
| `POLITICAL_` | Political | Factions, nations, organizations, governments | 6 |
| `SPECIES_` | Species | Races, creatures, species, kinds | 5 |
| `BIOME_` | Biomes | Environments, ecosystems, terrain types | 5 |
| `CELESTIAL_` | Celestial | Moons, suns, planets, cosmic bodies | 4 |
| `TECH_` | Tech/Magic | Technologies, magic systems, powers | 5 |
| `STYLE_` | Styles | Aesthetic periods, design movements | 4 |
| `CULTURE_` | Cultures | Customs, religions, traditions, practices | 5 |

**Total: 10 Categories**

## 1.3 Tag Examples

```
CHARACTERS
├── [CHAR_MEI]
├── [CHAR_LORD_ZHANG]
├── [CHAR_THE_STRANGER]
└── [CHAR_ELDER_WU]

LOCATIONS
├── [LOC_JADE_PAVILION]
├── [LOC_THRONE_ROOM]
├── [LOC_NORTHERN_WASTES]
└── [LOC_HIDDEN_TEMPLE]

PROPS
├── [PROP_JADE_SEAL]
├── [PROP_ANCIENT_SCROLL]
├── [PROP_SPIRIT_BLADE]
└── [PROP_GOLDEN_MASK]

POLITICAL
├── [POLITICAL_IRON_LOTUS]
├── [POLITICAL_EASTERN_EMPIRE]
├── [POLITICAL_SHADOW_COUNCIL]
└── [POLITICAL_MERCHANT_GUILD]

SPECIES
├── [SPECIES_HUMAN]
├── [SPECIES_SPIRIT_FOX]
├── [SPECIES_DRAGON_KIN]
└── [SPECIES_FOREST_DWELLER]

BIOMES
├── [BIOME_BAMBOO_FOREST]
├── [BIOME_CRIMSON_DESERT]
├── [BIOME_MIST_MOUNTAINS]
└── [BIOME_DEEP_OCEAN]

CELESTIAL
├── [CELESTIAL_TWIN_MOONS]
├── [CELESTIAL_DYING_SUN]
├── [CELESTIAL_WANDERING_STAR]
└── [CELESTIAL_VOID_BETWEEN]

TECH/MAGIC
├── [TECH_QI_CULTIVATION]
├── [TECH_SPIRIT_BINDING]
├── [TECH_ALCHEMY]
└── [TECH_VOID_WALKING]

STYLES
├── [STYLE_SONG_DYNASTY]
├── [STYLE_ART_DECO]
├── [STYLE_BRUTALIST]
└── [STYLE_NEO_BAROQUE]

CULTURES
├── [CULTURE_ANCESTOR_WORSHIP]
├── [CULTURE_TEA_CEREMONY]
├── [CULTURE_BLOOD_OATH]
└── [CULTURE_MOON_FESTIVAL]
```

## 1.4 Hierarchy Rules

Tags can express parent-child relationships through naming:

```
PATTERN: [PREFIX_PARENT_CHILD] implies parent [PREFIX_PARENT]

EXAMPLES:
[LOC_PALACE]                    ← Parent
[LOC_PALACE_THRONE_ROOM]        ← Child of PALACE
[LOC_PALACE_GARDENS]            ← Child of PALACE
[LOC_PALACE_GARDENS_FOUNTAIN]   ← Child of PALACE_GARDENS

[POLITICAL_EMPIRE]              ← Parent
[POLITICAL_EMPIRE_NORTHERN]     ← Child province
[POLITICAL_EMPIRE_SOUTHERN]     ← Child province

[CHAR_HOUSE_ZHANG]              ← Family/Group
[CHAR_HOUSE_ZHANG_ELDER]        ← Member
[CHAR_HOUSE_ZHANG_HEIR]         ← Member
```

**Hierarchy Extraction:**
```python
def get_parent_tag(tag: str) -> Optional[str]:
    """
    [LOC_PALACE_THRONE_ROOM] → [LOC_PALACE]
    [LOC_PALACE] → None (no parent)
    """
    inner = tag[1:-1]  # Remove brackets
    parts = inner.split('_')
    prefix = parts[0] + '_'
    name_parts = parts[1:]
    
    if len(name_parts) <= 1:
        return None
    
    parent_name = '_'.join(name_parts[:-1])
    return f"[{prefix}{parent_name}]"
```

## 1.5 Tag Validation

```python
import re
from typing import Optional, Tuple
from enum import Enum

class EntityCategory(Enum):
    CHARACTER = "CHAR_"
    LOCATION = "LOC_"
    PROP = "PROP_"
    POLITICAL = "POLITICAL_"
    SPECIES = "SPECIES_"
    BIOME = "BIOME_"
    CELESTIAL = "CELESTIAL_"
    TECH = "TECH_"
    STYLE = "STYLE_"
    CULTURE = "CULTURE_"

VALID_PREFIXES = [e.value for e in EntityCategory]

# Strict pattern: [PREFIX_NAME] where NAME is uppercase alphanumeric + underscores
TAG_PATTERN = re.compile(r'^\[([A-Z]+)_([A-Z0-9_]+)\]$')

# Extraction pattern: finds tags in prose
TAG_EXTRACT_PATTERN = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')


def validate_tag(tag: str) -> Tuple[bool, Optional[str]]:
    """
    Validate a canonical tag.
    Returns (is_valid, error_message)
    """
    if not tag:
        return False, "Tag is empty"
    
    if not tag.startswith('[') or not tag.endswith(']'):
        return False, "Tag must be wrapped in square brackets"
    
    match = TAG_PATTERN.match(tag)
    if not match:
        return False, "Tag must match pattern [PREFIX_NAME] with uppercase letters"
    
    prefix = match.group(1) + '_'
    if prefix not in VALID_PREFIXES:
        return False, f"Invalid prefix '{prefix}'. Valid: {VALID_PREFIXES}"
    
    name = match.group(2)
    if name.startswith('_') or name.endswith('_'):
        return False, "Name cannot start or end with underscore"
    
    if '__' in name:
        return False, "Name cannot contain double underscores"
    
    return True, None


def parse_tag(tag: str) -> Optional[dict]:
    """
    Parse a valid tag into components.
    Returns None if invalid.
    """
    is_valid, _ = validate_tag(tag)
    if not is_valid:
        return None
    
    inner = tag[1:-1]
    parts = inner.split('_', 1)
    prefix = parts[0] + '_'
    name = parts[1] if len(parts) > 1 else ''
    
    return {
        'tag': tag,
        'prefix': prefix,
        'category': EntityCategory(prefix).name,
        'name': name,
        'parent_tag': get_parent_tag(tag),
        'display_name': name.replace('_', ' ').title()
    }


def generate_tag(name: str, category: EntityCategory) -> str:
    """
    Generate a canonical tag from a human-readable name.
    
    "Lord Zhang Wei" + CHAR_ → [CHAR_LORD_ZHANG_WEI]
    "The Jade Pavilion" + LOC_ → [LOC_JADE_PAVILION]
    """
    # Remove articles
    cleaned = re.sub(r'^(the|a|an)\s+', '', name, flags=re.IGNORECASE)
    
    # Replace non-alphanumeric with underscore
    cleaned = re.sub(r'[^a-zA-Z0-9]+', '_', cleaned)
    
    # Uppercase and strip edge underscores
    cleaned = cleaned.upper().strip('_')
    
    # Collapse multiple underscores
    cleaned = re.sub(r'_+', '_', cleaned)
    
    return f"[{category.value}{cleaned}]"


def extract_tags_from_text(text: str) -> list[str]:
    """
    Extract all canonical tags from prose text.
    """
    return TAG_EXTRACT_PATTERN.findall(text)
```

## 1.6 Confidence Tiers

When extracting tags from source material:

| Tier | Value | Description |
|------|-------|-------------|
| `explicit` | 1.0 | Named directly in source text |
| `implied` | 0.7 | Inferred from context, not named |
| `speculated` | 0.4 | AI-suggested, not in source |
| `manual` | 1.0 | User-created manually |

```python
class ConfidenceTier(Enum):
    EXPLICIT = "explicit"      # "Mei walked to the Jade Pavilion"
    IMPLIED = "implied"        # Throne room mentioned but unnamed
    SPECULATED = "speculated"  # AI suggests entity might exist
    MANUAL = "manual"          # User adds entity directly
```

## 1.7 Tag Embedding in Prose

Tags are embedded naturally in narrative text:

```markdown
The [LOC_JADE_PAVILION] hummed with whispered secrets as twilight 
descended. [CHAR_MEI] paused at the threshold, her fingers brushing 
the [PROP_JADE_SEAL] hidden within her sleeve. She knew the 
[POLITICAL_IRON_LOTUS] had eyes everywhere—even here, in the heart 
of [POLITICAL_EASTERN_EMPIRE] power.

The [SPECIES_SPIRIT_FOX] had warned her about this place. Its ancient 
stones held memories of [CULTURE_BLOOD_OATH] rituals performed under 
the light of [CELESTIAL_TWIN_MOONS]. Now, armed with [TECH_QI_CULTIVATION] 
techniques passed down through her [CULTURE_ANCESTOR_WORSHIP], she 
would uncover the truth.
```

## 1.8 Reference Fields

When entity fields reference other entities:

```json
{
  "tag": "[CHAR_MEI]",
  "fields": {
    "species": "[SPECIES_HUMAN]",
    "birthplace": "[LOC_NORTHERN_VILLAGE]",
    "faction": "[POLITICAL_IRON_LOTUS]",
    "weapon": "[PROP_SPIRIT_BLADE]",
    "mentor": "[CHAR_ELDER_WU]",
    "culture": "[CULTURE_ANCESTOR_WORSHIP]",
    "magic_system": "[TECH_QI_CULTIVATION]"
  }
}
```

---

# 2. TAB GLYPH SYSTEM

## 2.1 Tab Markers

Circled numbers mark profile sections/tabs:

| Glyph | Tab | Unicode | Code Point |
|-------|-----|---------|------------|
| ① | 1 | CIRCLED DIGIT ONE | U+2460 |
| ② | 2 | CIRCLED DIGIT TWO | U+2461 |
| ③ | 3 | CIRCLED DIGIT THREE | U+2462 |
| ④ | 4 | CIRCLED DIGIT FOUR | U+2463 |
| ⑤ | 5 | CIRCLED DIGIT FIVE | U+2464 |
| ⑥ | 6 | CIRCLED DIGIT SIX | U+2465 |

## 2.2 Tab Definitions by Category

### CHARACTER (CHAR_) - 6 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Essence | Core identity, concept, role, tension |
| 2 | ② | History | Backstory, origin, formative events |
| 3 | ③ | External | Appearance, costume, physicality |
| 4 | ④ | Voice | Speech patterns, dialogue style |
| 5 | ⑤ | Psyche | Psychology, drives, fears, desires |
| 6 | ⑥ | Emotional | Emotional patterns, reactions |

### LOCATION (LOC_) - 6 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, type, significance |
| 2 | ② | Physical | Layout, architecture, geography |
| 3 | ③ | Sensory | Sights, sounds, smells, textures |
| 4 | ④ | Atmosphere | Mood, emotional quality |
| 5 | ⑤ | Directional | Approaches, views, spatial relations |
| 6 | ⑥ | Associations | History, memories, connections |

### PROP (PROP_) - 5 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, type, basic description |
| 2 | ② | Physical | Size, material, appearance |
| 3 | ③ | Function | Purpose, how it's used |
| 4 | ④ | History | Origin, previous owners |
| 5 | ⑤ | Significance | Story role, symbolic meaning |

### POLITICAL (POLITICAL_) - 6 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, type, purpose |
| 2 | ② | Structure | Hierarchy, organization |
| 3 | ③ | Territory | Domain, reach, influence |
| 4 | ④ | Culture | Values, practices, aesthetics |
| 5 | ⑤ | Relations | Allies, enemies, treaties |
| 6 | ⑥ | History | Origin, key events |

### SPECIES (SPECIES_) - 5 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, classification |
| 2 | ② | Physical | Appearance, biology |
| 3 | ③ | Behavior | Traits, instincts |
| 4 | ④ | Culture | Society, customs (if sentient) |
| 5 | ⑤ | Ecology | Habitat, role in world |

### BIOME (BIOME_) - 5 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, type, region |
| 2 | ② | Environment | Climate, terrain, features |
| 3 | ③ | Flora | Plants, vegetation |
| 4 | ④ | Fauna | Animals, creatures |
| 5 | ⑤ | Hazards | Dangers, challenges |

### CELESTIAL (CELESTIAL_) - 4 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, type, position |
| 2 | ② | Physical | Appearance, properties |
| 3 | ③ | Influence | Effects on world |
| 4 | ④ | Mythology | Cultural significance |

### TECH (TECH_) - 5 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, type, domain |
| 2 | ② | Mechanics | How it works |
| 3 | ③ | Costs | Requirements, limitations |
| 4 | ④ | Applications | Uses, manifestations |
| 5 | ⑤ | Society | Impact, practitioners |

### STYLE (STYLE_) - 4 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, era, origin |
| 2 | ② | Visual | Colors, shapes, motifs |
| 3 | ③ | Materials | Textures, substances |
| 4 | ④ | Philosophy | Underlying principles |

### CULTURE (CULTURE_) - 5 Tabs

| Tab | Glyph | Name | Purpose |
|-----|-------|------|---------|
| 1 | ① | Identity | Name, type, practitioners |
| 2 | ② | Practices | Rituals, customs |
| 3 | ③ | Beliefs | Values, cosmology |
| 4 | ④ | Expression | Art, music, dress |
| 5 | ⑤ | Transmission | How it's passed down |

## 2.3 Tab Glyph Code

```python
TAB_GLYPHS = {
    1: '①',
    2: '②',
    3: '③',
    4: '④',
    5: '⑤',
    6: '⑥',
}

TAB_GLYPH_REVERSE = {v: k for k, v in TAB_GLYPHS.items()}

def tab_to_glyph(tab_number: int) -> str:
    """Convert tab number to glyph."""
    return TAB_GLYPHS.get(tab_number, str(tab_number))

def glyph_to_tab(glyph: str) -> int:
    """Convert glyph to tab number."""
    return TAB_GLYPH_REVERSE.get(glyph, 0)

# Tab counts per category
CATEGORY_TAB_COUNTS = {
    'CHAR_': 6,
    'LOC_': 6,
    'PROP_': 5,
    'POLITICAL_': 6,
    'SPECIES_': 5,
    'BIOME_': 5,
    'CELESTIAL_': 4,
    'TECH_': 5,
    'STYLE_': 4,
    'CULTURE_': 5,
}
```

---

# 3. FIELD TYPE GLYPH SYSTEM

## 3.1 Field Type Markers

Geometric shapes classify field types:

| Glyph | Type | Unicode | Description |
|-------|------|---------|-------------|
| ◉ | Core | U+25C9 | Foundation field, locked after synthesis |
| ○ | Standard | U+25CB | Normal editable field |
| ◇ | Reference | U+25C7 | References another entity tag |
| □ | List | U+25A1 | Contains multiple values |
| △ | Derived | U+25B3 | Computed from other fields |
| ▽ | Optional | U+25BD | Not required for completion |

## 3.2 Field Type Definitions

```python
from enum import Enum

class FieldType(Enum):
    CORE = "◉"       # Foundation, locked after synthesis
    STANDARD = "○"   # Normal editable
    REFERENCE = "◇"  # Points to another entity
    LIST = "□"       # Array of values
    DERIVED = "△"    # Computed/inferred from others
    OPTIONAL = "▽"   # Not required

FIELD_GLYPHS = {
    'core': '◉',
    'standard': '○',
    'reference': '◇',
    'list': '□',
    'derived': '△',
    'optional': '▽',
}

FIELD_GLYPH_REVERSE = {v: k for k, v in FIELD_GLYPHS.items()}
```

## 3.3 Field Type Behaviors

| Type | Editable | Required | Source | Cascade Trigger |
|------|----------|----------|--------|-----------------|
| ◉ Core | After unlock | Yes | Foundation | High (0.8-1.0) |
| ○ Standard | Always | Yes | Inference/Manual | Medium (0.5-0.7) |
| ◇ Reference | Always | Depends | Manual/Extraction | High (entity link) |
| □ List | Always | Depends | Inference/Manual | Per-item |
| △ Derived | View only | N/A | Computed | N/A (recalculates) |
| ▽ Optional | Always | No | Inference/Manual | Low (0.3-0.5) |

## 3.4 Field Definition Schema

```python
from dataclasses import dataclass
from typing import Optional, List

@dataclass
class FieldDefinition:
    """Definition of a single field in an entity profile."""
    
    path: str                    # e.g., "1.concept", "3.visual_appearance"
    label: str                   # Human-readable label
    glyph_type: str              # ◉○◇□△▽
    tab_number: int              # 1-6
    description: str             # Help text
    
    # Validation
    required: bool = True
    min_length: Optional[int] = None
    max_length: Optional[int] = None
    
    # References (for ◇ type)
    reference_categories: Optional[List[str]] = None  # e.g., ['SPECIES_', 'CULTURE_']
    
    # List (for □ type)
    list_item_type: Optional[str] = None  # e.g., 'string', 'reference'
    
    # Derived (for △ type)
    derived_from: Optional[List[str]] = None  # Source field paths
    
    # Cascade
    cascade_weight: float = 0.5  # 0-1, how strongly changes propagate
```

---

# 4. DEPENDENCY GLYPH SYSTEM

## 4.1 Relationship Operators

Arrows and symbols express dependency relationships:

| Glyph | Name | Unicode | Meaning |
|-------|------|---------|---------|
| ⇒ | Strong Forward | U+21D2 | Source strongly determines target |
| → | Forward | U+2192 | Source influences target |
| ⇄ | Bidirectional | U+21C4 | Mutual influence |
| ⊳ | Inherits | U+22B3 | Target inherits from source |
| ⊲ | Provides | U+22B2 | Source provides to target |
| ∅ | None | U+2205 | No relationship |

## 4.2 Dependency Weight Scale

| Weight | Meaning | Operator | Cascade Action |
|--------|---------|----------|----------------|
| 0.9-1.0 | Critical | ⇒ | Auto re-infer |
| 0.7-0.8 | Strong | ⇒ | Suggest re-infer |
| 0.5-0.6 | Moderate | → | Flag for review |
| 0.3-0.4 | Weak | → | Note only |
| 0.0-0.2 | Minimal | ∅ | Ignore |

## 4.3 Dependency Rule Format

```python
@dataclass
class DependencyRule:
    """Defines how field changes cascade."""
    
    # Source
    source_category: str         # e.g., 'CHAR_'
    source_tab: int              # 1-6
    source_field: str            # e.g., 'concept'
    
    # Target
    target_category: str         # Same or different category
    target_tab: int
    target_field: str            # '*' for all fields in tab
    
    # Relationship
    operator: str                # ⇒→⇄⊳⊲
    weight: float                # 0.0-1.0
    
    # Scope
    cross_entity: bool = False   # Does this affect other entities?
    
    def to_notation(self) -> str:
        """Convert to compact notation."""
        return (
            f"{self.source_category}{self.source_tab}.{self.source_field} "
            f"{self.operator}({self.weight}) "
            f"{self.target_category}{self.target_tab}.{self.target_field}"
        )
```

## 4.4 Example Dependency Rules

```
CHARACTER Internal Dependencies:
├── CHAR_.①.concept ⇒(0.95) CHAR_.⑤.*           # Concept drives all psychology
├── CHAR_.①.core_tension ⇒(0.90) CHAR_.⑤.dm.*   # Tension drives decision making
├── CHAR_.②.backstory →(0.80) CHAR_.④.avoided   # History affects speech avoidance
├── CHAR_.①.species ⇒(0.85) CHAR_.③.physical    # Species determines physicality
└── CHAR_.②.cultural_bg →(0.70) CHAR_.③.costume # Culture influences dress

LOCATION Internal Dependencies:
├── LOC_.①.type ⇒(0.90) LOC_.②.*               # Type determines physical layout
├── LOC_.②.layout →(0.75) LOC_.③.sensory       # Layout affects sensory details
└── LOC_.④.atmosphere →(0.60) LOC_.⑥.memories  # Atmosphere colors associations

Cross-Entity Dependencies:
├── CHAR_.①.species ⊳(0.80) SPECIES_.②.physical  # Char inherits species traits
├── LOC_.①.biome ⊳(0.85) BIOME_.②.environment   # Location inherits biome
└── CHAR_.①.faction ⇄(0.70) POLITICAL_.⑤.members # Mutual membership link
```

## 4.5 Dependency Code

```python
from enum import Enum

class DependencyOperator(Enum):
    STRONG_FORWARD = "⇒"    # Critical influence
    FORWARD = "→"           # Standard influence
    BIDIRECTIONAL = "⇄"     # Mutual influence
    INHERITS = "⊳"          # Pulls from source
    PROVIDES = "⊲"          # Pushes to target
    NONE = "∅"              # No relationship

OPERATOR_GLYPHS = {op.name: op.value for op in DependencyOperator}

# Cascade action thresholds
CASCADE_THRESHOLDS = {
    'auto_reinfer': 0.8,    # Automatically re-infer affected field
    'suggest_reinfer': 0.6, # Suggest re-inference
    'flag_review': 0.4,     # Flag for manual review
    'note_only': 0.2,       # Just note the change
}
```

---

# 5. STATUS GLYPH SYSTEM

## 5.1 Completion Status Markers

| Glyph | Status | Unicode | Meaning |
|-------|--------|---------|---------|
| ✓ | Complete | U+2713 | Field/section fully populated |
| ✗ | Empty | U+2717 | Field/section has no value |
| ◐ | Partial | U+25D0 | Some values present |
| ◑ | Stale | U+25D1 | Needs update (cascade triggered) |
| ● | Locked | U+25CF | Cannot be edited (core after synthesis) |
| ○ | Unlocked | U+25CB | Can be edited |

## 5.2 Entity Status States

```python
class EntityStatus(Enum):
    PENDING = "pending"           # Awaiting foundation
    FOUNDATION = "foundation"     # In foundation flow
    BUILDING = "building"         # Profile being built
    COMPLETE = "complete"         # All required fields filled
    NEEDS_REVIEW = "needs_review" # Has stale fields from cascade

STATUS_GLYPHS = {
    'complete': '✓',
    'empty': '✗',
    'partial': '◐',
    'stale': '◑',
    'locked': '●',
    'unlocked': '○',
}
```

## 5.3 Completion Calculation

```python
def calculate_completion(entity: dict) -> dict:
    """
    Calculate completion metrics for an entity.
    
    Returns:
        {
            'overall_percent': 75.0,
            'tab_completion': {
                1: {'percent': 100, 'status': '✓'},
                2: {'percent': 80, 'status': '◐'},
                ...
            },
            'required_filled': 15,
            'required_total': 20,
            'optional_filled': 5,
            'stale_count': 2
        }
    """
    # Implementation
    pass
```

---

# 6. SEMANTIC GLYPH SYSTEM

## 6.1 Purpose

Semantic glyphs compress conceptual information to:
- **Reduce token costs** in LLM context
- **Anchor semantic meaning** consistently
- **Enable pattern matching** across content
- **Maintain conceptual fidelity** through transformations

## 6.2 Core Semantic Categories

### 6.2.1 Ontological Glyphs (What things ARE)

| Glyph | Meaning | Unicode | Usage |
|-------|---------|---------|-------|
| ◆ | Entity/Being | U+25C6 | Any discrete thing |
| ◇ | Concept/Abstract | U+25C7 | Ideas, qualities |
| ■ | Physical/Concrete | U+25A0 | Material objects |
| □ | Container/Space | U+25A1 | Locations, holders |
| ▲ | Force/Energy | U+25B2 | Powers, drives |
| ▼ | State/Condition | U+25BC | Status, mood |

### 6.2.2 Relational Glyphs (How things CONNECT)

| Glyph | Meaning | Unicode | Usage |
|-------|---------|---------|-------|
| ↔ | Equals/Same | U+2194 | Identity |
| → | Causes/Leads | U+2192 | Causation |
| ← | From/Because | U+2190 | Origin |
| ↑ | Increases/More | U+2191 | Growth |
| ↓ | Decreases/Less | U+2193 | Reduction |
| ⟷ | Transforms | U+27F7 | Change |

### 6.2.3 Temporal Glyphs (WHEN things happen)

| Glyph | Meaning | Unicode | Usage |
|-------|---------|---------|-------|
| ◀ | Past/Before | U+25C0 | Historical |
| ▶ | Future/After | U+25B6 | Upcoming |
| ⬤ | Present/Now | U+2B24 | Current |
| ⟳ | Recurring | U+27F3 | Cyclical |
| ⤳ | Eventually | U+2933 | Gradual |

### 6.2.4 Emotional/Experiential Glyphs

| Glyph | Meaning | Unicode | Usage |
|-------|---------|---------|-------|
| ♡ | Love/Affection | U+2661 | Positive bond |
| ♢ | Desire/Want | U+2662 | Aspiration |
| ♤ | Conflict/Opposition | U+2664 | Tension |
| ♧ | Mystery/Unknown | U+2667 | Uncertainty |
| ☆ | Important/Key | U+2606 | Significance |
| ★ | Climax/Peak | U+2605 | High point |

### 6.2.5 Narrative Function Glyphs

| Glyph | Meaning | Unicode | Usage |
|-------|---------|---------|-------|
| ⊕ | Addition/Gain | U+2295 | Plot addition |
| ⊖ | Loss/Remove | U+2296 | Plot subtraction |
| ⊗ | Block/Prevent | U+2297 | Obstacle |
| ⊘ | Reveal/Uncover | U+2298 | Discovery |
| ⊙ | Focus/Center | U+2299 | Key moment |
| ⊛ | Transform | U+229B | Character change |

## 6.3 Glyph Composition

Glyphs can combine to express complex concepts:

```
EXAMPLES:

◆→◇         Entity causes concept (character creates idea)
◆♤◆         Entity conflicts with entity (character vs character)
▼⟷▲         State transforms to force (fear becomes power)
◀⊘⬤         Past reveals in present (backstory emerges)
◆↑★         Entity rises to climax (protagonist peaks)
♡⊗♤         Love blocked by conflict (romance obstacle)
◇→■         Concept becomes physical (idea manifests)
□⊙◆         Space centers entity (location defines character)
```

## 6.4 Compressed Context Format

```python
def compress_context(full_context: str) -> str:
    """
    Compress verbose context into glyph notation.
    
    Input:
        "The protagonist Mei, driven by her desire for freedom, 
         conflicts with Lord Zhang who represents the oppressive 
         political system. Her backstory of losing her family 
         motivates her actions in the present."
    
    Output:
        "[CHAR_MEI]◆ ♢(freedom) ♤ [CHAR_LORD_ZHANG]◆⊙[POLITICAL_EMPIRE]
         ◀(family_loss)→⬤(motivation)"
    """
    pass

def expand_context(compressed: str) -> str:
    """
    Expand glyph notation to full prose context.
    """
    pass
```

## 6.5 Semantic Glyph Code

```python
# Complete glyph registry
SEMANTIC_GLYPHS = {
    # Ontological
    'entity': '◆',
    'concept': '◇',
    'physical': '■',
    'space': '□',
    'force': '▲',
    'state': '▼',
    
    # Relational
    'equals': '↔',
    'causes': '→',
    'from': '←',
    'increases': '↑',
    'decreases': '↓',
    'transforms': '⟷',
    
    # Temporal
    'past': '◀',
    'future': '▶',
    'present': '⬤',
    'recurring': '⟳',
    'eventually': '⤳',
    
    # Emotional
    'love': '♡',
    'desire': '♢',
    'conflict': '♤',
    'mystery': '♧',
    'important': '☆',
    'climax': '★',
    
    # Narrative
    'addition': '⊕',
    'loss': '⊖',
    'block': '⊗',
    'reveal': '⊘',
    'focus': '⊙',
    'transform': '⊛',
}

SEMANTIC_GLYPH_REVERSE = {v: k for k, v in SEMANTIC_GLYPHS.items()}


class SemanticEncoder:
    """Encode/decode between prose and glyph notation."""
    
    @staticmethod
    def encode_relationship(
        subject: str,
        predicate: str,
        object: str
    ) -> str:
        """
        Encode a semantic triple.
        
        encode_relationship("[CHAR_MEI]", "desires", "freedom")
        → "[CHAR_MEI]◆♢◇(freedom)"
        """
        pass
    
    @staticmethod
    def decode_notation(notation: str) -> dict:
        """
        Decode glyph notation to structured data.
        
        decode_notation("[CHAR_MEI]◆♢◇(freedom)")
        → {
            'subject': '[CHAR_MEI]',
            'subject_type': 'entity',
            'relation': 'desire',
            'object': 'freedom',
            'object_type': 'concept'
        }
        """
        pass
```

---

# 7. SHOT/FRAME NOTATION

## 7.1 Shot ID Format

For directing phase (optional integration):

```
PATTERN: {Sequence}.{Scene}{Letter}

EXAMPLES:
1.1a    → Sequence 1, Scene 1, Shot A
1.1b    → Sequence 1, Scene 1, Shot B
1.2a    → Sequence 1, Scene 2, Shot A (new scene)
2.1a    → Sequence 2, Scene 1, Shot A (new sequence)
```

## 7.2 Shot Type Codes

| Code | Type | Description |
|------|------|-------------|
| KF | Keyframe | Emotional peak, poster moment |
| DLG | Dialogue | Character speaking |
| RXN | Reaction | Non-verbal response |
| BRL | B-Roll | Establishing, atmosphere |
| INS | Insert | Object detail, props |
| ACT | Action | Movement, blocking |

## 7.3 Shot Size Codes

| Code | Size | Description |
|------|------|-------------|
| ELS | Extreme Long | Vast landscape |
| VLS | Very Long | Full environment |
| LS | Long | Full figure + environment |
| MLS | Medium Long | Knees up |
| MS | Medium | Waist up |
| MCU | Medium Close | Chest up |
| CU | Close Up | Face fills frame |
| ECU | Extreme Close | Feature detail |

---

# 8. COMPLETE REGISTRY

## 8.1 All Glyphs in One Place

```python
"""
morpheus/core/notation.py

Central registry for all notation systems.
"""

from enum import Enum
from dataclasses import dataclass
from typing import Dict, List, Optional
import re


# =============================================================================
# 1. CANONICAL TAGS
# =============================================================================

class EntityCategory(Enum):
    CHARACTER = "CHAR_"
    LOCATION = "LOC_"
    PROP = "PROP_"
    POLITICAL = "POLITICAL_"
    SPECIES = "SPECIES_"
    BIOME = "BIOME_"
    CELESTIAL = "CELESTIAL_"
    TECH = "TECH_"
    STYLE = "STYLE_"
    CULTURE = "CULTURE_"

ENTITY_PREFIXES = [e.value for e in EntityCategory]

TAG_PATTERN = re.compile(r'^\[([A-Z]+)_([A-Z0-9_]+)\]$')
TAG_EXTRACT = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')


# =============================================================================
# 2. TAB GLYPHS
# =============================================================================

TAB_GLYPHS: Dict[int, str] = {
    1: '①', 2: '②', 3: '③',
    4: '④', 5: '⑤', 6: '⑥',
}

CATEGORY_TAB_COUNTS: Dict[str, int] = {
    'CHAR_': 6, 'LOC_': 6, 'PROP_': 5,
    'POLITICAL_': 6, 'SPECIES_': 5, 'BIOME_': 5,
    'CELESTIAL_': 4, 'TECH_': 5, 'STYLE_': 4, 'CULTURE_': 5,
}


# =============================================================================
# 3. FIELD TYPE GLYPHS
# =============================================================================

class FieldType(Enum):
    CORE = "◉"
    STANDARD = "○"
    REFERENCE = "◇"
    LIST = "□"
    DERIVED = "△"
    OPTIONAL = "▽"

FIELD_GLYPHS: Dict[str, str] = {ft.name.lower(): ft.value for ft in FieldType}


# =============================================================================
# 4. DEPENDENCY GLYPHS
# =============================================================================

class DependencyOp(Enum):
    STRONG_FORWARD = "⇒"
    FORWARD = "→"
    BIDIRECTIONAL = "⇄"
    INHERITS = "⊳"
    PROVIDES = "⊲"
    NONE = "∅"

CASCADE_THRESHOLDS: Dict[str, float] = {
    'auto_reinfer': 0.8,
    'suggest_reinfer': 0.6,
    'flag_review': 0.4,
    'note_only': 0.2,
}


# =============================================================================
# 5. STATUS GLYPHS
# =============================================================================

STATUS_GLYPHS: Dict[str, str] = {
    'complete': '✓',
    'empty': '✗',
    'partial': '◐',
    'stale': '◑',
    'locked': '●',
    'unlocked': '○',
}

class EntityStatus(Enum):
    PENDING = "pending"
    FOUNDATION = "foundation"
    BUILDING = "building"
    COMPLETE = "complete"
    NEEDS_REVIEW = "needs_review"


# =============================================================================
# 6. SEMANTIC GLYPHS
# =============================================================================

SEMANTIC_GLYPHS: Dict[str, str] = {
    # Ontological
    'entity': '◆', 'concept': '◇', 'physical': '■',
    'space': '□', 'force': '▲', 'state': '▼',
    
    # Relational
    'equals': '↔', 'causes': '→', 'from': '←',
    'increases': '↑', 'decreases': '↓', 'transforms': '⟷',
    
    # Temporal
    'past': '◀', 'future': '▶', 'present': '⬤',
    'recurring': '⟳', 'eventually': '⤳',
    
    # Emotional
    'love': '♡', 'desire': '♢', 'conflict': '♤',
    'mystery': '♧', 'important': '☆', 'climax': '★',
    
    # Narrative
    'addition': '⊕', 'loss': '⊖', 'block': '⊗',
    'reveal': '⊘', 'focus': '⊙', 'transform': '⊛',
}


# =============================================================================
# 7. SHOT NOTATION
# =============================================================================

SHOT_TYPES: Dict[str, str] = {
    'KF': 'Keyframe',
    'DLG': 'Dialogue',
    'RXN': 'Reaction',
    'BRL': 'B-Roll',
    'INS': 'Insert',
    'ACT': 'Action',
}

SHOT_SIZES: Dict[str, str] = {
    'ELS': 'Extreme Long Shot',
    'VLS': 'Very Long Shot',
    'LS': 'Long Shot',
    'MLS': 'Medium Long Shot',
    'MS': 'Medium Shot',
    'MCU': 'Medium Close Up',
    'CU': 'Close Up',
    'ECU': 'Extreme Close Up',
}

SHOT_ID_PATTERN = re.compile(r'^(\d+)\.(\d+)([a-z])$')


# =============================================================================
# 8. CONFIDENCE TIERS
# =============================================================================

class ConfidenceTier(Enum):
    EXPLICIT = ("explicit", 1.0)
    IMPLIED = ("implied", 0.7)
    SPECULATED = ("speculated", 0.4)
    MANUAL = ("manual", 1.0)
    
    def __init__(self, tier_name: str, weight: float):
        self.tier_name = tier_name
        self.weight = weight


# =============================================================================
# REVERSE LOOKUPS
# =============================================================================

TAB_GLYPH_REVERSE = {v: k for k, v in TAB_GLYPHS.items()}
FIELD_GLYPH_REVERSE = {v: k for k, v in FIELD_GLYPHS.items()}
STATUS_GLYPH_REVERSE = {v: k for k, v in STATUS_GLYPHS.items()}
SEMANTIC_GLYPH_REVERSE = {v: k for k, v in SEMANTIC_GLYPHS.items()}
```

---

# 9. USAGE EXAMPLES

## 9.1 Entity Profile with Glyphs

```
[CHAR_MEI]
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

① ESSENCE                                        ✓ 100%
├── ◉ name: "Mei"
├── ◉ role: "protagonist"
├── ◉ age: "Early 20s"
├── ◇ species: [SPECIES_HUMAN]
├── ◉ concept: "A courtesan who weaponizes beauty..."
└── ◉ core_tension: "Performance vs. Authenticity"

② HISTORY                                        ◐ 80%
├── ○ backstory: "Born to a fallen noble family..."
├── ○ origin: "Northern provinces"
├── ◇ cultural_bg: [CULTURE_ANCESTOR_WORSHIP]
├── ◇ political_aff: [POLITICAL_IRON_LOTUS]
└── ▽ formative_event: ✗ EMPTY

③ EXTERNAL                                       ◑ STALE
├── △ visual_appearance: "Derived from species + age..."
├── ○ costume: "Flowing silk robes in jade green..."
├── ○ movement: "Deliberate, economical, dancer's grace"
└── □ distinguishing_features: ["Jade hairpin", "Scar on palm"]

④ VOICE                                          ✓ 100%
├── ○ speech_pattern: "Formal with occasional sharp wit"
├── ○ vocabulary: "Courtly language, poetic references"
├── □ verbal_tics: ["'As the saying goes...'", "Pauses before key words"]
└── □ avoided_topics: ["Her family", "The northern provinces"]

⑤ PSYCHE                                         ✓ 100%
├── △ dm.when_threatened: "Deploys charm as shield"
├── △ dm.when_vulnerable: "Masks with performance"
├── ○ deep_fear: "Being truly known and rejected"
├── ○ secret_desire: "Genuine connection"
└── ○ core_belief: "Trust is a weapon others wield"

⑥ EMOTIONAL                                      ◐ 60%
├── ○ baseline_mood: "Melancholic longing masked by composure"
├── ○ stress_response: "Becomes more controlled, not less"
├── ▽ joy_expression: ✗ EMPTY
└── ▽ anger_expression: ✗ EMPTY
```

## 9.2 Compressed Context Example

```
FULL CONTEXT (127 tokens):
"Mei is a young woman in her early twenties who works as a courtesan. 
She struggles with the tension between the performance required by her 
profession and her authentic self. Her backstory involves a fallen 
noble family from the northern provinces. She belongs to the Iron Lotus 
faction and practices ancestor worship. She fears being truly known 
and rejected, while secretly desiring genuine human connection."

COMPRESSED (41 tokens):
[CHAR_MEI]◆ ①(courtesan,20s) ◉(performance♤authenticity)
◀(fallen_noble,◇[LOC_NORTHERN]) ⊙[POLITICAL_IRON_LOTUS]
⊙[CULTURE_ANCESTOR_WORSHIP] ▼(fear:⊘+rejection) ♢(connection)

SAVINGS: 68% token reduction
```

## 9.3 Dependency Notation Example

```
CASCADE RULE SET: CHAR_.①.species CHANGE

When [CHAR_MEI].①.species changes from [SPECIES_HUMAN] to [SPECIES_SPIRIT_FOX]:

TRIGGERED CASCADES:
├── CHAR_.①.species ⇒(0.95) CHAR_.③.visual_appearance
│   └── Action: AUTO_REINFER (weight ≥ 0.8)
│
├── CHAR_.①.species ⇒(0.85) CHAR_.③.movement  
│   └── Action: SUGGEST_REINFER (weight ≥ 0.6)
│
├── CHAR_.①.species →(0.70) CHAR_.⑤.instincts
│   └── Action: SUGGEST_REINFER (weight ≥ 0.6)
│
├── CHAR_.①.species ⊳(0.80) SPECIES_.②.physical
│   └── Action: INHERIT_VALUES (cross-entity)
│
└── CHAR_.①.species →(0.50) CHAR_.④.speech_pattern
    └── Action: FLAG_REVIEW (weight ≥ 0.4)
```

---

# 10. IMPLEMENTATION CHECKLIST

## 10.1 Required Modules

```
morpheus/core/
├── notation.py          # This bible as code (central registry)
├── tags.py              # Tag validation, generation, parsing
├── glyphs.py            # Glyph encoding/decoding utilities
├── fields.py            # Field definitions by category
├── dependencies.py      # Dependency rules and cascade logic
└── compression.py       # Context compression/expansion
```

## 10.2 Validation at Every Layer

```python
# API Layer
@router.post("/entities")
async def create_entity(entity: EntityCreate):
    # Validate tag format
    is_valid, error = validate_tag(entity.tag)
    if not is_valid:
        raise HTTPException(400, error)
    
    # Validate category
    if entity.category_prefix not in ENTITY_PREFIXES:
        raise HTTPException(400, f"Invalid category: {entity.category_prefix}")
    
    # ... continue

# Engine Layer
class ContextEngine:
    def compile_context(self, entity: Entity) -> str:
        # Use glyph compression
        compressed = self.compress_with_glyphs(entity)
        return compressed

# LLM Layer
class PromptBuilder:
    def build_inference_prompt(self, field_path: str) -> str:
        # Include glyph legend in system prompt
        # Use compressed context
        pass
```

## 10.3 Test Coverage

```python
# tests/test_notation.py

def test_tag_validation():
    assert validate_tag("[CHAR_MEI]")[0] == True
    assert validate_tag("[char_mei]")[0] == False
    assert validate_tag("CHAR_MEI")[0] == False
    assert validate_tag("[INVALID_MEI]")[0] == False

def test_tag_generation():
    assert generate_tag("Lord Zhang", EntityCategory.CHARACTER) == "[CHAR_LORD_ZHANG]"
    assert generate_tag("The Jade Pavilion", EntityCategory.LOCATION) == "[LOC_JADE_PAVILION]"

def test_glyph_encoding():
    assert TAB_GLYPHS[1] == '①'
    assert FIELD_GLYPHS['core'] == '◉'
    assert SEMANTIC_GLYPHS['conflict'] == '♤'

def test_compression_ratio():
    full = "Long context string..."
    compressed = compress_context(full)
    assert len(compressed) < len(full) * 0.5  # At least 50% reduction
```

---

**END OF NOTATION BIBLE**

```
Document Version: 1.0
Last Updated: 2025-01-01
Authority: CANONICAL - All code must conform
```
