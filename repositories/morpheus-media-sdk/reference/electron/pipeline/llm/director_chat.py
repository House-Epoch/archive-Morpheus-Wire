"""Director chat: one running conversation per local project.

The studio's chat is the driver of a project. Each turn is executed through the
CLI the user picked (Claude Code, Codex, Gemini/agy, Grok or Kimi) with a
context package rebuilt from the project folder, so switching models keeps the
conversation. The transcript lives in ``<project>/chat/transcript.jsonl``.

The director asks the studio to do work by ending its reply with a fenced
``morpheus-actions`` JSON block. This module applies brief updates itself and
returns stage requests to the caller (the desktop app), which runs free
authoring stages immediately and gates paid media behind an approval card.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.llm.local_cli_adapters import (
    AgyCLIAdapter,
    BaseCLIAdapter,
    ClaudeCLIAdapter,
    CodexCLIAdapter,
    GrokCLIAdapter,
    KimiCLIAdapter,
    _terminate_cli_process,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TRANSCRIPT = Path("chat") / "transcript.jsonl"
DROPBOX = Path("references") / "dropbox"

FREE_STAGES = ("story", "world", "scenes", "shots", "stitch")
FREEDOMS = ("strict", "balanced", "creative")
PAID_STAGES = ("moodboard", "references", "cover", "frames", "video", "voiceover", "clip_edit")
# Paid stages that can remake chosen items: plates, boards or clips (or "all").
REDO_STAGES = ("moodboard", "references", "frames", "video")
# Trailer and music video are formats, not pipeline scopes yet: they are made as
# short films (with narration or a master track), so the director never sets them.
SCOPES = ("film", "short_story", "trailer", "music_video", "comic")

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}
DOC_EXT = {".pdf", ".txt", ".md", ".fountain", ".fdx", ".docx", ".rtf"}
MAX_ATTACHMENT_BYTES = 512 * 1024 * 1024


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    adapter: type[BaseCLIAdapter]
    models: tuple[tuple[str, str], ...]
    efforts: tuple[str, ...]
    # Providers that take the prompt on stdin can carry a much larger context
    # than those that only accept it as a command-line argument.
    stdin_prompt: bool
    tools: bool = False


PROVIDERS: dict[str, Provider] = {
    "claude": Provider("claude", "Claude Code", ClaudeCLIAdapter,
                       (("claude-opus-5-5", "Opus 5.5"), ("claude-sonnet-5-5", "Sonnet 5.5")),
                       ("low", "medium", "high", "xhigh", "max"), stdin_prompt=True, tools=True),
    "codex": Provider("codex", "Codex", CodexCLIAdapter,
                      (("gpt-6.1-sol", "GPT-6.1 Sol"), ("gpt-6-astra", "GPT-6 Astra"), ("gpt-6-luna", "GPT-6 Luna")),
                      ("low", "medium", "high", "xhigh"), stdin_prompt=True),
    "agy": Provider("agy", "Gemini CLI", AgyCLIAdapter,
                    (("gemini-3.8-flash", "Gemini 3.8 Flash"), ("gemini-4-argon", "Gemini 4 Argon")),
                    ("low", "medium", "high"), stdin_prompt=False),
    "grok": Provider("grok", "Grok CLI", GrokCLIAdapter,
                     (("", "Grok (CLI default)"), ("grok-4.7", "Grok 4.7")),
                     ("low", "medium", "high"), stdin_prompt=False),
    "kimi": Provider("kimi", "Kimi Code", KimiCLIAdapter,
                     (("", "Kimi (CLI default)"),),
                     (), stdin_prompt=False),
}

STDIN_CONTEXT_CHARS = 60_000
ARGV_CONTEXT_CHARS = 22_000


class DirectorChatError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_project(root: Path) -> Path:
    root = Path(root).resolve()
    if not (root / "project.json").is_file():
        raise DirectorChatError("Open an existing local project first.")
    return root


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

def catalog() -> dict[str, Any]:
    """Installed CLIs and the models/efforts the chat can drive through them."""
    items = []
    for provider in PROVIDERS.values():
        binary = provider.adapter().locate_binary()
        items.append({
            "providerId": provider.id,
            "label": provider.label,
            "installed": bool(binary),
            "path": binary or "",
            "tools": provider.tools,
            "efforts": list(provider.efforts),
            "models": [{"modelId": mid, "label": label} for mid, label in provider.models],
        })
    return {"providers": items}


def use_model(provider_id: str, model: str, effort: str) -> dict[str, Any]:
    """Make this the one model everything runs on: the chat, Story Atom and the directors."""
    from core.local_workspace_registry import (
        DEFAULT_DATABASE,
        _sync_local_settings_files,
        get_global_model_config,
        set_global_model_config,
    )

    provider = PROVIDERS.get(provider_id)
    if provider is None:
        raise DirectorChatError(f"Unknown provider: {provider_id}")
    model_ids = [mid for mid, _ in provider.models]
    model = model if model in model_ids else model_ids[0]
    resolved = resolve_effort(provider, effort)
    database = Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB") or DEFAULT_DATABASE)
    current = get_global_model_config(database) or {}
    if (current.get("providerId"), current.get("modelId"), current.get("reasoningEffort")) == (provider_id, model, resolved):
        try:
            if database.resolve() == DEFAULT_DATABASE.resolve():
                _sync_local_settings_files(provider_id, model, resolved)
        except Exception:
            pass
        return current
    return set_global_model_config(database, provider_id, model, resolved, int(current.get("configRevision") or 0))


def resolve_effort(provider: Provider, requested: str) -> str:
    """Map the studio's Low/Med/High/Max onto what this CLI accepts."""
    if not provider.efforts:
        return ""
    requested = (requested or "").lower()
    if requested in provider.efforts:
        return requested
    if requested == "max":
        return provider.efforts[-1]
    return "medium" if "medium" in provider.efforts else provider.efforts[0]


