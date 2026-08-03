"""Run policy: creative freedom + scope as pipeline behaviour, not just prose.

Before this module, `creative_freedom` and `scope` only selected which markdown
file got pasted into the system prompt. Sampling temperature was a constant,
beat density ignored scope entirely, and the scope files leaned on token-count
"budgets" that nothing measured and no agent could act on.

Here both knobs become a resolved :class:`RunPolicy` that drives:

* scene / beat / event floors **and** ceilings, which stop the continuation loops
* how many continuation passes each phase is allowed
* how much source context is padded around an excerpt
* a directive block, carrying the resolved numbers and permissions, injected
  into every prompt

Scope is expressed as *narrative structure* (act shape, container sizes,
coverage mode) rather than a token count, because a token count is not a
decision an agent can make while writing one scene.

Deliberately **not** here: sampling temperature. Freedom is an instruction, and
these agents follow instructions; turning it into randomness would blur the
directive rather than sharpen it. Every call samples at the same fixed
temperature and the difference is carried entirely by the prompt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

FREEDOM_KEYS = ("strict", "balanced", "creative")
SCOPE_KEYS = ("full-feature", "feature-length", "short-film", "comic", "trailer")

DEFAULT_FREEDOM = "balanced"
DEFAULT_SCOPE = "full-feature"


@dataclass(frozen=True)
class FreedomPolicy:
    """What the user's creative-freedom choice is allowed to change."""

    key: str
    label: str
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
    # Each tier drifts in a characteristic way. Naming the failure and how to
    # prevent it is a far stronger guardrail than listing what is permitted —
    # every tier's prose sounds reasonable while it is going wrong.
    failure_mode: str
    prevention: str
    # Dialogue needs four answers, not one boolean: BALANCED may reword a line
    # for delivery but must not add one, which a single flag cannot express.
    dialogue_may_add: bool
    dialogue_may_alter: bool
    dialogue_may_add_reactions: bool
    dialogue_fidelity: str

    def dialogue_matrix(self) -> str:
        """The four dialogue permissions as one readable line.

        Dialogue needs four answers, not one boolean: BALANCED may reword a
        line for delivery but must not add one, which a single flag cannot
        express.
        """
        def yn(flag: bool) -> str:
            return "yes" if flag else "**no**"

        return (
            f"add new lines: {yn(self.dialogue_may_add)} · "
            f"reword existing lines: {yn(self.dialogue_may_alter)} · "
            f"add reaction lines: {yn(self.dialogue_may_add_reactions)} · "
            f"fidelity: {self.dialogue_fidelity}"
        )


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
    # How this scope segments and what has_more means. The pipeline used to
    # append "prefer over-segmentation / has_more until the source is covered"
    # to every scope, which contradicts selection-based scopes like trailer.
    segmentation_directive: str
    # What dialogue coverage this scope expects. "Block every spoken line" is
    # right for a feature and wrong for a trailer.
    dialogue_directive: str
    # A density ceiling compresses how much is shown per moment. It never means
    # "stop covering the story" — the piece still runs beginning to end.
    coverage_rule: str
    # Rhythm, which density alone does not produce. Uniform pacing is the
    # characteristic failure of every scope: a trailer that never accelerates
    # is not a trailer, and a short film with no held moment has no turn.
    pacing_shape: str
    pacing_rule: str
    # Controlled vocabulary for beat.tension.pace so rhythm is measurable
    # instead of being free prose that cannot be compared beat to beat.
    pace_vocabulary: tuple[str, ...] = (
        "still",
        "suspended",
        "slow",
        "measured",
        "deliberate",
        "building",
        "quick",
        "urgent",
        "breakneck",
    )
    # The pipeline this scope actually runs.
    #
    # `scenes → beats → frames` is a *story-decomposition* shape: scenes segment
    # the source in order, beats decompose scenes in order, frames render events
    # in order. That cascade manufactures chronology, which is correct for a film
    # and wrong for a trailer — a trailer is a selection and reordering of
    # images, not a decomposition of a story. No amount of prompt text undoes a
    # shape the pipeline imposes, so the shape itself is per-scope.
    phase_plan: tuple[str, ...] = (
        "world",
        "story",
        "enrich",
        "scenes",
        "beats",
        "frames",
        "package",
    )
    # How this scope's containers come to exist, which decides what a band can
    # honestly measure.
    #
    # `cascade` — an agent authors scenes, then authors beats inside them, so
    # scene count and beats-per-scene are both authorial choices and both worth
    # holding to a band.
    #
    # `cut` — the containers are *synthesised* from a cut: a movement becomes a
    # scene and a montage run becomes one beat. Beats-per-scene is then an
    # artifact of how the montage grouped, not a decision anybody made, and
    # movement count is fixed by the act shape. Measuring those is measuring the
    # projection. The authored quantity is the shot, so that is what is banded.
    container_mode: str = "cascade"
    # Total shots the piece should carry, used only in `cut` mode. Zero means
    # "derive it from the scene x beat bands".
    shot_floor: int = 0
    shot_ceiling: int = 0
    # Physical page count, for formats that have one. A comic issue is 22 pages
    # because that is what gets printed and bound — the page count is a
    # constraint of the object, not an outcome of how much story there was.
    # Zero means the format has no physical extent.
    page_count: int = 0
    # Role prompt overlays live in agent_prompts/scope/<key>/<role_file>.
    prompt_overlay_dir: str = ""

    def overlay_dir(self) -> str:
        """Directory under `agent_prompts/scope/` holding this scope's overlays."""
        return self.prompt_overlay_dir or self.key


