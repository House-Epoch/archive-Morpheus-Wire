"""Build the runtime the Windows installer ships: a private Python with the engine's packages, and FFmpeg.

    python scripts/prepare_runtime.py [--python <python.exe>] [--ffmpeg-dir <dir>]

Copies a clean CPython (no site-packages, tests, IDLE or Tk) into build/runtime/python, installs the
backend's requirements into it, checks that the engine imports, and copies ffmpeg/ffprobe into
build/runtime/bin. electron-builder then places both beside the backend in resources/. The installed
app finds the interpreter there first, so a fresh machine needs no Python and no FFmpeg of its own.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
REPO = STUDIO.parents[1]
RUNTIME = STUDIO / "build" / "runtime"

# Never shipped: other packages, test suites, the IDE, Tk, docs and caches.
SKIP_DIRS = {"site-packages", "test", "tests", "idlelib", "tkinter", "turtledemo", "tcl", "Doc", "Tools",
             "Scripts", "include", "libs", "__pycache__", "ensurepip_bundled_cache"}
SKIP_FILES = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "pythonw.exe"}
SMOKE = (
    "import sys; sys.path[:0] = [r'{repo}', r'{repo}\\skills\\story_atom\\engine'];"
    "import core.local_project, pipeline.llm.director_chat, pipeline.local_runner, pipeline.studio_view;"
    "import pipeline.directing.director_boards, pipeline.media.higgsfield_cli_adapter, pipeline.media.moodboard;"
    "import pipeline.media.reference_plates, pipeline.storyatom.adapter, storyatom.waves.runner;"
    "import PIL, reportlab, pypdf, docx, fpdf, httpx, pydantic, jsonschema, openai;"
    "print('engine imports ok on', sys.version.split()[0])"
)


def copy_python(source: Path, target: Path) -> None:
    def ignore(directory: str, names: list[str]) -> set[str]:
        return {n for n in names if n in SKIP_DIRS or n in SKIP_FILES or n.endswith((".pyc", ".pdb"))}

    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=ignore)
    (target / "Lib" / "site-packages").mkdir(parents=True, exist_ok=True)


def run(python: Path, *args: str) -> None:
    subprocess.run([str(python), *args], check=True, env={"PYTHONNOUSERSITE": "1", "PATH": ""} | _system_env())


def _system_env() -> dict[str, str]:
    import os
    keep = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "HOMEDRIVE", "HOMEPATH")
    return {k: os.environ[k] for k in keep if k in os.environ}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", default=sys.executable, help="Interpreter whose base installation is copied.")
    parser.add_argument("--ffmpeg-dir", default=None, help="Folder holding ffmpeg.exe and ffprobe.exe.")
    args = parser.parse_args()

    base = Path(subprocess.check_output([args.python, "-c", "import sys; print(sys.base_prefix)"], text=True).strip())
    python_dir = RUNTIME / "python"
    print(f"copying CPython from {base}")
    copy_python(base, python_dir)
    python = python_dir / "python.exe"
    run(python, "-m", "ensurepip", "--upgrade", "--default-pip")
    run(python, "-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check",
        "-r", str(REPO / "requirements.txt"))
    run(python, "-B", "-c", SMOKE.format(repo=REPO))

    ffmpeg_dir = Path(args.ffmpeg_dir) if args.ffmpeg_dir else Path(shutil.which("ffmpeg") or "").parent
    bin_dir = RUNTIME / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in ("ffmpeg.exe", "ffprobe.exe"):
        source = ffmpeg_dir / tool
        if not source.is_file():
            raise SystemExit(f"{tool} was not found in {ffmpeg_dir}; pass --ffmpeg-dir.")
        shutil.copy2(source, bin_dir / tool)
    for license_file in ffmpeg_dir.parent.glob("LICENSE*"):
        shutil.copy2(license_file, bin_dir / f"FFMPEG-{license_file.name}")

    size = sum(p.stat().st_size for p in RUNTIME.rglob("*") if p.is_file()) / 2**20
    print(f"runtime ready in {RUNTIME} ({size:.0f} MB)")


if __name__ == "__main__":
    main()
