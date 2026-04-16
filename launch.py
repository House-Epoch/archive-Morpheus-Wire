#!/usr/bin/env python3
"""Cross-platform launcher for the ScreenWire pipeline."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import create_project as project_creator
import run_pipeline


APP_DIR = Path(__file__).resolve().parent
PROJECTS_DIR = APP_DIR / "projects"
MEDIA_STYLE_CHOICES = list(project_creator.MEDIA_STYLE_DISPLAY.keys())
MEDIA_STYLE_LABELS = project_creator.MEDIA_STYLE_DISPLAY
CREATIVE_FREEDOM_TIERS = project_creator.CREATIVE_FREEDOM_TIERS
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
PLACEHOLDER_PROJECT_ID_RE = re.compile(r"^[<{(]?\s*(?:YOUR[_ -]?PROJECT[_ -]?ID|PROJECT[_ -]?ID)\s*[>})]?$", re.IGNORECASE)


@dataclass(frozen=True)
class ResumeCandidate:
    project_id: str
    project_name: str
    next_phase: int
    reason: str
    issue: str

    @property
    def display_reason(self) -> str:
        if self.reason == "heal" and self.issue:
            return f"heal Phase {self.next_phase} ({self.issue})"
        if self.reason == "ready":
            return f"Phase {self.next_phase} ready"
        if self.reason == "not_started":
            return f"Phase {self.next_phase} not started"
        return f"Phase {self.next_phase} ({self.reason})"


class TeeWriter:
    def __init__(self, console, log_handle) -> None:
        self.console = console
        self.log_handle = log_handle

    def write(self, text: str) -> int:
        self.console.write(text)
        self.log_handle.write(ANSI_RE.sub("", text))
        return len(text)

    def flush(self) -> None:
        self.console.flush()
        self.log_handle.flush()

    def isatty(self) -> bool:
        return bool(getattr(self.console, "isatty", lambda: False)())


@contextmanager
def tee_output(log_path: Path) -> Iterator[None]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    with log_path.open("w", encoding="utf-8") as handle:
        sys.stdout = TeeWriter(original_stdout, handle)
        sys.stderr = TeeWriter(original_stderr, handle)
        try:
            print(f"Log file: {log_path}")
            yield
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            sys.stdout = original_stdout
            sys.stderr = original_stderr


def slugify_project_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "", re.sub(r"\s+", "_", name.strip().lower()))
    if not slug:
        raise ValueError("project name must contain letters or numbers")
    return slug


def build_project_id(project_name: str) -> str:
    return f"{slugify_project_name(project_name)}_{int(time.time())}"


def is_placeholder_project_id(value: str | None) -> bool:
    if not value:
        return False
    return bool(PLACEHOLDER_PROJECT_ID_RE.fullmatch(value.strip()))


def normalize_source_path(raw: str) -> Path:
    cleaned = raw.strip().strip('"').strip("'")
    path = Path(cleaned).expanduser()
    return path.resolve()


def copy_source_into_project(source_path: Path, project_source_dir: Path) -> None:
    project_source_dir.mkdir(parents=True, exist_ok=True)
    if source_path.is_file():
        shutil.copy2(source_path, project_source_dir / source_path.name)
        return

    for child in source_path.iterdir():
        dest = project_source_dir / child.name
        if child.is_dir():
            shutil.copytree(child, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(child, dest)


def update_onboarding_source_files(project_source_dir: Path) -> None:
    config_path = project_source_dir / "onboarding_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["sourceFiles"] = [
        f"source_files/{path.name}"
        for path in sorted(project_source_dir.iterdir())
        if path.is_file() and path.name != "onboarding_config.json"
    ]
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def collect_resume_candidates() -> list[ResumeCandidate]:
    candidates: list[ResumeCandidate] = []
    if not PROJECTS_DIR.exists():
        return candidates

    for project_dir in sorted(PROJECTS_DIR.iterdir()):
        if not project_dir.is_dir() or project_dir.name == "_template":
            continue
        manifest_path = project_dir / "project_manifest.json"
        if not manifest_path.exists():
            continue

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        project_name = manifest.get("projectName", project_dir.name)
        phases = manifest.get("phases", {})
        next_phase = 7
        reason = "complete"
        issue = ""

        for phase_num in range(7):
            status = phases.get(f"phase_{phase_num}", {}).get("status")
            if status != "complete":
                next_phase = phase_num
                reason = status or "not_started"
                break
            reusable, issues = run_pipeline._phase_reuse_status(phase_num, project_dir)
            if not reusable:
                next_phase = phase_num
                reason = "heal"
                issue = issues[0] if issues else ""
                break

        if next_phase < 7:
            candidates.append(
                ResumeCandidate(
                    project_id=project_dir.name,
                    project_name=project_name,
                    next_phase=next_phase,
                    reason=reason,
                    issue=issue,
                )
            )
    return candidates


def available_project_ids() -> list[str]:
    if not PROJECTS_DIR.exists():
        return []
    return sorted(
        project_dir.name
        for project_dir in PROJECTS_DIR.iterdir()
        if project_dir.is_dir() and project_dir.name != "_template"
    )


def prompt_choice(prompt: str, default: str) -> str:
    value = input(prompt).strip()
    return value or default


def prompt_new_project_args(args: argparse.Namespace) -> tuple[str, Path, str, str, str]:
    project_name = (args.name or "").strip()
    if not project_name:
        project_name = input("Project Name: ").strip()
    if not project_name:
        raise ValueError("project name is required")

    source_raw = args.source or ""
    if not source_raw:
        print("Paste the path to your source file or folder.")
        source_raw = input("Source path: ").strip()
    source_path = normalize_source_path(source_raw)
    if not source_path.exists():
        raise ValueError(f"source path not found: {source_path}")

    creative_freedom = args.creative_freedom
    if not creative_freedom:
        print("Creative freedom:")
        print("  1) strict      2) balanced")
        print("  3) creative    4) unbounded")
        creative_choice = prompt_choice("Creative freedom [2]: ", "2")
        creative_map = {"1": "strict", "2": "balanced", "3": "creative", "4": "unbounded"}
        creative_freedom = creative_map.get(creative_choice)
        if not creative_freedom:
            raise ValueError("invalid creative freedom selection")

    frame_budget = args.frame_budget
    if not frame_budget:
        print("Frame budget:")
        print("  Use auto for uncapped, maximum-quality full coverage.")
        frame_budget = prompt_choice("Frame budget [auto]: ", "auto")
    if not re.fullmatch(r"auto|[1-9][0-9]*", frame_budget):
        raise ValueError("frame budget must be 'auto' or a positive integer")

    media_style = args.media_style
    if not media_style:
        print("Media style:")
        for index, style_key in enumerate(MEDIA_STYLE_CHOICES, start=1):
            print(f"  {index}) {MEDIA_STYLE_LABELS[style_key]}")
        media_choice = prompt_choice(f"Media style [{len(MEDIA_STYLE_CHOICES)}]: ", str(len(MEDIA_STYLE_CHOICES)))
        try:
            media_style = MEDIA_STYLE_CHOICES[int(media_choice) - 1]
        except Exception as exc:
            raise ValueError("invalid media style selection") from exc

    if not args.yes:
        print("")
        print("Summary")
        print(f"  Name: {project_name}")
        print(f"  Source: {source_path}")
        print(f"  Creative Freedom: {creative_freedom}")
        print(f"  Frame Budget: {frame_budget}")
        print(f"  Style: {media_style}")
        confirm = prompt_choice("Proceed? [Y/n]: ", "Y")
        if confirm.lower() not in {"y", "yes"}:
            raise SystemExit(0)

    return project_name, source_path, creative_freedom, frame_budget, media_style


def has_explicit_new_project_args(args: argparse.Namespace) -> bool:
    return any(
        [
            bool(args.name),
            bool(args.source),
            bool(args.creative_freedom),
            bool(args.frame_budget),
            bool(args.media_style),
            bool(args.yes),
        ]
    )


def _candidate_ffmpeg_bin_dirs() -> list[Path]:
    candidates: list[Path] = []
    if os.name == "nt":
        local_appdata = Path(os.environ.get("LOCALAPPDATA", ""))
        winget_packages = local_appdata / "Microsoft" / "WinGet" / "Packages"
        if winget_packages.exists():
            candidates.extend(path.parent for path in winget_packages.rglob("ffmpeg.exe"))
        candidates.append(local_appdata / "Programs" / "ffmpeg" / "bin")
        candidates.append(Path(os.environ.get("ProgramFiles", "")) / "ffmpeg" / "bin")
        candidates.append(Path(os.environ.get("ProgramFiles(x86)", "")) / "ffmpeg" / "bin")
    seen: set[str] = set()
    ordered: list[Path] = []
    for candidate in candidates:
        normalized = str(candidate)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(candidate)
    return ordered


def discover_ffmpeg_bin_dir() -> Path | None:
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return None
    for candidate in _candidate_ffmpeg_bin_dirs():
        if (candidate / "ffmpeg.exe").exists() and (candidate / "ffprobe.exe").exists():
            return candidate
    return None


def build_runtime_env() -> dict[str, str]:
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}
    ffmpeg_bin_dir = discover_ffmpeg_bin_dir()
    if ffmpeg_bin_dir is not None:
        env["PATH"] = f"{ffmpeg_bin_dir}{os.pathsep}{env.get('PATH', '')}"
        env["SCREENWIRE_FFMPEG_BIN"] = str(ffmpeg_bin_dir)
    return env


def stream_process(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> int:
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    def _pump(stream, target) -> None:
        for line in iter(stream.readline, ""):
            target.write(line)
            target.flush()
        stream.close()

    stdout_thread = threading.Thread(target=_pump, args=(proc.stdout, sys.stdout), daemon=True)
    stderr_thread = threading.Thread(target=_pump, args=(proc.stderr, sys.stderr), daemon=True)
    stdout_thread.start()
    stderr_thread.start()
    proc.wait()
    stdout_thread.join(timeout=2)
    stderr_thread.join(timeout=2)
    return proc.returncode


def run_pipeline_process(project_id: str, *, resume: bool, live: bool) -> int:
    cmd = [sys.executable, str(APP_DIR / "run_pipeline.py"), "--project", project_id]
    if resume:
        cmd.append("--resume")
    if live:
        cmd.append("--live")
    env = build_runtime_env()
    return stream_process(cmd, cwd=APP_DIR, env=env)


def choose_mode(candidates: list[ResumeCandidate]) -> tuple[str, str | None]:
    if not candidates:
        return "new", None

    print("Existing projects that can resume or heal:")
    for index, candidate in enumerate(candidates, start=1):
        print(f"  {index}) {candidate.project_name} -> {candidate.display_reason}")
    print("  N) New project")
    pick = prompt_choice(f"Resume/heal or New? [1-{len(candidates)}/N]: ", "N")
    if pick.isdigit():
        value = int(pick)
        if 1 <= value <= len(candidates):
            return "resume", candidates[value - 1].project_id
    return "new", None


def ensure_project_exists(project_id: str) -> Path:
    project_dir = PROJECTS_DIR / project_id
    if not project_dir.exists():
        available = available_project_ids()
        if available:
            choices = ", ".join(available)
            extra = f" Available projects: {choices}. Omit --project to pick interactively."
        else:
            extra = " No projects exist under projects/ yet. Use --name and --source to create one."
        raise ValueError(f"project not found: {project_id}.{extra}")
    return project_dir


def log_path_for_project(project_id: str) -> Path:
    logs_dir = PROJECTS_DIR / project_id / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir / f"launch_{time.strftime('%Y%m%d_%H%M%S')}.log"


def preflight_warnings() -> None:
    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    if ffmpeg_path and ffprobe_path:
        print(f"ffmpeg detected: {ffmpeg_path}")
        print(f"ffprobe detected: {ffprobe_path}")
        return
    discovered_bin = discover_ffmpeg_bin_dir()
    if discovered_bin is not None:
        print(f"ffmpeg/ffprobe discovered outside current PATH: {discovered_bin}")
        print("Launcher will add that directory for the pipeline runtime.")
        return
    print("WARNING: ffmpeg/ffprobe not found. Phase 6 export will fail until they are installed.")
    if os.name == "nt":
        print("Install on Windows with: winget install -e --id Gyan.FFmpeg")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", help="Resume or heal an existing project id under projects/.")
    parser.add_argument("--name", help="Project name for new-project flow.")
    parser.add_argument("--source", help="Source file or folder path for new-project flow.")
    parser.add_argument("--creative-freedom", choices=CREATIVE_FREEDOM_TIERS)
    parser.add_argument("--frame-budget", help="Use auto or a positive integer.")
    parser.add_argument("--media-style", choices=MEDIA_STYLE_CHOICES)
    parser.add_argument("--yes", action="store_true", help="Skip the new-project confirmation prompt.")
    parser.add_argument("--no-live", action="store_true", help="Disable live progress updates in run_pipeline.py.")
    return parser


def _main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print("ScreenWire Pipeline Launcher")
    print("")
    preflight_warnings()

    candidates = collect_resume_candidates()
    mode: str | None = None
    project_id: str | None = None

    if args.project:
        if is_placeholder_project_id(args.project):
            if getattr(sys.stdin, "isatty", lambda: False)():
                print("Placeholder project id detected; opening the interactive project picker.")
            else:
                raise ValueError(
                    "placeholder --project value received. Replace YOUR_PROJECT_ID with an existing project directory name."
                )
        else:
            mode = "resume"
            project_id = args.project
    elif has_explicit_new_project_args(args):
        mode = "new"

    if mode is None:
        mode, project_id = choose_mode(candidates)

    if mode == "new":
        project_name, source_path, creative_freedom, frame_budget, media_style = prompt_new_project_args(args)
        project_id = build_project_id(project_name)
        project_dir = project_creator.create_project(
            project_id=project_id,
            project_name=project_name,
            seed_file=source_path if source_path.is_file() else None,
            creative_freedom=creative_freedom,
            frame_budget=frame_budget,
            media_style=media_style,
            pipeline_type="story_upload",
        )
        project_source_dir = project_dir / "source_files"
        copy_source_into_project(source_path, project_source_dir)
        update_onboarding_source_files(project_source_dir)
        print(f"Source files copied into {project_source_dir}")
    else:
        ensure_project_exists(project_id)
        print(f"Resuming/healing project: {project_id}")

    log_path = log_path_for_project(project_id)
    live = not args.no_live
    with tee_output(log_path):
        exit_code = run_pipeline_process(project_id, resume=(mode == "resume"), live=live)
        print("")
        if exit_code == 0:
            print("Pipeline completed successfully.")
        else:
            print(f"Pipeline exited with code {exit_code}.")
        print(f"Full log: {log_path}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
