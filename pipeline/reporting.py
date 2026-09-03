from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


LogFn = Callable[[str], None]

_INCLUDE_RE = re.compile(r"\{\{include:(.+?)\}\}")


def save_phase_report(
    phase_num: int,
    timer: Any,
    agent_id: str,
    result: subprocess.CompletedProcess | None,
    created_files: list[Path] | None = None,
    *,
    logs_dir: Path,
    phase_names: dict[int, str],
    log_fn: LogFn,
) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    report_path = logs_dir / f"phase_{phase_num}_report.json"

    file_info = []
    if created_files:
        for path in created_files:
            if path.exists():
                file_info.append(
                    {
                        "path": str(path),
                        "size_bytes": path.stat().st_size,
                    }
                )

    stdout_text = (result.stdout or "") if result else ""
    stderr_text = (result.stderr or "") if result else ""
    stdout_lines = stdout_text.splitlines()
    stderr_lines = stderr_text.splitlines()

    report = {
        "phase": phase_num,
        "name": phase_names.get(phase_num, "unknown"),
        "agent_id": agent_id,
        "duration_seconds": round(timer.elapsed(), 2),
        "duration_human": timer.elapsed_str(),
        "exit_code": result.returncode if result else None,
        "files_created": file_info,
        "stdout_first_20": stdout_lines[:20],
        "stdout_last_20": stdout_lines[-20:] if len(stdout_lines) > 20 else [],
        "stderr_first_20": stderr_lines[:20],
        "stderr_last_20": stderr_lines[-20:] if len(stderr_lines) > 20 else [],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    log_fn(f"Phase report saved: {report_path}")


def collect_files_in(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(path for path in directory.rglob("*") if path.is_file())


def _size_label(path: Path) -> str:
    size = path.stat().st_size
    return f"{size:,}B" if size < 1024 else f"{size // 1024:,}KB"


def print_file_summary(label: str, files: list[Path], *, log_fn: LogFn) -> None:
    if not files:
        return
    log_fn(f"Files in {label}:")
    for path in files:
        print(f"    {path.name}  ({_size_label(path)})", flush=True)
    print(f"    --- {len(files)} file(s) total ---", flush=True)


def list_dir_files(directory: Path, indent: str = "  ") -> int:
    count = 0
    if not directory.exists():
        return 0
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            print(
                f"{indent}{path.relative_to(directory).as_posix()}  ({_size_label(path)})",
                flush=True,
            )
            count += 1
    return count


def expand_includes(text: str, base_dir: Path, *, warn_fn: LogFn) -> str:
    def _replacer(match: re.Match[str]) -> str:
        include_path = base_dir / match.group(1)
        if include_path.exists():
            return include_path.read_text()
        warn_fn(f"Include file not found: {include_path}")
        return match.group(0)

    return _INCLUDE_RE.sub(_replacer, text)


def deploy_shared_conventions(project_dir: Path, *, app_dir: Path, log_fn: LogFn) -> None:
    source = app_dir / "CONTRIBUTING.md"
    target = project_dir / "CLAUDE.md"
    if not source.exists():
        return
    if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
        return
    import shutil

    shutil.copy2(source, target)
    log_fn(f"Deployed CLAUDE.md \u2192 {target.relative_to(project_dir)}")


def verify_files(
    phase: str,
    paths: list[Path],
    *,
    log_ok: LogFn,
    log_warn: LogFn,
) -> None:
    missing = [str(path) for path in paths if not path.exists()]
    if missing:
        log_warn(f"Phase {phase} verification \u2014 missing files (continuing):")
        for item in missing:
            print(f"  {item}", flush=True)
    else:
        log_ok(f"Phase {phase} verification passed ({len(paths)} file(s) confirmed)")
