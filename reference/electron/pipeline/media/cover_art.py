"""The cover-art skill: the project's 2:3 one-sheet on the shelf and in the Cover art tab.

One file is the cover: ``project_cover.png`` in the project folder, with a receipt beside it
(``project_cover.png.receipt.json``) saying where it came from:

    upload     the creator's own image (the new-project form or the Cover art tab)
    chosen     an earlier cover, or another image in the project, picked again
    prompted   rendered from the creator's words in the Cover art tab
    director   rendered from the director's words, on a cover card the creator approved
    auto       rendered by the pipeline before the project's first Director Boards or clips

A render follows the project's image routing. With no input images it is a first image (Soul 2.0,
Z Image fallback); made from the story's plates it is an edit (GPT Image 2.5 Flare, Nano Banana 2.1
fallback) and the STYLE REFERENCE moodboard rides as the last input image (the adapter's
``_with_style_reference`` puts it there). Every render and upload is kept under ``covers/`` so an
earlier cover can be picked again, and each render is on the media ledger as ``cover:project_cover.png``.

The pipeline only fills a project that has no cover; replacing one is always the creator's choice.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pipeline.directing import media_revision as revisions
from pipeline.media.reference_determinism import is_reference_satisfied
from pipeline.media.reference_plates import GPT, NANO, SOUL2, STYLE_NOTE, Z_IMAGE, moodboard, plate

COVER = "project_cover.png"
# Covers from the old poster code. Its local title cards are placeholders, never a cover.
LEGACY_COVER = "reports/project_cover.png"
LEGACY_PLACEHOLDER_MODELS = frozenset({"local/fallback-poster", "chatgpt_image_2_5_flare"})
HISTORY = Path("covers")
REQUEST = HISTORY / "request.json"
JOB_KEY = f"cover:{COVER}"
SOURCES = ("upload", "chosen", "prompted", "director", "auto")
MAX_PROMPT_CHARS = 2000

# 2:3 for every model that has it; Z Image has no 2:3, so its fallback is the nearest portrait.
BASE_ARGS = ["--aspect_ratio", "2:3", "--quality", "2k"]
BASE_FALLBACK_ARGS = ["--aspect_ratio", "3:4"]
EDIT_ARGS = ["--variant", "flare", "--aspect_ratio", "2:3", "--quality", "high", "--resolution", "2k"]
EDIT_FALLBACK_ARGS = ["--aspect_ratio", "2:3", "--resolution", "2k"]
# The leads a cover is made from: who carries the story, where, and with what.
INGREDIENT_LIMITS = (("cast", 2), ("locations", 1), ("props", 1))
MODEL_NAMES = {SOUL2: "Soul 2.0", Z_IMAGE: "Z Image", GPT: "GPT Image 2.5 Flare", NANO: "Nano Banana 2.1"}


def cover_file(root: Path) -> Path:
    return Path(root) / COVER


def _has_bytes(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _legacy_is_placeholder(root: Path) -> bool:
    meta = revisions.read_json(Path(root) / "reports" / "project_cover_meta.json") or {}
    status = str(meta.get("generationStatus") or "").strip().lower()
    model = str(meta.get("model") or "").strip().lower()
    return status in {"fallback", "healed_fallback"} or model in LEGACY_PLACEHOLDER_MODELS


def current_cover(root: Path) -> Path | None:
    """The project's cover, or None while the shelf shows its stand-in."""
    root = Path(root)
    if _has_bytes(cover_file(root)):
        return cover_file(root)
    legacy = root / LEGACY_COVER
    if _has_bytes(legacy) and not _legacy_is_placeholder(root):
        return legacy
    return None


def cover_receipt(root: Path) -> dict[str, Any]:
    """Where the current ``project_cover.png`` came from; {} when it has no current receipt."""
    path = cover_file(root)
    receipt = revisions.read_json(revisions.receipt_path(path)) or {}
    if not _has_bytes(path) or receipt.get("artifact_sha256") != revisions.file_digest(path):
        return {}
    return receipt


def _rel(root: Path, path: Path) -> str:
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")


# ---------------------------------------------------------------------------
# What a cover is made from
# ---------------------------------------------------------------------------