@dataclass(frozen=True)
class RunPolicy:
    """Resolved freedom x scope for one pipeline run."""

    freedom: FreedomPolicy
    scope: ScopePolicy
    line_count: int = 0
    key_event_count: int = 0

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
        """Upper bound on beats in one scene; the continuation loop stops here."""
        return max(1, int(round(self.scope.beat_ceiling * self.freedom.density_multiplier)))

    def movement_band(self) -> tuple[int, int]:
        """How many movements a cut runs.

        The act shape names every movement the piece needs, so its length is the
        floor — a cut missing one has skipped a job. A movement may repeat when
        two consecutive runs share that job, which is what the headroom is for.
        Freedom does not scale this: the act shape is the form, not the density.
        """
        floor = max(1, len(self.scope.act_shape))
        return floor, floor * 2

    def page_band(self, sequences: int = 0) -> tuple[int, int]:
        """Pages the issue runs, for formats with a physical extent.

        The declared count is the format's — 22 pages is what gets printed and
        bound. But a floor the source cannot fill is a floor that gets padded:
        live output told a complete story in 13 pages, was held to a floor of 18,
        and reached it by replaying five pages of its own middle. Every other
        band here already clamps to what the source supports; this one did not,
        which made the padding the compliant answer rather than a lapse.

        So the floor is clamped by the story's own size — roughly a page and a
        half per sequence — while the ceiling stays the format's. A short pitch
        yields a short issue, and that reads as an honest page count instead of
        a padded one.
        """
        count = self.scope.page_count
        if not count:
            return 0, 0
        mid = max(1, round(count * self.freedom.density_multiplier))
        floor, ceiling = max(1, round(mid * 0.8)), round(mid * 1.5)
        if sequences > 0:
            by_source = max(1, round(sequences * 1.5 * self.freedom.density_multiplier))
            floor = min(floor, by_source)
        return floor, ceiling

    def shot_band(self) -> tuple[int, int]:
        """How many shots a cut carries — the authored density in `cut` mode."""
        mult = self.freedom.density_multiplier
        floor = self.scope.shot_floor or (self.scope.scene_floor * self.scope.beat_floor)
        ceiling = self.scope.shot_ceiling or (self.scope.scene_ceiling * self.scope.beat_ceiling)
        floor = max(1, int(round(floor * mult)))
        ceiling = max(floor, int(round(ceiling * mult)))
        return floor, ceiling

    def event_band(self) -> tuple[int, int]:
        """Floor and ceiling for events on a single beat."""
        mult = self.freedom.density_multiplier
        floor = max(1, int(round(self.scope.event_floor * mult)))
        ceiling = max(floor, int(round(self.scope.event_ceiling * mult)))
        return floor, ceiling

    # ---- loop control --------------------------------------------------

    def scene_passes(self) -> int:
        """How many times the scene phase may ask for more before stopping."""
        return self.scope.scene_passes

    def beat_passes(self) -> int:
        """How many times one scene's beat call may continue."""
        return self.scope.beat_passes

    def excerpt_pad(self) -> int:
        """Extra source lines resolved around each excerpt, set by freedom.

        Strict leans on the source so it gets a wider window; creative treats
        the source as a seed and gets a narrower one.
        """
        return self.freedom.excerpt_pad

    # ---- positional pacing ---------------------------------------------

    # Pace and density target for each movement of the act shape, slowest term
    # first. Beats are generated one scene per call, in parallel, so a call has
    # no idea whether it is writing the hook or the button unless it is told.
    # Without this every scene independently runs the same little arc and the
    # piece as a whole never accelerates.
    _MOVEMENT_BRIEFS: ClassVar[dict[str, tuple[tuple[str, str, int], ...]]] = {
            "trailer": (
                ("still / slow", "hold one arresting image and let it sit — do not cut yet", 1),
                ("measured / deliberate", "state the world and the want; still mostly single images", 1),
                ("building / quick / urgent", "COMPRESS: stack images, multiple events per beat, cut faster each beat", 3),
                ("suspended / still", "hard stop — one final image in the silence after the fastest run", 1),
            ),
            "short-film": (
                ("still / slow", "establish the center and let it breathe", 2),
                ("measured / building", "apply pressure without releasing it", 3),
                ("quick / urgent", "THE TURN — this is where the rhythm breaks; run faster than anything around it", 4),
                ("suspended / still", "residue: hold, do not tidy up", 2),
            ),
            "comic": (
                ("measured", "cold open — establish the page rhythm", 3),
                ("building", "rising sequence; vary panel counts page to page", 5),
                ("quick / urgent", "the page-turn reveal lands here", 7),
                ("suspended", "cliffhanger — end on the held panel", 3),
            ),
    }

    def movement_for(self, index: int, total: int) -> tuple[str, str, str, int] | None:
        """Which movement of the act shape a scene at `index` belongs to.

        Returns (movement name, pace target, what this movement does, events/beat).
        """
        shape = self.scope.act_shape
        briefs = self._MOVEMENT_BRIEFS.get(self.scope.key)
        if not shape or total <= 0 or not briefs:
            return None
        slot = min(len(shape) - 1, int(index * len(shape) / max(1, total)))
        brief = briefs[min(slot, len(briefs) - 1)]
        pace, doing, events = brief
        floor, ceiling = self.event_band()
        return shape[slot], pace, doing, max(floor, min(ceiling, events))

    def position_brief(self, index: int, total: int) -> str:
        """The positional pacing contract for one scene's beat call."""
        movement = self.movement_for(index, total)
        if not movement:
            return ""
        name, pace, doing, events = movement
        return (
            f"## POSITION IN THE PIECE (binding — this is what makes the whole thing move)\n"
            f"This is scene {index + 1} of {total}: the **{name}** movement of "
            f"{' → '.join(self.scope.act_shape)}.\n"
            f"- What this movement does: {doing}\n"
            f"- Pace here: **{pace}** — relative to the rest of the piece, not to this scene alone.\n"
            f"- Target events per beat here: **~{events}**.\n"
            f"Do not run a self-contained arc inside this scene. Your beats are a segment of one "
            f"larger rhythm; a scene that starts slow and ends fast regardless of where it sits "
            f"flattens the piece, because every other scene is doing the same thing.\n"
        )

    def page_brief(self, index: int, total: int) -> str:
        """Which physical pages this sequence will occupy, and what that costs.

        Beats are generated one scene per call, in parallel, so a call knows it
        is writing four pages but not that they are pages 17-20 — and it cannot
        see that the previous call just wrote four nine-panel grids. Live output
        shows exactly that: panel counts identical down a whole sequence, which
        the scope's own pacing rule already names as its failure mode. A prompt
        that says "vary panel count" cannot fix it, because each call *is*
        varying, independently, and they agree by accident.

        The pagination is an estimate — the real numbering happens in `layout`
        once the pages exist. An estimate is enough: what a call needs is to
        know roughly where it sits and which side its turn will fall on.
        """
        if not self.scope.page_count or total <= 0:
            return ""
        per_scene = max(1, self.beat_target())
        first = index * per_scene + 1
        last = first + per_scene - 1
        side = "recto (right-hand)" if last % 2 else "verso (left-hand)"
        protected = last % 2 == 0
        return (
            "## PAGES THIS SEQUENCE OCCUPIES (binding — the issue is a physical object)\n"
            f"Sequence {index + 1} of {total}, roughly **pages {first}–{last}** of a "
            f"{self.scope.page_count}-page issue.\n"
            "- The reader sees page 1 alone, then spreads: (2,3), (4,5). A page turn happens only "
            "after a **recto** (odd page), so a reveal on a recto is seen beside its own setup and "
            "withholds nothing. A reveal on a **verso** (even page) cannot be seen until the reader "
            "commits to the turn.\n"
            f"- Your final page lands around page {last}, a {side} — "
            + (
                "the turn is protected there, so put your strongest reveal on it.\n"
                if protected
                else "the turn is *spent* there. Either give this sequence one more page or one "
                "fewer so the reveal falls on a verso, or hold the reveal and end on a question.\n"
            )
            + "- **Vary panel count page to page.** Every other sequence is being written at the "
            "same time by a call that cannot see yours, so uniform pages are the default failure. "
            "No two consecutive pages carry the same number of panels; a page that matters gets "
            "fewer and larger panels, a page that covers ground gets more.\n"
        )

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
                "## Density band (binding contract, not a token budget)",
                f"- Scenes for the whole story: **{scene_floor}–{scene_ceiling}**",
                f"- Beats per scene: **{self.beat_target()}–{self.beat_ceiling()}**",
                f"- Events per beat: **{event_floor}–{event_ceiling}**",
                "- These are hard bounds, counted after you return. Below the floor the piece "
                "is under-built; above the ceiling it stops being this scope and becomes a "
                "different medium.",
                "- **Count before you close the JSON.** If a list is over its ceiling, merge or "
                "cut until it fits — do not hand back an over-long list expecting it to be "
                "trimmed for you. Nothing downstream deletes your work; an over-long list "
                "ships as a scope violation with your name on it.",
                "- Events are the expensive unit: each one becomes exactly one rendered frame "
                "downstream. Spend them on moments that earn a shot.",
                "- The band is the density contract. Do not trade it for brevity, "
                "and do not exceed it to seem thorough.",
                "",
                "",
                "## Coverage vs density (do not confuse them)",
                f"- {self.scope.coverage_rule}",
                "",
                "## Pacing (rhythm is not produced by density)",
                f"- Shape: **{self.scope.pacing_shape}**",
                f"- {self.scope.pacing_rule}",
                f"- Use this vocabulary for `tension.pace`: {', '.join(self.scope.pace_vocabulary)}. "
                "One term, optionally with a short qualifier.",
                "- **The characteristic failure is uniformity.** If every beat you write "
                "carries the same pace and the same event count, you have produced a flat "
                "line, not a piece. Vary both on purpose.",
                "",
                "## How this freedom tier goes wrong",
                f"- Failure mode: {self.freedom.failure_mode}",
                f"- Prevention: {self.freedom.prevention}",
                "",
                "## Dialogue policy for this tier",
                f"- {self.freedom.dialogue_matrix()}",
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
        failure_mode=(
            "drift through 'helpful' additions — connective tissue, paraphrase and "
            "interpretive rewrite that each look like an improvement"
        ),
        prevention=(
            "block any new beat, new entity or reworded line; if it is not in the "
            "source, the only thing you may add is the staging a shot physically needs"
        ),
        dialogue_may_add=False,
        dialogue_may_alter=False,
        dialogue_may_add_reactions=False,
        dialogue_fidelity="word-for-word; zero improvisation",
    ),
    "balanced": FreedomPolicy(
        key="balanced",
        label="BALANCED",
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
        failure_mode=(
            "dialogue and incident start drifting under the excuse of making it feel "
            "natural, until the piece is quietly a different story told in the same order"
        ),
        prevention=(
            "expansion may add texture around the source's spine — motivation, business, "
            "transitions — but never a new plot turn, and rewording must preserve exact "
            "meaning and character voice"
        ),
        dialogue_may_add=False,
        dialogue_may_alter=True,
        dialogue_may_add_reactions=False,
        dialogue_fidelity="light rewording for delivery only; exact meaning must hold",
    ),
    "creative": FreedomPolicy(
        key="creative",
        label="CREATIVE",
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
        failure_mode=(
            "the piece balloons into a different arc and a different ending; invented "
            "subplots pull focus off the spine the seed actually carries"
        ),
        prevention=(
            "lock the core emotional arc and the final outcome first, then let everything "
            "else expand around them; every addition must reinforce that arc, not extend it"
        ),
        dialogue_may_add=True,
        dialogue_may_alter=True,
        dialogue_may_add_reactions=True,
        dialogue_fidelity="free to author, but voice and the ending stay fixed",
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
        segmentation_directive=(
            "Prefer over-segmentation: every distinct movement gets its own container. "
            "Set has_more=true while source material remains unsegmented."
        ),
        dialogue_directive=(
            "Block every spoken line by speaker on every beat. Do not summarize speech."
        ),
        coverage_rule=(
            "The band compresses density, never chronology. Cover the source from its "
            "beginning to its ending regardless of how tight the band is."
        ),
        pacing_shape="wave — each act builds and releases, with the largest build before the climax",
        pacing_rule=(
            "Pace varies within every scene and across acts. A run of beats that all "
            "carry the same pace is a failed sequence, not a steady one."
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
        segmentation_directive=(
            "Segment by what carries the arc, not by everything the source contains. "
            "Fold a movement into a neighbour when it would not earn its own scene. "
            "Set has_more=true only while arc-bearing scenes are still missing."
        ),
        dialogue_directive=(
            "Block every spoken line by speaker on every beat. Do not summarize speech."
        ),
        coverage_rule=(
            "The band compresses density, never chronology. Every act still reaches the "
            "screen; you choose what earns a scene, not whether the story finishes."
        ),
        pacing_shape="wave — three acts, each with its own build and release",
        pacing_rule=(
            "Contrast is what makes a feature readable: quiet before the set-piece, "
            "stillness after it. Uniform pace across a scene is a flat scene."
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
        segmentation_directive=(
            "Prefer fewer containers with more inside them. Do not build connective scenes; "
            "cut the bridge and trust the audience across the gap. "
            "Set has_more=true only while the center is not yet fully realised."
        ),
        dialogue_directive=(
            "Block every spoken line by speaker on every beat. Do not summarize speech."
        ),
        coverage_rule=(
            "The band compresses density, never the arc. The short still begins, turns "
            "and ends — compression is achieved by cutting bridges, never by stopping early."
        ),
        pacing_shape=(
            "contrast — held stillness against sudden compression; the turn is where the "
            "rhythm breaks"
        ),
        pacing_rule=(
            "A short earns its turn by holding still and then breaking. Spend at least one "
            "beat on genuine stillness and let one moment run faster than the rest. If "
            "every beat moves at the same speed, the turn has nothing to land against."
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
        segmentation_directive=(
            "Segment into sequences of pages. Each beat is one page and must end on a turn. "
            "Set has_more=true while the issue still has pages to run."
        ),
        dialogue_directive=(
            "Block every spoken line by speaker, with a lettering style on each line "
            "(balloon | caption | thought | whisper | burst | off_panel). Respect the balloon "
            "budget of a page: if the lines will not fit, that is another page."
        ),
        coverage_rule=(
            "The band compresses density, never chronology. The issue runs from its cold "
            "open to its cliffhanger however tight the page count."
        ),
        pacing_shape="page rhythm — panel count per page varies; the turn lands on the page break",
        pacing_rule=(
            "Vary panels per page deliberately: a splash is one, a grid is nine. Pages of "
            "identical panel count read as a storyboard, not a comic."
        ),
        # A comic is chronological, so it keeps the scene/beat cascade — it does
        # not need the trailer's reordering break. What it needs is the step the
        # cascade cannot supply: a whole-issue view. Pages arrive in spreads and
        # a turn only happens after a recto, so whether a reveal is protected
        # depends on which physical page it lands on, which no per-scene call
        # can know. `layout` paginates the finished issue before frames draw it.
        # A comic page is composed as a whole — panel count, panel size and the
        # page turn are one decision. Deciding them per panel, in parallel, made
        # 49% of a live issue undrawable: 22 of 45 pages claimed a full-page
        # panel beside other panels. So the issue is authored as pages, in one
        # pass that can see every page at once, and projected onto the graph.
        phase_plan=("world", "story", "enrich", "scenes", "pages", "package"),
        container_mode="pages",
        page_count=22,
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
        segmentation_directive=(
            "SELECT, do not cover. Segment by the movements of the cut — hook, promise, "
            "escalation, button — never by the source's chapters, and never to represent "
            "material just because it exists. has_more=true means another trailer movement "
            "is needed, NOT that source material remains unrepresented. Do not resolve the story."
        ),
        dialogue_directive=(
            "Dialogue is a stinger, not coverage. Most beats carry no spoken line at all; "
            "at most one line per beat, and more only when the exchange itself is the hook. "
            "Block whatever lines you do use by speaker."
        ),
        coverage_rule=(
            "A trailer selects rather than covers — but it still runs a complete shape from "
            "hook to button. Compression is achieved by cutting material, never by trailing off."
        ),
        pacing_shape=(
            "accelerating — slow arresting hook, then progressively shorter cuts through the "
            "escalation, a hard stop, then the button"
        ),
        pacing_rule=(
            "RHYTHM IS THE STRUCTURE HERE. The cut must measurably accelerate: later beats "
            "carry quicker pace and more events than early ones. Then stop dead before the "
            "final image — the button lands in the silence after the fastest run. A trailer "
            "whose beats are all 'measured' or 'slow' is not a trailer, it is a mood reel. "
            "At least one beat in the escalation MUST carry multiple events — that run of "
            "images IS the montage, and a cut where every beat holds exactly one image has "
            "no montage and therefore no build."
        ),
        # A trailer is a selection and reordering of images, not a decomposition
        # of a story, so it skips the scene/beat cascade entirely. The `cut`
        # phase chooses shots from the whole graph, orders them by trailer arc
        # rather than chronology, and synthesises the containers frames inherit.
        phase_plan=("world", "story", "enrich", "cut", "frames", "package"),
        container_mode="cut",
        # A trailer is measured in shots, not containers. Under twenty and the
        # cut has no montage to compress; past forty it has stopped selecting.
        shot_floor=20,
        shot_ceiling=40,
    ),
}


def resolve_freedom(key: str | None) -> FreedomPolicy:
    """Look up a freedom tier, falling back to the default on an unknown key."""
    return FREEDOMS.get((key or "").strip().lower(), FREEDOMS[DEFAULT_FREEDOM])


def resolve_scope(key: str | None) -> ScopePolicy:
    """Look up a scope, tolerating underscores and falling back to the default."""
    normalized = (key or "").strip().lower().replace("_", "-")
    return SCOPES.get(normalized, SCOPES[DEFAULT_SCOPE])


def resolve_policy(
    freedom: str | None,
    scope: str | None,
    *,
    line_count: int = 0,
    key_event_count: int = 0,
) -> RunPolicy:
    """Resolve one run's freedom x scope, with the source size that scales it.

    `line_count` and `key_event_count` raise density floors — a longer
    manuscript needs more containers — but never raise a ceiling, so a
    trailer cut from a 900-page novel is still a trailer.
    """
    return RunPolicy(
        freedom=resolve_freedom(freedom),
        scope=resolve_scope(scope),
        line_count=max(0, int(line_count or 0)),
        key_event_count=max(0, int(key_event_count or 0)),
    )