# ---------------------------------------------------------------------------
# Transcript
# ---------------------------------------------------------------------------

def history(root: Path) -> list[dict[str, Any]]:
    path = _require_project(root) / TRANSCRIPT
    if not path.is_file():
        return []
    messages = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            messages.append(json.loads(line))
        except ValueError:
            continue  # A torn final line never hides the rest of the conversation.
    return messages


def record(root: Path, role: str, content: str, **extra: Any) -> dict[str, Any]:
    if role not in {"user", "assistant", "activity", "error"}:
        raise DirectorChatError(f"Unknown chat role: {role}")
    root = _require_project(root)
    message = {"id": f"msg_{uuid.uuid4().hex[:12]}", "role": role, "content": content, "at": _now(),
               **{k: v for k, v in extra.items() if v not in (None, [], {})}}
    path = root / TRANSCRIPT
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(message, ensure_ascii=False) + "\n")
    return message


# ---------------------------------------------------------------------------
# Attachments (the DropBox)
# ---------------------------------------------------------------------------

def attachment_kind(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in VIDEO_EXT:
        return "video"
    if ext in DOC_EXT:
        return "document"
    return "file"


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(name).stem).strip(" ._") or "file"
    return stem[:80] + Path(name).suffix.lower()[:10]


def attach(root: Path, sources: list[str]) -> list[dict[str, Any]]:
    """Copy dropped files into the project's DropBox and describe them."""
    root = _require_project(root)
    dropbox = root / DROPBOX
    dropbox.mkdir(parents=True, exist_ok=True)
    out = []
    for raw in sources:
        src = Path(raw)
        if not src.is_file():
            raise DirectorChatError(f"Not a file: {src.name}")
        size = src.stat().st_size
        if size > MAX_ATTACHMENT_BYTES:
            raise DirectorChatError(f"{src.name} is larger than 512 MB.")
        name = _safe_name(src.name)
        target = dropbox / name
        n = 2
        while target.exists():
            target = dropbox / f"{Path(name).stem}_{n}{Path(name).suffix}"
            n += 1
        shutil.copy2(src, target)
        out.append({"name": target.name, "path": target.relative_to(root).as_posix(),
                    "kind": attachment_kind(target.name), "size": size})
    return out


def set_cover(root: Path, relative_path: str) -> dict[str, Any]:
    """Use an image in the project (an upload, an earlier cover) as its 2:3 cover art."""
    from pipeline.media.cover_art import choose_cover

    root = _require_project(root)
    if attachment_kind(str(relative_path or "")) != "image":
        raise DirectorChatError("Choose an image inside this project for the cover.")
    try:
        return choose_cover(root, relative_path)
    except ValueError as exc:
        raise DirectorChatError(str(exc)) from exc


def request_cover(root: Path, prompt: str = "", *, use_ingredients: bool = True) -> dict[str, Any]:
    """Save what the next ``cover`` stage renders (the Cover art tab) and say how it will be routed."""
    from pipeline.media.cover_art import save_request

    root = _require_project(root)
    try:
        return save_request(root, prompt=prompt, use_ingredients=use_ingredients, source="prompted")
    except ValueError as exc:
        raise DirectorChatError(str(exc)) from exc


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _story(root: Path) -> dict[str, Any]:
    ctx = _read_json(root / "story_context.json")
    return ctx if isinstance(ctx, dict) else {}


def _entities(root: Path) -> dict[str, list[str]]:
    ctx = _story(root)
    out: dict[str, list[str]] = {}
    for key in ("cast", "locations", "props"):
        items = ctx.get(key)
        # Story context keys entities by id; older files kept plain lists.
        items = list(items.values()) if isinstance(items, dict) else items
        names = []
        for item in items or []:
            if isinstance(item, dict):
                label = item.get("name") or item.get("title") or item.get("cid") or ""
                desc = item.get("description") or item.get("summary") or ""
                names.append(f"{label}" + (f" — {_clip(str(desc), 140)}" if desc else ""))
            elif isinstance(item, str):
                names.append(item)
        out[key] = names[:40]
    return out


def _references(root: Path) -> list[str]:
    ref_dir = root / "references"
    if not ref_dir.is_dir():
        return []
    files = [p for p in ref_dir.rglob("*") if p.is_file() and not p.name.startswith(".")]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [p.relative_to(root).as_posix() for p in files[:60]]


def _media_counts(root: Path) -> dict[str, int]:
    def count(folder: str, exts: frozenset[str] | set[str], pattern: str = "*") -> int:
        path = root / folder
        return sum(1 for p in path.glob(pattern) if p.suffix.lower() in exts) if path.is_dir() else 0
    return {
        "moodboard": int((root / "references" / "style" / "moodboard.png").is_file()),
        "cast_plates": count("references/cast", IMAGE_EXT),
        "location_plates": count("references/locations", IMAGE_EXT),
        "prop_plates": count("references/props", IMAGE_EXT),
        "director_boards": count("frames/director_boards", IMAGE_EXT, "board_*"),
        "video_clips": count("video/clips", VIDEO_EXT),
    }


def _moments(root: Path, limit: int = 80) -> list[str]:
    """Story events as the director reads them: id, place in the cut, plain-language line."""
    from pipeline.directing.cut import read_cut
    from pipeline.directing.story_text import entity_names, humanize

    ctx = _story(root)
    names = entity_names(ctx)
    cut = set(read_cut(root) or [])
    lines = []
    for event in (ctx.get("events") or [])[:limit]:
        if not isinstance(event, dict):
            continue
        text = humanize(str(event.get("line") or ""), names)
        mark = "* " if event.get("cid") in cut else ""
        lines.append(f"{mark}{event.get('cid')}: {_clip(text, 160)}")
    return lines