def _context(root: Path, context: Any = None) -> Any:
    """The story context, or the project's own name and style before there is a story."""
    if context is not None:
        return context
    from pipeline.directing.story_context import StoryContext, load_story_context

    if (Path(root) / "story_context.json").is_file():
        try:
            return load_story_context(root)
        except Exception:  # noqa: BLE001 - a cover can still be made from the brief
            pass
    manifest = revisions.read_json(Path(root) / "project.json") or {}
    brief = (manifest.get("meta") or {}).get("conversation_context") or {}
    return StoryContext(project_id=str(manifest.get("id") or ""), name=str(manifest.get("name") or Path(root).name),
                        scope=str(manifest.get("scope") or "film"),
                        media_style=str(manifest.get("media_style") or "live_clear"),
                        aspect_ratio=str(manifest.get("aspect_ratio") or "16:9"),
                        synopsis=str(brief.get("synopsis") or ""), premise=str(brief.get("premise") or ""))


def _appearances(context: Any) -> dict[str, int]:
    """How many story moments each person, place, prop and wardrobe state is in."""
    counts: dict[str, int] = {}
    for event in getattr(context, "events", None) or []:
        ids = [*(event.get("cast_ids") or []), *(event.get("prop_ids") or []), *(event.get("participants") or []),
               event.get("location_id")]
        for cid in {str(i) for i in ids if i}:
            counts[cid] = counts.get(cid, 0) + 1
    return counts


def _cast_plates(root: Path, context: Any, cid: str, counts: dict[str, int]) -> list[Path]:
    """A person's wardrobe plates, the one they wear most first; conditions (wet, wounded) after outfits.

    Never the identity base or age plates: those show the person in plain base layers, and a cover
    made from them dresses its lead the same way.
    """
    states = [(sid, info) for sid, info in (getattr(context, "variants", None) or {}).items()
              if sid.startswith("state_") and str((info or {}).get("owner") or "") == cid]
    order = sorted(enumerate(states), key=lambda item: ("condition" in str((item[1][1] or {}).get("kind") or ""),
                                                        -counts.get(item[1][0], 0), item[0]))
    return [plate(root, "cast", sid) for _, (sid, _info) in order]


def cover_ingredients(root: Path, context: Any, *, strict: bool = False) -> list[dict[str, str]]:
    """The plates a cover is made from: the leads as they are dressed in the story, the place they are most in,
    a key prop.

    Ranked by how many moments each is in (story order breaks ties). A lead with no wardrobe plate yet is left
    to the prompt's words. ``strict`` decodes each plate, as a render needs; the studio's quick read only checks
    the file is there.
    """
    root = Path(root)
    counts = _appearances(context)
    usable = (lambda path: is_reference_satisfied(path)) if strict else (
        lambda path: _has_bytes(path) and path.stat().st_size >= 10 * 1024)
    picked: list[dict[str, str]] = []
    for kind, limit in INGREDIENT_LIMITS:
        entities = getattr(context, kind, None) or {}
        ranked = sorted(enumerate(entities.items()), key=lambda item: (-counts.get(item[1][0], 0), item[0]))
        for _, (cid, info) in ranked:
            if sum(1 for p in picked if p["kind"] == kind) >= limit:
                break
            options = _cast_plates(root, context, cid, counts) if kind == "cast" else [plate(root, kind, cid)]
            path = next((option for option in options if usable(option)), None)
            if path is not None:
                picked.append({"id": cid, "kind": kind, "name": str((info or {}).get("name") or cid),
                               "path": _rel(root, path)})
    return picked


@dataclass(frozen=True)
class CoverJob:
    """One cover render: its route, models, input images and prompt."""
    route: str                     # "base" (text only) or "edit" (from input images)
    model: str
    args: list[str]
    fallback: str
    fallback_args: list[str]
    prompt: str
    references: list[Path] = field(default_factory=list)   # the plates; the adapter adds the style reference last
    ingredients: list[dict[str, str]] = field(default_factory=list)
    style_reference: bool = False

    def describe(self) -> dict[str, Any]:
        return {"route": self.route, "model": self.model, "modelName": MODEL_NAMES.get(self.model, self.model),
                "fallback": self.fallback, "fallbackName": MODEL_NAMES.get(self.fallback, self.fallback),
                "ingredients": [{k: i[k] for k in ("id", "kind", "name")} for i in self.ingredients],
                "styleReference": self.style_reference}


