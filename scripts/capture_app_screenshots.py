"""Capture screenshots of every canonical Morpheus Wire UI surface.

Drops a folder full of full-page PNGs (one per route) so you can do
design work on the whole app at once. Uses Playwright (headless
Chromium) to:

  1. Hit /login, sign in with the dev creds
  2. Wait for the Studio shell to settle
  3. Navigate to each route in ROUTES + take a viewport + a full-page PNG
  4. Land everything in `screenshots/<run_id>/<route>.png`

USAGE
-----

  pip install playwright
  playwright install chromium
  python scripts/capture_app_screenshots.py [--base https://app.morpheuswire.io]
                                            [--out screenshots]
                                            [--width 1440] [--height 900]
                                            [--full-page]
                                            [--include admin_console:usage,...]

ENV
---
  MORPHEUSWIRE_DEV_USER_EMAIL    (default: from ~/.claude/.env)
  MORPHEUSWIRE_DEV_USER_PASSWORD (default: from ~/.claude/.env)

The script reads ~/.claude/.env if the env vars aren't already set.

ROUTES
------

The ROUTES table at the top is the source of truth. Add or remove
entries to change what gets captured. Routes that need a project_id
get one substituted from the most recent project the dev user owns.

Each route definition:
  ("display_name", "url_template", auth_required: bool, settle_ms: int)

`url_template` may use {project_id} which is filled in at runtime.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path


# ════════════════════════════════════════════════════════════════════════
# ROUTE TABLE — add / remove / reorder freely
# ════════════════════════════════════════════════════════════════════════

ROUTES: list[tuple[str, str, bool, int]] = [
    # (filename_stem, url_path, requires_auth, settle_ms_after_navigate)

    # Public / pre-auth surfaces
    ("00_landing",                        "/",                                       False, 1500),
    ("01_login",                          "/login",                                  False, 1200),
    ("02_loading",                        "/loading",                                False, 1500),
    ("03_access_request_pending",         "/access/pending",                         False, 1000),

    # Studio shell — requires auth
    ("10_studio_home",                    "/",                                       True,  2500),
    ("11_studio_projects_grid",           "/projects",                               True,  2500),
    ("12_studio_onboarding",              "/onboarding",                             True,  2000),
    ("13_studio_workspace",               "/projects/{project_id}/workspace",        True,  3500),
    ("14_studio_skeleton",                "/projects/{project_id}/skeleton",         True,  3000),
    ("15_studio_entities",                "/projects/{project_id}/entities",         True,  3000),
    ("16_studio_storyboard",              "/projects/{project_id}/storyboard",       True,  3000),
    ("17_studio_timeline",                "/projects/{project_id}/timeline",         True,  3000),
    ("18_studio_chat",                    "/projects/{project_id}/chat",             True,  2000),

    # Admin Console — operator surfaces
    ("20_console_overview",               "/admin-console#overview",                  True,  2000),
    ("21_console_usage",                  "/admin-console#usage",                     True,  2500),
    ("22_console_operations",             "/admin-console#reports",                   True,  2500),
    ("23_console_health",                 "/admin-console#health",                    True,  2000),
    ("24_console_members",                "/admin-console#members",                   True,  2000),
    ("25_console_projects",               "/admin-console#projects",                  True,  2500),
    ("26_console_requests",               "/admin-console#requests",                  True,  2000),
    ("27_console_trials",                 "/admin-console#trials",                    True,  2000),
    ("28_console_permissions",            "/admin-console#permissions",               True,  1500),
    ("29_console_security",               "/admin-console#security",                  True,  1500),
    ("30_console_web_exposure",           "/admin-console#web",                       True,  1500),
]


# ════════════════════════════════════════════════════════════════════════
# Env reader (fallback to ~/.claude/.env)
# ════════════════════════════════════════════════════════════════════════

def _env_or_dotenv(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if val:
        return val
    env_path = Path.home() / ".claude" / ".env"
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(f"{key}="):
                return line[len(key) + 1:].strip()
    except Exception:
        pass
    return ""


SUPABASE_URL = _env_or_dotenv("MORPHEUSWIRE_SUPABASE_URL") or "https://ecemhjaqlfzbirxwtudc.supabase.co"
ANON_KEY = _env_or_dotenv("MORPHEUSWIRE_SUPABASE_ANON_KEY")
DEV_EMAIL = _env_or_dotenv("MORPHEUSWIRE_DEV_USER_EMAIL")
DEV_PASS = _env_or_dotenv("MORPHEUSWIRE_DEV_USER_PASSWORD")
SERVICE_KEY = _env_or_dotenv("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY")


# ════════════════════════════════════════════════════════════════════════
# Resolve a project_id we can use for the per-project routes
# ════════════════════════════════════════════════════════════════════════

def _resolve_project_id() -> str | None:
    """Pull the most recently updated project owned by the dev user."""
    if not SERVICE_KEY:
        return None
    req = urllib.request.Request(
        f"{SUPABASE_URL}/rest/v1/user_projects"
        f"?owner_email=eq.{DEV_EMAIL}&select=id&order=updated_at.desc&limit=1",
        headers={
            "apikey": SERVICE_KEY,
            "Authorization": f"Bearer {SERVICE_KEY}",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            rows = json.loads(resp.read().decode("utf-8"))
            if rows:
                return rows[0].get("id")
    except Exception:
        pass
    return None


# ════════════════════════════════════════════════════════════════════════
# Capture loop (Playwright)
# ════════════════════════════════════════════════════════════════════════

async def _capture(args) -> int:
    try:
        from playwright.async_api import async_playwright
    except ModuleNotFoundError:
        print("ERROR: Playwright not installed.\n"
              "Install with:\n"
              "  pip install playwright\n"
              "  playwright install chromium", file=sys.stderr)
        return 2

    project_id = _resolve_project_id() or ""
    if not project_id:
        print("[capture] WARN: could not resolve a project_id; per-project routes will be skipped", flush=True)

    out_dir = Path(args.out) / datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[capture] saving to {out_dir}", flush=True)

    include = set(s.strip() for s in (args.include or "").split(",") if s.strip())

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=not args.headed)
        context = await browser.new_context(
            viewport={"width": args.width, "height": args.height},
            device_scale_factor=2,  # retina-quality screenshots for design work
            color_scheme="dark",
        )
        page = await context.new_page()

        # ── Auth: drop the supabase session into localStorage BEFORE
        #         the studio app boots so the Studio router treats us
        #         as already-authenticated and skips the login flow.
        if DEV_EMAIL and DEV_PASS and ANON_KEY:
            print(f"[auth] signing in {DEV_EMAIL} via Supabase gotrue...", flush=True)
            req = urllib.request.Request(
                f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
                data=json.dumps({"email": DEV_EMAIL, "password": DEV_PASS}).encode("utf-8"),
                headers={
                    "apikey": ANON_KEY,
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                session = json.loads(resp.read().decode("utf-8"))

            # Supabase JS client stores the session under
            # "sb-<project-ref>-auth-token". Project ref is the
            # subdomain of the Supabase URL.
            project_ref = SUPABASE_URL.split("//")[-1].split(".")[0]
            session_key = f"sb-{project_ref}-auth-token"

            # Visit the app origin so localStorage has somewhere to land,
            # then inject the session, then reload so the Studio picks it up.
            await page.goto(args.base, wait_until="domcontentloaded")
            await page.evaluate(
                "([key, value]) => window.localStorage.setItem(key, value)",
                [session_key, json.dumps(session)],
            )
        else:
            print("[auth] WARN: dev creds incomplete — auth-required routes may bounce to /login",
                  flush=True)

        for index, (stem, path_template, requires_auth, settle_ms) in enumerate(ROUTES):
            if include and stem not in include:
                continue
            if "{project_id}" in path_template:
                if not project_id:
                    print(f"[skip] {stem} — no project_id resolved", flush=True)
                    continue
                path = path_template.format(project_id=project_id)
            else:
                path = path_template
            url = args.base.rstrip("/") + path

            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            except Exception as exc:
                print(f"[warn] {stem} navigate failed: {exc}", flush=True)
                continue
            # Let the page settle — animations, fetches, render. Each
            # route declares its own settle window because the dashboards
            # need longer than a static page.
            await page.wait_for_timeout(settle_ms)

            file_path = out_dir / f"{stem}.png"
            try:
                await page.screenshot(
                    path=str(file_path),
                    full_page=args.full_page,
                )
                size = file_path.stat().st_size
                print(f"[ok]  {stem:30s} {url}  ({size:,}B)", flush=True)
            except Exception as exc:
                print(f"[warn] {stem} screenshot failed: {exc}", flush=True)

        await context.close()
        await browser.close()

    print(f"\n[done] {out_dir}", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Capture screenshots of every Morpheus Wire UI surface for design work.",
    )
    parser.add_argument("--base", default="https://app.morpheuswire.io",
                        help="App base URL (default: https://app.morpheuswire.io)")
    parser.add_argument("--out", default="screenshots",
                        help="Output dir; a timestamped subfolder is created inside (default: ./screenshots)")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--full-page", action="store_true",
                        help="Capture full scrollable page (taller PNG); default = viewport only")
    parser.add_argument("--include", default="",
                        help="Comma-separated stems to capture (default: all). e.g. '11_studio_projects_grid,21_console_usage'")
    parser.add_argument("--headed", action="store_true",
                        help="Run with a visible browser window (debugging)")
    args = parser.parse_args()

    return asyncio.run(_capture(args))


if __name__ == "__main__":
    raise SystemExit(main())
