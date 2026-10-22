"""Morpheus Wire — Persistent Context Primer & CLI Launch Orchestrator.

Assembles and maintains the 5 core project documents:
1. agent.md: Co-Director persona, skill contracts, emit.md shapes, power words, and ChatRight directing directives.
2. project_manifest.md: Story Atom entities, active stage status, timeline cut, master audio, settings.
3. chat/transcript.jsonl: Durable turn history across sessions and model swaps.
4. references/catalog.pdf: 6-up / 9-up high-resolution contact sheet of approved reference plates.
5. frames/storyboard.pdf: Rolling 8-up storyboard PDF with current blocking stills and scene intents.

Provides launch methods to spawn persistent CLI sessions (Claude, Codex, Antigravity, Kimi, Grok)
directly inside the project directory (cd <project_dir>) primed with active context.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

LOGGER = logging.getLogger("morpheuswire.primer")

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})


# ---------------------------------------------------------------------------
# 1. agent.md Generator
# ---------------------------------------------------------------------------

SKILLS_DIR = REPO_ROOT / "skills"
AGENT_TEMPLATE = SKILLS_DIR / "AGENT.md"
# The Chat-Write video doctrine, vendored with the 30 s seam-contained duration rule.
VIDEO_DOCTRINE = SKILLS_DIR / "video_director" / "chatwrite_reference.md"


def generate_agent_md(project_dir: Path) -> str:
    """Write the project's agent.md: the director contract, then the video doctrine."""
    from pipeline.media_style import MEDIA_STYLE_PREFIX

    project_dir = Path(project_dir).resolve()
    content = AGENT_TEMPLATE.read_text(encoding="utf-8").format(
        project_dir=project_dir.as_posix(),
        skills_dir=SKILLS_DIR.as_posix(),
        style_ids=", ".join(f"`{style}`" for style in MEDIA_STYLE_PREFIX),
    )
    if VIDEO_DOCTRINE.is_file():
        content += "\n\n---\n\n# Video doctrine (Chat-Write reference)\n\n" + VIDEO_DOCTRINE.read_text(encoding="utf-8")
    (project_dir / "agent.md").write_text(content, encoding="utf-8")
    return content


# ---------------------------------------------------------------------------
# 2. project_manifest.md Generator
# ---------------------------------------------------------------------------