def _describe(info: dict[str, Any] | None) -> str:
    info = info or {}
    look = next((" ".join(str(info.get(k) or "").split()) for k in ("appearance", "physical_description", "description")
                 if str(info.get(k) or "").strip()), "")
    wardrobe = " ".join(str(info.get("wardrobe") or "").split())
    return "; ".join(part for part in (look[:160], f"wearing {wardrobe[:120]}" if wardrobe else "") if part)


def cover_prompt(root: Path, context: Any, *, words: str = "", ingredients: list[dict[str, str]] = (),
                 style_reference: bool = False) -> str:
    """The cover's prompt: the style's sentence first, the film, the creator's direction, the leads, the title."""
    from pipeline.directing.story_text import project_look
    from pipeline.media.reference_prompts import plate_style

    title = " ".join(str(getattr(context, "name", "") or Path(root).name).split())
    story = " ".join(str(getattr(context, "logline", "") or getattr(context, "synopsis", "")
                         or getattr(context, "premise", "") or "").split())[:600]
    look = project_look(root)
    lines = [plate_style(getattr(context, "media_style", "") or "live_clear"),
             f'Theatrical one-sheet movie poster, vertical 2:3 key art, for the film "{title}".']
    if story:
        lines.append(f"The film: {story}")
    if look:
        lines.append(f"Look: {look}")
    words = " ".join(str(words or "").split())[:MAX_PROMPT_CHARS]
    lines.append(f"The creator's direction for this cover comes first: {words}" if words else
                 "One emotionally clear image from the heart of the film: its lead, their world, its mood. "
                 "A strong single focal point and a calm, uncluttered composition.")
    if ingredients:
        named = ", ".join(f"{item['name']} (input image {n})" for n, item in enumerate(ingredients, 1))
        lines.append(f"Featuring {named}. Keep each person's face, build and the wardrobe they wear in their reference "
                     "image, and each place and object, as the references show them. The name labels on the reference "
                     "images are for you: never draw them.")
    shown = {item["id"] for item in ingredients}
    counts = _appearances(context)
    leads = []
    for kind, limit in INGREDIENT_LIMITS:
        entities = list((getattr(context, kind, None) or {}).items())
        for cid, info in sorted(entities, key=lambda item: -counts.get(item[0], 0))[:limit]:
            if cid not in shown and not (ingredients and kind != "cast"):
                about = _describe(info)
                leads.append(f"{(info or {}).get('name') or cid}{f' ({about})' if about else ''}")
    if leads:
        lines.append(("Also featuring " if ingredients else "Featuring ") + "; ".join(leads)
                     + ", dressed as the story has them.")
    if style_reference:
        lines.append(STYLE_NOTE)
    lines.append(f'Title lettering, clearly legible and spelled exactly: "{title}". No other text: no tagline, '
                 "credits, logos or watermarks. One image, never a collage, grid or split panel.")
    return " ".join(line.strip() for line in lines if line and line.strip())


def plan_cover(root: Path, context: Any = None, *, prompt: str = "", use_ingredients: bool = True) -> CoverJob:
    """The routing for one cover.

    Made from the story (``use_ingredients``) with its style reference on disk, it is an edit: the lead
    plates, then the moodboard last, through GPT Image 2.5 Flare (Nano Banana 2.1 fallback). Otherwise
    it is a first image from text alone through Soul 2.0 (Z Image fallback); an edit never goes without
    the style reference.
    """
    root = Path(root).resolve()
    context = _context(root, context)
    if use_ingredients and is_reference_satisfied(moodboard(root)):
        picked = cover_ingredients(root, context, strict=True)
        return CoverJob(route="edit", model=GPT, args=list(EDIT_ARGS), fallback=NANO,
                        fallback_args=list(EDIT_FALLBACK_ARGS),
                        prompt=cover_prompt(root, context, words=prompt, ingredients=picked, style_reference=True),
                        references=[root / item["path"] for item in picked], ingredients=picked, style_reference=True)
    return CoverJob(route="base", model=SOUL2, args=list(BASE_ARGS), fallback=Z_IMAGE,
                    fallback_args=list(BASE_FALLBACK_ARGS), prompt=cover_prompt(root, context, words=prompt))


