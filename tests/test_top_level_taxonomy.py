from __future__ import annotations

import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]

ALLOWED_TRACKED_TOP_LEVEL = {
    ".agents",
    ".claude",
    # Agent/editor configuration, same class as .agents and .claude.
    # .cursor carries the Cloud agent environment that AGENTS.md documents.
    ".cursor",
    ".dockerignore",
    ".env.example",
    ".flake8",
    ".gitattributes",
    ".github",
    ".gitignore",
    ".gitmodules",
    ".pre-commit-config.yaml",
    ".vscode",
    "AGENTS.md",
    "CONTRIBUTING.md",
    "Dockerfile",
    "LICENSE",
    "MORPHEUS_REDESIGN_CHECKLIST.md",
    "docs/00-overview/Product Outline.md",
    "README.md",
    "SECURITY.md",
    "access",
    "agent_prompts",
    "alpha_gating",
    "apps",
    "bin",
    "core",
    "docs",
    "legal",
    "media",
    "observability",
    "open",
    "persistence",
    "pipeline",
    "pytest.ini",
    "railway.json",
    "requirements-dev.txt",
    "requirements.txt",
    "scripts",
    "supabase",
    "tests",
    "vendors",
    "web",
    "workers",
}

REMOVED_COMPATIBILITY_SURFACES = {
    "body_limit.py",
    "build_api_reference.py",
    "build_architecture_reports.py",
    "create_project.py",
    "error_responses.py",
    "generate_project_cover.py",
    "graph",
    "image_tagger.py",
    "infra_cost_tracker.py",
    "launch.sh",
    "media_mirror.py",
    "media_paths.py",
    "project_report.py",
    "projects",
    "public",
    "rep_health_coordinator.py",
    "morpheuswire_contracts.py",
    "security_headers.py",
    "server.py",
    "src",
    "supabase_cache.py",
    "admin_console_api.py",
    "train_agent.py",
    "video_prompt_projection.py",
    "web_gateway.py",
    "workspace_api.py",
}


def _tracked_top_level_names() -> set[str]:
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    return {
        line.split("/", 1)[0]
        for line in result.stdout.splitlines()
        if line.strip()
    }


def test_tracked_top_level_matches_phase6_taxonomy() -> None:
    tracked = _tracked_top_level_names()

    assert tracked <= ALLOWED_TRACKED_TOP_LEVEL
    assert not (tracked & REMOVED_COMPATIBILITY_SURFACES)