def generate_project_manifest_md(project_dir: Path) -> str:
    """Generate or update project_manifest.md from durable project files and store.db."""
    project_dir = Path(project_dir).resolve()
    
    # Read project.json or project_manifest.json
    manifest_data: Dict[str, Any] = {}
    for mf_name in ("project.json", "project_manifest.json"):
        mf_path = project_dir / mf_name
        if mf_path.is_file():
            try:
                manifest_data = json.loads(mf_path.read_text(encoding="utf-8"))
                break
            except Exception:
                pass

    name = manifest_data.get("name") or project_dir.name
    scope = manifest_data.get("scope") or "film"
    media_style = manifest_data.get("media_style") or "live_clear"
    aspect_ratio = manifest_data.get("aspect_ratio") or "16:9"
    creative_freedom = manifest_data.get("creative_freedom") or "balanced"
    phases = manifest_data.get("phases") or {}

    # Read Story Context (entities)
    story_ctx_path = project_dir / "story_context.json"
    story_ctx: Dict[str, Any] = {}
    if story_ctx_path.is_file():
        try:
            story_ctx = json.loads(story_ctx_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    cast_items = story_ctx.get("cast") or {}
    if isinstance(cast_items, dict):
        cast_list = list(cast_items.values())
    else:
        cast_list = list(cast_items)

    loc_items = story_ctx.get("locations") or {}
    if isinstance(loc_items, dict):
        loc_list = list(loc_items.values())
    else:
        loc_list = list(loc_items)

    prop_items = story_ctx.get("props") or {}
    if isinstance(prop_items, dict):
        prop_list = list(prop_items.values())
    else:
        prop_list = list(prop_items)

    events_list = story_ctx.get("events") or []
    variants_map = story_ctx.get("variants") or {}
    dialogue_roster = story_ctx.get("dialogue") or []

    # Read cut moments
    cut_path = project_dir / "story" / "cut.json"
    cut_moments: List[str] = []
    if cut_path.is_file():
        try:
            cut_data = json.loads(cut_path.read_text(encoding="utf-8"))
            if isinstance(cut_data, dict):
                cut_moments = cut_data.get("moments") or []
            elif isinstance(cut_data, list):
                cut_moments = cut_data
        except Exception:
            pass

    # Media counts
    def count_files(subdir: str, exts: frozenset[str]) -> int:
        d = project_dir / subdir
        return sum(1 for p in d.rglob("*") if p.is_file() and p.suffix.lower() in exts) if d.is_dir() else 0

    cast_img_count = count_files("references/cast", IMAGE_EXTENSIONS)
    loc_img_count = count_files("references/locations", IMAGE_EXTENSIONS)
    prop_img_count = count_files("references/props", IMAGE_EXTENSIONS)
    director_board_count = count_files("frames/director_boards", IMAGE_EXTENSIONS)
    frame_count = count_files("frames/composed", IMAGE_EXTENSIONS)
    video_count = count_files("video/clips", frozenset({".mp4", ".mov", ".webm"}))

    catalog_pdf_exists = (project_dir / "references" / "catalog.pdf").is_file()
    storyboard_pdf_exists = (project_dir / "frames" / "storyboard.pdf").is_file()

    # Build Markdown
    lines = [
        f"# Project Manifest: {name}",
        "",
        "## Configuration",
        f"- **Project Directory**: `{project_dir.as_posix()}`",
        f"- **Scope**: `{scope}`",
        f"- **Visual Media Style**: `{media_style}`",
        f"- **Aspect Ratio**: `{aspect_ratio}`",
        f"- **Creative Freedom**: `{creative_freedom}`",
        "",
        "## Conversation notes",
    ]
    conversation = {}
    meta = manifest_data.get("meta") if isinstance(manifest_data.get("meta"), dict) else {}
    if isinstance(meta.get("conversation_context"), dict):
        conversation = meta["conversation_context"]
    synopsis = conversation.get("synopsis") or conversation.get("premise") or ""
    if synopsis:
        lines.append(f"- **Synopsis**: {synopsis}")
    if conversation.get("look"):
        lines.append(f"- **Look**: {conversation['look']}")
    if conversation.get("notes"):
        lines.append(f"- **Story notes**: {conversation['notes']}")
    if conversation.get("agreed_duration_seconds"):
        lines.append(f"- **Agreed duration**: {conversation['agreed_duration_seconds']}s")
    if len(lines) == lines.index("## Conversation notes") + 1:
        lines.append("- Nothing recorded yet. The director writes style, synopsis and story notes here as you talk.")
    lines.extend([
        "",
        "## Stage Statuses",
    ])
    for stage in ("world", "scenes", "shots", "references", "frames", "video", "voiceover", "stitch"):
        st = phases.get(stage, {}).get("status", "pending") if isinstance(phases, dict) else "pending"
        lines.append(f"- **{stage.capitalize()}**: `{st}`")

    lines.extend([
        "",
        "## Story Atom Entities Roster",
        f"- **Cast Members ({len(cast_list)})**:",
    ])
    for c in cast_list[:30]:
        if isinstance(c, dict):
            c_name = c.get("name") or c.get("cid") or "Unknown"
            c_desc = str(c.get("description") or c.get("summary") or "")[:120]
            c_ref = f" — ref: `{c['reference_image']}`" if c.get("reference_image") else ""
            lines.append(f"  - `{c.get('cid', 'cast')}`: **{c_name}**" + (f" — {c_desc}" if c_desc else "") + c_ref)
        elif isinstance(c, str):
            lines.append(f"  - {c}")

    lines.extend([
        f"- **Locations ({len(loc_list)})**:",
    ])
    for l in loc_list[:20]:
        if isinstance(l, dict):
            l_name = l.get("name") or l.get("cid") or "Unknown"
            l_desc = str(l.get("description") or l.get("summary") or "")[:100]
            lines.append(f"  - `{l.get('cid', 'loc')}`: **{l_name}**" + (f" — {l_desc}" if l_desc else ""))
        elif isinstance(l, str):
            lines.append(f"  - {l}")

    lines.extend([
        f"- **Props ({len(prop_list)})**:",
    ])
    for p in prop_list[:20]:
        if isinstance(p, dict):
            p_name = p.get("name") or p.get("cid") or "Unknown"
            lines.append(f"  - `{p.get('cid', 'prop')}`: **{p_name}**")
        elif isinstance(p, str):
            lines.append(f"  - {p}")

    world_status = phases.get("world", {}).get("status", "pending") if isinstance(phases, dict) else "pending"
    lines.extend([
        "",
        "## Timeline & Cut Sequence",
        f"- **Total Story Events**: {len(events_list)}" + (
            " *(preliminary conversational seed beats — Story Atom world stage has NOT completed yet; emit `launch_story_atom` to build the full Story Atom graph)*"
            if events_list and world_status != "completed"
            else ""
        ),
        f"- **Moments in Cut ({len(cut_moments)})**: {', '.join(str(m) for m in cut_moments[:20]) if cut_moments else 'All moments active'}",
        "",
        "## Chronology",
    ])
    if events_list:
        if world_status != "completed":
            lines.append("- *Note: The beats below are preliminary conversational seed beats. Story Atom (`world` stage) has not completed yet — emit `launch_story_atom` to build the full Story Atom chronology.*")
        for event in events_list[:40]:
            if not isinstance(event, dict):
                continue
            cid = event.get("cid") or "?"
            line = str(event.get("line") or "").strip()
            notes = str(event.get("movement_notes") or "").strip()
            note_suffix = f" *(Staging/Camera: {notes})*" if notes else ""
            lines.append((f"- `{cid}`: {line}{note_suffix}") if line else f"- `{cid}`{note_suffix}")
            dialogue = event.get("dialogue") if isinstance(event.get("dialogue"), list) else []
            for spoken in dialogue[:4]:
                if isinstance(spoken, dict) and spoken.get("text"):
                    speaker = spoken.get("speaker_name") or spoken.get("speaker") or "Speaker"
                    lines.append(f"  - **{speaker}**: \"{spoken.get('text')}\"")
    else:
        lines.append("- The chronology appears once the world stage writes it.")

    # Wave ≤3.5 variants: wardrobe states, ages, prop modes, sublocations, state triggers
    if isinstance(variants_map, dict) and variants_map:
        kind_labels = {
            "wardrobe_state": "Wardrobe / condition states",
            "age": "Ages of life",
            "prop_mode": "Prop modes",
            "sublocation": "Sublocations",
            "state_trigger": "State triggers",
        }
        lines.extend(["", "## Variants (authored by waves ≤3.5)"])
        for kind, label in kind_labels.items():
            entries = [v for v in variants_map.values() if isinstance(v, dict) and v.get("kind") == kind]
            if not entries:
                continue
            lines.append(f"- **{label} ({len(entries)})**:")
            for v in entries[:20]:
                applies_to = ", ".join(map(str, (v.get("applies") or [])[:6]))
                suffix = f"; applies: {applies_to}" if applies_to else ""
                owner_id = v.get("owner") or "?"
                v_name = v.get("name") or ""
                lines.append(f"  - `{v.get('cid')}` of `{owner_id}`" + (f" — {v_name}" if v_name else "") + suffix)

    # Dialogue roster
    if dialogue_roster:
        lines.extend(["", f"## Dialogue Roster ({len(dialogue_roster)} lines)"])
        for d in dialogue_roster[:40]:
            if not isinstance(d, dict):
                continue
            speaker = d.get("speaker_name") or d.get("speaker_id") or "?"
            screen = "on screen" if d.get("on_screen") else "off screen / narration"
            delivery = f", {d['delivery']}" if d.get("delivery") else ""
            moments = ", ".join(map(str, (d.get("moments") or [])[:4]))
            at = f" @ {moments}" if moments else ""
            text = str(d.get("text") or "")[:100]
            lines.append(f"- `{d.get('cid')}` — **{speaker}** ({screen}{delivery}){at}: \"{text}\"")

    lines.extend([
        "",
        "## Wave Provenance (world stage: Story Atom waves 0.5–3.5)",
        "- `0.5` expand → `exp_` · `1` synopsis/aesthetic/visuals/cultures/species → `syn_ aes_ vis_ cul_ spc_`",
        "- `2` cast/locations/props → `cast_ age_ loc_ subloc_ prop_ mode_` · `2.2` body roster → `xtr_ crd_`",
        "- `2.5` dialogue → `dlg_` · `2.7` thematics/choreography → `nar_ ke_ cfl_ thm_ cho_`",
        "- `3` chronology/relations/factions/lore → `chr_ lane_ rel_ fac_ lore_` · `3.2` expanded dialogue → `dlgx_`",
        "- `3.4` arcs → `arc_` · `3.5` viewer/movement/states/presence → `vw_ mov_ state_ state_trigger_`",
        "",
        "## Media Assets on Disk",
        f"- **Cast Plates**: {cast_img_count}",
        f"- **Location Grids / Stills**: {loc_img_count}",
        f"- **Prop References**: {prop_img_count}",
        f"- **Director Boards (16:9 Specs)**: {director_board_count}",
        f"- **Composed Frames / Stills**: {frame_count}",
        f"- **Rendered Video Clips**: {video_count}",
        f"- **Reference Catalog PDF**: {'`references/catalog.pdf` (READY)' if catalog_pdf_exists else 'Not yet generated'}",
        f"- **Storyboard PDF**: {'`frames/storyboard.pdf` (READY)' if storyboard_pdf_exists else 'Not yet generated'}",
    ])

    manifest_md = "\n".join(lines) + "\n"
    target_file = project_dir / "project_manifest.md"
    target_file.write_text(manifest_md, encoding="utf-8")
    return manifest_md


# ---------------------------------------------------------------------------
# 3. PDF Catalog & Storyboard Hydration Helpers
# ---------------------------------------------------------------------------

def ensure_reference_catalog_pdf(project_dir: Path) -> Optional[Path]:
    """Hydrate or verify references/catalog.pdf with a multi-up grid of approved reference plates."""
    project_dir = Path(project_dir).resolve()
    ref_dir = project_dir / "references"
    if not ref_dir.is_dir():
        return None

    target_pdf = ref_dir / "catalog.pdf"
    image_files: List[Path] = []
    for sub in ("cast", "locations", "props"):
        d = ref_dir / sub
        if d.is_dir():
            image_files.extend(
                p for p in d.rglob("*")
                if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS and not p.name.startswith(".")
            )

    if not image_files:
        return None

    # Check if target PDF is already up to date
    latest_img_mtime = max(p.stat().st_mtime for p in image_files)
    if target_pdf.is_file() and target_pdf.stat().st_mtime >= latest_img_mtime:
        return target_pdf

    try:
        from pipeline.export_archives import StoryboardPanel, write_frame_storyboard_pdf, is_renderable_image

        panels: List[StoryboardPanel] = []
        for img in sorted(image_files, key=lambda x: x.name):
            try:
                data = img.read_bytes()
                if not is_renderable_image(data):
                    continue
                panel_id = img.stem
                heading = img.parent.name.capitalize() + f": {panel_id}"
                caption = f"{img.name} ({round(len(data)/1024, 1)} KB)"
                panels.append(StoryboardPanel(image=data, heading=heading, caption=caption))
            except Exception:
                continue

        if panels:
            target_pdf.parent.mkdir(parents=True, exist_ok=True)
            write_frame_storyboard_pdf(panels, target_pdf, title=f"Visual References Catalog — {project_dir.name}")
            LOGGER.info("Hydrated reference catalog PDF: %s (%d panels)", target_pdf, len(panels))
            return target_pdf
    except Exception as exc:
        LOGGER.warning("Could not assemble catalog PDF via export_archives: %s", exc)

    return None


def ensure_storyboard_pdf(project_dir: Path) -> Optional[Path]:
    """Hydrate or verify frames/storyboard.pdf with Director Boards (or rolling blocking frames)."""
    project_dir = Path(project_dir).resolve()
    target_pdf = project_dir / "frames" / "storyboard.pdf"

    # 1. Check for Director Boards first (full-bleed landscape album)
    boards_dir = project_dir / "frames" / "director_boards"
    if boards_dir.is_dir():
        board_files = [
            p for p in boards_dir.glob("*")
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS and not p.name.startswith(".")
        ]
        if board_files:
            latest_board_mtime = max(p.stat().st_mtime for p in board_files)
            if target_pdf.is_file() and target_pdf.stat().st_mtime >= latest_board_mtime:
                return target_pdf
            try:
                from pipeline.directing.storyboard_pdf import StoryboardPDFBuilder
                builder = StoryboardPDFBuilder(project_dir)
                compiled = builder.build_director_board_album()
                if compiled and compiled.is_file():
                    LOGGER.info("Hydrated Director Board album PDF: %s (%d boards)", compiled, len(board_files))
                    return compiled
            except Exception as exc:
                LOGGER.warning("Could not assemble Director Board album via StoryboardPDFBuilder: %s", exc)

    # 2. Fallback to composed blocking frames
    frames_dir = project_dir / "frames" / "composed"
    if not frames_dir.is_dir():
        return None

    frame_files = [
        p for p in frames_dir.glob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS and not p.name.startswith(".")
    ]
    if not frame_files:
        return None

    latest_mtime = max(p.stat().st_mtime for p in frame_files)
    if target_pdf.is_file() and target_pdf.stat().st_mtime >= latest_mtime:
        return target_pdf

    try:
        from pipeline.export_archives import StoryboardPanel, write_frame_storyboard_pdf, is_renderable_image

        panels: List[StoryboardPanel] = []
        for img in sorted(frame_files, key=lambda x: x.name):
            try:
                data = img.read_bytes()
                if not is_renderable_image(data):
                    continue
                panel_id = img.stem
                heading = f"Shot: {panel_id}"
                caption = f"{img.name}"
                panels.append(StoryboardPanel(image=data, heading=heading, caption=caption))
            except Exception:
                continue

        if panels:
            target_pdf.parent.mkdir(parents=True, exist_ok=True)
            write_frame_storyboard_pdf(panels, target_pdf, title=f"Storyboard Stills — {project_dir.name}")
            LOGGER.info("Hydrated storyboard PDF: %s (%d panels)", target_pdf, len(panels))
            return target_pdf
    except Exception as exc:
        LOGGER.warning("Could not assemble storyboard PDF: %s", exc)

    return None


# ---------------------------------------------------------------------------
# 4. Context Preparation & Priming Package Assembler
# ---------------------------------------------------------------------------

@dataclass
class PrimedContextPackage:
    project_dir: Path
    agent_md_path: Path
    manifest_md_path: Path
    transcript_path: Path
    catalog_pdf_path: Optional[Path]
    storyboard_pdf_path: Optional[Path]
    priming_prompt: str


def prepare_project_context(project_dir: Path) -> PrimedContextPackage:
    """Synchronize all 5 core project documents and assemble the priming prompt."""
    root = Path(project_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)

    # 1. agent.md
    generate_agent_md(root)
    agent_md_path = root / "agent.md"

    # 2. project_manifest.md
    generate_project_manifest_md(root)
    manifest_md_path = root / "project_manifest.md"

    # 3. chat/transcript.jsonl
    chat_dir = root / "chat"
    chat_dir.mkdir(parents=True, exist_ok=True)
    transcript_path = chat_dir / "transcript.jsonl"
    if not transcript_path.is_file():
        transcript_path.write_text("", encoding="utf-8")

    # 4. references/catalog.pdf
    catalog_pdf_path = ensure_reference_catalog_pdf(root)

    # 5. frames/storyboard.pdf
    storyboard_pdf_path = ensure_storyboard_pdf(root)

    # Assemble Priming Prompt
    priming_prompt = assemble_priming_prompt(root)

    return PrimedContextPackage(
        project_dir=root,
        agent_md_path=agent_md_path,
        manifest_md_path=manifest_md_path,
        transcript_path=transcript_path,
        catalog_pdf_path=catalog_pdf_path,
        storyboard_pdf_path=storyboard_pdf_path,
        priming_prompt=priming_prompt,
    )


def assemble_priming_prompt(project_dir: Path, max_turns: int = 15) -> str:
    """Assemble the unified startup prompt containing instructions, manifest, and transcript."""
    root = Path(project_dir).resolve()

    agent_md = (root / "agent.md").read_text(encoding="utf-8") if (root / "agent.md").is_file() else ""
    manifest_md = (root / "project_manifest.md").read_text(encoding="utf-8") if (root / "project_manifest.md").is_file() else ""

    # Read recent transcript messages
    transcript_path = root / "chat" / "transcript.jsonl"
    recent_turns: List[str] = []
    if transcript_path.is_file():
        lines = transcript_path.read_text(encoding="utf-8").splitlines()
        messages: List[Dict[str, Any]] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                messages.append(json.loads(line))
            except Exception:
                continue

        for msg in messages[-max_turns:]:
            role = msg.get("role", "user")
            content = str(msg.get("content") or "").strip()
            if role == "user":
                recent_turns.append(f"Creator: {content}")
            elif role == "assistant":
                recent_turns.append(f"Director: {content}")
            elif role in ("activity", "error"):
                recent_turns.append(f"Studio ({role}): {content}")

    prompt_parts = [
        agent_md,
        "\n\n---\n\n## Current Project Manifest\n",
        manifest_md,
    ]

    catalog_path = root / "references" / "catalog.pdf"
    if catalog_path.is_file():
        prompt_parts.append(f"\n[Active Reference Catalog available at: `{catalog_path.as_posix()}`]\n")

    storyboard_path = root / "frames" / "storyboard.pdf"
    if storyboard_path.is_file():
        prompt_parts.append(f"\n[Active Storyboard PDF available at: `{storyboard_path.as_posix()}`]\n")

    if recent_turns:
        prompt_parts.append("\n\n---\n\n## Conversation History So Far\n" + "\n".join(recent_turns))

    prompt_parts.append(
        "\n\n---\n\n"
        "You are now running in the project directory with full terminal access. "
        "Engage with the creator as their creative co-director to progress the project."
    )

    return "\n".join(prompt_parts)


# ---------------------------------------------------------------------------
# 5. CLI Session Launcher
# ---------------------------------------------------------------------------

def launch_cli_session(
    project_dir: Path,
    engine: str = "agy",
    model: str = "",
    interactive: bool = True,
) -> int:
    """Run an interactive prompt loop through the authenticated local cli-route boundary."""
    import asyncio
    from pipeline.llm.local_cli_adapters import (
        AgyCLIAdapter, ClaudeCLIAdapter, CodexCLIAdapter, GrokCLIAdapter, KimiCLIAdapter,
    )

    engine = (engine or "agy").lower().strip()
    adapters = {
        "agy": AgyCLIAdapter,
        "claude": ClaudeCLIAdapter,
        "codex": CodexCLIAdapter,
        "grok": GrokCLIAdapter,
        "kimi": KimiCLIAdapter,
    }

    adapter_cls = adapters.get(engine)
    if not adapter_cls:
        print(f"Error: Unknown engine '{engine}'. Choose from {list(adapters.keys())}.", file=sys.stderr)
        return 1

    adapter = adapter_cls()
    if model and hasattr(adapter, "default_model"):
        adapter.default_model = model

    package = prepare_project_context(project_dir)
    root = package.project_dir
    priming_file = root / ".priming_prompt.txt"
    priming_file.write_text(package.priming_prompt, encoding="utf-8")

    print("=================================================================")
    print(f"  Launching {adapter.display_name} in Morpheus Wire Studio")
    print(f"  Working Directory: {root}")
    print("  Primed Context: agent.md, project_manifest.md, transcript.jsonl")
    if package.catalog_pdf_path:
        print(f"  Catalog: {package.catalog_pdf_path.name}")
    if package.storyboard_pdf_path:
        print(f"  Storyboard: {package.storyboard_pdf_path.name}")
    print("=================================================================")

    history: list[str] = []
    try:
        while True:
            try:
                user_input = input("\nYou (type /exit to close): ").strip()
            except EOFError:
                return 0
            if user_input.lower() in {"/exit", "/quit"}:
                return 0
            if not user_input:
                continue
            prompt = package.priming_prompt
            if history:
                prompt += "\n\n## Conversation so far\n" + "\n".join(history)
            result = asyncio.run(adapter.execute_reasoning(
                user_input, system_instruction=prompt, timeout=3600,
            ))
            answer = str(result.get("content") or "").strip()
            if not answer:
                print("Error: cli-route returned an empty reply.", file=sys.stderr)
                return 1
            print(f"\n{adapter.display_name}:\n{answer}")
            history.extend((f"User: {user_input}", f"Assistant: {answer}"))
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"Error running cli-route session: {exc}", file=sys.stderr)
        return 1