# ---------------------------------------------------------------------------
# Putting a cover on the project
# ---------------------------------------------------------------------------

def _install(root: Path, image: Path, receipt: dict[str, Any]) -> Path:
    """Make ``image`` the cover (as PNG) and write its receipt."""
    from PIL import Image

    target = cover_file(root)
    temporary = target.with_name(f".{target.name}.{_stamp()}.tmp")
    try:
        with Image.open(image) as picture:
            picture.load()
            picture.convert("RGB").save(temporary, format="PNG")
    except Exception:  # noqa: BLE001 - an image Pillow cannot read is kept as given
        shutil.copy2(image, temporary)
    temporary.replace(target)
    revisions.checkpoint(target, revisions.digest({"cover": receipt}), **receipt)
    return target


def choose_cover(root: Path, relative_path: str) -> dict[str, Any]:
    """Use an image in the project as its cover: an upload, an earlier cover, or any project image."""
    root = Path(root).resolve()
    source = (root / str(relative_path or "")).resolve()
    if root not in source.parents or not source.is_file() or source.suffix.lower() not in {
            ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
        raise ValueError("Choose an image inside this project for the cover.")
    if source == cover_file(root):
        return {"cover": COVER, "source": cover_receipt(root).get("source") or "upload"}
    earlier = revisions.read_json(revisions.receipt_path(source)) or {}
    if source.parent == root / HISTORY and earlier.get("source") in SOURCES:
        # An earlier cover keeps the story of how it was made.
        receipt = {k: v for k, v in earlier.items() if k not in {"format", "input_revision", "artifact_sha256"}}
        receipt.update(chosen_at=_now(), file=_rel(root, source))
    else:
        uploaded = source.is_relative_to(root / "references" / "dropbox")
        kept = root / HISTORY / f"{'upload' if uploaded else 'chosen'}_{_stamp()}{source.suffix.lower()}"
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, kept)
        receipt = {"source": "upload" if uploaded else "chosen", "original": _rel(root, source),
                   "file": _rel(root, kept), "created_at": _now()}
        revisions.checkpoint(kept, revisions.digest({"cover": receipt}), **receipt)
    _install(root, source, receipt)
    return {"cover": COVER, "source": receipt["source"]}