def _story_graph_pointer(root: Path) -> str:
    """Where Story Atom's newest context pack is, and how to ask it (storyatom.context.query).

    The live context below carries only the first moments and names; the pack holds the
    whole graph — every node, edge, community and source row — for the director to query
    when a question needs more than this summary.
    """
    newest: tuple[float, Path] | None = None
    for latest in (root / "story_atom").glob("*/context/latest.json"):
        try:
            mtime = latest.stat().st_mtime
        except OSError:
            continue
        if newest is None or mtime > newest[0]:
            newest = (mtime, latest)
    if newest is None:
        return ""
    context = newest[1].parent
    try:
        pack = context / json.loads(newest[1].read_text(encoding="utf-8"))["pack"]
        query = context / json.loads((pack / "manifest.json").read_text(encoding="utf-8"))["query"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    q = f'"{Path(sys.executable).as_posix()}" "{query.as_posix()}" --pack "{pack.as_posix()}"'
    return (
        f"Story graph (complete, on disk): read `{(pack / 'INDEX.md').as_posix()}` for its map — namespaces, "
        "hub nodes, communities (scenes of the story) and the source outline. Ask it rather than guessing; "
        f"answers are scoped and budgeted: {q} subgraph \"<question>\" | node <cid> | community <id> | "
        "path <cid> <cid> | rows r0001-r0400"
    )


def _record_turn(root: Path, entry: dict[str, Any]) -> None:
    """One JSON line per director turn in <project>/telemetry/director_calls.jsonl; never raises."""
    try:
        folder = root / "telemetry"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "director_calls.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def project_context(root: Path) -> str:
    root = _require_project(root)
    manifest = _read_json(root / "project.json") or {}
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    brief = meta.get("conversation_context") if isinstance(meta.get("conversation_context"), dict) else {}
    source = ""
    for rel in ("source/source_script.txt", "source/raw_prompt.txt"):
        if (root / rel).is_file():
            source = (root / rel).read_text(encoding="utf-8", errors="replace")
            break
    phases = manifest.get("phases") or {}
    lines = [
        f"Project folder: {root}",
        f"Name: {manifest.get('name') or 'Untitled'}",
        f"Scope: {manifest.get('scope')}  Style: {manifest.get('media_style')}  Aspect: {manifest.get('aspect_ratio')}",
        "Stages: " + ", ".join(f"{k}={(v or {}).get('status', 'pending')}" for k, v in phases.items()),
    ]
    if brief:
        lines.append("Brief so far: " + json.dumps(brief, ensure_ascii=False))
    if source.strip():
        lines.append("Source text (excerpt):\n" + _clip(source, 3500))
    ents = _entities(root)
    for key, label in (("cast", "Cast"), ("locations", "Locations"), ("props", "Props")):
        if ents.get(key):
            lines.append(f"{label}: " + "; ".join(ents[key]))
    refs = _references(root)
    if refs:
        lines.append("Reference files (newest first): " + ", ".join(refs))
    moments = _moments(root)
    world_status = str((phases.get("world") or {}).get("status") or "pending")
    graph = _story_graph_pointer(root)
    if graph:
        lines.append(graph)
    if moments:
        if world_status == "completed":
            lines.append("Story moments (* = in the cut; frames and video render the cut, or every moment if there is none):\n"
                         + "\n".join(moments))
        else:
            lines.append(
                f"Preliminary conversational seed beats (Story Atom world stage is {world_status}, NOT completed yet — emit launch_story_atom to build the full Story Atom graph):\n"
                + "\n".join(moments)
            )
    counts = _media_counts(root)
    lines.append("Media on disk: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    try:
        from pipeline.media_style import resolve_media_style_prefix

        prefix = resolve_media_style_prefix(None, str(manifest.get("media_style") or ""))
        lines.append("Media style prefix (lead every new picture with this, then the shot): " + prefix.strip())
    except Exception:
        pass
    try:
        from pipeline.media.cover_art import cover_summary

        lines.append(cover_summary(root))
    except Exception:
        pass
    for label, rel in (("Reference catalog", "references/catalog.pdf"), ("Storyboard PDF", "frames/storyboard.pdf")):
        if (root / rel).is_file():
            lines.append(f"{label}: {rel}")
    try:
        from pipeline.media.audio_tracks import list_audio_tracks

        tracks = list_audio_tracks(root)
    except Exception:
        tracks = []
    if tracks:
        lines.append("Audio tracks: " + "; ".join(
            f"{t['track']} {t.get('kind')} '{t.get('name')}' {t.get('duration_sec') or '?'}s" for t in tracks))
    voices = _voice_names(fetch=bool(moments))
    if voices:
        lines.append("Voiceover voices: " + ", ".join(voices))
    return "\n".join(lines)


def _voice_names(fetch: bool = False, limit: int = 150) -> list[str]:
    """Voice names on the Higgsfield account. Cached for a day; fetched only once a story exists."""
    try:
        from pipeline.media.voiceover import VOICE_CACHE, list_voices

        if VOICE_CACHE.is_file() or fetch:
            return [v["name"] for v in list_voices()][:limit]
    except Exception:
        pass
    return []


def _style_ids() -> tuple[str, ...]:
    from pipeline.media_style import MEDIA_STYLE_PREFIX
    return tuple(MEDIA_STYLE_PREFIX)


def prime(root: Path) -> tuple[str, str]:
    """Refresh the rolling context on disk and return (agent.md, project_manifest.md).

    Every launch is primed afresh: the director contract, the manifest, and the
    catalog and storyboard PDFs the agent can open from the project folder.
    """
    from pipeline.context_primer import generate_agent_md, generate_project_manifest_md

    return generate_agent_md(root), generate_project_manifest_md(root)


def _is_stale_image_adapter_error(text: str) -> bool:
    lowered = text.lower().replace("’", "'")
    return (
        "does not support image input" in lowered
        or "rejected image input" in lowered
        or "accept image" in lowered
        or "supports images" in lowered
        or "image-capable adapter" in lowered
        or "xai cli adapter" in lowered
        or "text-only cli adapter" in lowered
    )


def _format_turn(message: dict[str, Any]) -> str:
    role = message.get("role")
    content = _clip(str(message.get("content") or ""), 2000)
    if _is_stale_image_adapter_error(content):
        return ""
    if role == "user":
        extra = []
        for att in message.get("attachments") or []:
            extra.append(f"[attached {att.get('kind')}: {att.get('path')}]")
        for tgt in message.get("targets") or []:
            extra.append(f"[pointing at {tgt.get('label')}" + (f" — {tgt.get('path')}" if tgt.get("path") else "") + "]")
        return "Creator: " + content + ("\n" + "\n".join(extra) if extra else "")
    if role == "assistant":
        return "Director: " + content
    if role == "activity" or (role == "error" and message.get("stage")):
        # A stage that stopped is studio news the director has to act on.
        return "Studio: " + content
    return ""


def build_prompt(root: Path, messages: list[dict[str, Any]], budget: int) -> str:
    agent, manifest = prime(root)
    context = project_context(root)
    turns = [t for t in (_format_turn(m) for m in messages) if t]
    if len(agent) + len(manifest) + len(context) + 4000 <= budget:
        head = f"{agent}\n\n---\n\n{manifest}\n\n## Live project context\n{context}\n\n## Conversation\n"
    else:
        # A command-line prompt cannot carry the whole contract: the agent reads it from its folder.
        head = ("You are the co-director in this project folder. Before replying, read `agent.md` (your contract and "
                "the action protocol) and `project_manifest.md` here, and open `references/catalog.pdf` and "
                "`frames/storyboard.pdf` when the question is about how things look or follow each other. When the "
                "studio should act, end with one ```morpheus-actions block as agent.md describes.\n\n"
                f"## Live project context\n{_clip(context, max(2000, budget // 2))}\n\n## Conversation\n")
    tail = "\n\nReply as the director to the creator's last message."
    room = max(2000, budget - len(head) - len(tail))
    kept: list[str] = []
    used = 0
    for turn in reversed(turns):
        if used + len(turn) + 2 > room and kept:
            break
        kept.append(turn)
        used += len(turn) + 2
    kept.reverse()
    if len(kept) < len(turns):
        kept.insert(0, f"(…{len(turns) - len(turns[:len(turns) - len(kept)]) if False else len(turns) - len(kept)} earlier messages omitted)")
    return head + "\n\n".join(kept) + tail


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

ACTION_BLOCK = re.compile(r"```morpheus-actions\s*([\s\S]*?)```", re.IGNORECASE)
# The Codex CLI cites files it read as ``:codex-file-citation{path="..." purpose="..."}``; the creator never sees them.
CLI_CITATION = re.compile(r"\s*:codex-file-citation\{[^{}]*\}")


def split_actions(text: str) -> tuple[str, list[dict[str, Any]]]:
    actions: list[dict[str, Any]] = []
    for block in ACTION_BLOCK.findall(text or ""):
        try:
            parsed = json.loads(block.strip() or "[]")
        except ValueError:
            continue
        for item in parsed if isinstance(parsed, list) else [parsed]:
            if isinstance(item, dict) and isinstance(item.get("type"), str):
                actions.append(item)
    reply = CLI_CITATION.sub("", ACTION_BLOCK.sub("", text or "")).strip()
    return reply, actions


def validate_actions(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    valid = []
    for action in actions:
        kind = action.get("type")
        if kind == "update_brief":
            fields = {k: action[k].strip() for k in ("name", "premise", "synopsis", "notes", "scope", "media_style", "look", "aspect_ratio")
                      if isinstance(action.get(k), str) and action[k].strip()}
            if len(fields.get("notes", "")) > 4000:
                fields["notes"] = fields["notes"][:4000].rstrip()
            if len(fields.get("synopsis", "")) > 2000:
                fields["synopsis"] = fields["synopsis"][:2000].rstrip()
            if fields.get("synopsis") and not fields.get("premise"):
                fields["premise"] = fields["synopsis"]
            if fields.get("scope") and fields["scope"] not in SCOPES:
                fields.pop("scope")
            if fields.get("media_style") and fields["media_style"] not in _style_ids():
                style = fields.pop("media_style")
                if len(style) <= 1200:
                    fields.setdefault("look", style)
            if fields.get("aspect_ratio") and fields["aspect_ratio"] not in {"16:9", "9:16", "2:3", "1:1", "4:3", "3:4"}:
                fields.pop("aspect_ratio")
            duration = action.get("duration_sec")
            if isinstance(duration, (int, float)) and not isinstance(duration, bool) and 3 <= duration <= 3600:
                fields["duration_sec"] = float(duration)
            if fields:
                valid.append({"type": kind, **fields})
        elif kind == "launch_story_atom":
            # The Story Atom launch form; scope, style and aspect come from update_brief.
            form: dict[str, Any] = {"type": kind}
            if str(action.get("creative_freedom") or "").strip().lower() in FREEDOMS:
                form["creative_freedom"] = str(action["creative_freedom"]).strip().lower()
            if isinstance(action.get("expand_prompt"), bool):
                form["expand_prompt"] = action["expand_prompt"]
            if isinstance(action.get("dialogue_policy"), str) and action["dialogue_policy"].strip():
                form["dialogue_policy"] = _clip(action["dialogue_policy"].strip(), 400)
            valid.append(form)
        elif kind == "run_stage" and action.get("stage") in FREE_STAGES:
            valid.append({"type": kind, "stage": action["stage"]})
        elif kind == "set_cut" and isinstance(action.get("moments"), list):
            moments = [str(m).strip() for m in action["moments"] if isinstance(m, (str, int)) and str(m).strip()]
            if moments:
                valid.append({"type": kind, "moments": moments[:60]})
        elif kind == "set_clip_audio" and isinstance(action.get("muted"), list):
            valid.append({"type": kind, "muted": [str(c).strip() for c in action["muted"] if str(c).strip()][:60]})
        elif kind == "set_master_audio" and isinstance(action.get("path"), str) and attachment_kind(action["path"]) == "audio":
            valid.append({"type": kind, "path": action["path"].strip()})
        elif kind == "swap_plate":
            cid = str(action.get("cid") or action.get("plate_id") or "").strip()
            path = str(action.get("path") or action.get("image") or action.get("reference_image") or "").strip()
            if cid and path and attachment_kind(path) == "image":
                valid.append({"type": "swap_plate", "cid": cid, "path": path})
        elif kind == "generate_cover":
            # Cover art is a paid render: the director proposes it, the creator approves the card.
            valid.extend(validate_actions([{**action, "type": "request_approval", "stage": "cover",
                                            "title": action.get("title") or "Cover art",
                                            "summary": action.get("summary") or "Render the project's cover art "
                                            "from its cast, places and look (one image)."}]))
        elif kind == "graph_node":
            raw_nodes = action.get("nodes") if isinstance(action.get("nodes"), list) else [action]
            for raw_node in raw_nodes[:40]:
                if not isinstance(raw_node, dict):
                    continue
                cid = str(raw_node.get("cid") or "").strip()
                if not cid:
                    continue
                node_type = str(raw_node.get("node_type") or raw_node.get("entity_type") or "").strip()
                fields = dict(raw_node.get("fields")) if isinstance(raw_node.get("fields"), dict) else {}
                for extra_key in ("name", "title", "role", "archetype", "description", "summary", "appearance",
                                  "wardrobe", "voice", "backstory", "motivations", "atmosphere", "lighting",
                                  "function", "state", "line", "hair", "eyes", "skin", "gender",
                                  "reference_image", "image"):
                    if isinstance(raw_node.get(extra_key), str) and raw_node[extra_key].strip() and extra_key not in fields:
                        fields[extra_key] = raw_node[extra_key].strip()
                node_action: dict[str, Any] = {"type": "graph_node", "cid": cid, "fields": fields}
                if node_type:
                    node_action["node_type"] = node_type
                if isinstance(raw_node.get("body"), str) and raw_node["body"].strip():
                    node_action["body"] = _clip(raw_node["body"].strip(), 4000)
                if isinstance(raw_node.get("edges"), list):
                    edges = [
                        {
                            "from_cid": str(e.get("from_cid") or cid).strip(),
                            "to_cid": str(e.get("to_cid") or e.get("target") or "").strip(),
                            "type": str(e.get("type") or e.get("relation") or "related_to").strip(),
                        }
                        for e in raw_node["edges"]
                        if isinstance(e, dict) and str(e.get("to_cid") or e.get("target") or "").strip()
                    ]
                    if edges:
                        node_action["edges"] = edges[:30]
                if isinstance(raw_node.get("reason"), str) and raw_node["reason"].strip():
                    node_action["reason"] = _clip(raw_node["reason"].strip(), 240)
                valid.append(node_action)
        elif kind == "request_approval" and action.get("stage") in PAID_STAGES:
            item = {"type": kind, "stage": action["stage"],
                    "title": _clip(str(action.get("title") or f"Render {action['stage']}"), 120),
                    "summary": _clip(str(action.get("summary") or ""), 600)}
            redo = action.get("redo")
            if action["stage"] in REDO_STAGES and (redo == "all" or isinstance(redo, list)):
                moments = ["all"] if redo == "all" else [str(m).strip() for m in redo if str(m).strip()][:60]
                if moments:
                    item["redo"] = moments
            raw_clip_edit = action.get("clip_edit") if isinstance(action.get("clip_edit"), dict) else (
                action if action["stage"] == "clip_edit" or action.get("video_path") or action.get("node_id") else None
            )
            if isinstance(raw_clip_edit, dict) and (raw_clip_edit.get("video_path") or raw_clip_edit.get("node_id")):
                node_id = str(raw_clip_edit.get("node_id") or "").strip()
                video_path = str(raw_clip_edit.get("video_path") or "").strip()
                if not video_path and node_id:
                    video_path = f"video/clips/{node_id}.mp4"
                try:
                    start_sec = float(raw_clip_edit.get("start_sec", raw_clip_edit.get("edit_start_sec", 0.0)))
                    end_sec = float(raw_clip_edit.get("end_sec", raw_clip_edit.get("edit_end_sec", start_sec + 4.0)))
                except (TypeError, ValueError):
                    start_sec, end_sec = 0.0, 4.0
                refs = raw_clip_edit.get("reference_images") or raw_clip_edit.get("references") or []
                if isinstance(refs, str):
                    refs = [refs]
                instruction = _clip(
                    str(
                        raw_clip_edit.get("edit_instruction")
                        or raw_clip_edit.get("instruction")
                        or raw_clip_edit.get("prompt")
                        or item["summary"]
                    ),
                    1000,
                )
                item["stage"] = "clip_edit"
                item["clip_edit"] = {
                    "node_id": node_id,
                    "video_path": video_path,
                    "output_path": str(raw_clip_edit.get("output_path") or "").strip(),
                    "edit_instruction": instruction,
                    "prompt": instruction,
                    "start_sec": max(0.0, start_sec),
                    "edit_start_sec": max(0.0, start_sec),
                    "end_sec": max(start_sec + 0.1, end_sec),
                    "edit_end_sec": max(start_sec + 0.1, end_sec),
                    "reference_images": [str(r).strip() for r in refs if str(r).strip()][:8],
                    "model": str(raw_clip_edit.get("model") or "seedance_2_5").strip() or "seedance_2_5",
                }
            if item["stage"] == "clip_edit" and "clip_edit" not in item:
                continue
            if action["stage"] == "cover":
                item["prompt"] = _clip(" ".join(str(action.get("prompt") or "").split()), 2000)
                item["use_ingredients"] = action.get("use_ingredients") is not False
            if action["stage"] == "voiceover":
                from pipeline.media.voiceover import VoiceoverError, normalize_script

                try:
                    item["script"] = normalize_script(action.get("script"))
                except VoiceoverError:
                    continue  # A voiceover card without lines has nothing to approve.
            valid.append(item)
    return valid


def complete_reference_redo(root: Path, action: dict[str, Any]) -> dict[str, Any]:
    """Add the plates a references card must also remake (noted plates, and what is made from a remade
    plate), and say so on the card, so the creator approves the whole run and it does not stop half way."""
    from pipeline.directing.story_context import load_story_context
    from pipeline.media.reference_plates import complete_redo, plan_plates

    plan = complete_redo(root, plan_plates(root, load_story_context(root)), action.get("redo") or [])
    if not plan["added"]:
        return {}
    also = "; ".join(f"{cid} ({why})" for cid, why in plan["added"].items())
    return {"redo": plan["redo"][:60], "added": plan["added"],
            "summary": _clip(" ".join(p for p in (action.get("summary") or "", f"Also remaking: {also}.") if p), 600)}


def adopt_dropped_audio(root: Path, attachments: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """First dropped song becomes Track A1. Later drops stay in the dropbox."""
    audios = [a for a in attachments or [] if a.get("kind") == "audio" and isinstance(a.get("path"), str)]
    if not audios:
        return None
    from pipeline.media.audio_tracks import list_audio_tracks, set_master_audio

    try:
        if any(t.get("track") == "A1" for t in list_audio_tracks(root)):
            return None
    except Exception:
        return None
    try:
        track = set_master_audio(root, Path(audios[0]["path"]))
    except Exception as exc:
        record(root, "activity", f"Dropped audio stayed in the dropbox. It is not Track A1 yet: {_clip(str(exc), 220)}")
        return None
    record(
        root, "activity",
        f"Dropped audio is Track A1 ({track.get('name') or 'master'}).",
    )
    return track


FORM_FIELDS = {"creative_freedom": "creativeFreedom", "expand_prompt": "expandPrompt", "dialogue_policy": "dialoguePolicy"}


def apply_story_form(root: Path, action: dict[str, Any]) -> dict[str, Any]:
    """Fill Story Atom's launch form and gather its source: the conversation, the notes, the uploads."""
    from pipeline.storyatom.sources import assemble_sources

    sources = assemble_sources(root)
    path = root / "source_files" / "onboarding_config.json"
    form = _read_json(path) or {}
    # The project settings the chat chose are the form's settings: one source, project.json.
    manifest = _read_json(root / "project.json") or {}
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    for field_name, value in (("projectScope", manifest.get("scope")), ("scope", manifest.get("scope")),
                              ("mediaStyle", manifest.get("media_style")), ("aspectRatio", manifest.get("aspect_ratio")),
                              ("projectName", manifest.get("name")),
                              ("conversationContext", meta.get("conversation_context"))):
        if value:
            form[field_name] = value
    for key, field_name in FORM_FIELDS.items():
        if key in action:
            form[field_name] = action[key]
    path.write_text(json.dumps(form, indent=2, ensure_ascii=False), encoding="utf-8")
    return {**{field_name: form.get(field_name) for field_name in FORM_FIELDS.values()}, "sources": sources}


def apply_brief(root: Path, action: dict[str, Any]) -> None:
    from core.local_project import LocalProject
    from core.questionnaire import QuestionnaireManager

    project = LocalProject(root)
    QuestionnaireManager(root).update_answers(
        premise=action.get("premise"), media_scope=action.get("scope"),
        visual_style=action.get("media_style"), aspect_ratio=action.get("aspect_ratio"))
    if action.get("name"):
        manifest = project.get_manifest()
        manifest.name = action["name"].strip()[:120]
        project.save_manifest(manifest)
    if any(action.get(key) for key in ("premise", "synopsis", "notes", "look", "duration_sec")):
        project.update_project_context(
            premise=action.get("premise"), synopsis=action.get("synopsis"), notes=action.get("notes"),
            look=action.get("look"), agreed_duration_seconds=action.get("duration_sec"))
    if action.get("premise"):
        raw = root / "source" / "raw_prompt.txt"
        if not (root / "source" / "source_script.txt").is_file():
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_text(action["premise"], encoding="utf-8")
    # The markdown manifest is what the next launch reads. Refresh it now, not on the next turn.
    from pipeline.context_primer import generate_project_manifest_md

    generate_project_manifest_md(root)


# ---------------------------------------------------------------------------
# Running a CLI
# ---------------------------------------------------------------------------

def _mcp_config() -> str:
    python = sys.executable or "python"
    return json.dumps({"mcpServers": {"morpheus": {
        "command": python, "args": ["-B", "-m", "cli.morpheus_cli", "mcp"],
        "env": {"PYTHONPATH": str(REPO_ROOT), "PYTHONIOENCODING": "utf-8", "MORPHEUS_DIRECTOR_CHAT": "1"},
    }}})


# Paid media only ever starts from a card the creator approves; the agent may not start it itself.
NO_PAID_MEDIA = ["Bash(higgsfield:*)", "Bash(*--authorize-media*)"]


def provider_command(provider: Provider, binary: str, model: str, effort: str,
                     prompt: str, images: list[Path], root: Path) -> tuple[list[str], str | None]:
    """Argv and stdin for one turn of an agent working in the project folder.

    Each CLI gets read and write access to the project folder and a terminal,
    in its own vocabulary; paid generation stays behind the creator's approval.
    """
    if provider.id == "claude":
        cmd = [binary, "-p", "--output-format", "text", "--mcp-config", _mcp_config(), "--strict-mcp-config",
               "--permission-mode", "acceptEdits", "--add-dir", str(root),
               "--allowedTools", "Read", "Write", "Edit", "Glob", "Grep", "Bash", "mcp__morpheus",
               "--disallowedTools", *NO_PAID_MEDIA]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
        return cmd, prompt
    if provider.id == "codex":
        # workspace-write keeps edits inside the project folder. Its Windows sandbox helper cannot start
        # commands on every machine, so there the agent runs unsandboxed in the project folder instead.
        sandbox = "danger-full-access" if os.name == "nt" else "workspace-write"
        cmd = [binary, "exec", "--skip-git-repo-check", "--sandbox", sandbox, "-C", str(root)]
        if model:
            cmd += ["-m", model]
        if effort:
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
        for image in images:
            cmd += ["-i", str(image)]
        return cmd + ["-"], prompt
    if provider.id == "agy":
        cli_model = f"{model}-{effort}" if model and effort else (model or "flash")
        return [binary, "--model", cli_model, "--mode", "accept-edits", "--add-dir", str(root),
                "-p", prompt, "--output-format", "text"], None
    if provider.id == "grok":
        if len(prompt) > 4000 and (root / "project.json").is_file():
            work_dir = root / "work"
            work_dir.mkdir(parents=True, exist_ok=True)
            prompt_file = work_dir / "director_chat_prompt.md"
            prompt_file.write_text(prompt, encoding="utf-8")
            prompt_args = ["--prompt-file", str(prompt_file)]
        else:
            prompt_args = ["-p", prompt]
        cmd = [binary, *prompt_args, "--no-alt-screen", "--output-format", "plain", "--cwd", str(root),
               "--permission-mode", "acceptEdits"]
        for rule in NO_PAID_MEDIA:
            cmd += ["--deny", rule]
        if model:
            cmd += ["-m", model]
        if effort:
            cmd += ["--reasoning-effort", effort]
        return cmd, None
    if provider.id == "kimi":
        from core.cli_credentials import heal_kimi_config
        heal_kimi_config()
        if len(prompt) > 4000 and (root / "project.json").is_file():
            work_dir = root / "work"
            work_dir.mkdir(parents=True, exist_ok=True)
            prompt_file = work_dir / "director_chat_prompt.md"
            prompt_file.write_text(prompt, encoding="utf-8")
            kimi_prompt = (
                "Read the file work/director_chat_prompt.md in this project folder and follow its "
                "instructions to reply to the creator."
            )
        else:
            kimi_prompt = prompt
        cmd = [binary, "-p", kimi_prompt, "--output-format", "text", "--yolo", "--add-dir", str(root)]
        if model:
            cmd += ["-m", model]
        return cmd, None
    raise DirectorChatError(f"Unknown provider: {provider.id}")


GUARD_MESSAGE = "Paid media starts only from the creator's approval in the studio: ask with request_approval."


def paid_media_guard() -> Path:
    """A folder put first on the agent's PATH whose `higgsfield` refuses and points at the approval card."""
    guard = Path.home() / ".morpheuswire" / "agent-bin"
    guard.mkdir(parents=True, exist_ok=True)
    scripts = {"higgsfield.cmd": f"@echo off\r\necho {GUARD_MESSAGE} 1>&2\r\nexit /b 3\r\n",
               "higgsfield": f"#!/bin/sh\necho \"{GUARD_MESSAGE}\" >&2\nexit 3\n"}
    for name, body in scripts.items():
        target = guard / name
        if not target.is_file() or target.read_text(encoding="utf-8") != body:
            target.write_text(body, encoding="utf-8", newline="")
            if os.name != "nt":
                target.chmod(0o755)
    return guard


def run_cli(cmd: list[str], stdin_text: str | None, cwd: Path, timeout: float) -> str:
    from core import cli_credentials

    base_env = dict(cli_credentials.apply(dict(os.environ)))
    exe = str(cmd[0]) if cmd else ""
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        # MORPHEUS_DIRECTOR_AGENT: the engine refuses paid media for anything the agent runs, and the
        # guard folder answers any direct `higgsfield` call the same way.
        env={**base_env, "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1", "MORPHEUS_DIRECTOR_AGENT": "1",
             "PATH": str(paid_media_guard()) + os.pathsep + base_env.get("PATH", "")},
        shell=(os.name == "nt" and exe.lower().endswith((".cmd", ".bat"))),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        out, err = proc.communicate(stdin_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        _terminate_cli_process(proc)
        raise DirectorChatError(f"The model did not answer within {int(timeout)} seconds.")
    if proc.returncode != 0:
        detail = (err or out or "").strip().splitlines()
        raise DirectorChatError(_clip(" ".join(detail[-3:]) or f"The CLI exited with code {proc.returncode}.", 400))
    text = (out or "").strip()
    if not text:
        raise DirectorChatError("The model returned an empty reply.")
    return text


def send(root: Path, *, provider_id: str, model: str, effort: str, text: str,
         attachments: list[dict[str, Any]] | None = None, targets: list[dict[str, Any]] | None = None,
         timeout: float = 600.0, continue_turn: bool = False) -> dict[str, Any]:
    """Run one director turn. ``continue_turn`` answers the latest studio activity
    (a finished stage) without recording a creator message."""
    root = _require_project(root)
    provider = PROVIDERS.get(provider_id)
    if provider is None:
        raise DirectorChatError(f"Unknown provider: {provider_id}")
    binary = provider.adapter().locate_binary()
    if not binary:
        raise DirectorChatError(f"{provider.label} is not installed on this computer.")
    model_ids = {mid for mid, _ in provider.models}
    model = model if model in model_ids else provider.models[0][0]
    effort = resolve_effort(provider, effort)
    try:
        use_model(provider_id, model, effort)
    except Exception:
        pass
    if not continue_turn and not (text or "").strip() and not attachments:
        raise DirectorChatError("Write a message or attach a file.")

    label = f"{provider.label}" + (f" · {dict(provider.models).get(model)}" if model else "")
    user = None if continue_turn else record(
        root, "user", (text or "").strip(), attachments=attachments or [], targets=targets or [])
    if not continue_turn:
        adopt_dropped_audio(root, attachments)
    budget = STDIN_CONTEXT_CHARS if provider.stdin_prompt else ARGV_CONTEXT_CHARS
    prompt = build_prompt(root, history(root), budget)
    images = [root / a["path"] for a in attachments or [] if a.get("kind") == "image"]
    images += [root / t["path"] for t in targets or [] if t.get("path") and attachment_kind(t["path"]) == "image"]
    images = [p for p in images if p.is_file()][:6]
    cmd, stdin_text = provider_command(provider, binary, model, effort, prompt, images, root)

    started = time.monotonic()
    turn = {"ts": round(time.time(), 3), "provider": provider_id, "model": model, "effort": effort,
            "prompt_chars": len(prompt), "images": len(images), "continue": continue_turn,
            "story_graph": "Story graph (complete, on disk)" in prompt}
    try:
        raw = run_cli(cmd, stdin_text, root, timeout)
    except DirectorChatError as exc:
        _record_turn(root, {**turn, "status": "error", "error": str(exc)[:300],
                            "elapsed_ms": int((time.monotonic() - started) * 1000)})
        error = record(root, "error", str(exc), model=label, replyTo=user["id"] if user else None)
        return {"ok": False, "error": str(exc), "user": user, "message": error}

    reply, actions = split_actions(raw)
    applied = []
    for action in validate_actions(actions):
        try:
            if action["type"] == "update_brief":
                apply_brief(root, action)
            elif action["type"] == "launch_story_atom":
                action["form"] = apply_story_form(root, action)
            elif action["type"] == "set_cut":
                from pipeline.directing.cut import save_cut

                action["moments"] = save_cut(root, action["moments"], _story(root).get("events") or [])
            elif action["type"] == "set_clip_audio":
                from pipeline.media.clip_audio import set_muted_clips

                action["muted"] = set_muted_clips(root, action["muted"])
            elif action["type"] == "set_master_audio":
                from pipeline.media.audio_tracks import set_master_audio

                track = set_master_audio(root, Path(action["path"]))
                action["track"] = {"track": track["track"], "name": track.get("name"),
                                   "duration_sec": track.get("duration_sec"), "blocks": len(track.get("blocks") or [])}
            elif action["type"] == "swap_plate":
                from pipeline.directing.story_context import load_story_context
                from pipeline.media.reference_plates import swap_plate

                img_path = (root / action["path"]).resolve()
                if not img_path.is_file() or not img_path.is_relative_to(root):
                    raise DirectorChatError(f"Reference image not found in project: {action['path']}")
                swapped = swap_plate(root, load_story_context(root), action["cid"], img_path, allow_unplanned=True)
                action.update(swapped)
            elif action["type"] == "graph_node":
                from pipeline.storyatom.graph_edit import upsert_node

                edit = upsert_node(
                    root,
                    action["cid"],
                    action.get("node_type"),
                    action.get("fields") or {},
                    body=str(action.get("body") or ""),
                    edges=action.get("edges"),
                    reason=str(action.get("reason") or "Conversational graph update"),
                )
                action["saved"] = True
                action["changedCids"] = list(edit.changed_cids)
            elif action["type"] == "request_approval" and action["stage"] == "references":
                action.update(complete_reference_redo(root, action))
            elif action["type"] == "request_approval" and action["stage"] == "cover":
                from pipeline.media.cover_art import save_request

                # The card shows how the cover will be made; approving it renders exactly this request.
                action["plan"] = save_request(root, prompt=action.get("prompt") or "",
                                              use_ingredients=action.get("use_ingredients", True),
                                              source="director")["plan"]
            elif action["type"] == "request_approval" and action["stage"] == "voiceover":
                from pipeline.media.voiceover import list_voices, resolve_voices, save_pending_script

                # Check the voices now, so the card the creator approves can actually record.
                resolved = resolve_voices(action["script"], list_voices())
                action["script"] = [{"text": r["text"], "voice": r["voice"]} for r in resolved]
                save_pending_script(root, action["script"], title=action["title"])
            elif action["type"] == "request_approval" and action["stage"] == "clip_edit":
                from pipeline.media.clip_edit import save_pending_clip_edit

                save_pending_clip_edit(root, {**(action.get("clip_edit") or {}), "title": action["title"]})
        except Exception as exc:  # One bad action is reported to the director; the turn still lands.
            record(root, "error", f"Could not {action['type'].replace('_', ' ')}: {_clip(str(exc), 300)}",
                   stage=action.get("stage") or action["type"])
            continue
        applied.append(action)
    actions = applied
    _record_turn(root, {**turn, "status": "ok", "reply_chars": len(reply or ""),
                        "actions": [a.get("type") for a in actions],
                        "elapsed_ms": int((time.monotonic() - started) * 1000)})
    message = record(root, "assistant", reply or "Done.", model=label, effort=effort or None,
                     actions=actions, elapsedMs=int((time.monotonic() - started) * 1000))
    return {"ok": True, "user": user, "message": message, "actions": actions}
