"""Run policy: creative freedom + scope as pipeline behaviour, not just prose.

Before this module, `creative_freedom` and `scope` only selected which markdown
file got pasted into the system prompt. Sampling temperature was a constant,
beat density ignored scope entirely, and the scope files leaned on token-count
"budgets" that nothing measured and no agent could act on.

Here both knobs become a resolved :class:`RunPolicy` that drives:

* sampling temperature per phase
* scene / beat / event floors **and** ceilings, which stop the continuation loops
* how many continuation passes each phase is allowed
* how much source context is padded around an excerpt
* a directive block, carrying the resolved numbers, injected into every prompt

Scope is expressed as *narrative structure* (act shape, container sizes,
coverage mode) rather than a token count, because a token count is not a
decision an agent can make while writing one scene.
"""

from __future__ import annotations

from dataclasses import dataclass, field

FREEDOM_KEYS = ("strict", "balanced", "creative")
SCOPE_KEYS = ("full-feature", "feature-length", "short-film", "comic", "trailer")

DEFAULT_FREEDOM = "balanced"
DEFAULT_SCOPE = "full-feature"

# Phases whose job is structural resolution rather than invention. They run
# cooler than the narrative phases at every freedom level.
STRUCTURAL_PHASES = ("enrich", "frames")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass(frozen=True)
class FreedomPolicy:
    """What the user's creative-freedom choice is allowed to change."""

    key: str
    label: str
    temperature: float
    # Multiplies scope floors/ceilings — creative writes a bigger piece than
    # the same scope under strict, from the same source.
    density_multiplier: float
    # Extra source lines resolved around each excerpt. Strict leans on source,
    # so it gets a wider window; creative treats source as a seed.
    excerpt_pad: int
    source_authority: str
    may_invent_entities: bool
    may_author_dialogue: bool
    may_invent_atmosphere: bool
    directive: str

    def temperature_for(self, phase: str) -> float:
        """Structural phases sample cooler so geometry and pointers stay stable."""
        base = self.temperature
        if phase in STRUCTURAL_PHASES:
            base -= 0.15
        return round(_clamp(base, 0.15, 1.0), 2)


@dataclass(frozen=True)
class ScopePolicy:
    """What the user's scope choice is allowed to change.

    Deliberately structural. `scene_ceiling`/`beat_ceiling` are the first real
    upper bounds in the pipeline — previously only trailer and short-film had
    any cap at all, and nothing enforced the caps that did exist.
    """

    key: str
    label: str
    medium: str
    act_shape: tuple[str, ...]
    coverage_mode: str
    scene_floor: int
    scene_ceiling: int
    beat_floor: int
    beat_ceiling: int
    event_floor: int
    event_ceiling: int
    scene_passes: int
    beat_passes: int
    # Scenes implied per 100 source lines. Replaces the ad-hoc `lines // 50`.
    scenes_per_100_lines: float
    structure_directive: str
    # Role prompt overlays live in agent_prompts/scope/<key>/<role_file>.
    prompt_overlay_dir: str = ""

    def overlay_dir(self) -> str:
        return self.prompt_overlay_dir or self.key


