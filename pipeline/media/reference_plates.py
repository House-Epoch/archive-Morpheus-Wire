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
    locations/<loc_id>_tour.png   3x3 shot spectrum, from its plate
    locations/views/<loc_id>_<row>_<angle>.png   the tour's nine cells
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
from pipeline.directing.story_nodes import variants
from pipeline.media.reference_determinism import is_reference_satisfied
from pipeline.media_style import resolve_media_style_prefix

NAME_TAG = ", top right corner, black text, written in apostrophes, '{name}', with white background label"
# Live action: descriptive words about age and weathering must read as a real person, not exaggerated.
REAL_PERSON = ("A real person photographed on set: natural human proportions, realistic skin tone and texture, "
               "a believable face; never a caricature, sculpture, puppet or figurine")
TOUR_ROWS = ("wide", "medium", "close")
TOUR_ANGLES = ("high", "eye", "low")
STYLE_NOTE = ("The image stamped STYLE REFERENCE is a palette, light and texture guide only: "
              "never copy its content or its stamp.")

SOUL, Z_IMAGE, GPT, NANO = "text2image_soul_v2", "z_image", "gpt_image_2_5", "nano_banana_2_1"


def plate(root: Path, kind: str, cid: str) -> Path:
    return root / "references" / kind / f"{cid}.png"


def tour(root: Path, location_id: str) -> Path:
    return root / "references" / "locations" / f"{location_id}_tour.png"


def tour_views(root: Path, location_id: str) -> list[Path]:
    return [root / "references" / "locations" / "views" / f"{location_id}_{row}_{angle}.png"
            for row in TOUR_ROWS for angle in TOUR_ANGLES]


def moodboard(root: Path) -> Path:
    return root / "references" / "style" / "moodboard.png"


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


def _cut_tour(location_id: str, root: Path) -> Callable[[Path], None]:
    def cut(grid_path: Path) -> None:
        from PIL import Image

        image = Image.open(grid_path)
        width, height = image.size
        for index, target in enumerate(tour_views(root, location_id)):
            row, col = divmod(index, 3)
            target.parent.mkdir(parents=True, exist_ok=True)
            image.crop((col * width // 3, row * height // 3, (col + 1) * width // 3, (row + 1) * height // 3)).save(target)
    return cut


def plan_plates(root: Path, context: StoryContext) -> list[Plate]:
    """Every plate in render order: first images before the edits made from them."""
    style = resolve_media_style_prefix(None, context.media_style)
    direction = notes(root)
    live = style.lower().startswith("live action")
    landmarks = _landmarks(context)
    plates: list[Plate] = []

    for cid, cast in context.cast.items():
        name = str(cast.get("name") or cid)
        ages = variants(root, "age_", cid)
        age = ages[0][1] if ages else {}
        base = plate(root, "cast", cid)
        clothing = cast.get("clothing") or "practical everyday clothes that suit who they are and the story's world"
        plates.append(Plate(
            key=f"cast:{cid}", kind="cast", cid=cid, path=base, model=SOUL, args=["--aspect_ratio", "3:4"],
            fallback=Z_IMAGE, fallback_args=["--aspect_ratio", "3:4"],
            prompt=_join(style, f"Full-body character reference of {name}, standing upright and facing the camera, "
                         "arms relaxed at the sides, head to feet in frame", cast.get("description"),
                         age.get("face"), age.get("build"), age.get("height"), age.get("hair") or cast.get("hair"),
                         f"eyes {cast['eyes']}" if cast.get("eyes") else "", f"skin {cast['skin']}" if cast.get("skin") else "",
                         age.get("marks"), f"Fully clothed, wearing {clothing}", REAL_PERSON if live else "",
                         direction.get(cid),
                         "Even soft light, plain light-grey studio background, no other people, no props")
            + NAME_TAG.format(name=name)))
        for age_id, other in ages[1:]:
            plates.append(Plate(
                key=f"cast:{age_id}", kind="cast", cid=age_id, path=plate(root, "cast", age_id), model=GPT,
                args=_edit_args("3:4"), fallback=NANO, fallback_args=["--aspect_ratio", "3:4"], base=base,
                prompt=_join(style, f"The same person as the reference image, {name}, at the {other.get('band') or 'other'} age of life",
                             other.get("face"), other.get("build"), other.get("hair"),
                             "Keep their identity; change only age. Full body, standing upright, fully clothed, plain light-grey background",
                             direction.get(age_id))
                + NAME_TAG.format(name=name)))
        for state_id, state in variants(root, "state_", cid):
            plates.append(Plate(
                key=f"cast:{state_id}", kind="cast", cid=state_id, path=plate(root, "cast", state_id), model=GPT,
                args=_edit_args("3:4"), fallback=NANO, fallback_args=["--aspect_ratio", "3:4"], base=base,
                prompt=_join(style, f"The same person as the reference image, {name}, same face, body and age",
                             f"Change only the wardrobe and condition: {state.get('name') or ''}", state.get("wardrobe"),
                             state.get("condition"), "Full body, standing upright, plain light-grey background",
                             direction.get(state_id))
                + NAME_TAG.format(name=name)))

    for cid, prop in context.props.items():
        name = str(prop.get("name") or cid)
        base = plate(root, "props", cid)
        plates.append(Plate(
            key=f"prop:{cid}", kind="props", cid=cid, path=base, model=Z_IMAGE, args=["--aspect_ratio", "1:1"],
            fallback=SOUL, fallback_args=["--aspect_ratio", "1:1"],
            prompt=_join(style, f"Object reference of {name}", prop.get("description"), direction.get(cid),
                         "Centered on a plain neutral background, no people, no text")))
        for mode_id, mode in variants(root, "mode_", cid):
            plates.append(Plate(
                key=f"prop:{mode_id}", kind="props", cid=mode_id, path=plate(root, "props", mode_id), model=GPT,
                args=_edit_args("1:1"), fallback=NANO, fallback_args=["--aspect_ratio", "1:1"], base=base,
                prompt=_join(style, f"The same object as the reference image, {name}, now {mode.get('name') or mode_id}",
                             mode.get("appearance"), direction.get(mode_id),
                             "Same design and materials, plain neutral background, no people, no text")))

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
                prompt=_join(style, f"Wide establishing view of {name}", location.get("description"), location.get("lighting"),
                             f"Where {other} is in view it is exactly the {other} in the reference image: same design, "
                             "materials and colours", direction.get(cid), "Empty of people, no text")))
        else:
            plates.append(Plate(
                key=f"location:{cid}", kind="locations", cid=cid, path=base, model=SOUL, args=["--aspect_ratio", "16:9"],
                fallback=Z_IMAGE, fallback_args=["--aspect_ratio", "16:9"],
                prompt=_join(style, f"Wide establishing view of {name}", location.get("description"), location.get("lighting"),
                             direction.get(cid), "Empty of people, no text")))
        for sub_id, sub in variants(root, "subloc_", cid):
            plates.append(Plate(
                key=f"location:{sub_id}", kind="locations", cid=sub_id, path=plate(root, "locations", sub_id), model=GPT,
                args=_edit_args("16:9"), fallback=NANO, fallback_args=["--aspect_ratio", "16:9"], base=base,
                prompt=_join(style, f"{sub.get('name') or sub_id}, a place inside {name} as seen in the reference image",
                             sub.get("description"), direction.get(sub_id),
                             "Same materials and lighting as the reference, wide view, empty of people, no text")))
        plates.append(Plate(
            key=f"tour:{cid}", kind="locations", cid=f"{cid}_tour", path=tour(root, cid), model=GPT,
            args=_edit_args("1:1"), fallback=NANO, fallback_args=["--aspect_ratio", "1:1"], base=base,
            after=_cut_tour(cid, root),
            prompt=_join(style, f"Shot-spectrum reference sheet of {name}, the same place as the reference image",
                         "A 3 by 3 grid of nine equal views separated by thin white gutters: rows are wide, medium and close "
                         "detail; columns are high angle, eye level and low angle",
                         "Identical architecture, materials and lighting in every cell, empty of people, no text or labels")))
    return plates


