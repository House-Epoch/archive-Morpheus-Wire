"""The generate-references skill: every reference plate a project needs, made once.

Ported from the Story-Atom-native reference workflow (commit 69853a1c) onto the
local Higgsfield CLI. Deterministic: a plate already on disk (decodable, over
10 KB) is never made again unless the creator asks for that one or for all.

First images come from text alone (Soul 2 for people and places, Z Image for
props); every later image of the same person, prop or place is edited from its
first image with GPT Image 2.5 so the likeness holds. Layout under
``references/``:

    cast/<cast_id>.png            base, name-tagged
    cast/<state_id>.png           wardrobe/condition states, from the base
    cast/<age_id>.png             other ages of life, from the base
    props/<prop_id>.png           base
    props/<mode_id>.png           modes (docked, active, ...), from the base
    locations/<loc_id>.png        wide establishing plate
    locations/<subloc_id>.png     places inside it, from its plate
    locations/<loc_id>_tour.png   2x3 degree-view tour (21:9), from its plate
    locations/views/<loc_id>_<rad|orb>_<bearing>.png   the tour's six views
    style/moodboard.png           the STYLE REFERENCE grid (moodboard skill)
    notes.json                    the director's notes per plate id, added to that plate's prompt

A place that names another place in the story (the rocks below the lighthouse) is
edited from that place's plate, so the shared landmark never changes between plates.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from pipeline.directing.story_context import StoryContext
from pipeline.media.reference_determinism import is_reference_satisfied
from pipeline.media.reference_prompts import (
    cast_age_prompt,
    cast_base_prompt,
    cast_identity_fields,
    cast_state_prompt,
    location_prompt,
    location_tour_prompt,
    plate_style,
    tour_cells,
    prop_prompt,
)
from pipeline.media.reference_tagger import stamp_reference_label
from pipeline.media_style import resolve_media_style_prefix

NAME_TAG = ", top right corner, black text, written in apostrophes, '{name}', with white background label"
STYLE_NOTE = ("The image stamped STYLE REFERENCE is a palette, light and texture guide only: "
              "never copy its content or its stamp.")

# First images: Soul 2 (people, places) or Z Image (props). Every edit: GPT Image 2.5 Flare, else Nano Banana 2.1.
SOUL2, Z_IMAGE, GPT, NANO = "text2image_soul_v2", "z_image", "gpt_image_2_5", "nano_banana_2_1"


def plate(root: Path, kind: str, cid: str) -> Path:
    return root / "references" / kind / f"{cid}.png"


def tour(root: Path, location_id: str) -> Path:
    return root / "references" / "locations" / f"{location_id}_tour.png"


def tour_views(root: Path, location_id: str) -> list[Path]:
    """The tour's six cut views on disk, in bearing order."""
    views = root / "references" / "locations" / "views"
    return sorted(views.glob(f"{location_id}_rad_*.png")) + sorted(views.glob(f"{location_id}_orb_*.png"))


def _tour_targets(root: Path, location_id: str, view_ids: list[str]) -> list[Path]:
    return [root / "references" / "locations" / "views" / f"{location_id}_{view_id}.png" for view_id in view_ids]

def moodboard(root: Path) -> Path:
    return root / "references" / "style" / "moodboard.png"


def style_last(root: Path, references: Iterable[Path | str]) -> list[Path]:
    """A multi-ingredient job's input images with the project's STYLE REFERENCE last, once.

    The stamped moodboard drives the colour, light, texture and rendering of every GPT Image 2.5,
    Nano Banana 2.1 and Seedance job, so it always rides as the final input image. A job that would
    go without it stops here, before anything is priced or spent.
    """
    style = moodboard(Path(root))
    if not is_reference_satisfied(style):
        raise ValueError("The style reference (references/style/moodboard.png) is missing. Render the style "
                         "moodboard first: every GPT Image, Nano Banana and Seedance job carries it as its last input.")
    key = style.resolve()
    return [*(Path(r) for r in references if Path(r).resolve() != key), style]