@dataclass(frozen=True)
class RunPolicy:
    """Resolved freedom x scope for one pipeline run."""

    freedom: FreedomPolicy
    scope: ScopePolicy
    line_count: int = 0
    key_event_count: int = 0
    _scene_target: tuple[int, int] = field(default=(0, 0), repr=False)

    # ---- targets -------------------------------------------------------

    def scene_target(self) -> int:
        """Floor: keep asking for scenes until this many exist."""
        return self._scene_band()[0]

    def scene_ceiling(self) -> int:
        """Ceiling: stop the continuation loop here regardless of has_more."""
        return self._scene_band()[1]

    def _scene_band(self) -> tuple[int, int]:
        """Ceiling is the scope's; the floor is clamped to it, never the reverse.

        Source size and key-event count raise the floor — a long manuscript needs
        more containers — but they must not raise the ceiling. A trailer cut from
        a 900-page novel is still a trailer.
        """
        mult = self.freedom.density_multiplier
        ceiling = max(1, int(round(self.scope.scene_ceiling * mult)))
        by_source = int(round(self.line_count * self.scope.scenes_per_100_lines / 100.0))
        floor = max(self.scope.scene_floor, by_source, self.key_event_count)
        floor = max(1, int(round(floor * mult)))
        return min(floor, ceiling), ceiling

    def beat_target(self, scene_summary: str = "") -> int:
        """Beat floor for one scene, scaled by how much that scene carries."""
        mult = self.freedom.density_multiplier
        by_len = len(scene_summary or "") // 120
        floor = max(self.scope.beat_floor, by_len)
        floor = int(round(floor * mult))
        return max(1, min(floor, self.beat_ceiling()))

    def beat_ceiling(self) -> int:
        return max(1, int(round(self.scope.beat_ceiling * self.freedom.density_multiplier)))

    def event_band(self) -> tuple[int, int]:
        mult = self.freedom.density_multiplier
        floor = max(1, int(round(self.scope.event_floor * mult)))
        ceiling = max(floor, int(round(self.scope.event_ceiling * mult)))
        return floor, ceiling

    # ---- loop control --------------------------------------------------

    def scene_passes(self) -> int:
        return self.scope.scene_passes

    def beat_passes(self) -> int:
        return self.scope.beat_passes

    def temperature_for(self, phase: str) -> float:
        return self.freedom.temperature_for(phase)

    def excerpt_pad(self) -> int:
        return self.freedom.excerpt_pad

    # ---- prompt surface ------------------------------------------------

    def directive_block(self) -> str:
        """Resolved policy, in the system prompt of every call.

        The agent sees the actual numbers it is being held to instead of a
        token budget it cannot reason about mid-scene.
        """
        scene_floor, scene_ceiling = self._scene_band()
        event_floor, event_ceiling = self.event_band()
        return "\n".join(
            [
                "# RESOLVED RUN POLICY (binding)",
                "",
                f"- Creative freedom: **{self.freedom.label}** — {self.freedom.directive}",
                f"- Scope: **{self.scope.label}** ({self.scope.medium}) — {self.scope.structure_directive}",
                f"- Act shape: {' → '.join(self.scope.act_shape)}",
                f"- Coverage mode: {self.scope.coverage_mode}",
                f"- Source authority: {self.freedom.source_authority}",
                "",
                "## Density band (structural, not a token budget)",
                f"- Scenes for the whole story: **{scene_floor}–{scene_ceiling}**",
                f"- Beats per scene: **{self.beat_target()}–{self.beat_ceiling()}**",
                f"- Events per beat: **{event_floor}–{event_ceiling}**",
                "- Write to the band. Below the floor the piece is under-built; "
                "above the ceiling it stops being this scope and becomes a different medium.",
                "- The band is the density contract. Do not trade it for brevity, "
                "and do not exceed it to seem thorough.",
                "",
                "## Invention permissions",
                f"- New cast / locations / props / factions: **{'allowed' if self.freedom.may_invent_entities else 'forbidden'}**",
                f"- Authoring dialogue not present in source: **{'allowed' if self.freedom.may_author_dialogue else 'forbidden'}**",
                f"- Authoring atmosphere not evidenced in source: **{'allowed' if self.freedom.may_invent_atmosphere else 'forbidden — infer only from source evidence'}**",
            ]
        )


FREEDOMS: dict[str, FreedomPolicy] = {
    "strict": FreedomPolicy(
        key="strict",
        label="STRICT",
        temperature=0.35,
        density_multiplier=0.8,
        excerpt_pad=3,
        source_authority="source is law — the graph extends it, never replaces it",
        may_invent_entities=False,
        may_author_dialogue=False,
        may_invent_atmosphere=False,
        directive=(
            "map the source completely and invent nothing beyond the staging detail "
            "a shot physically requires"
        ),
    ),
    "balanced": FreedomPolicy(
        key="balanced",
        label="BALANCED",
        temperature=0.65,
        density_multiplier=1.0,
        excerpt_pad=1,
        source_authority="source is scaffolding — expand around it without contradicting it",
        may_invent_entities=True,
        may_author_dialogue=True,
        may_invent_atmosphere=True,
        directive=(
            "enlarge the source into a fully stageable piece: connective tissue, "
            "motivation, environmental business, and the emotional turns the source implies"
        ),
    ),
    "creative": FreedomPolicy(
        key="creative",
        label="CREATIVE",
        temperature=0.85,
        density_multiplier=1.3,
        excerpt_pad=0,
        source_authority="source is a seed — you own the resulting work",
        may_invent_entities=True,
        may_author_dialogue=True,
        may_invent_atmosphere=True,
        directive=(
            "construct the complete work from the seed: premise, conflict, escalation, "
            "climax, resolution, and the set-pieces that carry them"
        ),
    ),
}