def render_cover(root: Path, adapter: Any, *, context: Any = None, prompt: str = "", use_ingredients: bool = True,
                 source: str = "prompted", progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Render one cover through the Higgsfield adapter and make it the project's cover."""
    from pipeline.local_media_state import LocalMediaLedger

    if source not in SOURCES:
        raise ValueError(f"Unknown cover source: {source}")
    root = Path(root).resolve()
    context = _context(root, context)
    job = plan_cover(root, context, prompt=prompt, use_ingredients=use_ingredients)
    target = root / HISTORY / f"cover_{_stamp()}.png"
    if progress:
        inputs = f" from {len(job.ingredients)} plates and the style reference" if job.route == "edit" else ""
        progress(f"Rendering the cover art with {MODEL_NAMES[job.model]}{inputs}...", 10)
    path = adapter.render_image(model=job.model, prompt=job.prompt, destination=target, job_key=JOB_KEY,
                                references=job.references, extra_args=job.args,
                                fallback=job.fallback, fallback_args=job.fallback_args)
    rendered = LocalMediaLedger(root).get(JOB_KEY) or {}
    references = [*(i["path"] for i in job.ingredients), *([_rel(root, moodboard(root))] if job.style_reference else [])]
    receipt = {"source": source, "route": job.route,
               "model": str((rendered.get("metadata") or {}).get("model") or job.model),
               "prompt": " ".join(str(prompt or "").split())[:MAX_PROMPT_CHARS], "full_prompt": job.prompt,
               "references": references, "ingredients": [i["name"] for i in job.ingredients],
               "job_key": JOB_KEY, "file": _rel(root, path), "created_at": _now()}
    revisions.checkpoint(path, revisions.input_revision(
        root, plan={"cover": source, "route": job.route}, prompt=job.prompt, references=references,
        route={"model": job.model, "args": job.args, "fallback": job.fallback, "fallback_args": job.fallback_args}),
        **receipt)
    _install(root, path, receipt)
    if progress:
        progress(f"Cover art ready ({MODEL_NAMES.get(receipt['model'], receipt['model'])}).", 100)
    return {"cover": COVER, **{k: receipt[k] for k in ("source", "route", "model", "references", "file")}}


def ensure_cover(root: Path, adapter: Any, *, context: Any = None,
                 progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Before a project's first Director Boards or clips: give it cover art if it has none.

    Made from the story's lead plates with the style reference last. A cover that exists, uploaded,
    chosen or rendered, is never replaced. Never raises: a cover must not stop the boards or clips.
    """
    root = Path(root).resolve()
    try:
        existing = current_cover(root)
        if existing:
            return {"status": "kept", "cover": _rel(root, existing)}
        context = _context(root, context)
        if not is_reference_satisfied(moodboard(root)) or not cover_ingredients(root, context, strict=True):
            return {"status": "skipped", "reason": "The cover waits for the style moodboard and the lead plates."}
        return {"status": "made", **render_cover(root, adapter, context=context, use_ingredients=True,
                                                 source="auto", progress=progress)}
    except Exception as exc:  # noqa: BLE001 - reported on the stage result; the stage goes on
        return {"status": "failed", "error": str(exc)[:300]}


# ---------------------------------------------------------------------------
# The pending request (what the next ``cover`` stage renders) and what the studio shows
# ---------------------------------------------------------------------------

def save_request(root: Path, *, prompt: str = "", use_ingredients: bool = True, source: str = "prompted") -> dict[str, Any]:
    """Record what the next cover render makes, and say how it will be routed."""
    root = Path(root).resolve()
    if source not in {"prompted", "director"}:
        raise ValueError("A cover request comes from the creator or the director.")
    request = {"prompt": " ".join(str(prompt or "").split())[:MAX_PROMPT_CHARS],
               "use_ingredients": bool(use_ingredients), "source": source, "saved_at": _now()}
    revisions.write_json(root / REQUEST, request)
    return {"request": request, "plan": plan_cover(root, prompt=request["prompt"],
                                                   use_ingredients=request["use_ingredients"]).describe()}


def pending_request(root: Path) -> dict[str, Any]:
    request = revisions.read_json(Path(root) / REQUEST) or {}
    return {"prompt": str(request.get("prompt") or ""), "use_ingredients": request.get("use_ingredients") is not False,
            "source": request.get("source") if request.get("source") in {"prompted", "director"} else "prompted"}


def clear_request(root: Path) -> None:
    (Path(root) / REQUEST).unlink(missing_ok=True)


def cover_state(root: Path, context: Any = None) -> dict[str, Any]:
    """The Cover art tab: the cover, where it came from, earlier covers, and what a render would use.

    File reads only; it runs for every card on the shelf.
    """
    root = Path(root).resolve()
    current = current_cover(root)
    receipt = cover_receipt(root) if current == cover_file(root) else {}
    source = receipt.get("source") if receipt.get("source") in SOURCES else (
        "upload" if current == cover_file(root) else "legacy" if current else None)
    history = root / HISTORY
    earlier = sorted((p for p in history.glob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                      and not p.name.startswith(".")), key=lambda p: p.stat().st_mtime, reverse=True) if history.is_dir() else []
    ingredients = cover_ingredients(root, context) if context is not None else []
    return {
        "path": _rel(root, current) if current else None,
        "source": source,
        "model": receipt.get("model"),
        "route": receipt.get("route"),
        "prompt": receipt.get("prompt") or "",
        "ingredients": list(receipt.get("ingredients") or []),
        "createdAt": receipt.get("chosen_at") or receipt.get("created_at"),
        "file": receipt.get("file"),
        "history": [_rel(root, p) for p in earlier[:12]],
        "available": [{k: i[k] for k in ("id", "kind", "name")} for i in ingredients],
        "styleReference": _has_bytes(moodboard(root)),
    }


def cover_summary(root: Path) -> str:
    """One line for the director's context."""
    state = cover_state(root)
    if not state["path"]:
        return ("Cover art: none yet (the shelf shows a stand-in). It is made automatically before the first "
                "Director Boards or clips; offer a cover card sooner if the creator wants one.")
    made = f" with {MODEL_NAMES.get(state['model'], state['model'])}" if state.get("model") else ""
    return f"Cover art: {state['path']} ({state['source']}{made}). Only the creator replaces it."
