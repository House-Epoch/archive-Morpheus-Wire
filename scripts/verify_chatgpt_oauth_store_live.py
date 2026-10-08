"""Bounded live OAuth-store diagnostic; never creates a user grant or provider job."""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"
import httpx
from morpheus_chatgpt.oauth_store import RpcAuthStore, record_key

async def run(variables: dict, report_path: Path):
    url = variables["SUPABASE_URL"].rstrip("/")
    if url != "https://ecemhjaqlfzbirxwtudc.supabase.co":
        raise RuntimeError("Diagnostic target mismatch")
    secret, public = variables["SUPABASE_SERVICE_ROLE_KEY"], variables["SUPABASE_ANON_KEY"]
    identity = "isolated-oauth-store-proof-" + str(uuid4())
    grant, code = record_key("grant", identity), record_key("code", identity)
    expires = int(time.time()) + 3600
    def data(**fields):
        return {"schema_version": 1, "diagnostic_run": identity, "expires_at": expires, **fields}
    async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as http:
        store = RpcAuthStore(url, secret, http)
        assert await store.commit({grant: None, code: None}, {
            grant: data(revoked_at=None), code: data(consumed_at=None)})
    async def competitor(index):
        async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as http:
            store = RpcAuthStore(url, secret, http)
            access = record_key("access", identity + ":" + str(index))
            refresh = record_key("refresh", identity + ":" + str(index))
            won = await store.commit({grant: 1, code: 1, access: None, refresh: None}, {
                code: data(consumed_at=int(time.time())),
                access: data(synthetic=True), refresh: data(synthetic=True)},
                require_unexpired=frozenset({grant, code}))
            return {"won": won, "access_key": access, "refresh_key": refresh}
    candidates = await asyncio.gather(*(competitor(i) for i in range(8)))
    assert sum(c["won"] for c in candidates) == 1
    async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as http:
        store = RpcAuthStore(url, secret, http)
        code_row = await store.get(code)
        assert code_row.revision == 2
        for result in candidates:
            assert (await store.get(tuple(result["access_key"])) is not None) == result["won"]
            assert (await store.get(tuple(result["refresh_key"])) is not None) == result["won"]
        assert await store.commit({grant: 1}, {grant: data(revoked_at=int(time.time()))})
        child = record_key("access", identity + ":stale")
        assert not await store.commit({grant: 1, child: None}, {child: data(synthetic=True)},
                                      require_unexpired=frozenset({grant}))
        assert await store.get(child) is None
        headers = {"apikey": public}
        if not public.startswith("sb_publishable_"):
            headers["Authorization"] = "Bearer " + public
        denied = await http.post(url + "/rest/v1/rpc/morpheus_oauth_record_read",
                                 headers=headers, json={"p_kind": code[0], "p_key": code[1]})
        assert denied.status_code in {401, 403}
    receipt = {"schema_version": 1, "at": datetime.now(timezone.utc).isoformat(),
        "diagnostic_run": identity, "target": url, "code_key": code, "grant_key": grant,
        "parallel_connections": 8, "winning_commits": 1, "code_revision": 2,
        "successor_pairs": 1, "stale_grant_rejected": True,
        "anonymous_rpc_status": denied.status_code, "real_user_grant_created": False,
        "provider_calls": 0, "synthetic_records_retained": True}
    # A fresh OS process reads only the recorded identities with fresh clients.
    result = subprocess.run([sys.executable, __file__, "--verify-restart"], input=json.dumps({
        "variables": variables, "receipt": receipt}), capture_output=True, text=True,
        timeout=40, check=True, cwd=ROOT)
    assert json.loads(result.stdout) == {"fresh_process_read": True}
    receipt["fresh_process_read"] = True
    report_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in receipt.items() if k not in {"code_key","grant_key"}}))

async def verify(payload):
    values, receipt = payload["variables"], payload["receipt"]
    async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as http:
        store = RpcAuthStore(values["SUPABASE_URL"], values["SUPABASE_SERVICE_ROLE_KEY"], http)
        assert (await store.get(tuple(receipt["code_key"]))).revision == 2
        assert (await store.get(tuple(receipt["grant_key"]))).revision == 2
    print(json.dumps({"fresh_process_read": True}))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-restart", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        if args.verify_restart:
            asyncio.run(verify(json.loads(sys.stdin.read())))
        else:
            result = subprocess.run(["railway", "variable", "list", "--service", "web",
                "--environment", "production", "--json"], capture_output=True, text=True, check=True,
                cwd=ROOT, timeout=30)
            asyncio.run(run(json.loads(result.stdout), args.report))
    except Exception as error:
        # Raw transport errors/configuration can contain credentials; report type only.
        print(json.dumps({"ok": False, "error_type": type(error).__name__}), file=sys.stderr)
        raise SystemExit(1)