SCOPES: dict[str, ScopePolicy] = {
    "full-feature": ScopePolicy(
        key="full-feature",
        label="FULL-FEATURE",
        medium="feature film, exhaustive coverage",
        act_shape=("setup", "confrontation", "escalation", "climax", "resolution"),
        coverage_mode="exhaustive — atomize every movement the source contains",
        scene_floor=16,
        scene_ceiling=120,
        beat_floor=5,
        beat_ceiling=20,
        event_floor=2,
        event_ceiling=6,
        scene_passes=10,
        beat_passes=4,
        scenes_per_100_lines=2.0,
        structure_directive=(
            "every movement of the source becomes its own container; chapters never "
            "collapse into a single scene"
        ),
    ),
    "feature-length": ScopePolicy(
        key="feature-length",
        label="FEATURE-LENGTH",
        medium="feature film, shooting-schedule discipline",
        act_shape=("setup", "confrontation", "escalation", "climax", "resolution"),
        coverage_mode="structured — full arc at a schedulable size",
        scene_floor=24,
        scene_ceiling=70,
        beat_floor=5,
        beat_ceiling=14,
        event_floor=2,
        event_ceiling=5,
        scene_passes=8,
        beat_passes=4,
        scenes_per_100_lines=1.4,
        structure_directive=(
            "a complete three-act feature that a unit could actually schedule: full "
            "arcs, supporting cast, set-pieces, and no summary-only scenes"
        ),
    ),
    "short-film": ScopePolicy(
        key="short-film",
        label="SHORT-FILM",
        medium="short film, radical concentration",
        act_shape=("center established", "pressure", "turn", "residue"),
        coverage_mode="concentrated — one potent center, realised fully",
        scene_floor=6,
        scene_ceiling=18,
        beat_floor=4,
        beat_ceiling=10,
        event_floor=2,
        event_ceiling=4,
        scene_passes=4,
        beat_passes=2,
        scenes_per_100_lines=0.6,
        structure_directive=(
            "take a single potent center — an idea, a relationship, an image — and "
            "realise it through extreme economy; every beat serves that center or is cut"
        ),
    ),
    "comic": ScopePolicy(
        key="comic",
        label="COMIC",
        medium="comic book — scene = sequence, beat = page, event = panel",
        act_shape=("cold open", "rising sequence", "page-turn reveal", "cliffhanger"),
        coverage_mode="paged — panel-legible moments with deliberate page turns",
        scene_floor=10,
        scene_ceiling=40,
        beat_floor=4,
        beat_ceiling=12,
        event_floor=3,
        event_ceiling=7,
        scene_passes=6,
        beat_passes=3,
        scenes_per_100_lines=1.2,
        structure_directive=(
            "compose in pages: each beat is a page whose events are its panels, ending "
            "on a turn worth turning the page for"
        ),
    ),
    "trailer": ScopePolicy(
        key="trailer",
        label="TRAILER",
        medium="trailer cut — impact per shot, no resolution",
        act_shape=("hook", "promise", "escalation", "button"),
        coverage_mode="distilled — only the most magnetic images, lines and turns",
        scene_floor=4,
        scene_ceiling=10,
        beat_floor=3,
        beat_ceiling=6,
        event_floor=1,
        event_ceiling=3,
        scene_passes=2,
        beat_passes=1,
        scenes_per_100_lines=0.2,
        structure_directive=(
            "arrest attention in the first shot, state tone and stakes without "
            "resolving them, and end on an image that leaves a residue"
        ),
    ),
}


def resolve_freedom(key: str | None) -> FreedomPolicy:
    return FREEDOMS.get((key or "").strip().lower(), FREEDOMS[DEFAULT_FREEDOM])


def resolve_scope(key: str | None) -> ScopePolicy:
    normalized = (key or "").strip().lower().replace("_", "-")
    return SCOPES.get(normalized, SCOPES[DEFAULT_SCOPE])


def resolve_policy(
    freedom: str | None,
    scope: str | None,
    *,
    line_count: int = 0,
    key_event_count: int = 0,
) -> RunPolicy:
    return RunPolicy(
        freedom=resolve_freedom(freedom),
        scope=resolve_scope(scope),
        line_count=max(0, int(line_count or 0)),
        key_event_count=max(0, int(key_event_count or 0)),
    )
