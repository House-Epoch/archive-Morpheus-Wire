#!/usr/bin/env python3
"""One-shot heal: stamp location camera_views from existing cloud assets.

Fixes projects stuck on generating_references after reference_build media
succeeded but root-location asset_path stamps were lost.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request

PROJECT_ID = "this_is_a_cult_test_1784803194618_01ky78yxqs3jbvr7s49qds7hve"


def main() -> int:
    sb = os.environ["MORPHEUSWIRE_SUPABASE_URL"].rstrip("/")
    key = os.environ["MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY"]
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }

    def rest(method: str, path: str, data=None, extra_headers=None):
        url = f"{sb}{path}"
        body = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(url, data=body, method=method)
        for k, v in headers.items():
            req.add_header(k, v)
        if extra_headers:
            for k, v in extra_headers.items():
                req.add_header(k, v)
        with urllib.request.urlopen(req) as resp:
            raw = resp.read()
            return json.loads(raw.decode()) if raw else None

    def rest_bytes(method: str, path: str, data=None, content_type=None, extra_headers=None):
        url = f"{sb}{path}"
        req = urllib.request.Request(url, data=data, method=method)
        for k, v in headers.items():
            if k == "Content-Type" and content_type:
                continue
            req.add_header(k, v)
        if content_type:
            req.add_header("Content-Type", content_type)
        if extra_headers:
            for k, v in extra_headers.items():
                req.add_header(k, v)
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{method} {path} -> {exc.code}: {detail[:500]}") from exc

    enc_proj = urllib.parse.quote(PROJECT_ID)
    assets = rest(
        "GET",
        f"/rest/v1/screenwire_project_assets?project_id=eq.{enc_proj}"
        "&select=logical_path,storage_bucket,storage_object_path,byte_size",
    )
    by_path = {a["logical_path"]: a for a in assets}
    print(f"assets={len(assets)}")

    def download_logical(logical: str) -> bytes:
        row = by_path[logical]
        sign = rest(
            "POST",
            f"/storage/v1/object/sign/{row['storage_bucket']}/{row['storage_object_path']}",
            {"expiresIn": 180},
        )
        signed = sign["signedURL"]
        url = signed if signed.startswith("http") else f"{sb}/storage/v1{signed}"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as resp:
            return resp.read()

    graph = json.loads(download_logical("graph/narrative_graph.v5.json").decode("utf-8"))

    def variant_cells(location_id: str) -> list[str]:
        prefix = f"locations/variants/{location_id}_"
        return sorted(p for p in by_path if p.startswith(prefix) and p.endswith(".png"))

    def stamp_location(item: dict) -> bool:
        views = item.get("camera_views") or []
        if not views:
            return False
        if all(str(v.get("asset_path") or "").strip() for v in views):
            return False
        loc_id = item.get("location_id") or ""
        cells = variant_cells(loc_id)
        primary = f"locations/primary/{loc_id}.png"
        if not cells and primary in by_path:
            cells = [primary]
        if not cells:
            print(f"  no assets for {loc_id}")
            return False
        for i, view in enumerate(views):
            asset = cells[i % len(cells)]
            view["asset_path"] = asset
            if not str(view.get("untagged_asset_path") or "").strip():
                view["untagged_asset_path"] = asset
        if isinstance(item.get("spatial"), dict):
            grids = list(item["spatial"].get("grid_artifact_ids") or [])
            if primary in by_path and primary not in grids:
                grids.append(primary)
            elif cells and cells[0] not in grids:
                grids.append(cells[0])
            item["spatial"]["grid_artifact_ids"] = grids
        print(f"  stamped {loc_id}: {len(views)} views from {len(cells)} cells")
        return True

    changed = 0
    print("locations:")
    for loc in graph.get("locations") or []:
        if stamp_location(loc):
            changed += 1
    print("sublocations:")
    for loc in graph.get("sublocations") or []:
        if stamp_location(loc):
            changed += 1
    print(f"changed_nodes={changed}")

    def ready(item: dict) -> bool:
        views = item.get("camera_views") or []
        if views and all(str(v.get("asset_path") or "").strip() for v in views):
            return True
        spatial = item.get("spatial") if isinstance(item.get("spatial"), dict) else {}
        return bool(any(str(x or "").strip() for x in (spatial.get("grid_artifact_ids") or [])))

    loc_ok = all(ready(x) for x in graph.get("locations") or [])
    sub_ok = all(ready(x) for x in graph.get("sublocations") or [])
    print(f"location_refs_ready={loc_ok} sublocation_refs_ready={sub_ok}")
    if not (loc_ok and sub_ok):
        raise SystemExit("heal incomplete — not marking reference_review")

    out = json.dumps(graph, indent=2, ensure_ascii=False) + "\n"
    out_bytes = out.encode("utf-8")
    sha = hashlib.sha256(out_bytes).hexdigest()

    for logical in ("graph/narrative_graph.v5.json", "graph/narrative_graph.json"):
        row = by_path.get(logical)
        if not row:
            print(f"missing asset row {logical}")
            continue
        bucket = row["storage_bucket"]
        obj = row["storage_object_path"]
        # Supabase Storage accepts upsert via header; query-only is rejected.
        rest_bytes(
            "POST",
            f"/storage/v1/object/{bucket}/{obj}",
            data=out_bytes,
            content_type="application/json",
            extra_headers={"x-upsert": "true"},
        )
        rest(
            "PATCH",
            f"/rest/v1/screenwire_project_assets?project_id=eq.{enc_proj}"
            f"&logical_path=eq.{urllib.parse.quote(logical)}",
            {
                "byte_size": len(out_bytes),
                "checksum_sha256": sha,
                "content_type": "application/json",
            },
            extra_headers={"Prefer": "return=minimal"},
        )
        print(f"uploaded {logical} size={len(out_bytes)} sha={sha[:12]}")

    listing = {"status": "reference_review", "progress": 58, "current_gate": "references"}
    rest(
        "PATCH",
        f"/rest/v1/user_projects?id=eq.{enc_proj}",
        listing,
        extra_headers={"Prefer": "return=minimal"},
    )
    print("listing patched", listing)
    row = rest(
        "GET",
        f"/rest/v1/user_projects?id=eq.{enc_proj}"
        "&select=id,name,status,progress,current_gate,cover_image_url",
    )
    print("project", row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