def notes(root: Path) -> dict[str, str]:
    """The director's notes per plate id (``references/notes.json``): what to change on a redo."""
    try:
        data = json.loads((Path(root) / "references" / "notes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v).strip() for k, v in data.items() if str(v).strip()} if isinstance(data, dict) else {}


def _bare(name: str) -> str:
    return name.lower().removeprefix("the ").strip()


def _landmarks(context: StoryContext) -> dict[str, str]:
    """For each place, another place it names (the rocks below *the lighthouse*), whose plate it is edited from."""
    names = {cid: _bare(str(info.get("name") or "")) for cid, info in context.locations.items()}
    out: dict[str, str] = {}
    for cid, info in context.locations.items():
        own = names[cid]
        for other, name in names.items():
            # Named in this place's own name ("the black rocks below the lighthouse"); never both ways.
            if other != cid and len(name) > 3 and name in own and own != name and out.get(other) != cid:
                out[cid] = other
                break
    return out


@dataclass
class Plate:
    key: str                      # ledger job key and redo id
    kind: str
    cid: str
    path: Path
    prompt: str
    model: str
    args: list[str]
    fallback: str | None = None
    fallback_args: list[str] = field(default_factory=list)
    base: Path | None = None       # the first image this one is edited from
    after: Callable[[Path], None] | None = None
    label: str = ""


def _context_variants(context: StoryContext, prefix: str, owner_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Use variants from the same extracted graph snapshot as the base entities."""
    return sorted(
        (cid, node) for cid, node in context.variants.items()
        if cid.startswith(prefix) and str(node.get("owner") or "") == owner_id
    )


def packaged_cast_fields(root: Path) -> dict[str, dict[str, Any]]:
    """``cast_id -> fields`` from Story Atom's generation packages (the August cast-base source)."""
    from core.storyatom_paths import find_story_atom_sandbox

    sandbox = find_story_atom_sandbox(root)
    out: dict[str, dict[str, Any]] = {}
    for path in sorted((Path(sandbox) / "graph").glob("generation_packages*.json")) if sandbox else []:
        try:
            raw = json.loads(path.read_text(encoding="utf-8")).get("packages") or []
        except (OSError, ValueError, AttributeError):
            continue
        for package in raw.values() if isinstance(raw, dict) else raw:
            if not isinstance(package, dict) or package.get("package_kind") != "cast_base":
                continue
            contract = package.get("reference_contract") or {}
            generation = ((contract.get("gen_reference") or {}).get("generation") or {}) if isinstance(contract, dict) else {}
            fields = generation.get("fields") or package.get("generation_fields")
            if isinstance(fields, dict) and package.get("cast_id"):
                out.setdefault(str(package["cast_id"]), fields)
    return out


def _cast_fields(packaged: dict[str, dict[str, Any]], nodes: dict[str, Any], cid: str, cast: dict[str, Any],
                 primary_age_id: str) -> dict[str, Any]:
    """The packaged fields, or the same fields built from the graph when Story Atom packaged none."""
    if cid in packaged:
        return packaged[cid]
    row = {**cast, **(nodes.get(cid) or {})}
    genotype = row.get("genotype") or row.get("species")
    spc_id = str((genotype.get("species") or genotype.get("id")) if isinstance(genotype, dict) else genotype or "")
    spc_id = spc_id.split(",", 1)[0].strip()
    return cast_identity_fields(row, nodes.get(primary_age_id), nodes.get(spc_id) if spc_id.startswith("spc_") else None)


def _worn_over(nodes: dict[str, Any], state_id: str, siblings: set[str]) -> str:
    """The outfit a condition state lies on: the sibling wardrobe state it cites, if any."""
    node = nodes.get(state_id) or {}
    if str(node.get("kind") or "") != "condition":
        return ""
    return next((str(e.get("to")) for e in node.get("edges") or []
                 if isinstance(e, dict) and e.get("to") in siblings and e.get("to") != state_id
                 and str((nodes.get(e.get("to")) or {}).get("kind") or "") != "condition"), "")


def _join(*parts: Any) -> str:
    out = []
    for part in parts:
        if isinstance(part, dict):
            part = "; ".join(f"{k}: {v}" for k, v in part.items() if v)
        elif isinstance(part, (list, tuple)):
            part = ", ".join(map(str, part))
        part = str(part or "").strip().rstrip(".")
        if part:
            out.append(part)
    return ". ".join(out) + "." if out else ""


def _edit_args(ratio: str) -> list[str]:
    return ["--variant", "flare", "--aspect_ratio", ratio, "--quality", "medium"]


def _cut_tour(location_id: str, root: Path, view_ids: list[str]) -> Callable[[Path], None]:
    """Cut the 2x3 tour sheet into its six views, row-major, named by bearing."""
    def cut(grid_path: Path) -> None:
        from PIL import Image

        image = Image.open(grid_path)
        width, height = image.size
        for index, target in enumerate(_tour_targets(root, location_id, view_ids)):
            row, col = divmod(index, 3)
            target.parent.mkdir(parents=True, exist_ok=True)
            image.crop((col * width // 3, row * height // 2, (col + 1) * width // 3, (row + 1) * height // 2)).save(target)
    return cut


def plan_plates(root: Path, context: StoryContext) -> list[Plate]:
    """Every plate in render order: first images before the edits made from them."""
    # The style's own plate sentence leads every plate, power words first (the Sep 1 program). The
    # creator's free-text look reaches plates through the moodboard, never in place of the style.
    style = plate_style(context.media_style)
    direction = notes(root)
    live = style.lower().startswith("live action")
    landmarks = _landmarks(context)
    from pipeline.directing.story_nodes import load_nodes

    nodes = load_nodes(root)  # species and carried props resolve against the graph
    packaged = packaged_cast_fields(root)  # Story Atom's own cast-base fields, when it packaged them
    plates: list[Plate] = []

    for cid, cast in context.cast.items():
        name = str(cast.get("name") or cid)
        ages = _context_variants(context, "age_", cid)
        primary_age_id = str(cast.get("primary_age_id") or cast.get("age_id") or "")
        age = next((value for age_id, value in ages if age_id == primary_age_id), {})
        base = plate(root, "cast", cid)
        plates.append(Plate(
            key=f"cast:{cid}", kind="cast", cid=cid, path=base, model=SOUL2,
            args=["--aspect_ratio", "3:4", "--quality", "2k"],
            fallback=Z_IMAGE, fallback_args=["--aspect_ratio", "3:4"],
            prompt=cast_base_prompt(style, _cast_fields(packaged, nodes, cid, cast, primary_age_id),
                                    note=direction.get(cid, "")),
            label=name))
        for age_id, other in ages:
            if age_id == primary_age_id:
                continue
            plates.append(Plate(
                key=f"cast:{age_id}", kind="cast", cid=age_id, path=plate(root, "cast", age_id), model=GPT,
                args=_edit_args("3:4"), fallback=NANO, fallback_args=["--aspect_ratio", "3:4"], base=base,
                prompt=cast_age_prompt(style, {**other, **(nodes.get(age_id) or {})}, note=direction.get(age_id, "")),
                label=name))
        states = _context_variants(context, "state_", cid)
        worn = {state_id: _worn_over(nodes, state_id, {s for s, _ in states}) for state_id, _ in states}
        for state_id, state in sorted(states, key=lambda s: bool(worn[s[0]])):  # outfits before what lies on them
            state = {**state, **(nodes.get(state_id) or {})}  # the authored node: wardrobe, condition, carried
            plates.append(Plate(
                key=f"cast:{state_id}", kind="cast", cid=state_id, path=plate(root, "cast", state_id), model=GPT,
                args=_edit_args("3:4"), fallback=NANO, fallback_args=["--aspect_ratio", "3:4"],
                base=plate(root, "cast", worn[state_id]) if worn[state_id] else base,
                prompt=cast_state_prompt(style, state, note=direction.get(state_id, ""), nodes=nodes,
                                         condition=bool(worn[state_id])),
                label=name))

    for cid, prop in context.props.items():
        name = str(prop.get("name") or cid)
        base = plate(root, "props", cid)
        modes = "; ".join(f"{m.get('name') or mid}: {m.get('appearance') or m.get('description') or ''}".strip(": ")
                          for mid, m in _context_variants(context, "mode_", cid))
        plates.append(Plate(
            key=f"prop:{cid}", kind="props", cid=cid, path=base, model=Z_IMAGE, args=["--aspect_ratio", "1:1"],
            fallback=SOUL2, fallback_args=["--aspect_ratio", "1:1", "--quality", "2k"],
            prompt=prop_prompt(style, name, str(prop.get("description") or ""),
                               function=str(prop.get("function") or ""), note=direction.get(cid, ""), modes=modes),
            label=name))
        for mode_id, mode in _context_variants(context, "mode_", cid):
            plates.append(Plate(
                key=f"prop:{mode_id}", kind="props", cid=mode_id, path=plate(root, "props", mode_id), model=GPT,
                args=_edit_args("1:1"), fallback=NANO, fallback_args=["--aspect_ratio", "1:1"], base=base,
                prompt=prop_prompt(
                    style, name, str(prop.get("description") or ""),
                    appearance=str(mode.get("appearance") or ""), function=str(prop.get("function") or ""),
                    note=direction.get(mode_id, "")), label=name))

    order = sorted(context.locations, key=lambda cid: cid in landmarks)
    for cid in order:
        location = context.locations[cid]
        name = str(location.get("name") or cid)
        base = plate(root, "locations", cid)
        landmark = landmarks.get(cid)
        if landmark:
            other = str(context.locations[landmark].get("name") or landmark)
            plates.append(Plate(
                key=f"location:{cid}", kind="locations", cid=cid, path=base, model=GPT, args=_edit_args("16:9"),
                fallback=NANO, fallback_args=["--aspect_ratio", "16:9"], base=plate(root, "locations", landmark),
                prompt=location_prompt(style, location, note=direction.get(cid, ""), landmark=other), label=name))
        else:
            plates.append(Plate(
                key=f"location:{cid}", kind="locations", cid=cid, path=base, model=SOUL2,
                args=["--aspect_ratio", "16:9", "--quality", "2k"],
                fallback=Z_IMAGE, fallback_args=["--aspect_ratio", "16:9"],
                prompt=location_prompt(style, location, note=direction.get(cid, "")), label=name))
        for sub_id, sub in _context_variants(context, "subloc_", cid):
            plates.append(Plate(
                key=f"location:{sub_id}", kind="locations", cid=sub_id, path=plate(root, "locations", sub_id), model=GPT,
                args=_edit_args("16:9"), fallback=NANO, fallback_args=["--aspect_ratio", "16:9"], base=base,
                prompt=location_prompt(style, sub, note=direction.get(sub_id, ""), parent=name,
                                       parent_description=str(location.get("description") or "")),
                label=str(sub.get("name") or name)))
        view_ids = [view_id for view_id, _ in tour_cells(location)]
        plates.append(Plate(
            key=f"tour:{cid}", kind="locations", cid=f"{cid}_tour", path=tour(root, cid), model=GPT,
            args=_edit_args("21:9"), fallback=NANO, fallback_args=["--aspect_ratio", "21:9"], base=base,
            after=_cut_tour(cid, root, view_ids), prompt=location_tour_prompt(style, location), label=name))
    return plates


def _is_user_supplied_current(path: Path) -> bool:
    from pipeline.directing import media_revision as revisions

    receipt = revisions.read_json(revisions.receipt_path(path)) or {}
    return bool(
        receipt.get("user_supplied")
        and path.is_file()
        and receipt.get("artifact_sha256") == revisions.file_digest(path)
    )


def _infer_plate_kind(cid: str) -> str | None:
    token = str(cid or "").strip()
    if token.startswith(("cast_", "state_", "age_")):
        return "cast"
    if token.startswith(("loc_", "subloc_")):
        return "locations"
    if token.startswith(("prop_", "mode_")):
        return "props"
    return None


def render_plates(root: Path, context: StoryContext, adapter: Any, *, redo: Iterable[str] = (),
                  progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Render what is missing (or asked again), in order. Returns what was made and skipped."""
    from pipeline.directing import media_revision as revisions

    root = Path(root).resolve()
    plates = plan_plates(root, context)
    style_ref = moodboard(root)
    redo = set(complete_redo(root, plates, redo)["redo"])
    made, kept, failed = [], [], []
    for index, item in enumerate(plates, 1):
        again = "all" in redo or item.cid in redo or item.key.split(":", 1)[1] in redo
        if item.base and not is_reference_satisfied(item.base):
            failed.append({"key": item.key, "error": "its first image is missing"})
            continue
        prompt, references = _plate_inputs(item, style_ref, redo_base=again)
        revision = _plate_revision(root, item, prompt, references=references)
        if is_reference_satisfied(item.path) and not again:
            if revisions.is_current(item.path, revision):
                kept.append(item.key)
            elif _is_user_supplied_current(item.path):
                revisions.checkpoint(item.path, revision, user_supplied=True, label=item.label)
                kept.append(item.key)
            else:
                failed.append({"key": item.key,
                               "error": "A valid plate exists without a current prompt/source revision receipt. "
                                        "It was preserved; explicitly redo this id after review."})
            continue
        if progress:
            progress(f"Rendering {item.key} ({index}/{len(plates)})", int(100 * index / max(1, len(plates))))
        try:
            model = GPT if (not item.base and references) else item.model
            args = _edit_args("3:4" if item.kind == "cast" else ("1:1" if item.kind == "props" else "16:9")) if (not item.base and references) else item.args
            fallback = NANO if (not item.base and references) else item.fallback
            fallback_args = ["--aspect_ratio", "3:4" if item.kind == "cast" else ("1:1" if item.kind == "props" else "16:9")] if (not item.base and references) else item.fallback_args
            path = adapter.render_image(model=model, prompt=prompt, destination=item.path, job_key=f"ref:{item.key}",
                                        references=references, extra_args=args,
                                        fallback=fallback, fallback_args=fallback_args)
            if item.after:
                item.after(path)
            stamp_reference_label(path, item.label)
            if item.key.startswith("tour:"):
                for view in tour_views(root, item.cid.removesuffix("_tour")):
                    stamp_reference_label(view, item.label)
                    revisions.checkpoint(view, revisions.digest([revision, view.name]), parent_revision=revision)
            revisions.checkpoint(path, revision, label=item.label)
            made.append(item.key)
        except Exception as exc:  # noqa: BLE001 - keep going; the report names what failed
            failed.append({"key": item.key, "error": str(exc)[:300]})
    return {"made": made, "kept": kept, "failed": failed, "total": len(plates)}


def _plate_inputs(item: Plate, style_ref: Path, *, redo_base: bool = False) -> tuple[str, list[Path]]:
    """The prompt and input images a plate renders from: its base and the moodboard for an edit."""
    base_ref = item.base
    if base_ref is None and redo_base:
        source_copy = item.path.with_name(f"{item.cid}_source.png")
        if is_reference_satisfied(source_copy):
            base_ref = source_copy
    references = [base_ref] if base_ref else []
    if references and is_reference_satisfied(style_ref):
        references.append(style_ref)
    prompt = f"{item.prompt} {STYLE_NOTE}" if base_ref and style_ref in references else item.prompt
    return prompt, references


def complete_redo(root: Path, plates: list[Plate], redo: Iterable[str]) -> dict[str, Any]:
    """What a references run must remake so it does not stop half way, and why each was added.

    A director's note changes its plate's prompt, so that plate is redone with the note. Remaking a
    plate changes the input of every plate edited from it (its states, modes, tour), so those follow.
    """
    from pipeline.directing import media_revision as revisions

    root = Path(root).resolve()
    asked = [str(r) for r in redo]
    if "all" in asked:
        return {"redo": asked, "added": {}}
    chosen = {p.cid for p in plates if p.cid in asked or p.key.split(":", 1)[1] in asked}
    added: dict[str, str] = {}
    directed, style_ref = notes(root), moodboard(root)
    for item in plates:
        if item.cid in chosen or item.cid not in directed or not is_reference_satisfied(item.path):
            continue
        if not item.base or is_reference_satisfied(item.base):
            prompt, references = _plate_inputs(item, style_ref)
            if not revisions.is_current(item.path, _plate_revision(root, item, prompt, references=references)):
                chosen.add(item.cid)
                added[item.cid] = "your note changed it"
    by_path = {p.path: p for p in plates}
    for item in plates:  # plan order puts every base before what is edited from it
        parent = by_path.get(item.base) if item.base else None
        if parent and parent.cid in chosen and item.cid not in chosen and is_reference_satisfied(item.path):
            chosen.add(item.cid)
            added[item.cid] = f"made from {parent.label or parent.cid}"
    ordered = [p.cid for p in plates if p.cid in chosen]
    return {"redo": [*ordered, *(r for r in asked if r not in ordered and r not in chosen)], "added": added}


def _plate_revision(root: Path, item: Plate, prompt: str, *, references: list[Path]) -> str:
    from pipeline.directing import media_revision as revisions

    use_edit = not item.base and bool(references)
    ratio = "3:4" if item.kind == "cast" else ("1:1" if item.kind == "props" else "16:9")
    model = GPT if use_edit else item.model
    args = _edit_args(ratio) if use_edit else item.args
    fallback = NANO if use_edit else item.fallback
    fallback_args = ["--aspect_ratio", ratio] if use_edit else item.fallback_args
    relative_references = [path.resolve().relative_to(root).as_posix() for path in references]
    return revisions.input_revision(
        root,
        plan={"key": item.key, "cid": item.cid, "label": item.label, "prompt": prompt},
        prompt=prompt,
        references=relative_references,
        route={"model": model, "args": args, "fallback": fallback,
               "fallback_args": fallback_args},
    )


def swap_plate(
    root: Path,
    context: StoryContext,
    cid: str,
    image: Path,
    *,
    allow_unplanned: bool = False,
) -> dict[str, Any]:
    """Put the creator's image in as a plate; return the plates edited from it, which now need redoing.

    The image replaces the plate as given (a person, place or prop, or one of their variants); every
    plate made from it (states, ages, modes, sublocations, a place's tour) is listed for a redo so the
    likeness carries through. Works both before and after Story Atom has authored the full graph.
    """
    from PIL import Image
    from pipeline.directing import media_revision as revisions
    from pipeline.directing.story_nodes import load_nodes

    root = Path(root).resolve()
    plates = {item.cid: item for item in plan_plates(root, context)}
    item = plates.get(cid)
    nodes = load_nodes(root)
    if item is None:
        kind = _infer_plate_kind(cid)
        if kind is None or (cid not in nodes and not allow_unplanned):
            raise ValueError(f"{cid} is not a person, place or prop in this story.")
        target_path = plate(root, kind, cid)
        node_info = nodes.get(cid) or {}
        label = str(node_info.get("name") or "")
    else:
        target_path = item.path
        label = item.label

    with Image.open(image) as picture:
        picture.load()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        rgb = picture.convert("RGB")
        rgb.save(target_path)
        source_copy = target_path.with_name(f"{cid}_source.png")
        if image.resolve() != source_copy.resolve():
            rgb.save(source_copy)

    if label:
        try:
            stamp_reference_label(target_path, label)
        except Exception:
            pass

    try:
        style_ref = moodboard(root)
        if item is not None:
            prompt, references = _plate_inputs(item, style_ref)
            rev = _plate_revision(root, item, prompt, references=references)
        else:
            rev = revisions.digest({"user_supplied": cid, "sha256": revisions.file_digest(target_path)})
        revisions.checkpoint(target_path, rev, user_supplied=True, label=label or cid)
    except Exception:
        pass

    rel_plate = target_path.relative_to(root).as_posix()
    if cid in nodes:
        try:
            from pipeline.storyatom.graph_edit import set_node_fields

            set_node_fields(
                root,
                cid,
                {"reference_image": rel_plate},
                reason=f"Assigned reference plate {rel_plate}",
            )
        except Exception:
            pass

    dependents = [p.cid for p in plates.values() if p.base is not None and p.base == target_path]
    return {"plate": rel_plate, "redo": dependents}


