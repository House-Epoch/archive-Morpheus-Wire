"""The world vocab tree — the shared symbolic element language.

``vocab.py`` is the solver-OUTPUT vocabulary (camera, screen, facing).
This module is the world-ELEMENT vocabulary: a hierarchical, runtime-
extensible registry of typed categories and namespaced kinds that chat
intake, the worldgraph DAG, acts, fullness logic, and rendering all speak.

Architecture (registry > enum):

  * ``WorldElementType`` is the CLOSED core: five branch roots plus the
    mid-level categories (path, waterway, building, character, ...).
  * ``WorldTaxonomyRegistry`` is the OPEN part: every category's named
    subtypes auto-expand into namespaced kind entries (``path.lane``,
    ``waterway.canal``, ``building.temple``), and agents may register new
    kinds at runtime. World-local kinds ride the world doc's meta as an
    overlay patch, so a world that invented ``waterway.moon_canal`` in one
    session validates and renders it in the next.
  * Fast symbolic ingestion: ``resolve_kind("cobblestone lane") ->
    "path.lane"`` via alias/contains/fuzzy tiers with NO LLM call; an
    optional LLM hook fires only on a total miss, and its answer is cached
    as a session alias so the second occurrence is free.
    ``emit_prompt(category=..., rung=...)`` produces the compact,
    context-sized cheat-sheet slice for system prompts.
  * Containment integration: every entry carries ``rung_affinity`` — the
    containment-ladder rungs (mapcog.ladder.CONTAINMENT_LADDER) where the
    element may appear — alongside element-level ``containment_rules``.
  * CUSTOM rules: unknown kinds ALWAYS resolve to ``custom.<category>``
    (``custom.thing`` with no context), the free text is preserved, and
    validation emits soft repairable violations — it never hard-fails.
    Openness lives inside the contract, not by weakening validation.

Resolution and emission are deterministic (sorted iteration, no clock, no
randomness) except the explicit, opt-in LLM fallback.
"""

from __future__ import annotations

import copy
import difflib
import re
from enum import Enum
from typing import Any, Callable, ClassVar, Literal, Optional, Union

from pydantic import BaseModel, Field