def render_plates(root: Path, context: StoryContext, adapter: Any, *, redo: Iterable[str] = (),
                  progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Render what is missing (or asked again), in order. Returns what was made and skipped."""
    redo = set(redo)
    plates = plan_plates(root, context)
    style_ref = moodboard(root)
    made, kept, failed = [], [], []
    for index, item in enumerate(plates, 1):
        again = "all" in redo or item.cid in redo or item.key.split(":", 1)[1] in redo
        if is_reference_satisfied(item.path) and not again:
            kept.append(item.key)
            continue
        if item.base and not is_reference_satisfied(item.base):
            failed.append({"key": item.key, "error": "its first image is missing"})
            continue
        if progress:
            progress(f"Rendering {item.key} ({index}/{len(plates)})", int(100 * index / max(1, len(plates))))
        references = [item.base] if item.base else []
        prompt = item.prompt
        if references and is_reference_satisfied(style_ref):
            references.append(style_ref)
            prompt = f"{prompt} {STYLE_NOTE}"
        try:
            path = adapter.render_image(model=item.model, prompt=prompt, destination=item.path, job_key=f"ref:{item.key}",
                                        references=references, extra_args=item.args,
                                        fallback=item.fallback, fallback_args=item.fallback_args)
            if item.after:
                item.after(path)
            made.append(item.key)
        except Exception as exc:  # noqa: BLE001 - keep going; the report names what failed
            failed.append({"key": item.key, "error": str(exc)[:300]})
    return {"made": made, "kept": kept, "failed": failed, "total": len(plates)}


def swap_plate(root: Path, context: StoryContext, cid: str, image: Path) -> dict[str, Any]:
    """Put the creator's image in as a plate; return the plates edited from it, which now need redoing.

    The image replaces the plate as given (a person, place or prop, or one of their variants); every
    plate made from it (states, ages, modes, sublocations, a place's tour) is listed for a redo so the
    likeness carries through.
    """
    from PIL import Image

    root = Path(root).resolve()
    plates = {item.cid: item for item in plan_plates(root, context)}
    item = plates.get(cid)
    if item is None:
        raise ValueError(f"{cid} is not a person, place or prop in this story.")
    with Image.open(image) as picture:
        picture.load()
        item.path.parent.mkdir(parents=True, exist_ok=True)
        picture.convert("RGB").save(item.path)
    dependents = [p.cid for p in plates.values() if p.base is not None and p.base == item.path]
    return {"plate": item.path.relative_to(root).as_posix(), "redo": dependents}

