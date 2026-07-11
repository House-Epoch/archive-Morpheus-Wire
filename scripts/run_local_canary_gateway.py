"""Launch the authenticated gateway with frontend pipeline work kept local.

This is the Windows-friendly counterpart to the general deployment-parity
shell harness. It loads the normal repo env files without printing them, then
sets the explicit local-subprocess lane *after* dotenv so `.env.local` cannot
silently switch the canary back to the Supabase queue.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projects-root", type=Path, required=True)
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument(
        "--sync-to-supabase",
        action="store_true",
        help="Intentionally sync locally generated artifacts to Supabase.",
    )
    args = parser.parse_args(argv)

    load_dotenv(REPO_ROOT / ".env")
    load_dotenv(REPO_ROOT / ".env.local", override=True)
    projects_root = args.projects_root.expanduser().resolve()
    projects_root.mkdir(parents=True, exist_ok=True)

    os.environ.update(
        {
            "MORPHEUSWIRE_DOTENV_LOADED": "1",
            "MORPHEUSWIRE_LOCAL_DEV": "1",
            "MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION": "1",
            "MORPHEUSWIRE_LOCAL_PIPELINE_SYNC_TO_SUPABASE": (
                "1" if args.sync_to_supabase else "0"
            ),
            "MORPHEUSWIRE_WORKFLOW_LEDGER": "shadow",
            "MORPHEUSWIRE_PROJECTS_ROOT": str(projects_root),
            "PORT": str(args.port),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )

    from web.gateway import main as run_gateway

    run_gateway()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
