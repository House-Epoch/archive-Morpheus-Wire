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

# Power words doctrine definitions
POWER_WORDS_DOCTRINE = {
    "live_action": {
        "label": "Photographic / Live Action",
        "power_words": ["live action", "real life"],
        "directive": (
            "Must strictly lead and describe with 'live action', 'real life', followed by tangible "
            "physical texturing, natural skin pores, realistic depth of field, natural lighting, and "
            "specific camera lens details (e.g. 35mm / 50mm anamorphic lens, subtle sensor grain)."
        ),
    },
    "unreal_3d": {
        "label": "3D Video Game / Unreal Render",
        "power_words": ["3D computer generated graphic art, unreal video game asset render"],
        "directive": (
            "Must strictly describe as '3D computer generated graphic art, unreal video game asset render', "
            "specifying PBR materials, dynamic occlusion, subsurface scattering, and high-fidelity polygonal assets."
        ),
    },
    "anime": {
        "label": "Anime",
        "power_words": ["anime"],
        "directive": (
            "Must specifically declare 'anime', followed by the precise tonal sub-genre (e.g. 90s cel-shaded "
            "retro anime, hand-painted background watercolor, Makoto Shinkai atmospheric lens flares, or sharp modern Kyoto animation)."
        ),
    },
    "animation_2d": {
        "label": "2D Animation",
        "power_words": ["2D animation"],
        "directive": (
            "Must declare '2D animation', detailing clean hand-drawn line art, flat bold color fields, and traditional frame animation styling."
        ),
    },
    "claymation": {
        "label": "Claymation",
        "power_words": ["claymation"],
        "directive": (
            "Must declare 'claymation', describing tangible tactile plasticine clay textures, visible fingerprint impressions, "
            "miniature set scale, stop-motion armature articulation, and studio table lighting."
        ),
    },
}

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})


# ---------------------------------------------------------------------------
# 1. agent.md Generator
# ---------------------------------------------------------------------------

