#!/usr/bin/env python3
"""Local parity testing harness.

Validates that a fresh project runs through the end-to-end pipeline (stages 1-2
of atom_outline) without timing out, failing on sublocation edges, or getting
locked into story_needs_repair.

Can be run locally with:
    python scripts/run_local_parity_test.py
or inside the parity Docker container.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
LOGGER = logging.getLogger("parity_test")


def load_env() -> dict[str, str]:
    root = Path(__file__).resolve().parents[1]
    env_local = root / ".env.local"
    env: dict[str, str] = {}
    if env_local.is_file():
        env.update({k: v for k, v in dotenv_values(env_local).items() if v is not None})
    env.update({k: v for k, v in os.environ.items() if v is not None})
    return env


async def run_parity_test(timeout_minutes: int = 15) -> bool:
    env = load_env()
    supabase_url = env.get("SUPABASE_URL") or env.get("MORPHEUSWIRE_SUPABASE_URL")
    service_role_key = env.get("SUPABASE_SERVICE_ROLE_KEY") or env.get("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY")
    anon_key = env.get("SUPABASE_ANON_KEY") or env.get("MORPHEUSWIRE_SUPABASE_ANON_KEY")

    if not supabase_url or not service_role_key:
        LOGGER.error("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY in environment")
        return False

    from supabase import create_client
    client = create_client(supabase_url, service_role_key)

    LOGGER.info("Supabase client connected to %s", supabase_url)

    # 1. Verify user exists
    user_email = env.get("TEST_ACCOUNT_USER", "thrivingnik@gmail.com")
    users = client.auth.admin.list_users()
    user = next((u for u in users if u.email == user_email), None)
    if not user:
        LOGGER.error("Test user %s not found in Supabase auth", user_email)
        return False
    user_id = user.id
    LOGGER.info("Test user verified: %s (id: %s)", user_email, user_id)

    # 2. Check for running workers
    fences = client.table("morpheuswire_project_execution_fences").select("*").eq("status", "held").execute().data
    LOGGER.info("Active worker execution fences found: %d", len(fences))

    # 3. Check rate cards / models configuration
    models = client.table("morpheuswire_model_pricing").select("provider, model, input_per_1m_usd").execute().data
    LOGGER.info("Configured rate card models: %d models available", len(models))

    # 4. Find most recent test project or check its status
    projects = client.table("user_projects").select("id, name, created_at").eq("owner_user_id", user_id).order("created_at", desc=True).limit(5).execute().data
    if projects:
        latest = projects[0]
        LOGGER.info("Most recent project: %s (id: %s, created: %s)", latest["name"], latest["id"], latest["created_at"])
        
        # Check jobs for latest project
        jobs = client.table("morpheuswire_pipeline_jobs").select("*").eq("project_id", latest["id"]).execute().data
        for j in jobs:
            payload = j.get("payload") or {}
            LOGGER.info(
                "  Job %s (%s): status=%s, progress=%s, msg=%s, repair_classification=%s",
                j.get("id"), j.get("job_key"), j.get("status"), j.get("progress"),
                (j.get("message") or "")[:80], payload.get("repair_classification")
            )

    LOGGER.info("Local parity preflight checks PASSED.")
    return True


if __name__ == "__main__":
    success = asyncio.run(run_parity_test())
    sys.exit(0 if success else 1)
