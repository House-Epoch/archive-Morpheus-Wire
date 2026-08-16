"""Generation packages — deterministic handoff views over the finished graph.

Story Atom does not generate media. A package gathers and orders what the graph
already says into a shape a provider can consume, and that is the whole of its
job:

> The graph is authored truth. Packages are deterministic, generation-ready
> handoff views that gather and organize already-authored graph fields without
> interpretation, invention, summarization, or artistic decision-making.

So the compiler has exactly one behaviour when something is missing: **report the
upstream gap**. If packaging would have to decide an emotion, a movement, a
composition, a visibility, a clip boundary, a duration, a delivery, a wardrobe
state or a page layout, that is a hole in the graph and repairing it here would
put a creative decision in the layer furthest from the evidence for it — and hide
the hole, which is worse, because a package that looks complete is one nobody
goes back to fix.

**Identity is metadata, never prompt prose.** Once a cast member, location, prop,
extra or crowd has a reference asset, that asset *is* generation truth and the
canonical name is what links the prompt to it. Expanding an entity's description
into the prompt string does not add information; it adds a *second* description
that can disagree with the picture the reference already holds. So every package
carries identity as reference bindings — `cast_id` + `age_id` + `state_id`,
`prop_id` + `mode_id`, `xtr_`, `crd_`, location, sublocation — beside a prompt
that names entities only where an authored prose field already named them.

Provenance stays provenance. `chr_`, `mov_`, `arc_` and trace refs are carried so
a reader can walk back to why, and are never turned into prompt text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "TILINGS",
    "comic_pictures",
    "compile_packages",
    "Gap",
    "PackageResult",
    "cast_base_package",
    "cast_variant_package",
    "clip_package",
    "comic_page_package",
    "frame_package",
    "frame_prompt",
]

#: The ten page templates `page_agent` chooses between, and the panel count each
#: supplies. A tiling is a template rather than free-form geometry, so the
#: package can state a page's layout without measuring anything — and
#: `panel_budget` disagreeing with the tiling's count is a gap rather than
#: something to reconcile, because deciding which of the two is right would be
#: the compiler choosing a layout.
TILINGS: dict[str, int] = {
    "spread": 1,
    "splash": 1,
    "two_stack": 2,
    "three_tier": 3,
    "feature_pair": 3,
    "four_grid": 4,
    "feature_row": 4,
    "five_beat": 5,
    "six_grid": 6,
    "seven_beat": 7,
}


@dataclass(frozen=True)
class Gap:
    """An authored dependency the package needed and the graph did not hold.

    Named where it is, and never filled. A gap is the compiler's only honest
    output when a field is absent: the alternative is a package that reads as
    complete and quietly carries a decision nobody authored.
    """

    kind: str
    where: str
    detail: str


@dataclass
class PackageResult:
    """What compiled, and what could not."""

    packages: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Frame / image package
# --------------------------------------------------------------------------- #

#: The only authored fields that reach the frame prompt string. Everything else a
#: frame knows — location, view, subjects, props, motion phase, dialogue, palette
#: roles — is identity or provenance and rides in metadata, where a renderer
#: resolves it against a reference rather than reading a second description of it.
FRAME_PROMPT_FIELDS: tuple[str, ...] = ("shot", "angle", "composition", "focus")

#: Atmosphere fields that are renderer-facing. `inherited_from` is deliberately
#: absent: it says where a value came from, which is provenance, and a renderer
#: that read it would be told about a frame it is not drawing.
ATMOSPHERE_FIELDS: tuple[str, ...] = (
    "hour", "light", "shadow", "temperature", "air", "mood", "palette_shift",
)


def frame_prompt(frame: dict[str, Any]) -> str:
    """The plaintext visual instruction for one picture, and nothing else.

    Deliberately small. `composition` is the body of the prompt; `shot` and
    `angle` frame it; `focus` says where the eye goes; blocking supplies the
    staging and atmosphere the light. Weather and any materially applicable
    scene condition follow.

    Nothing here prints an entity's appearance. A renderer holding a reference
    plate for `cast_ren` does not need her face described, and describing it is
    how a prompt starts arguing with the picture it is supposed to reproduce.
    """
    lines: list[str] = []
    if frame.get("shot"):
        lines.append(f"Shot: {frame['shot']}")
    if frame.get("angle"):
        lines.append(f"Angle: {frame['angle']}")
    if frame.get("composition"):
        lines.extend(["", str(frame["composition"])])
    if frame.get("focus"):
        lines.extend(["", "Focus:", str(frame["focus"])])
    if frame.get("position"):
        lines.extend(["", "Blocking:", str(frame["position"])])

    light = [
        f"{name.replace('_', ' ').capitalize()}: {frame[name]}"
        for name in ATMOSPHERE_FIELDS
        if frame.get(name)
    ]
    if light:
        lines.extend(["", "Lighting:", *light])
    if frame.get("weather"):
        lines.extend(["", "Weather:", str(frame["weather"])])
    for extra in ("scene_condition", "progression"):
        if frame.get(extra):
            lines.extend(["", str(frame[extra])])
    return "\n".join(lines).strip() + "\n"


def frame_package(frames: list[dict[str, Any]]) -> PackageResult:
    """One entry per authored picture, in one global order across the piece.

    `sequence` is `1..X` over the finished piece and runs *beside* the canonical
    chunk-local id rather than replacing it: the id says which picture this is
    and the sequence says where it is delivered, and collapsing them would lose
    the container relationship a reader needs to walk back.
    """
    out = PackageResult()
    for index, frame in enumerate(frames, start=1):
        cid = frame.get("cid")
        if not cid:
            out.gaps.append(Gap("frame_without_id", "", "a picture with no cid"))
            continue
        prompt = frame_prompt(frame)
        if not prompt.strip():
            out.gaps.append(Gap(
                "frame_prompt_empty", str(cid),
                "no shot, angle, composition or focus — nothing to render from",
            ))
        out.packages.append({
            "package_kind": "frame",
            "sequence": index,
            "frame_id": cid,
            "container_id": frame.get("container_id", ""),
            "scene_id": frame.get("scene_id", ""),
            "beat_id": frame.get("beat_id", ""),
            "evt_id": frame.get("evt_id", ""),
            "chr_ids": list(frame.get("chr_ids", []) or []),
            "location_id": frame.get("location", ""),
            "view": frame.get("view", ""),
            # Identity, as reference bindings. Never expanded into the prompt.
            "subjects": list(frame.get("subjects", []) or []),
            "cast_ages": dict(frame.get("cast_ages", {}) or {}),
            "cast_states": dict(frame.get("cast_states", {}) or {}),
            "presence": list(frame.get("presence", []) or []),
            "props": list(frame.get("props", []) or []),
            "prop_modes": dict(frame.get("prop_modes", {}) or {}),
            # Provenance, carried and never rendered.
            "movement": list(frame.get("movements", []) or []),
            "motion_phase": frame.get("motion_phase", ""),
            "palette_roles": list(frame.get("palette_roles", []) or []),
            "prompt": prompt,
        })
    return out


# --------------------------------------------------------------------------- #
# Cast base + variant family
# --------------------------------------------------------------------------- #

def cast_base_package(cast: dict[str, Any], *, supplied: bool = False) -> PackageResult:
    """The root visual identity one character's variants derive from.

    Two source modes and they are not interchangeable. A **generated** base
    serialises the canonical construction truth — species baseline, permanent
    build, face, hair, colouration, marks, bearing — because there is no picture
    yet and the prose is what makes one. A **supplied** base treats the user's
    reference asset as physical truth and must **not** serialise competing
    reconstruction prose: a description beside a photograph is a second opinion
    about a face that is already settled, and the provider has no way to know
    which to believe.

    Voice is excluded. This is a visual package, and a voice field here would be
    carried into an image generation that cannot use it.
    """
    out = PackageResult()
    cid = cast.get("cid")
    if not cid:
        out.gaps.append(Gap("cast_without_id", "", "a cast entry with no cid"))
        return out

    ages = list(cast.get("ages", []) or [])
    primary = cast.get("primary_age_id") or (ages[0] if ages else "")
    if not primary:
        out.gaps.append(Gap(
            "cast_without_primary_age", str(cid),
            "no age to establish the root identity at",
        ))

    package: dict[str, Any] = {
        "package_kind": "cast_base",
        "package_id": f"pkg_{cid}",
        "cast_id": cid,
        "name": cast.get("name", ""),
        "source_mode": "supplied" if supplied else "generated",
        "primary_age_id": primary,
        "age_variant_ids": [f"pkg_{cid}_{age}" for age in ages],
        "reference_assets": list(cast.get("reference_assets", []) or []),
    }
    if supplied:
        # The asset is the truth. Anything reconstructed here competes with it.
        package["construction"] = None
    else:
        package["construction"] = {
            key: cast.get(key, "")
            for key in ("genotype", "build", "face", "hair", "coloration",
                        "marks", "bearing")
            if cast.get(key)
        }
        if not package["construction"]:
            out.gaps.append(Gap(
                "cast_base_has_no_construction", str(cid),
                "a generated base with nothing to build the character from",
            ))
    out.packages.append(package)
    return out


def cast_variant_package(
    cast_id: str,
    *,
    variant_kind: str,
    parent_package_id: str,
    target_age_id: str,
    target_state_id: str = "",
    delta: dict[str, Any] | None = None,
) -> PackageResult:
    """One derived visual variant, stateless, naming its parent explicitly.

    Every variant executes **independently** against its declared parent
    reference. No hidden provider state, no conversational memory, no implicit
    prior prompt — a variant that only works because the previous request is
    still in a session is a variant that silently changes when the session does.

    A state variant derives from the relevant **age** variant, not from the base:
    wardrobe sits on a body at a life stage, and skipping the age would apply an
    adult's coat to whichever body the base happened to establish.

    The delta is only what differs. Re-expanding the full physical identity after
    a parent picture exists is the same failure as describing a face beside its
    reference plate, one level down.
    """
    out = PackageResult()
    if variant_kind not in ("age", "state"):
        out.gaps.append(Gap(
            "variant_kind_unknown", cast_id, f"{variant_kind!r} is not age or state",
        ))
        return out
    if not parent_package_id:
        out.gaps.append(Gap(
            "variant_without_parent", cast_id,
            "a variant with no parent reference cannot execute independently",
        ))
    if variant_kind == "state" and not target_state_id:
        out.gaps.append(Gap(
            "state_variant_without_state", cast_id, "no target state to derive",
        ))

    suffix = target_state_id or target_age_id
    out.packages.append({
        "package_kind": "cast_variant",
        "package_id": f"pkg_{cast_id}_{suffix}",
        "variant_kind": variant_kind,
        "cast_id": cast_id,
        "parent_package_id": parent_package_id,
        "target_age_id": target_age_id,
        "target_state_id": target_state_id or None,
        "delta": dict(delta or {}),
    })
    return out


# --------------------------------------------------------------------------- #
# Clip / video package
# --------------------------------------------------------------------------- #

def clip_package(
    clip: dict[str, Any],
    *,
    sequence: int,
    authored_prompt: str,
    extension_prompt: str = "",
    dialogue: dict[str, str] | None = None,
    voices: dict[str, dict[str, str]] | None = None,
    audio_fx: list[str] | None = None,
) -> PackageResult:
    """One entry per authored clip. The prompt is the agent's, transformed thrice.

    The Video agent's prompt is the temporal direction sheet and it is taken
    **exactly as authored** — not rewritten, not summarised, not reordered.
    Packaging adds three deterministic transformations and nothing else:

    1. every `dlg_` / `dlgx_` tag replaced with the exact canonical text, with
       timing and speaker preserved and the ids kept in metadata;
    2. a `Speaker Voice Details` block appended, resolving the canonical voice
       for every speaker;
    3. an `Audio FX` block appended, in the authored temporal order.

    A tag left unresolved is a **gap**, not a line to leave in the prompt: a
    provider handed `dlg_0042` will read it aloud.
    """
    out = PackageResult()
    dialogue = dialogue or {}
    voices = voices or {}
    clip_id = clip.get("clip_id", "")
    frames = list(clip.get("frame_ids", []) or [])
    if not frames:
        out.gaps.append(Gap("clip_consumes_no_frame", str(clip_id), "no frames_consumed"))

    def rehydrate(text: str) -> str:
        for cid, line in dialogue.items():
            text = text.replace(cid, line)
        return text

    spoken = [cid for cid in dialogue if cid in authored_prompt + extension_prompt]
    for cid in spoken:
        if not dialogue.get(cid):
            out.gaps.append(Gap(
                "dialogue_text_missing", str(clip_id),
                f"{cid} is spoken here and no text resolves",
            ))

    speakers = [cid for cid in dict.fromkeys(clip.get("speakers", []) or [])]
    voice_lines: list[str] = []
    for speaker in speakers:
        card = voices.get(speaker)
        if not card:
            out.gaps.append(Gap(
                "voice_baseline_missing", str(clip_id),
                f"{speaker} speaks here and no canonical voice resolves",
            ))
            continue
        missing = [k for k in ("pitch", "timbre", "tone", "delivery") if not card.get(k)]
        if missing:
            out.gaps.append(Gap(
                "voice_baseline_incomplete", str(clip_id),
                f"{speaker} is missing {', '.join(missing)}",
            ))
        voice_lines.append(
            f"{speaker}: " + "; ".join(
                f"{k} {card[k]}" for k in ("pitch", "timbre", "tone", "delivery")
                if card.get(k)
            )
        )

    def assemble(body: str) -> str:
        parts = [rehydrate(body).rstrip()]
        if voice_lines:
            parts.extend(["", "Speaker Voice Details", *voice_lines])
        if audio_fx:
            parts.extend(["", "Audio FX", *audio_fx])
        return "\n".join(parts).strip() + "\n"

    out.packages.append({
        "package_kind": "clip",
        "sequence": sequence,
        "clip_id": clip_id,
        "container_id": clip.get("container_id", ""),
        "frames_consumed": frames,
        "represented_chr": list(clip.get("represented_chr", []) or []),
        "duration_s": clip.get("duration_s"),
        "extension": clip.get("extension"),
        "tail_visible_cast": list(clip.get("tail_visible_cast", []) or []),
        "dialogue_ids": spoken,
        "speakers": speakers,
        "prompt": assemble(authored_prompt),
        "extension_prompt": assemble(extension_prompt) if extension_prompt else None,
    })
    return out


# --------------------------------------------------------------------------- #
# Comic page package
# --------------------------------------------------------------------------- #

def comic_page_package(
    page: dict[str, Any], panels: list[dict[str, Any]]
) -> PackageResult:
    """One page, its panels in reading order, and an entity set derived from them.

    **The entity union is taken over the final panels and nothing else.** Not
    re-read from prose, and not a blind union of raw `applies[]` for every event
    on the page — the first invents, and the second returns presence the panels
    decided not to draw. What a page contains is what its drawings contain.

    `tiling` is required, because a page's geometry is a template and the package
    has to state which one without measuring anything. A `panel_budget` that
    disagrees with the tiling's panel count is reported rather than reconciled:
    deciding which of the two is right would be the compiler choosing a layout.
    """
    out = PackageResult()
    page_id = page.get("cid", "")
    tiling = page.get("tiling")
    if not tiling:
        out.gaps.append(Gap(
            "page_without_tiling", str(page_id),
            "no tiling — the page's geometry is a template and none is named",
        ))
    elif tiling not in TILINGS:
        out.gaps.append(Gap(
            "page_tiling_unknown", str(page_id),
            f"{tiling!r} is not one of {', '.join(sorted(TILINGS))}",
        ))
    else:
        budget = page.get("panel_budget")
        if isinstance(budget, int) and budget != TILINGS[tiling]:
            out.gaps.append(Gap(
                "page_budget_disagrees_with_tiling", str(page_id),
                f"{tiling} supplies {TILINGS[tiling]} panels and the budget is {budget}",
            ))
        if len(panels) != TILINGS[tiling]:
            out.gaps.append(Gap(
                "page_panel_count_disagrees_with_tiling", str(page_id),
                f"{tiling} supplies {TILINGS[tiling]} panels and the page has "
                f"{len(panels)}",
            ))

    ordered = sorted(panels, key=lambda p: (p.get("delivery_order", 0), p.get("cid", "")))
    entities: dict[str, list[str]] = {
        "cast": [], "presence": [], "props": [], "places": []
    }

    def add(bucket: str, values: Any) -> None:
        for value in values or []:
            text = value if isinstance(value, str) else str(value)
            for cid in text.split():
                if cid not in entities[bucket] and "_" in cid:
                    entities[bucket].append(cid)

    lettering: list[dict[str, Any]] = []
    for panel in ordered:
        add("cast", panel.get("cast_age_state"))
        add("presence", panel.get("presence"))
        add("props", panel.get("prop_state"))
        add("places", [panel.get("location", "")])
        for line in panel.get("dialogue", []) or []:
            if isinstance(line, dict) and line.get("id"):
                lettering.append({
                    "panel_id": panel.get("cid", ""),
                    "dialogue_id": line["id"],
                    "lettering": line.get("lettering", "balloon"),
                })

    out.packages.append({
        "package_kind": "comic_page",
        "page_id": page_id,
        "number": page.get("number"),
        "recto_verso": page.get("recto_verso", ""),
        "tiling": tiling,
        "spread": bool(page.get("spread")),
        "panel_ids": [p.get("cid", "") for p in ordered],
        # Derived from the final panels — never from prose, never from raw
        # applicability.
        "entities": entities,
        # Speech is structured lettering data beside the art, not inside its
        # prompt: a balloon is typography and the drawing is a drawing.
        "lettering": lettering,
        "sfx_lettering": [
            item for p in ordered for item in (p.get("sfx_lettering") or [])
        ],
    })
    return out


# --------------------------------------------------------------------------- #
# Comic: one public picture hierarchy, and it is `panel_`
# --------------------------------------------------------------------------- #

def comic_pictures(
    panels: list[dict[str, Any]], legacy_frames: list[dict[str, Any]] | None = None
) -> PackageResult:
    """The pictures of a comic page, normalized back to `panel_`.

    Under comic scope the drawn picture is a `panel_`, and wave 6 does not run —
    `panel_agent` composes at wave 5 and the page is a layout over what it drew.
    Some stores still carry `frame_page_*` from before that settled, and reading
    them as pictures would put **two public picture hierarchies** in the package:
    a consumer would have to know which one this page used, and two consumers
    would eventually disagree.

    So panels are the answer whenever any exist, and a legacy frame that survives
    beside them is reported rather than merged — a page whose art comes from two
    namespaces is a page nobody can bind references for. Where a page has *only*
    legacy frames the gap is louder, because there is nothing to normalize to and
    the drawing the package needs was never authored as a panel.
    """
    out = PackageResult()
    legacy = list(legacy_frames or [])
    if panels:
        if legacy:
            out.gaps.append(Gap(
                "comic_page_has_legacy_frames", str(panels[0].get("page_id", "")),
                f"{len(legacy)} frame_page_* node(s) beside {len(panels)} panel(s); "
                "the comic picture is panel_ and two hierarchies cannot both be it",
            ))
        out.packages.extend(panels)
        return out
    if legacy:
        out.gaps.append(Gap(
            "comic_page_has_no_panels", str(legacy[0].get("cid", "")),
            "only frame_page_* pictures — the comic picture is panel_, and there "
            "is nothing to normalize to",
        ))
    return out


# --------------------------------------------------------------------------- #
# The compile pass
# --------------------------------------------------------------------------- #

def compile_packages(store: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Every package family this store can produce, plus every gap it cannot.

    One artifact rather than four, because the gaps matter more together than
    apart: a run whose frames compiled and whose voices did not is a run that
    will render silent video, and a reader looking at four files would find that
    out last.
    """
    base = getattr(store, "base", store)
    result = PackageResult()

    def rows(prefix: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for node in sorted(base.nodes(prefix=prefix), key=lambda n: n.cid):
            if scope is not None and node.scope not in (None, scope):
                continue
            out.append({"cid": node.cid, **(node.fields or {})})
        return out

    frames = rows("frame_")
    if frames:
        found = frame_package(frames)
        result.packages.extend(found.packages)
        result.gaps.extend(found.gaps)

    for cast in rows("cast_"):
        supplied = bool(cast.get("reference_assets"))
        found = cast_base_package(cast, supplied=supplied)
        result.packages.extend(found.packages)
        result.gaps.extend(found.gaps)

    panels_by_page: dict[str, list[dict[str, Any]]] = {}
    for panel in rows("panel_"):
        page_id = panel.get("page_id") or ""
        panels_by_page.setdefault(str(page_id), []).append(panel)
    for page in rows("page_"):
        page_id = str(page.get("cid", ""))
        pictures = comic_pictures(
            panels_by_page.get(page_id, []),
            [f for f in frames if f.get("cid", "").startswith(f"frame_{page_id}_")],
        )
        result.gaps.extend(pictures.gaps)
        found = comic_page_package(page, pictures.packages)
        result.packages.extend(found.packages)
        result.gaps.extend(found.gaps)

    return {
        "format": "storyatom.generation_packages.v1",
        "package_count": len(result.packages),
        "packages": result.packages,
        "gaps": [
            {"kind": g.kind, "where": g.where, "detail": g.detail} for g in result.gaps
        ],
    }