_FUZZY_THRESHOLD = 0.84
_CAT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_KIND_RE = re.compile(
    r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$")

# Containment rungs (MapCog ladder order). Kept local so native3d stays
# hermetic — no mapcog.* imports on the production spatial path.
_FALLBACK_RUNGS = ("world", "region", "settlement", "district", "block",
                   "building", "floor", "unit", "room")
_PROMPT_CATEGORY_ORDER = (
    "path", "waterway", "waterbody", "building", "interior_space",
    "settlement", "greenspace", "utility", "boundary", "prop", "furniture",
    "character", "ground_vehicle", "water_vehicle", "air_vehicle", "vehicle",
)


def _known_rungs() -> tuple[str, ...]:
    return _FALLBACK_RUNGS


def _prompt_category_key(cat: str) -> tuple[int, str]:
    try:
        return (_PROMPT_CATEGORY_ORDER.index(cat), cat)
    except ValueError:
        return (len(_PROMPT_CATEGORY_ORDER), cat)


class VocabError(ValueError):
    """Raised on illegal REGISTRY operations (bad id, unknown parent, bad
    rung, core collision). NEVER raised by resolution or validation — those
    degrade to ``custom.<category>`` / soft violations instead."""


# ---------------------------------------------------------------------------
# The closed core tree: branch roots + mid-level categories. Leaf kinds
# (path.lane, building.temple, ...) live in the registry, not the enum.
# ---------------------------------------------------------------------------
class WorldElementType(str, Enum):
    # branch roots
    GEOGRAPHIC_NATURAL = "geographic_natural"
    INFRASTRUCTURE = "infrastructure"
    BUILT_ENVIRONMENT = "built_environment"
    NARRATIVE_DYNAMIC = "narrative_dynamic"
    UTILITY_EXTENSIBLE = "utility_extensible"

    # geographic / natural
    BIOME_REGION = "biome_region"
    LANDFORM = "landform"
    WATERBODY = "waterbody"
    WATERWAY = "waterway"
    VEGETATION = "vegetation"
    GREENSPACE = "greenspace"

    # infrastructure
    PATH = "path"
    TRAVELWAY = "travelway"
    BOUNDARY = "boundary"
    UTILITY = "utility"

    # built environment
    SETTLEMENT = "settlement"
    BUILDING = "building"
    INTERIOR_SPACE = "interior_space"
    FORTIFICATION = "fortification"

    # narrative / dynamic (for acts)
    CHARACTER = "character"
    PROP = "prop"
    FURNITURE = "furniture"
    VEHICLE = "vehicle"
    GROUND_VEHICLE = "ground_vehicle"
    WATER_VEHICLE = "water_vehicle"
    AIR_VEHICLE = "air_vehicle"
    PLANTING = "planting"
    EVENT = "event"

    # utility / extensible
    GENERIC = "generic"
    CUSTOM = "custom"
    NODE = "node"


TypeLike = Union[WorldElementType, str]

SpatialRep = Literal["point", "polyline", "polygon", "volume", "region"]

# Lightweight environmental state vocabulary — act/world modifiers that
# fullness heuristics may key on (a market is fuller at noon than at night).
STATE_VOCAB: dict[str, tuple[str, ...]] = {
    "weather": ("clear", "rain", "snow", "fog", "storm"),
    "season": ("spring", "summer", "autumn", "winter"),
    "time_of_day": ("dawn", "morning", "noon", "afternoon", "dusk", "night"),
}


def _tid(t: TypeLike) -> str:
    return t.value if isinstance(t, WorldElementType) else str(t)


def _norm(text: str) -> str:
    """casefold + collapse separators. No stemming (it corrupts:
    grass -> gras); the contains/fuzzy tiers absorb morphology instead."""
    return re.sub(r"[-_\s\.]+", " ", str(text).casefold()).strip()


class WorldElementSpec(BaseModel):
    """Everything the system knows about one element type — a category
    (``path``) or a namespaced kind (``path.lane``). Kind entries inherit
    unset metadata from their category via ``effective()``."""

    type: str                                  # "path" or "path.lane"
    parent: Optional[str] = None               # category or another kind
    label: str = ""
    description: str = ""
    aliases: list[str] = Field(default_factory=list)   # normalized synonyms
    subtypes: list[str] = Field(default_factory=list)  # auto-expanded on seed
    rung_affinity: list[str] = Field(default_factory=list)
    typical_properties: dict[str, Any] = Field(default_factory=dict)
    typical_scale: dict[str, Any] = Field(default_factory=dict)
                                # measurement hints, e.g. {"w_m": [2, 12]},
                                # {"levels": [1, 3]} — sanity bands, not law
    spatial_representation: Optional[SpatialRep] = None
    containment_rules: list[str] = Field(default_factory=list)
    rendering_hint: str = ""
    render: dict[str, Any] = Field(default_factory=dict)
                               # concrete draw params: {"preset": "table"}
                               # names an assets.OBJECT_PRESETS entry
    fullness_heuristics: dict[str, Any] = Field(default_factory=dict)
    relationship_templates: list[str] = Field(default_factory=list)
    act_modifiers: dict[str, Any] = Field(default_factory=dict)
    source: str = "core"                       # "core" | "world" | "session"

    def model_post_init(self, __context: Any) -> None:
        self.type = _tid(self.type)
        if self.parent is not None:
            self.parent = _tid(self.parent)
        if not self.label:
            self.label = self.type.split(".")[-1].replace("_", " ")
        self.aliases = sorted({_norm(a) for a in self.aliases if _norm(a)})
        self.containment_rules = sorted(_tid(c) for c in self.containment_rules)
        self.rung_affinity = sorted(set(self.rung_affinity))

    @property
    def category(self) -> str:
        return self.type.split(".")[0]

    @property
    def is_kind(self) -> bool:
        return "." in self.type


# ---------------------------------------------------------------------------
# The registry.
# ---------------------------------------------------------------------------
class WorldTaxonomyRegistry:
    """Core taxonomy + per-world overlay + session cache, one lookup surface.

    ``core()`` returns the seeded shared singleton. For world isolation,
    ``fork()`` gives an independent copy to load a world overlay into.
    """

    _core_instance: ClassVar[Optional["WorldTaxonomyRegistry"]] = None

    def __init__(self, *, seed: bool = True):
        self._entries: dict[str, WorldElementSpec] = {}
        if seed:
            _seed(self)

    # -- lifecycle ---------------------------------------------------------
    @classmethod
    def core(cls) -> "WorldTaxonomyRegistry":
        if cls._core_instance is None:
            cls._core_instance = cls(seed=True)
        return cls._core_instance

    def fork(self) -> "WorldTaxonomyRegistry":
        dup = WorldTaxonomyRegistry(seed=False)
        dup._entries = {k: v.model_copy(deep=True)
                        for k, v in self._entries.items()}
        return dup

    # -- registration ------------------------------------------------------
    def register(self, spec: WorldElementSpec, *,
                 world_local: bool = False) -> WorldElementSpec:
        if world_local and spec.source == "core":
            spec.source = "world"
        pat = _KIND_RE if "." in spec.type else _CAT_RE
        if not pat.match(spec.type):
            raise VocabError(f"bad type id {spec.type!r}: expected snake_case "
                             f"or category.name")
        existing = self._entries.get(spec.type)
        if existing is not None and existing.source == "core" \
                and spec.source != "core":
            raise VocabError(f"cannot replace core type {spec.type!r}")
        if spec.parent is not None and spec.parent not in self._entries:
            raise VocabError(f"unknown parent {spec.parent!r} for {spec.type!r}")
        if spec.is_kind and spec.parent is None:
            cat = spec.category
            if cat not in self._entries:
                raise VocabError(f"unknown category {cat!r} for {spec.type!r}")
            spec.parent = cat
        known = _known_rungs()
        for r in spec.rung_affinity:
            if r not in known:
                raise VocabError(f"{spec.type!r}: unknown rung {r!r}; "
                                 f"expected one of {known}")
        for a in spec.aliases:
            holder = self._alias_owner(a)
            if holder is not None and holder != spec.type:
                raise VocabError(f"alias {a!r} already owned by {holder!r}")
        self._entries[spec.type] = spec
        return spec

    def register_custom_type(self, type_id: str, *, parent: TypeLike,
                             description: str = "",
                             aliases: tuple[str, ...] = (),
                             world_local: bool = True,
                             **fields: Any) -> WorldElementSpec:
        """Runtime extension point: agents introduce new kinds
        mid-conversation. Unspecified metadata inherits from the parent."""
        p = self.get_spec(parent)
        spec = WorldElementSpec(
            type=type_id, parent=p.type, description=description,
            aliases=list(aliases),
            source="world" if world_local else "session", **fields)
        return self.register(spec)

    # -- lookup --------------------------------------------------------------
    def get_spec(self, t: TypeLike) -> WorldElementSpec:
        tid = _tid(t)
        spec = self._entries.get(tid)
        if spec is not None:
            return spec
        if tid.startswith("custom.") and _KIND_RE.match(tid):
            # custom.<anything> is always addressable — synthesized on demand
            return WorldElementSpec(
                type=tid, parent=WorldElementType.CUSTOM.value,
                description="runtime custom kind", source="session")
        raise VocabError(f"unknown element type {tid!r}")

    def has(self, t: TypeLike) -> bool:
        tid = _tid(t)
        return tid in self._entries or tid.startswith("custom.")

    def category_of(self, t: TypeLike) -> str:
        return _tid(t).split(".")[0]

    def ancestors(self, t: TypeLike) -> list[str]:
        chain: list[str] = []
        cur = self.get_spec(t).parent
        while cur is not None and cur not in chain:
            chain.append(cur)
            cur = self._entries[cur].parent if cur in self._entries else None
        return chain

    def expand_type(self, t: TypeLike) -> list[str]:
        """``t`` plus every registered descendant (t first, rest sorted)."""
        tid = _tid(t)
        out = [tid]
        frontier = [tid]
        while frontier:
            cur = frontier.pop()
            for k in sorted(s.type for s in self._entries.values()
                            if s.parent == cur):
                if k not in out:
                    out.append(k)
                    frontier.append(k)
        return [out[0]] + sorted(out[1:])

    def entries(self, *, category: Optional[str] = None,
                rung: Optional[str] = None,
                kinds_only: bool = False) -> list[WorldElementSpec]:
        out = []
        for tid in sorted(self._entries):
            spec = self._entries[tid]
            if kinds_only and not spec.is_kind:
                continue
            if category is not None and spec.category != _tid(category):
                continue
            if rung is not None and rung not in self.effective(spec,
                                                               "rung_affinity"):
                continue
            out.append(spec)
        return out

    def effective(self, spec: WorldElementSpec, field: str) -> Any:
        """A field's value, inheriting up the parent chain while unset."""
        val = getattr(spec, field)
        cur = spec
        while (val in (None, [], {}, "") and cur.parent is not None
               and cur.parent in self._entries):
            cur = self._entries[cur.parent]
            val = getattr(cur, field)
        return val

    # -- containment ---------------------------------------------------------
    def is_compatible(self, container: TypeLike, containee: TypeLike) -> bool:
        """May ``container`` contain ``containee``? True when the containee
        or any of its ancestors appears in the container line's
        containment_rules (category-level rules admit all their kinds).
        custom/generic containees are always placeable — openness never
        blocks placement."""
        cid = _tid(containee)
        if cid.split(".")[0] in (WorldElementType.CUSTOM.value,
                                 WorldElementType.GENERIC.value):
            return True
        try:
            line = [cid] + self.ancestors(cid)
            rules: set[str] = set()
            for holder in [_tid(container)] + self.ancestors(container):
                if holder in self._entries:
                    rules.update(self._entries[holder].containment_rules)
        except VocabError:
            return True                  # unknown types never hard-block
        return any(c in rules for c in line)

    def allowed_on_rung(self, t: TypeLike, rung: str) -> bool:
        try:
            spec = self.get_spec(t)
        except VocabError:
            return True
        affinity = self.effective(spec, "rung_affinity")
        return not affinity or rung in affinity

    # -- fast symbolic ingestion ----------------------------------------------
    def _alias_owner(self, alias: str) -> Optional[str]:
        for tid in sorted(self._entries):
            if alias in self._entries[tid].aliases:
                return tid
        return None

    def _match_table(self, *, category: Optional[str],
                     rung: Optional[str]) -> list[tuple[str, str]]:
        """sorted [(normalized phrase, type_id)], longest phrase first so
        'market square' beats 'square'."""
        rows: list[tuple[str, str]] = []
        for spec in self.entries(category=category, rung=rung):
            rows.append((_norm(spec.type), spec.type))
            rows.append((_norm(spec.label), spec.type))
            for a in spec.aliases:
                rows.append((a, spec.type))
        rows.sort(key=lambda r: (-len(r[0]), r[1]))
        return rows

    def resolve(self, text: str, *, category: Optional[str] = None,
                rung: Optional[str] = None,
                llm: Optional[Callable[[str], str]] = None) -> dict[str, Any]:
        """Free text -> {"id", "method", "confidence"}. Tiers: exact/alias
        -> token-contains -> fuzzy -> optional LLM -> custom.<category>.
        Never raises; the original text is preserved on a custom miss."""
        q = _norm(text)
        table = self._match_table(category=category, rung=rung)

        # Prefer exact type-id hits over equal-length aliases (e.g. bare
        # "fixture" / "structure" must resolve to the core categories, not
        # furniture/building aliases that reuse the same word).
        for phrase, tid in table:
            if q == phrase and _norm(tid) == phrase:
                return {"id": tid, "method": "exact", "confidence": 1.0}
        for phrase, tid in table:                        # exact / alias
            if q == phrase:
                return {"id": tid, "method": "alias", "confidence": 1.0}
        q_tokens = q.split()
        for phrase, tid in table:                        # token-contains
            p_tokens = phrase.split()
            if p_tokens and all(t in q_tokens for t in p_tokens):
                return {"id": tid, "method": "contains", "confidence": 0.9}
        best = ("", "", 0.0)                             # fuzzy
        for phrase, tid in table:
            r = difflib.SequenceMatcher(None, q, phrase).ratio()
            if r > best[2]:
                best = (phrase, tid, r)
        if best[2] >= _FUZZY_THRESHOLD:
            return {"id": best[1], "method": "fuzzy",
                    "confidence": round(best[2], 3)}

        if llm is not None:                              # opt-in LLM fallback
            hit = self._resolve_llm(text, category=category, rung=rung, llm=llm)
            if hit is not None:
                return hit

        cat = _tid(category) if category else "thing"
        return {"id": f"custom.{cat}", "method": "custom",
                "confidence": 0.0, "text": str(text)}

    def _resolve_llm(self, text: str, *, category, rung, llm) -> Optional[dict]:
        prompt = (
            "Classify the world element below against this vocabulary. "
            "Reply with EXACTLY one existing id, or NEW <category>.<name> "
            "to propose a new kind.\n\n"
            f"{self.emit_prompt(category=category, rung=rung)}\n\n"
            f"Element: {text}")
        try:
            reply = str(llm(prompt)).strip().split()[-1].strip("`'\".")
        except Exception:
            return None
        if self.has(reply) and not reply.startswith("custom."):
            self._cache_alias(reply, text)
            return {"id": reply, "method": "llm", "confidence": 0.8}
        if _KIND_RE.match(reply) and reply.split(".")[0] in self._entries:
            spec = self.register_custom_type(
                reply, parent=reply.split(".")[0], description=str(text),
                aliases=(text,), world_local=False)
            return {"id": spec.type, "method": "llm_new", "confidence": 0.7}
        return None

    def _cache_alias(self, tid: str, text: str) -> None:
        """Cache a resolved phrase as an alias so the next occurrence is a
        tier-1 hit with zero LLM calls."""
        a = _norm(text)
        if a and self._alias_owner(a) is None and tid in self._entries:
            spec = self._entries[tid]
            spec.aliases = sorted(set(spec.aliases) | {a})

    def resolve_kind(self, text: str, *, category: Optional[str] = None,
                     rung: Optional[str] = None,
                     llm: Optional[Callable[[str], str]] = None) -> str:
        """The normalizer: ``resolve_kind("cobblestone lane") -> "path.lane"``."""
        return self.resolve(text, category=category, rung=rung, llm=llm)["id"]

    def emit_prompt(self, *, category: Optional[str] = None,
                    rung: Optional[str] = None,
                    max_chars: int = 3200) -> str:
        """Compact vocab slice for system prompts, grouped per category::

            path (polyline) — a traversable way
              kinds: path.alley path.bridge path.lane path.street ...

        Filtered by category and rung_affinity so a room agent sees
        furnishing-scale kinds and a district agent sees streets and
        canals. Deterministic; hard-capped at max_chars (whole trailing
        groups dropped, category order preserved)."""
        groups: dict[str, list[str]] = {}
        for spec in self.entries(category=category, rung=rung,
                                 kinds_only=True):
            groups.setdefault(spec.category, []).append(spec.type)
        blocks: list[str] = []
        for cat in sorted(groups, key=_prompt_category_key):
            cs = self.get_spec(cat)
            head = f"{cat} ({self.effective(cs, 'spatial_representation')})"
            desc = cs.description.split(".")[0][:70]
            if desc:
                head += f" — {desc}"
            blocks.append(head + "\n  kinds: " + " ".join(sorted(groups[cat])))
        out: list[str] = []
        used = 0
        for block in blocks:
            if used + len(block) + 1 > max_chars:
                break
            out.append(block)
            used += len(block) + 1
        return "\n".join(out)

    # -- fullness / narrative --------------------------------------------------
    def fullness_for(self, t: TypeLike, *, state: Optional[str] = None) -> dict:
        """The fullness heuristics for a type, with the act state's
        overrides folded in (a plaza is fuller when 'bustling' than when
        'abandoned'). This is the dict the REP enrichment / repair loop
        consumes as its density target."""
        spec = self.get_spec(t)
        base = copy.deepcopy(self.effective(spec, "fullness_heuristics") or {})
        mods = self.effective(spec, "act_modifiers") or {}
        by_state = mods.get("fullness_by_state") or {}
        if state and state in by_state:
            base.update(copy.deepcopy(by_state[state]))
        return base

    def suggest_children(self, t: TypeLike, *,
                         state: Optional[str] = None) -> list[dict]:
        """Relationship-driven child suggestions (a road implies lamps,
        trees, signage at sensible intervals)."""
        return list(self.fullness_for(t, state=state).get(
            "suggest_children", []))

    # -- persistence (world-local overlay) --------------------------------------
    def to_overlay(self) -> list[dict[str, Any]]:
        return [self._entries[k].model_dump()
                for k in sorted(self._entries)
                if self._entries[k].source == "world"]

    def overlay_patch_op(self) -> dict[str, Any]:
        """The mapcog world-store op persisting this registry's world-local
        kinds: apply via WorldStore.apply_patch, versioned like geometry."""
        return {"op": "set_meta", "key": "vocab_overlay",
                "value": self.to_overlay()}

    def load_world_overlay(self, world_doc: dict[str, Any]) -> int:
        """Load a world doc's vocab overlay (``meta.vocab_overlay``)."""
        n = 0
        for e in (world_doc.get("meta") or {}).get("vocab_overlay") or []:
            spec = WorldElementSpec(**{**e, "source": "world"})
            if spec.type not in self._entries:
                self.register(spec)
                n += 1
        return n

    # -- validation ---------------------------------------------------------------
    def validate_world_elements(self, elements: list[dict[str, Any]],
                                *, rung: Optional[str] = None) -> list[dict]:
        """Check agent-emitted elements. Soft by design: every violation is
        ``repairable: True``; unknown types get the resolver's suggestion.
        Elements: [{"id", "type", "parent_type"?, "properties"?}]."""
        violations: list[dict[str, Any]] = []
        for el in elements or []:
            eid = str(el.get("id") or "?")
            tid = _tid(el.get("type") or "")
            if not self.has(tid):
                guess = self.resolve(tid)
                violations.append({
                    "code": "UNKNOWN_TYPE", "subject": eid,
                    "repairable": True,
                    "detail": f"type {tid!r} not registered",
                    "suggest": guess["id"]})
                continue
            parent = el.get("parent_type")
            if parent and self.has(parent) \
                    and not self.is_compatible(parent, tid):
                violations.append({
                    "code": "CONTAINMENT", "subject": eid,
                    "repairable": True,
                    "detail": f"{_tid(parent)!r} does not contain {tid!r}"})
            if rung is not None and not self.allowed_on_rung(tid, rung):
                violations.append({
                    "code": "RUNG_AFFINITY", "subject": eid,
                    "repairable": True,
                    "detail": f"{tid!r} does not belong on rung {rung!r}"})
        return violations


# ---------------------------------------------------------------------------
# Core seed. Categories carry the rich metadata; their ``subtypes`` lists
# auto-expand into namespaced kind entries that inherit it. The high-value
# categories (BUILDING, PATH, WATERWAY, BIOME_REGION, GREENSPACE, CHARACTER,
# PROP) are fully specified; the rest start lighter and grow in Phase 4.
# ---------------------------------------------------------------------------
_R_OUTDOOR = ["region", "settlement", "district", "block"]
_R_INDOOR = ["floor", "unit", "room"]

# Extra normalized phrases for the kinds free text most often names.
_KIND_ALIASES: dict[str, list[str]] = {
    "prop.lamp": ["lantern", "streetlamp", "street lamp", "lamppost",
                  "streetlight"],
    "prop.table": ["desk"],
    "prop.sign": ["signpost", "signboard"],
    "waterway.canal": ["channel"],
    "waterway.stream": ["creek bed"],
    "building.residence": ["dwelling", "cottage", "house", "home"],
    "building.inn": ["tavern", "lodge"],
    "building.temple": ["shrine"],
    "building.tea_house": ["teahouse"],
    "building.shop": ["store", "storefront"],
    "building.market_hall": ["market"],
    "path.trail": ["footpath", "dirt path"],
    "greenspace.city_park": ["public park"],
    "boundary.city_wall": ["rampart", "town wall"],
    "utility.well": ["waterwell"],
    "vehicle.ground": ["ground vehicle", "land vehicle", "road vehicle"],
    "vehicle.ground.small": ["small ground vehicle", "cart", "rickshaw",
                             "motorcycle"],
    "vehicle.ground.medium": ["medium ground vehicle", "car", "truck",
                              "van", "wagon"],
    "vehicle.ground.large": ["large ground vehicle", "bus",
                             "large truck", "armored vehicle"],
    "vehicle.ground.huge": ["huge ground vehicle", "train car",
                            "heavy transport"],
    "vehicle.water": ["water vehicle", "watercraft", "vessel"],
    "vehicle.water.small": ["small water vehicle", "rowboat", "canoe",
                            "jet ski"],
    "vehicle.water.medium": ["medium water vehicle", "motorboat",
                             "patrol boat", "fishing boat"],
    "vehicle.water.large": ["large water vehicle", "ship", "ferry",
                            "yacht"],
    "vehicle.water.huge": ["huge water vehicle", "cargo ship", "tanker",
                           "warship"],
    "vehicle.air": ["air vehicle", "aircraft"],
    "vehicle.air.small": ["small air vehicle", "small plane",
                          "helicopter", "drone"],
    "vehicle.air.medium": ["medium air vehicle", "medium plane",
                           "attack helicopter"],
    "vehicle.air.large": ["large air vehicle", "airliner",
                          "large helicopter", "bomber"],
    "vehicle.air.huge": ["huge air vehicle", "airship", "cargo plane",
                         "flying fortress"],
}

# Render metadata for kinds the 3D overlay can draw today — "preset" names
# an assets.OBJECT_PRESETS entry. Renderers consult this via
# effective(spec, "render") BEFORE their legacy string dispatch.
_KIND_RENDER: dict[str, dict] = {
    "prop.table": {"preset": "table"},
    "prop.tea_set": {"preset": "tea_set"},
    "prop.crate": {"preset": "crate"},
    "prop.chair": {"preset": "stool"},
    "prop.lamp": {"preset": "pillar"},
    "prop.statue": {"preset": "pillar"},
    "prop.cart": {"preset": "crate"},
    "furniture.table": {"preset": "table"},
    "furniture.chair": {"preset": "stool"},
    "furniture.bed": {"preset": "crate"},
    "furniture.shelf": {"preset": "crate"},
    "furniture.door": {"preset": "screen"},
    "furniture.window": {"preset": "screen"},
    "ground_vehicle.cart": {"preset": "cart"},
    "ground_vehicle.wagon": {"preset": "cart"},
    "ground_vehicle.car": {"preset": "car"},
    "water_vehicle.rowboat": {"preset": "boat"},
    "water_vehicle.canoe": {"preset": "boat"},
    "vehicle.ground.small": {"preset": "cart"},
    "vehicle.ground.medium": {"preset": "car"},
    "vehicle.ground.large": {"preset": "car"},
    "vehicle.ground.huge": {"preset": "car"},
    "vehicle.water.small": {"preset": "boat"},
    "vehicle.water.medium": {"preset": "boat"},
    "vehicle.water.large": {"preset": "boat"},
    "vehicle.water.huge": {"preset": "boat"},
    "vehicle.air.small": {"preset": "car"},
    "vehicle.air.medium": {"preset": "car"},
    "vehicle.air.large": {"preset": "car"},
    "vehicle.air.huge": {"preset": "car"},
}


def _seed(reg: WorldTaxonomyRegistry) -> None:
    E = WorldElementType

    def put(**kw: Any) -> WorldElementSpec:
        return reg.register(WorldElementSpec(**kw))

    for root, desc in (
        (E.GEOGRAPHIC_NATURAL, "Natural geography: biomes, landforms, water, vegetation."),
        (E.INFRASTRUCTURE, "Human-made connective tissue: paths, boundaries, utilities."),
        (E.BUILT_ENVIRONMENT, "Settlements, buildings, interiors, fortifications."),
        (E.NARRATIVE_DYNAMIC, "Act-time elements: characters, props, plantings, events."),
        (E.UTILITY_EXTENSIBLE, "Generic, custom, and graph-plumbing types."),
    ):
        put(type=root, description=desc, spatial_representation="region")

    # --- geographic / natural ------------------------------------------------
    put(type=E.BIOME_REGION, parent=E.GEOGRAPHIC_NATURAL,
        description="A climate/ecology region that sets terrain, vegetation "
                    "density, and settlement character beneath it",
        aliases=["biome", "countryside", "wilderness"],
        subtypes=["temperate_forest", "arid", "tropical", "alpine", "wetland",
                  "coastal", "farmland", "meadow", "hills"],
        rung_affinity=["world", "region"],
        typical_properties={"amp_u": 3.5, "roughness": 0.6,
                            "trees_per_ha": 10, "rocks": 2, "fields": False},
        typical_scale={"span_m": [500, 50000]},
        spatial_representation="region",
        containment_rules=[E.LANDFORM, E.WATERBODY, E.WATERWAY, E.VEGETATION,
                           E.GREENSPACE, E.SETTLEMENT, E.PATH, E.BUILDING],
        rendering_hint="terrain_heightfield",
        fullness_heuristics={
            "suggest_children": [
                {"type": "vegetation", "coverage": 0.3},
                {"type": "waterway", "count": [0, 2]},
                {"type": "path", "count": [1, 3]},
                {"type": "landform", "count": [1, 4]}]},
        relationship_templates=["transitions_to", "contains", "borders"],
        act_modifiers={"states": ["lush", "dormant", "storm", "drought"],
                       "default_state": "lush",
                       "fullness_by_state": {
                           "drought": {"suggest_children": [
                               {"type": "vegetation", "coverage": 0.1}]}}})
    put(type=E.LANDFORM, parent=E.GEOGRAPHIC_NATURAL,
        description="A terrain feature: mountain, hill, plain, valley, cliff",
        subtypes=["mountain", "hill", "plain", "valley", "cliff", "cave",
                  "ridge"],
        rung_affinity=["world", "region"],
        spatial_representation="region", rendering_hint="terrain_relief",
        relationship_templates=["overlooks", "shelters", "borders"])
    put(type=E.WATERBODY, parent=E.GEOGRAPHIC_NATURAL,
        description="Standing water: lake, pond, reservoir, sea",
        subtypes=["lake", "pond", "reservoir", "sea", "ocean"],
        rung_affinity=_R_OUTDOOR + ["world"],
        typical_scale={"span_m": [5, 100000]},
        spatial_representation="polygon", rendering_hint="water_polygon",
        relationship_templates=["fed_by", "adjacent_to", "reflects"])
    put(type=E.WATERWAY, parent=E.GEOGRAPHIC_NATURAL,
        description="Flowing water that carves terrain and wants bridges "
                    "where paths cross",
        aliases=["brook"],
        subtypes=["river", "stream", "canal", "creek", "moat"],
        rung_affinity=_R_OUTDOOR + ["world"],
        typical_properties={"flow": "slow|fast|still", "navigable": False},
        typical_scale={"width_m": [1, 40]},
        spatial_representation="polyline", rendering_hint="water_polyline",
        fullness_heuristics={
            "suggest_children": [
                {"type": "vegetation.reeds", "along_banks": True},
                {"type": "utility.dock", "if": "navigable"}],
            "crossing_needs": "path.bridge"},
        relationship_templates=["flows_into", "crosses", "irrigates",
                                "runs_through"],
        act_modifiers={"states": ["calm", "flooded", "frozen", "dry"],
                       "default_state": "calm"})
    put(type=E.VEGETATION, parent=E.GEOGRAPHIC_NATURAL,
        description="Plant cover: forest, meadow, field, orchard, garden",
        subtypes=["forest", "meadow", "grassland", "orchard", "garden",
                  "grove", "hedge", "reeds", "field", "paddock", "tree"],
        rung_affinity=_R_OUTDOOR,
        typical_properties={"density": "sparse|normal|dense"},
        spatial_representation="polygon", rendering_hint="vegetation_scatter",
        relationship_templates=["borders", "shades", "screens", "tended_by"])
    put(type=E.GREENSPACE, parent=E.GEOGRAPHIC_NATURAL,
        description="Deliberate green space inside built areas",
        aliases=["park", "green", "common"],
        subtypes=["city_park", "nature_reserve", "plaza_garden",
                  "courtyard_garden", "courtyard", "yard", "cemetery"],
        rung_affinity=["settlement", "district", "block"],
        typical_scale={"span_m": [10, 800]},
        spatial_representation="polygon", rendering_hint="greenspace_polygon",
        containment_rules=[E.VEGETATION, E.PATH, E.UTILITY, E.PROP,
                           E.PLANTING, E.WATERBODY],
        fullness_heuristics={
            "suggest_children": [
                {"type": "path.trail", "count": [1, 3]},
                {"type": "vegetation", "coverage": 0.5},
                {"type": "prop.bench", "per_100m_path": 2},
                {"type": "utility.fountain", "count": [0, 1]}]},
        relationship_templates=["serves", "adjacent_to", "contains"],
        act_modifiers={"states": ["busy", "quiet", "overgrown", "festive"],
                       "default_state": "quiet"})

    # --- infrastructure ---------------------------------------------------------
    put(type=E.PATH, parent=E.INFRASTRUCTURE,
        description="A traversable way — the connective tissue of every scale",
        aliases=["avenue", "boulevard", "footpath", "track", "walkway"],
        subtypes=["road", "street", "lane", "alley", "trail", "bridge",
                  "tunnel", "boardwalk", "stair", "causeway", "surface"],
        rung_affinity=_R_OUTDOOR,
        typical_properties={"surface": "paved|cobbled|gravel|dirt|wood",
                            "connects": []},
        typical_scale={"width_m": [1, 12]},
        spatial_representation="polyline", rendering_hint="road_polyline",
        containment_rules=[E.PROP, E.PLANTING, E.NODE],
        fullness_heuristics={
            "suggest_children": [
                {"type": "prop.lamp", "interval_m": 25},
                {"type": "planting.street_tree", "interval_m": 12},
                {"type": "prop.sign", "at": "junctions"}],
            "min_connections": 2, "dead_end_needs_reason": True},
        relationship_templates=["connects_to", "crosses", "leads_to",
                                "lined_with"],
        act_modifiers={"states": ["busy", "quiet", "blocked", "abandoned"],
                       "default_state": "quiet",
                       "fullness_by_state": {
                           "busy": {"suggest_children": [
                               {"type": "character", "per_100m": [4, 12]},
                               {"type": "prop.cart", "count": [1, 3]}]},
                           "abandoned": {"suggest_children": []}}})
    put(type=E.TRAVELWAY, parent=E.INFRASTRUCTURE,
        description="Long-range routes between settlements",
        subtypes=["highway", "railway", "waterway_route", "caravan_route"],
        rung_affinity=["world", "region"],
        spatial_representation="polyline", rendering_hint="route_polyline",
        relationship_templates=["connects_to", "serves"])
    put(type=E.BOUNDARY, parent=E.INFRASTRUCTURE,
        description="Dividers and edges: walls, fences, hedges, gates",
        subtypes=["city_wall", "fence", "hedge_line", "gate",
                  "property_line"],
        rung_affinity=_R_OUTDOOR,
        spatial_representation="polyline", rendering_hint="boundary_polyline",
        relationship_templates=["encloses", "separates", "gated_by"])
    put(type=E.UTILITY, parent=E.INFRASTRUCTURE,
        description="Point infrastructure serving daily life",
        subtypes=["well", "fountain", "dock", "pier", "cistern", "aqueduct",
                  "mill_wheel", "market_cross"],
        rung_affinity=["district", "block", "building"],
        spatial_representation="point", rendering_hint="utility_point",
        relationship_templates=["serves", "at"])

    # --- built environment ---------------------------------------------------------
    put(type=E.SETTLEMENT, parent=E.BUILT_ENVIRONMENT,
        description="An inhabited place at any grain, city to farmstead",
        subtypes=["city", "town", "village", "hamlet", "district",
                  "neighborhood", "farmstead", "crossroads"],
        rung_affinity=["region", "settlement", "district"],
        typical_properties={"density": "sparse|normal|dense"},
        typical_scale={"span_m": [50, 20000]},
        spatial_representation="region", rendering_hint="settlement_region",
        containment_rules=[E.SETTLEMENT, E.BUILDING, E.PATH, E.GREENSPACE,
                           E.WATERWAY, E.BOUNDARY, E.UTILITY,
                           E.FORTIFICATION],
        fullness_heuristics={
            "suggest_children": [
                {"type": "path.street", "grid_or_organic": True},
                {"type": "building", "coverage": 0.4},
                {"type": "greenspace", "count": [1, 3]},
                {"type": "utility.well", "per_district": 1}]},
        relationship_templates=["contains", "adjacent_to", "governed_by",
                                "trades_with"],
        act_modifiers={"states": ["bustling", "quiet", "festival", "curfew",
                                  "abandoned"], "default_state": "quiet"})
    put(type=E.BUILDING, parent=E.BUILT_ENVIRONMENT,
        description="A roofed structure with levels and a primary function",
        # "structure" is reserved for the structure.* core category.
        aliases=["edifice", "built form"],
        subtypes=["residence", "temple", "palace", "tea_house", "shop",
                  "tower", "warehouse", "market_hall", "inn", "workshop",
                  "stable", "gatehouse", "barn"],
        rung_affinity=["district", "block", "building"],
        typical_properties={"levels": 1, "style": "", "primary_function": ""},
        typical_scale={"footprint_m": [4, 40], "levels": [1, 8]},
        spatial_representation="volume", rendering_hint="building_mass",
        containment_rules=[E.INTERIOR_SPACE, E.PROP, E.FURNITURE],
        fullness_heuristics={
            "suggest_children": [
                {"type": "interior_space", "per_level": [2, 6]},
                {"type": "prop.sign", "if": "public_facing"}],
            "levels_by_function": {"tower": [3, 8], "residence": [1, 3],
                                   "warehouse": [1, 2]}},
        relationship_templates=["faces", "adjacent_to", "owned_by",
                                "entered_from"],
        act_modifiers={"states": ["open", "closed", "lit", "dark", "ruined"],
                       "default_state": "open"})
    put(type=E.INTERIOR_SPACE, parent=E.BUILT_ENVIRONMENT,
        description="A space inside or framed by a building — the leaf "
                    "scene the engine renders",
        aliases=["chamber"],
        subtypes=["room", "hall", "courtyard", "corridor", "cellar",
                  "attic", "kitchen", "workshop_room", "level"],
        rung_affinity=_R_INDOOR,
        typical_properties={"grid": {"width": 8, "depth": 8}},
        spatial_representation="volume", rendering_hint="room_scene",
        containment_rules=[E.PROP, E.FURNITURE, E.CHARACTER, E.PLANTING],
        fullness_heuristics={
            "suggest_children": [{"type": "prop", "count_by_function": True},
                                 {"type": "character", "count": [0, 4]}],
            "bare_room_needs_reason": True},
        relationship_templates=["opens_to", "overlooks", "part_of"],
        act_modifiers={"states": ["tidy", "disturbed", "crowded", "empty"],
                       "default_state": "tidy"})
    put(type=E.FORTIFICATION, parent=E.BUILT_ENVIRONMENT,
        description="Defensive works: walls, towers, gatehouses, keeps",
        subtypes=["wall_segment", "watchtower", "keep", "bastion"],
        rung_affinity=["settlement", "district", "block"],
        spatial_representation="volume", rendering_hint="fortification_mass",
        containment_rules=[E.INTERIOR_SPACE],
        relationship_templates=["defends", "part_of", "overlooks"])

    # --- narrative / dynamic ---------------------------------------------------------
    put(type=E.CHARACTER, parent=E.NARRATIVE_DYNAMIC,
        description="A posable mannequin in acts: posture, expression, "
                    "clothing, held props",
        aliases=["person", "cast", "mannequin", "figure", "npc"],
        subtypes=["human", "animal"],
        rung_affinity=_R_INDOOR + ["block", "district"],
        typical_properties={
            "posture": "standing|sitting|crouching|kneeling|lying|falling",
            "expression": "", "clothing": "", "holding": []},
        spatial_representation="point", rendering_hint="articulated_figure",
        containment_rules=[E.PROP],       # held / carried
        fullness_heuristics={"crowd_by_state": {
            "bustling": [6, 20], "quiet": [0, 3], "abandoned": [0, 0]}},
        relationship_templates=["talks_to", "faces", "holds", "follows",
                                "owns", "serves", "employs", "married_to",
                                "rivals", "parent_of"],
        act_modifiers={"per_beat": ["position", "posture", "expression",
                                    "holding", "facing"]})
    put(type=E.PROP, parent=E.NARRATIVE_DYNAMIC,
        description="A placeable object, indoors or out",
        aliases=["object", "item", "furniture"],
        subtypes=["table", "chair", "bench", "lamp", "sign", "stall",
                  "tea_set", "bonsai", "statue", "cart", "crate", "fire",
                  "shelf", "bed", "mat"],
        rung_affinity=_R_INDOOR + ["block", "district"],
        typical_properties={"shape": "box|low_box|cylinder|pillar|sphere|cone",
                            "portable": False},
        typical_scale={"size_m": [0.2, 4.0]},
        spatial_representation="point", rendering_hint="struct_shape",
        fullness_heuristics={"cluster_with": ["prop", "character"]},
        relationship_templates=["on", "beside", "held_by", "belongs_to"],
        act_modifiers={"per_beat": ["position", "state"],
                       "states": ["intact", "moved", "broken", "missing"]})
    put(type=E.FURNITURE, parent=E.NARRATIVE_DYNAMIC,
        description="Furniture and architectural interactables with state "
                    "and attachment points for characters",
        # "fixture" is reserved for the fixture.* core category.
        aliases=["furnishing", "seat"],
        subtypes=["chair", "table", "bed", "shelf", "door", "window",
                  "cabinet", "counter", "bench", "stool", "screen", "sofa"],
        rung_affinity=_R_INDOOR + ["block"],
        typical_properties={"state": "open|closed|occupied|empty",
                            "attachment_points": []},
        typical_scale={"size_m": [0.3, 4.0]},
        spatial_representation="point", rendering_hint="interactive_furniture",
        containment_rules=[E.PROP, E.CHARACTER],
        fullness_heuristics={"cluster_with": ["character", "prop"]},
        relationship_templates=["supports", "seats", "opens_to", "blocks"],
        act_modifiers={"per_beat": ["state", "occupant"],
                       "states": ["empty", "occupied", "open", "closed"]})
    put(type=E.VEHICLE, parent=E.NARRATIVE_DYNAMIC,
        description="Movable containers that carry characters or props",
        aliases=["transport", "conveyance", "mount"],
        rung_affinity=["region", "settlement", "district", "block"] + _R_INDOOR,
        typical_properties={"capacity": 1,
                            "movement_domain": "ground|water|air",
                            "locomotion": "ground|water|air"},
        spatial_representation="point", rendering_hint="vehicle_body",
        containment_rules=[E.CHARACTER, E.PROP],
        relationship_templates=["carries", "driven_by", "travels_on"],
        act_modifiers={"per_beat": ["position", "state", "occupants"],
                       "states": ["parked", "moving", "occupied", "empty"]})
    for domain, label, capacity, dims, hint in (
            ("ground", "ground vehicle", 2,
             {"small": [1.2, 2.5], "medium": [2.0, 5.0],
              "large": [2.5, 9.0], "huge": [3.0, 30.0]},
             "vehicle_ground"),
            ("water", "water vehicle", 4,
             {"small": [1.0, 4.0], "medium": [2.0, 8.0],
              "large": [4.0, 30.0], "huge": [8.0, 300.0]},
             "vehicle_water"),
            ("air", "air vehicle", 1,
             {"small": [0.6, 12.0], "medium": [8.0, 20.0],
              "large": [20.0, 80.0], "huge": [60.0, 250.0]},
             "vehicle_air"),
    ):
        put(type=f"vehicle.{domain}", parent=E.VEHICLE,
            label=label,
            description=f"{label.title()} domain for act-time movement",
            rung_affinity=["region", "settlement", "district", "block"],
            typical_properties={"movement_domain": domain,
                                "locomotion": domain,
                                "capacity": capacity,
                                "typical_dimensions": dims},
            spatial_representation="point", rendering_hint=hint,
            containment_rules=[E.CHARACTER, E.PROP],
            relationship_templates=["carries", "driven_by", "travels_on"])
        for size, span in dims.items():
            put(type=f"vehicle.{domain}.{size}",
                parent=f"vehicle.{domain}",
                label=f"{size} {label}",
                description=f"{size.title()} {label} movement container",
                rung_affinity=["region", "settlement", "district", "block"],
                typical_properties={
                    "movement_domain": domain,
                    "locomotion": domain,
                    "capacity": {"small": max(1, capacity // 2),
                                 "medium": capacity,
                                 "large": capacity * 3,
                                 "huge": capacity * 12}[size],
                    "typical_dimensions": {"length_m": span}},
                typical_scale={"length_m": span},
                spatial_representation="point", rendering_hint=hint,
                containment_rules=[E.CHARACTER, E.PROP],
                relationship_templates=["carries", "driven_by",
                                        "travels_on"])
    put(type=E.GROUND_VEHICLE, parent=E.VEHICLE,
        description="Ground vehicles and mounts that travel on paths, streets, "
                    "roads, or firm terrain",
        aliases=["road vehicle", "land vehicle"],
        subtypes=["small", "medium", "large", "huge", "cart", "rickshaw",
                  "motorcycle", "car", "truck", "van", "wagon", "bus",
                  "train_car", "horse", "mount"],
        rung_affinity=["region", "settlement", "district", "block"],
        typical_properties={"movement_domain": "ground",
                            "locomotion": "ground",
                            "capacity": 2,
                            "typical_dimensions": {
                                "small": [1.2, 2.5],
                                "medium": [2.0, 5.0],
                                "large": [2.5, 9.0],
                                "huge": [3.0, 30.0]}},
        spatial_representation="point", rendering_hint="vehicle_ground",
        containment_rules=[E.CHARACTER, E.PROP])
    put(type=E.WATER_VEHICLE, parent=E.VEHICLE,
        description="Water vehicles that travel on waterways or waterbodies",
        aliases=["watercraft", "vessel"],
        subtypes=["small", "medium", "large", "huge", "rowboat", "canoe",
                  "jet_ski", "motorboat", "patrol_boat", "fishing_boat",
                  "ship", "ferry", "yacht", "cargo_ship", "tanker",
                  "warship"],
        rung_affinity=["region", "settlement", "district", "block"],
        typical_properties={"movement_domain": "water",
                            "locomotion": "water",
                            "capacity": 4,
                            "typical_dimensions": {
                                "small": [1.0, 4.0],
                                "medium": [2.0, 8.0],
                                "large": [4.0, 30.0],
                                "huge": [8.0, 300.0]}},
        spatial_representation="point", rendering_hint="vehicle_water",
        containment_rules=[E.CHARACTER, E.PROP])
    put(type=E.AIR_VEHICLE, parent=E.VEHICLE,
        description="Air vehicles that travel above terrain",
        aliases=["aircraft", "plane", "helicopter", "drone"],
        subtypes=["small", "medium", "large", "huge", "small_plane",
                  "helicopter", "drone", "medium_plane",
                  "attack_helicopter", "airliner", "large_helicopter",
                  "bomber", "airship", "cargo_plane", "flying_fortress"],
        rung_affinity=["region", "settlement", "district", "block"],
        typical_properties={"movement_domain": "air",
                            "locomotion": "air",
                            "capacity": 1,
                            "typical_dimensions": {
                                "small": [0.6, 12.0],
                                "medium": [8.0, 20.0],
                                "large": [20.0, 80.0],
                                "huge": [60.0, 250.0]}},
        spatial_representation="point", rendering_hint="vehicle_air",
        containment_rules=[E.CHARACTER, E.PROP])
    put(type=E.PLANTING, parent=E.NARRATIVE_DYNAMIC,
        description="Deliberate plant placement: a row, cluster, or single "
                    "specimen",
        subtypes=["row", "cluster", "single", "street_tree", "flowerbed",
                  "orchid_row"],
        rung_affinity=_R_INDOOR + ["block", "district"],
        spatial_representation="point", rendering_hint="planting_point",
        relationship_templates=["lines", "decorates", "tended_by"],
        act_modifiers={"states": ["thriving", "wilting", "dead"],
                       "default_state": "thriving"})
    put(type=E.EVENT, parent=E.NARRATIVE_DYNAMIC,
        description="A story moment binding acts to timeline markers; "
                    "carries no geometry",
        aliases=["beat", "moment"],
        subtypes=["arrival", "confrontation", "departure", "discovery"],
        spatial_representation="point",
        relationship_templates=["occurs_at", "involves", "follows"])

    # --- utility / extensible ---------------------------------------------------------
    put(type=E.GENERIC, parent=E.UTILITY_EXTENSIBLE,
        description="Typed-but-unclassified; better than free text, weaker "
                    "than a real type",
        spatial_representation="point", rendering_hint="struct_shape")
    put(type=E.CUSTOM, parent=E.UTILITY_EXTENSIBLE,
        description="The open door: unresolved or user-defined elements "
                    "land here with their text preserved; never an error",
        spatial_representation="point", rendering_hint="struct_shape")
    put(type=E.NODE, parent=E.UTILITY_EXTENSIBLE,
        description="Graph plumbing: an anchor or connection point other "
                    "elements reference",
        subtypes=["junction", "anchor", "portal_point"],
        spatial_representation="point",
        relationship_templates=["anchors", "joins"])

    # --- worldform STRUCT_SHAPES coverage kinds (honest, not 232 meshes) ------
    # Fixture / solid / structure are core categories so catalog kind_ids
    # (fixture.toilet, solid.cone, structure.building, ...) resolve via has().
    put(type="fixture", parent=E.NARRATIVE_DYNAMIC,
        description="Plumbing and appliance fixtures for interior mesh coverage",
        subtypes=["toilet", "sink", "tub", "stove", "fridge"],
        rung_affinity=_R_INDOOR + ["block"],
        typical_scale={"size_m": [0.4, 2.0]},
        spatial_representation="point",
        rendering_hint="interactive_furniture",
        relationship_templates=["on", "beside", "belongs_to"],
        act_modifiers={"per_beat": ["state"],
                       "states": ["intact", "open", "closed", "broken"]})
    put(type="solid", parent=E.UTILITY_EXTENSIBLE,
        description="Primitive renderer solids from the STRUCT_SHAPES mesh enum "
                    "(honest primitives; not bespoke architectural taxonomy)",
        subtypes=["cone", "cylinder", "flat", "slab", "sphere", "box", "low_box"],
        rung_affinity=_R_INDOOR + ["block", "building"],
        typical_scale={"size_m": [0.2, 8.0]},
        spatial_representation="point",
        rendering_hint="struct_shape",
        relationship_templates=["on", "beside"])
    put(type="structure", parent=E.BUILT_ENVIRONMENT,
        description="Coarse structure shells, niches, and posts for mesh enum "
                    "coverage (prefab modules; not a full building typology)",
        subtypes=["alcove", "building", "building_shell", "pillar"],
        rung_affinity=["district", "block", "building"] + _R_INDOOR,
        typical_scale={"footprint_m": [0.4, 40]},
        spatial_representation="volume",
        rendering_hint="building_mass",
        relationship_templates=["adjacent_to", "part_of", "faces"])

    # Auto-expand every category's subtypes into namespaced kind entries
    # (path.lane, building.temple, ...) inheriting the category metadata.
    for cat in [s for s in list(reg._entries.values()) if not s.is_kind]:
        for sub in cat.subtypes:
            kid = f"{cat.type}.{sub}"
            if kid not in reg._entries:
                alias = sub.replace("_", " ")
                # a subtype name shared by two categories (e.g. "meadow" in
                # biome_region and vegetation) stays resolvable by full id;
                # the bare alias goes to whichever category seeded first
                free = reg._alias_owner(_norm(alias)) is None
                reg.register(WorldElementSpec(
                    type=kid, parent=cat.type,
                    aliases=[alias] if free else [],
                    description=""))

    # Alias enrichment for high-traffic kinds — each extra phrase here is
    # an ingestion that never needs the fuzzy tier or an LLM call.
    for kid, extra in _KIND_ALIASES.items():
        spec = reg._entries[kid]
        fresh = []
        for a in extra:
            owner = reg._alias_owner(_norm(a))
            if owner in (None, kid) or (
                    kid.startswith("vehicle.")
                    and str(owner or "").endswith(
                        tuple("." + x for x in (
                            "cart", "rickshaw", "motorcycle", "car",
                            "truck", "van", "wagon", "bus", "train_car",
                            "rowboat", "canoe", "jet_ski", "motorboat",
                            "patrol_boat", "fishing_boat", "ship", "ferry",
                            "yacht", "cargo_ship", "tanker", "warship",
                            "small_plane", "helicopter", "drone",
                            "medium_plane", "attack_helicopter", "airliner",
                            "large_helicopter", "bomber", "airship",
                            "cargo_plane", "flying_fortress")))):
                fresh.append(a)
        spec.aliases = sorted(set(spec.aliases) | {_norm(a) for a in fresh})

    # Render enrichment: presets the 3D overlay can draw right now.
    for kid, render in _KIND_RENDER.items():
        reg._entries[kid].render = dict(render)


# ---------------------------------------------------------------------------
# Module-level convenience surface over the shared core registry.
# ---------------------------------------------------------------------------
def _core() -> WorldTaxonomyRegistry:
    return WorldTaxonomyRegistry.core()


def get_spec(t: TypeLike) -> WorldElementSpec:
    return _core().get_spec(t)


def is_compatible(container: TypeLike, containee: TypeLike) -> bool:
    return _core().is_compatible(container, containee)


def expand_type(t: TypeLike) -> list[str]:
    return _core().expand_type(t)


def register_custom_type(type_id: str, *, parent: TypeLike,
                         **kw: Any) -> WorldElementSpec:
    return _core().register_custom_type(type_id, parent=parent, **kw)


def resolve_kind(text: str, **kw: Any) -> str:
    return _core().resolve_kind(text, **kw)


def resolve_element(text: str, **kw: Any) -> dict[str, Any]:
    return _core().resolve(text, **kw)


def emit_prompt(**kw: Any) -> str:
    return _core().emit_prompt(**kw)


def validate_world_elements(elements: list[dict[str, Any]],
                            **kw: Any) -> list[dict[str, Any]]:
    return _core().validate_world_elements(elements, **kw)


__all__ = [
    "WorldElementType", "WorldElementSpec", "WorldTaxonomyRegistry",
    "VocabError", "STATE_VOCAB",
    "get_spec", "is_compatible", "expand_type", "register_custom_type",
    "resolve_kind", "resolve_element", "emit_prompt",
    "validate_world_elements",
]
