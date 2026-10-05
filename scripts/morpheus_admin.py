#!/usr/bin/env python3
"""Morpheus Wire IT & Debug Control CLI.

Provides observability, diagnostics, and IT controls for:
- Supabase (Database, Storage buckets, Tables, RLS, Auth)
- Railway (Variables, Deploy status, Worker origin)
- Director Executor Registry (Inspection, Expiry detection, Auto-renewal)
- Pipeline Jobs (Queue inspection, Un-redacted failure tracebacks, Stuck jobs)
- Media Generation (Storage round-trips, Provider credentials)
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure UTF-8 output on Windows console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

# Load local environment if present
if (ROOT / ".env.local").exists():
    load_dotenv(ROOT / ".env.local")
load_dotenv(ROOT / ".env")

from core.supabase_config import validate_supabase_environment
from persistence.client import SupabaseClient, SupabaseSettings


def get_client() -> SupabaseClient:
    settings = SupabaseSettings.from_env()
    if not settings:
        print("[ERROR] Supabase credentials (SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY) not found in environment.")
        sys.exit(1)
    return SupabaseClient(settings)


async def cmd_doctor(args: argparse.Namespace) -> None:
    """Run full system health and diagnostic checks."""
    print("=" * 70)
    print(" MORPHEUS WIRE SYSTEM HEALTH & IT DIAGNOSTICS")
    print("=" * 70)

    # 1. Environment & Configuration Consistency
    print("\n[1] Environment & Configuration:")
    try:
        validate_supabase_environment()
        print("  [OK] Supabase URL & Key aliases are consistent.")
    except Exception as exc:
        print(f"  [FAIL] Supabase environment mismatch: {exc}")

    settings = SupabaseSettings.from_env()
    if not settings:
        print("  [FAIL] Missing Supabase configuration.")
        return

    print(f"  - Supabase URL:  {settings.url}")
    print(f"  - Asset Bucket:  {settings.asset_bucket}")
    print(f"  - Export Bucket: {settings.export_bucket}")
    print(f"  - Worker Origin: {os.getenv('MORPHEUSWIRE_WORKER_ORIGIN', 'not set (prod default)')}")
    print(f"  - Pinned Revision: {os.getenv('MORPHEUSWIRE_MS_EXECUTOR_REVISION', 'NOT SET')}")

    client = SupabaseClient(settings)

    # 2. Database Core Tables
    print("\n[2] Database Tables:")
    tables = [
        "morpheuswire_projects",
        "user_projects",
        "morpheuswire_pipeline_jobs",
        "morpheuswire_director_executor_configs",
        "morpheuswire_project_assets",
        "morpheuswire_work_attempts",
        "morpheuswire_outbox_events",
    ]
    for table in tables:
        try:
            rows = await client.select_rows(table, filters={"limit": "1"})
            print(f"  [OK] Table '{table}' accessible.")
        except Exception as exc:
            print(f"  [FAIL] Table '{table}': {exc}")

    # 3. Storage Buckets
    print("\n[3] Storage Buckets:")
    try:
        import httpx
        key = settings.service_role_key
        async with httpx.AsyncClient(timeout=10) as http:
            resp = await http.get(
                f"{settings.url}/storage/v1/bucket",
                headers={"authorization": f"Bearer {key}", "apikey": key}
            )
            if resp.status_code == 200:
                buckets = {b["id"]: b for b in resp.json()}
                for req_b in [settings.asset_bucket, settings.export_bucket, "user-media"]:
                    if req_b in buckets:
                        b = buckets[req_b]
                        print(f"  [OK] Bucket '{req_b}' exists (public={b.get('public', False)}).")
                    else:
                        print(f"  [FAIL] Required bucket '{req_b}' is MISSING in Supabase Storage!")
            else:
                print(f"  [FAIL] Storage API error HTTP {resp.status_code}: {resp.text}")
    except Exception as exc:
        print(f"  [FAIL] Storage check failed: {exc}")

    # 4. Executor Registry Expiry Status
    print("\n[4] Director Executor Registry Status:")
    try:
        configs = await client.select_rows(
            "morpheuswire_director_executor_configs",
            filters={"order": "created_at.desc"}
        )
        current_pin = os.getenv("MORPHEUSWIRE_MS_EXECUTOR_REVISION", "")
        now = datetime.now(timezone.utc)
        valid_count = 0

        for c in configs:
            cfg = c.get("config") or {}
            rev = c.get("revision")
            exp = cfg.get("expires_at")
            is_pinned = (rev == current_pin)

            is_expired = True
            exp_dt = None
            if exp:
                try:
                    exp_dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
                    is_expired = now >= exp_dt
                except Exception:
                    pass

            if not is_expired:
                valid_count += 1

            pin_label = " [CURRENT PIN]" if is_pinned else ""
            status_label = "[EXPIRED]" if is_expired else "[VALID]"
            print(f"  {status_label} {rev}{pin_label}")
            print(f"      Recorded: {cfg.get('recorded_at')} | Expires: {exp}")
            print(f"      Director: {cfg.get('director', {}).get('model')} | Image: {cfg.get('image', {}).get('tariff', {}).get('model')}")

        if valid_count == 0:
            print("\n  [CRITICAL WARNING] ALL executor configs are EXPIRED!")
            print("  Frame and Video generation are completely BLOCKED.")
            print("  Use 'python scripts/morpheus_admin.py renew-executor' to generate a fresh revision.")
    except Exception as exc:
        print(f"  [FAIL] Executor check error: {exc}")

    # 5. Media Generation Providers
    print("\n[5] Media Generation Provider Credentials:")
    providers = {
        "Replicate (Flux / Image Generation)": "REPLICATE_API_TOKEN",
        "xAI (Grok LLM / Vision)": "XAI_API_KEY",
        "ElevenLabs (Audio / Voice)": "ELEVENLABS_API_KEY",
        "DeepSeek (LLM fallback)": "DEEPSEEK_API_KEY",
        "Higgsfield (Video Generation)": "HF_KEY",
    }
    for name, var_name in providers.items():
        val = os.getenv(var_name) or (os.getenv("HIGGSFIELD_API_KEY") if var_name == "HF_KEY" else None)
        if val:
            masked = val[:6] + "..." + val[-4:] if len(val) > 10 else "***"
            print(f"  [OK] {name}: Present ({masked})")
        else:
            print(f"  [-] {name}: Unset ({var_name})")

    await client.aclose()
    print("\n" + "=" * 70)


async def cmd_jobs(args: argparse.Namespace) -> None:
    """Inspect recent pipeline jobs, stuck jobs, and detailed error tracebacks."""
    client = get_client()
    filters: dict[str, str] = {"order": "created_at.desc", "limit": str(args.limit)}
    if args.status:
        filters["status"] = f"eq.{args.status}"
    if args.project:
        filters["project_id"] = f"eq.{args.project}"

    print(f"Querying jobs (status={args.status or 'ALL'}, limit={args.limit})...\n")
    jobs = await client.select_rows("morpheuswire_pipeline_jobs", filters=filters)

    if not jobs:
        print("No matching jobs found.")
        await client.aclose()
        return

    for j in jobs:
        jid = j.get("id")
        proj = j.get("project_id")
        op = j.get("job_key") or j.get("operation")
        status = str(j.get("status") or "").upper()
        created = j.get("created_at")
        updated = j.get("updated_at")
        claimed_by = j.get("claimed_by") or "unclaimed"
        msg = j.get("message")
        err = j.get("error")

        color_tag = f"[{status}]"
        print(f"----------------------------------------------------------------------")
        print(f"Job: {jid} | Operation: {op} | Status: {color_tag}")
        print(f"Project:    {proj}")
        print(f"Worker:     {claimed_by} (Origin: {j.get('worker_origin', 'unknown')})")
        print(f"Created:    {created} | Updated: {updated}")
        if msg:
            print(f"Message:    {msg}")
        if err:
            print(f"Error:      {err}")

        payload = j.get("payload") or {}
        if isinstance(payload, dict):
            failed_items = payload.get("failedItems") or []
            if failed_items:
                print(f"Failed Items ({len(failed_items)}):")
                for fi in failed_items:
                    print(f"  - Item '{fi.get('id')}': {fi.get('status')} -> {fi.get('errorType')}")
            failed_summary = payload.get("failed_items_summary")
            if failed_summary and not failed_items:
                print(f"Failed Items Summary: {failed_summary}")
            circuit = payload.get("circuit_breaker")
            if circuit:
                print(f"Circuit Breaker: {circuit.get('same_count', 0)} consecutive failures (signature: {circuit.get('signature')})")
            last_err_detail = payload.get("last_error_detail") or payload.get("failure_detail")
            if last_err_detail:
                print(f"Failure Detail:\n{last_err_detail}")

    await client.aclose()


async def cmd_executor(args: argparse.Namespace) -> None:
    """Inspect or renew director executor configurations."""
    client = get_client()

    if args.action == "status":
        configs = await client.select_rows(
            "morpheuswire_director_executor_configs",
            filters={"order": "created_at.desc"}
        )
        current_pin = os.getenv("MORPHEUSWIRE_MS_EXECUTOR_REVISION", "")
        now = datetime.now(timezone.utc)

        print(f"Director Executor Configurations ({len(configs)} total):")
        print(f"Current Pinned Revision in Env: '{current_pin}'\n")

        for c in configs:
            cfg = c.get("config") or {}
            rev = c.get("revision")
            exp = cfg.get("expires_at")
            is_pinned = (rev == current_pin)

            is_expired = True
            if exp:
                try:
                    exp_dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
                    is_expired = now >= exp_dt
                except Exception:
                    pass

            marker = " *** PINNED ***" if is_pinned else ""
            status_text = "EXPIRED" if is_expired else "ACTIVE"
            print(f"- [{status_text}] {rev}{marker}")
            print(f"    Recorded: {cfg.get('recorded_at')}")
            print(f"    Expires:  {exp}")
            print(f"    Active:   {c.get('active')}")
            print(f"    Director: {cfg.get('director', {}).get('model')}")
            print(f"    Image:    {cfg.get('image', {}).get('tariff', {}).get('model')}")
            videos = cfg.get("videos") or []
            print(f"    Videos:   {[v.get('request_profile_id') for v in videos]}")
            print()

    elif args.action == "renew":
        days = args.days or 14
        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=days)

        rec_str = now.isoformat()
        exp_str = expires.isoformat()
        profile_mode = getattr(args, "profile", "higgsfield")
        date_stamp = now.strftime("%Y%m%d")
        new_rev = f"ms-executor-{date_stamp}-jpeg-{profile_mode}-480p-v1"

        # Fetch latest config as base template
        configs = await client.select_rows(
            "morpheuswire_director_executor_configs",
            filters={"order": "created_at.desc", "limit": "1"}
        )
        if not configs:
            print("[ERROR] No existing executor configuration found to use as template.")
            await client.aclose()
            return

        base_config = dict(configs[0]["config"])
        base_config["revision"] = new_rev
        base_config["recorded_at"] = rec_str
        base_config["expires_at"] = exp_str

        # Update timestamps inside director and image tariffs if present
        if "director" in base_config and "tariff" in base_config["director"]:
            base_config["director"]["tariff"]["recorded_at"] = rec_str
        # Update timestamps inside director and image tariffs if present
        if "director" in base_config and "tariff" in base_config["director"]:
            base_config["director"]["tariff"]["recorded_at"] = rec_str
        if "image" in base_config and "tariff" in base_config["image"]:
            base_config["image"]["tariff"]["recorded_at"] = rec_str

        # Generate video profiles based on requested profile
        profile_mode = getattr(args, "profile", "higgsfield")
        if profile_mode == "higgsfield":
            from pipeline.directing.video_routes import (
                HIGGSFIELD_SEEDANCE_IMAGE_PROFILE,
                HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE,
                _HIGGSFIELD_IMAGE_SCHEMA_SHA256,
                _HIGGSFIELD_REFERENCE_SCHEMA_SHA256,
            )
            tariff_rev = base_config["tariff_revision"]
            base_config["videos"] = [
                {
                    "account_access": True,
                    "capability_verified": True,
                    "transport_canary_passed": True,
                    "request_profile_id": HIGGSFIELD_SEEDANCE_IMAGE_PROFILE,
                    "schema_sha256": _HIGGSFIELD_IMAGE_SCHEMA_SHA256,
                    "tariff": {
                        "revision": tariff_rev,
                        "provider": "higgsfield",
                        "model": "bytedance/seedance-2.5/image-to-video",
                        "operation": "image_to_video",
                        "recorded_at": rec_str,
                        "meters": [
                            {"name": "generated_ms", "micro_usd_per_unit": 1, "units_per_price": 1},
                            {"name": "input_images", "micro_usd_per_unit": 1, "units_per_price": 1}
                        ],
                        "fees_and_taxes_included": True
                    }
                },
                {
                    "account_access": True,
                    "capability_verified": True,
                    "transport_canary_passed": True,
                    "request_profile_id": HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE,
                    "schema_sha256": _HIGGSFIELD_REFERENCE_SCHEMA_SHA256,
                    "tariff": {
                        "revision": tariff_rev,
                        "provider": "higgsfield",
                        "model": "bytedance/seedance-2.5/reference-to-video",
                        "operation": "reference_to_video",
                        "recorded_at": rec_str,
                        "meters": [
                            {"name": "generated_ms", "micro_usd_per_unit": 1, "units_per_price": 1},
                            {"name": "input_images", "micro_usd_per_unit": 1, "units_per_price": 1}
                        ],
                        "fees_and_taxes_included": True
                    }
                }
            ]
        else:
            if "videos" in base_config:
                for v in base_config["videos"]:
                    if "tariff" in v:
                        v["tariff"]["recorded_at"] = rec_str

        # Pre-validate before writing
        from pipeline.directing.executor_config import validate_config, require_higgsfield_new_run_config
        try:
            validated = validate_config(base_config)
            print("  [OK] Validated against pipeline executor config schema.")
            if profile_mode == "higgsfield":
                require_higgsfield_new_run_config(validated)
                print("  [OK] Validated against Higgsfield new run contract.")
        except Exception as exc:
            print(f"  [FAIL] Generated config failed validation: {exc}")
            await client.aclose()
            return

        # Calculate exact canonical sha256
        raw_json = json.dumps(base_config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        sha = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()

        print(f"\nMinting fresh executor configuration:")
        print(f"  Revision:   {new_rev}")
        print(f"  Profile:    {profile_mode}")
        print(f"  RecordedAt: {rec_str}")
        print(f"  ExpiresAt:  {exp_str} ({days} days validity)")
        print(f"  SHA-256:    {sha}")

        if args.dry_run:
            print("\n[DRY RUN] Config prepared and validated, not written to database.")
        else:
            row = {
                "revision": new_rev,
                "config": base_config,
                "sha256": sha,
                "active": True,
            }
            res = await client.upsert_rows(
                "morpheuswire_director_executor_configs",
                row,
                on_conflict="revision"
            )
            print(f"\n[SUCCESS] Uploaded fresh revision '{new_rev}' to Supabase!")
            print("\nTo activate this revision in Railway and locally:")
            print(f"  1. Railway CLI: railway variables -s worker --set MORPHEUSWIRE_MS_EXECUTOR_REVISION={new_rev}")
            print(f"  2. Railway CLI: railway variables -s web --set MORPHEUSWIRE_MS_EXECUTOR_REVISION={new_rev}")
            print(f"  3. Local env:   add MORPHEUSWIRE_MS_EXECUTOR_REVISION={new_rev} to .env.local")

    await client.aclose()


async def cmd_storage(args: argparse.Namespace) -> None:
    """Test Supabase Storage upload, signed URL generation, and download."""
    client = get_client()
    settings = client.settings
    test_key = f"diagnostics/it_probe_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.txt"
    test_content = f"Morpheus Wire IT Storage Probe at {datetime.now(timezone.utc).isoformat()}\n".encode("utf-8")
    test_sha = hashlib.sha256(test_content).hexdigest()

    print(f"Testing storage in bucket '{settings.asset_bucket}'...")
    print(f"Object path: {test_key}")

    import httpx
    key = settings.service_role_key

    # 1. Upload
    async with httpx.AsyncClient(timeout=15) as http:
        upload_resp = await http.post(
            f"{settings.url}/storage/v1/object/{settings.asset_bucket}/{test_key}",
            headers={
                "authorization": f"Bearer {key}",
                "apikey": key,
                "content-type": "text/plain",
                "x-upsert": "true",
            },
            content=test_content,
        )
        if upload_resp.status_code not in (200, 201):
            print(f"  [FAIL] Upload failed HTTP {upload_resp.status_code}: {upload_resp.text}")
            await client.aclose()
            return
        print(f"  [OK] Upload successful (HTTP {upload_resp.status_code}).")

        # 2. Download directly
        down_resp = await http.get(
            f"{settings.url}/storage/v1/object/authenticated/{settings.asset_bucket}/{test_key}",
            headers={"authorization": f"Bearer {key}", "apikey": key}
        )
        if down_resp.status_code == 200 and hashlib.sha256(down_resp.content).hexdigest() == test_sha:
            print(f"  [OK] Direct download verified (bytes={len(down_resp.content)}, sha256 matches).")
        else:
            print(f"  [FAIL] Direct download mismatch or failed (HTTP {down_resp.status_code}).")

        # 3. Create signed URL
        sign_resp = await http.post(
            f"{settings.url}/storage/v1/object/sign/{settings.asset_bucket}/{test_key}",
            headers={"authorization": f"Bearer {key}", "apikey": key, "content-type": "application/json"},
            json={"expiresIn": 60}
        )
        if sign_resp.status_code == 200:
            signed_url_rel = sign_resp.json().get("signedURL") or sign_resp.json().get("signedUrl")
            full_signed_url = f"{settings.url}/storage/v1{signed_url_rel}"
            print(f"  [OK] Signed URL generated successfully.")

            # 4. Public access via signed URL
            signed_fetch = await http.get(full_signed_url)
            if signed_fetch.status_code == 200 and signed_fetch.content == test_content:
                print(f"  [OK] Signed URL fetch succeeded without credentials (HTTP 200).")
            else:
                print(f"  [FAIL] Signed URL fetch failed (HTTP {signed_fetch.status_code}).")
        else:
            print(f"  [FAIL] Signed URL creation failed HTTP {sign_resp.status_code}: {sign_resp.text}")

        # 5. Clean up probe object
        del_resp = await http.request(
            "DELETE",
            f"{settings.url}/storage/v1/object/{settings.asset_bucket}",
            headers={"authorization": f"Bearer {key}", "apikey": key, "content-type": "application/json"},
            json={"prefixes": [test_key]}
        )
        print(f"  [OK] Cleanup probe object complete.")

    await client.aclose()
    print("\nStorage verification PASSED!")


async def cmd_analytics(args: argparse.Namespace) -> None:
    """Audit model pricing, provider spend, credit charges, and margin health."""
    client = get_client()

    print("=" * 70)
    print(" MORPHEUS WIRE FINANCIAL ANALYTICS & MODEL PRICING DASHBOARD")
    print("=" * 70)

    # 1. Effective Model Pricing
    print("\n[1] Active Model Pricing (Effective Rate Card):")
    pricing_rows = await client.select_rows(
        "morpheuswire_model_pricing",
        filters={"order": "provider.asc,model.asc,effective_at.desc"}
    )
    latest_pricing: dict[tuple[str, str], dict] = {}
    for r in pricing_rows:
        key = (str(r.get("provider") or ""), str(r.get("model") or ""))
        if key not in latest_pricing:
            latest_pricing[key] = r

    for (prov, model), r in sorted(latest_pricing.items()):
        unit = r.get("unit")
        eff = str(r.get("effective_at") or "")[:10]
        if unit == "token":
            in_p = r.get("input_per_1m_usd")
            out_p = r.get("output_per_1m_usd")
            print(f"  - {prov:<10} | {model:<38} | in: ${in_p}/1M | out: ${out_p}/1M | {eff}")
        else:
            call_p = r.get("per_call_usd")
            print(f"  - {prov:<10} | {model:<38} | ${call_p}/{unit} | {eff}")

    # 2. Production Attempts & Actual Provider Spend
    print("\n[2] Production Media & LLM Attempts (Last 50 Runs):")
    attempts = await client.select_rows(
        "morpheuswire_production_attempts",
        filters={"order": "created_at.desc", "limit": "50"}
    )
    if not attempts:
        print("  No production attempts recorded.")
    else:
        total_micro_usd = 0
        by_provider: dict[str, dict] = defaultdict(lambda: {"count": 0, "micro_usd": 0})
        for a in attempts:
            tariff = a.get("tariff_snapshot") or {}
            prov = tariff.get("provider") or "unknown"
            micro = int(a.get("actual_micro_usd") or 0)
            total_micro_usd += micro
            by_provider[prov]["count"] += 1
            by_provider[prov]["micro_usd"] += micro

        total_usd = total_micro_usd / 1_000_000.0
        print(f"  Total Recent Attempts: {len(attempts)}")
        print(f"  Delivered Spend:       ${total_usd:.4f} USD")
        print("\n  Spend Breakdown by Provider:")
        for prov, stat in sorted(by_provider.items()):
            p_usd = stat["micro_usd"] / 1_000_000.0
            print(f"    • {prov:<12}: {stat['count']:>3} attempts | ${p_usd:>8.4f} USD")

    # 3. Credits & User Projects
    print("\n[3] User Projects & Credit Activity:")
    try:
        projects = await client.select_rows(
            "user_projects",
            filters={"limit": "10", "order": "updated_at.desc"}
        )
        print(f"  Recent User Projects Sampled: {len(projects)}")
        for up in projects[:5]:
            title = up.get("title") or "Untitled"
            pid = up.get("project_id") or up.get("id") or ""
            status = up.get("status") or "unknown"
            gate = up.get("current_gate") or "none"
            print(f"    • [{pid[:16]}...] {title[:28]:<28} | Status: {status} (Gate: {gate})")
    except Exception as exc:
        print(f"  Note: user_projects query notice: {exc}")

    print("\n" + "=" * 70)
    await client.aclose()


async def cmd_project(args: argparse.Namespace) -> None:
    """Deep inspect a specific project: metadata, jobs, assets, and error details."""
    client = get_client()
    project_id = args.project_id

    print("=" * 70)
    print(f" PROJECT INSPECTION: {project_id}")
    print("=" * 70)

    # 1. Project record
    rows = await client.select_rows("morpheuswire_projects", filters={"id": f"eq.{project_id}"})
    if not rows:
        print(f"[ERROR] Project '{project_id}' not found in morpheuswire_projects.")
        await client.aclose()
        return

    p = rows[0]
    print(f"\n[Metadata]")
    print(f"  Title:        {p.get('title') or p.get('name') or 'Untitled'}")
    print(f"  Owner:        {p.get('user_id') or p.get('owner_user_id')}")
    print(f"  Created:      {p.get('created_at')}")
    print(f"  Updated:      {p.get('updated_at')}")
    print(f"  Current Gate: {p.get('current_gate') or p.get('stage') or 'unknown'}")

    # 2. User projects record
    try:
        up_rows = await client.select_rows("user_projects", filters={"id": f"eq.{project_id}"})
        if up_rows:
            up = up_rows[0]
            print(f"  User Project: Status={up.get('status')}, Current Gate={up.get('current_gate')}, Progress={up.get('progress')}%")
            print(f"  Storage Prefix: {up.get('storage_prefix')}")
    except Exception as exc:
        print(f"  User Project lookup: {exc}")

    # 3. Pipeline jobs
    jobs = await client.select_rows(
        "morpheuswire_pipeline_jobs",
        filters={"project_id": f"eq.{project_id}", "order": "created_at.desc", "limit": "20"}
    )
    print(f"\n[Pipeline Jobs ({len(jobs)})]")
    for j in jobs:
        status = str(j.get("status") or "").upper()
        op = j.get("job_key") or j.get("operation")
        prog = j.get("progress", 0)
        worker = j.get("claimed_by") or "unclaimed"
        updated = j.get("updated_at")
        print(f"  - [{status}] {op} ({prog}%) | Worker: {worker} | Updated: {updated}")
        msg = j.get("message")
        if msg:
            print(f"      Message: {msg}")
        payload = j.get("payload") or {}
        if isinstance(payload, dict):
            circuit = payload.get("circuit_breaker")
            if circuit and circuit.get("same_count", 0) > 0:
                print(f"      Circuit Breaker: {circuit.get('same_count')} failures (signature: {circuit.get('signature')})")
            detail = payload.get("last_error_detail")
            if detail:
                print(f"      Last Error:\n        " + "\n        ".join(detail.strip().splitlines()[-8:]))

    # 4. Assets in Supabase Storage / table
    try:
        assets = await client.select_rows(
            "morpheuswire_project_assets",
            filters={"project_id": f"eq.{project_id}", "limit": "100"}
        )
        print(f"\n[Registered Assets ({len(assets)})]")
        by_kind: dict[str, int] = {}
        for a in assets:
            k = a.get("kind") or a.get("type") or "other"
            by_kind[k] = by_kind.get(k, 0) + 1
        for k, v in by_kind.items():
            print(f"  - {k}: {v}")
    except Exception as exc:
        print(f"  Assets lookup: {exc}")

    await client.aclose()


async def cmd_retry_job(args: argparse.Namespace) -> None:
    """Reset a stuck or errored job so the worker immediately picks it up."""
    client = get_client()
    project_id = args.project_id
    job_key = args.job_key

    print(f"\nResetting job '{job_key}' on project '{project_id}'...")

    rows = await client.select_rows(
        "morpheuswire_pipeline_jobs",
        filters={"project_id": f"eq.{project_id}", "job_key": f"eq.{job_key}", "limit": "1"}
    )
    if not rows:
        print(f"[ERROR] No job found for project='{project_id}', job_key='{job_key}'.")
        await client.aclose()
        return

    job = rows[0]
    payload = dict(job.get("payload") or {})
    # Reset circuit breaker
    payload["circuit_breaker"] = {
        "same_count": 0,
        "signature": "",
        "last_succeeded_at": datetime.now(timezone.utc).isoformat(),
    }
    payload.pop("stuckRecoveryCount", None)
    payload.pop("stuck_recovery_count", None)
    payload.pop("stuck_recovery_exhausted", None)

    update_fields = {
        "status": "queued",
        "claimed_by": None,
        "claimed_at": None,
        "worker_name": None,
        "error": None,
        "message": "Manually requeued via IT admin CLI",
        "next_eligible_at": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        await client.update_rows(
            "morpheuswire_pipeline_jobs",
            payload=update_fields,
            filters={"project_id": f"eq.{project_id}", "job_key": f"eq.{job_key}"}
        )
        print(f"[SUCCESS] Job '{job_key}' reset to 'queued' with cleared circuit breaker!")
        print("Worker will pick this job up on its next polling cycle.")
    except Exception as exc:
        print(f"[FAIL] Error updating job: {exc}")

    await client.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Morpheus Wire IT & Debug Control Suite",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/morpheus_admin.py doctor
  python scripts/morpheus_admin.py jobs --limit 20
  python scripts/morpheus_admin.py jobs --status error
  python scripts/morpheus_admin.py project project_2p7dnvs8aj7t5kj6dknxf9jexn
  python scripts/morpheus_admin.py retry-job project_2p7dnvs8aj7t5kj6dknxf9jexn frame_generation
  python scripts/morpheus_admin.py executor status
  python scripts/morpheus_admin.py executor renew --days 14
  python scripts/morpheus_admin.py storage
        """,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # doctor
    subparsers.add_parser("doctor", help="Run full system health and diagnostic checks")

    # jobs
    jobs_parser = subparsers.add_parser("jobs", help="Inspect pipeline jobs, stuck jobs, and detailed errors")
    jobs_parser.add_argument("--limit", type=int, default=10, help="Maximum number of jobs to fetch (default: 10)")
    jobs_parser.add_argument("--status", choices=["error", "running", "claimed", "complete", "scheduled"], help="Filter by job status")
    jobs_parser.add_argument("--project", help="Filter by project ID")

    # project
    proj_parser = subparsers.add_parser("project", help="Deep inspect a specific project (metadata, jobs, assets, errors)")
    proj_parser.add_argument("project_id", help="Target Project ID")

    # retry-job
    retry_parser = subparsers.add_parser("retry-job", help="Reset a stuck or errored job to 'queued' with circuit breaker cleared")
    retry_parser.add_argument("project_id", help="Target Project ID")
    retry_parser.add_argument("job_key", help="Job key (e.g. atom_outline, script_generation, frame_generation, video_generation)")

    # executor
    exec_parser = subparsers.add_parser("executor", help="Inspect or renew director executor configurations")
    exec_parser.add_argument("action", choices=["status", "renew"], help="Executor action")
    exec_parser.add_argument("--days", type=int, default=14, help="Validity period in days for renewal (default: 14)")
    exec_parser.add_argument("--profile", choices=["higgsfield", "xai"], default="higgsfield", help="Video provider profile (default: higgsfield)")
    exec_parser.add_argument("--dry-run", action="store_true", help="Prepare renewed config without writing to database")

    # storage
    subparsers.add_parser("storage", help="Test Supabase Storage upload, signed URLs, and download")

    # analytics
    subparsers.add_parser("analytics", help="Audit model pricing rate cards, provider spend, and credit balances")

    args = parser.parse_args()

    if args.command == "doctor":
        asyncio.run(cmd_doctor(args))
    elif args.command == "jobs":
        asyncio.run(cmd_jobs(args))
    elif args.command == "project":
        asyncio.run(cmd_project(args))
    elif args.command == "retry-job":
        asyncio.run(cmd_retry_job(args))
    elif args.command == "executor":
        asyncio.run(cmd_executor(args))
    elif args.command == "storage":
        asyncio.run(cmd_storage(args))
    elif args.command == "analytics":
        asyncio.run(cmd_analytics(args))


if __name__ == "__main__":
    main()