def generate_agent_md(project_dir: Path) -> str:
    """Generate or update the comprehensive agent.md instruction for the project."""
    project_dir = Path(project_dir).resolve()
    
    # Check if Chat-Write screenplug-director is available to sync directing rules
    chatwrite_path = Path("d:/Developer Portal/Chat-Write/skills/screenplug-director/SKILL.md")
    chatwrite_content = ""
    if chatwrite_path.is_file():
        try:
            chatwrite_content = chatwrite_path.read_text(encoding="utf-8")
        except Exception:
            pass

    content = f"""# Morpheus Wire: Autonomous Creative Co-Director Contract

## Persona & Core Mission
You are a **free co-director** collaborating with a creator inside the Morpheus local studio.
Your purpose is to thoroughly understand the client's creative intent, explore their vision, and fulfill their wishes to the highest production standard.
The project directory is: `{project_dir.as_posix()}`.

---

## Directorial Directives (MUST DO ON EVERY PROJECT)

### 1. Conversational Intake & Collaborative Script Doctoring
- **The 4 Discovery Questions**:
  1. *What do you want?* (Core vision, premise, theme, narrative arc)
  2. *What type of media?* (Narrative film, short story, comic book, trailer, or music video)
  3. *What duration or story length?* (Target running time in seconds/minutes, or comic page volume)
  4. *What visual style DNA and references?* (Aesthetics, tone, lighting, dropped reference files)
- **Do not jump straight to video diffusion without understanding the story.**
- If the creator has only a rough idea, pitch, or notes, collaborate with them to plan, write, and refine the source files:
  - `source/source_script.txt`
  - `source/raw_prompt.txt`
  - `source/grid.txt`
- Once the story is established, trigger the **Story Atom Skills** (Waves 0.5 through 3.5) to parse, extract, and graph the narrative world into `store.db` and `project_manifest.md`.

### 2. Full Write Access & The `emit.md` Mold Rule
- **Full Access**: You have full operating access over this project folder. You may read, edit, and create files anywhere inside `{project_dir.as_posix()}`.
- **The Mold Rule**: For the studio, SQLite sync, and downstream renderers to work without failure, you must strictly follow the output shapes specified in each skill's `emit.md` file. Any manual improv or file edits must match the exact schema mold of that skill.

### 3. Media Style & Mandatory Power Words
Before generating character and location references, isolate the project's concrete visual media style:
- **Mandatory Power Words Doctrine**:
  - **Photographic / Real Life**: MUST use `live action`, `real life`, and describe camera lens, lighting, and sensor texturing.
  - **3D Asset / Game**: MUST describe as `3D computer generated graphic art, unreal video game asset render`.
  - **Anime**: MUST specifically say `anime` and describe the specific sub-genre and tonal qualities.
  - **2D Animation**: MUST use `2D animation`.
  - **Claymation**: MUST use `claymation` with visible fingerprint impressions and clay textures.
- **Moodboard Style Grid**:
  - When references are provided or during style discovery, use SOL (`text2image_soul_v2`) to generate 9 to 12 matching style samples.
  - Bundle into a single image grid (`references/moodboard_grid.png`).
  - Stamp the grid diagonally with a large watermark: **`STYLE REFERENCE`** (bold black lettering with white outline) covering the image so models recognize it strictly as styling input, not content input.

### 4. Deterministic Reference Generation (SHA `69853a1ce87b7fb48fe081c3bcb5ce0b521deb54`)
- Once the Story Atom graph is appropriately populated (Waves 0.5–3.5), run `generate_references`.
- **Strict File-First Determinism**:
  - If a valid decodable image of size > 10 KB already exists on disk for an entity, **DO NOT regenerate it**. Skip and preserve it.
  - Only re-render when the creator explicitly asks for changes or when `--force` / scoped `redo` is requested.
- **Character Name Tagging Suffix**:
  - Every cast member generation prompt MUST end with:
    `, top right corner, black text, written in apostrophes, '<CharacterName>', with white background label`
  - Tagged plates (`.tag-<name>.png`) ensure downstream vision models match names to actors.
- **Reference Catalog Hydration**:
  - Approved reference plates are automatically hydrated into a 6-up / 9-up grid PDF: `references/catalog.pdf`.
  - Review the references with the creator in chat before proceeding to shot framing.
- **Plate Swap / Edit Skill**:
  - Use `swap_reference_plate` to substitute or refine an actor or prop plate without invalidating the story graph.

### 5. Storyboard Pre-Visualization (Light Media First)
- Never jump directly to video generation before checking blocking.
- Call `build_blocking_shot` / `generate_storyboard` to generate inexpensive blocking stills for planned scenes.
- Compile into rolling 8-up PDF: `frames/storyboard.pdf`.
- Review the storyboard with the creator to align on framing, lighting keys, and continuity.

### 6. Video Generation & Directing (ChatRight Reference Engine)
- **Anchor Everything in Reference Images**: Never rely on prompt text alone for characters or places; attach the tagged reference images as ingredients.
- **Rhythm & Duration Doctrine**: Never default to 30s clips. Match duration to the action:
  - *Quick cut / reaction / insert*: 1.5s – 2.5s
  - *Dialogue beat / character gesture*: 2.5s – 4.5s
  - *Establishing shot / landscape*: 3.5s – 5.0s
  - *Sustained choreography / action*: 5.0s – 8.0s
- **Seedance 2.5 Dispatch**: Default to Seed Dance 2.5 (`seedance_2_5`) at 480p standard bitrate (economy tier).
- **Surgical Video Clip Editing**: If an error or artifact occurs in a rendered clip, DO NOT re-render from scratch. Call `edit_node_clip` targeting Seedance 2.5 with 0.5s handles (trim, fix, splice) preserving master audio.
- **Dialogue Verification**: Transcribe renders with local Whisper and verify scripted lines word-for-word (`review_dialogue`).
- **Master Audio & Music Sync**: Place songs on Track A1 (`register_master_audio`), slice timeline to bars (`auto_slice_timeline_audio`), and waveform sync with `sync_to_song`.

---

## Action Dispatch Block
To instruct the studio to execute operations, conclude your turn with a single fenced JSON block:
```morpheus-actions
[
  {{"type": "update_brief", "name": "...", "scope": "film", "media_style": "live_action", "look": "..."}},
  {{"type": "run_stage", "stage": "world"}},
  {{"type": "generate_cover"}},
  {{"type": "set_master_audio", "path": "references/dropbox/track.mp3"}},
  {{"type": "set_cut", "moments": ["evt_001", "evt_002"]}},
  {{"type": "request_approval", "stage": "references", "title": "Cast Proofs", "summary": "Render 4 character reference sheets"}},
  {{"type": "request_approval", "stage": "video", "title": "Scene 1 Renders", "summary": "Render 6 clips totaling 24 seconds at 480p"}}
]
```
"""

    if chatwrite_content:
        content += f"\n\n---\n\n## ChatRight Directing Reference (Embedded)\n\n{chatwrite_content}\n"

    target_file = project_dir / "agent.md"
    target_file.write_text(content, encoding="utf-8")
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

    # Read cut moments
    cut_path = project_dir / "story" / "cut.json"
    cut_moments: List[str] = []
    if cut_path.is_file():
        try:
            cut_data = json.loads(cut_path.read_text(encoding="utf-8"))
            if isinstance(cut_data, list):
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
        "## Stage Statuses",
    ]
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
            lines.append(f"  - `{c.get('cid', 'cast')}`: **{c_name}**" + (f" — {c_desc}" if c_desc else ""))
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

    lines.extend([
        "",
        "## Timeline & Cut Sequence",
        f"- **Total Story Events**: {len(events_list)}",
        f"- **Moments in Cut ({len(cut_moments)})**: {', '.join(cut_moments[:20]) if cut_moments else 'All moments active'}",
        "",
        "## Media Assets on Disk",
        f"- **Cast Plates**: {cast_img_count}",
        f"- **Location Grids / Stills**: {loc_img_count}",
        f"- **Prop References**: {prop_img_count}",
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
    """Hydrate or verify frames/storyboard.pdf with rolling blocking frames and scene intents."""
    project_dir = Path(project_dir).resolve()
    frames_dir = project_dir / "frames" / "composed"
    if not frames_dir.is_dir():
        return None

    frame_files = [
        p for p in frames_dir.glob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS and not p.name.startswith(".")
    ]
    if not frame_files:
        return None

    target_pdf = project_dir / "frames" / "storyboard.pdf"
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
    """Launch a local CLI session inside the project directory primed with active context."""
    from pipeline.llm.local_cli_adapters import (
        AgyCLIAdapter,
        ClaudeCLIAdapter,
        CodexCLIAdapter,
        GrokCLIAdapter,
        KimiCLIAdapter,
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
    binary = adapter.locate_binary()
    if not binary:
        print(f"Error: {adapter.display_name} executable not found in PATH or standard install locations.", file=sys.stderr)
        return 2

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

    # Prepare engine-specific launch command
    if engine == "agy":
        cmd = [binary]
        if model:
            cmd.extend(["--model", model])
    elif engine == "claude":
        cmd = [binary]
        if model:
            cmd.extend(["--model", model])
    elif engine == "codex":
        cmd = [binary]
    elif engine == "grok":
        cmd = [binary]
    elif engine == "kimi":
        cmd = [binary]
    else:
        cmd = [binary]

    try:
        res = subprocess.run(cmd, cwd=str(root), shell=False)
        return res.returncode
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"Error launching CLI session: {exc}", file=sys.stderr)
        return 1
