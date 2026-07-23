#!/usr/bin/env python3
"""Stamp frame image_artifact_id from Storage assets so Studio can show mid-run stills."""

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

    def rest(method: str, path: str, data=None, extra=None):
        req = urllib.request.Request(
            f"{sb}{path}",
            data=None if data is None else json.dumps(data).encode(),
            method=method,
        )
        for k, v in headers.items():
            req.add_header(k, v)
        if extra:
            for k, v in extra.items():
                req.add_header(k, v)
        try:
            with urllib.request.urlopen(req) as resp:
                raw = resp.read()
                return json.loads(raw.decode()) if raw else None
        except urllib.error.HTTPError as exc:
            raise RuntimeError(exc.read().decode("utf-8", errors="replace")[:500]) from exc

    def rest_bytes(method: str, path: str, data: bytes, content_type: str, extra=None):
        req = urllib.request.Request(f"{sb}{path}", data=data, method=method)
        for k, v in headers.items():
            if k == "Content-Type":
                continue
            req.add_header(k, v)
        req.add_header("Content-Type", content_type)
        if extra:
            for k, v in extra.items():
                req.add_header(k, v)
        with urllib.request.urlopen(req) as resp:
            return resp.read()

    enc = urllib.parse.quote(PROJECT_ID)
    assets = rest(
        "GET",
        f"/rest/v1/screenwire_project_assets?project_id=eq.{enc}"
        "&select=logical_path&logical_path=like.frames/composed/*",
    )
    by_id: dict[str, str] = {}
    for row in assets or []:
        path = str(row.get("logical_path") or "")
        if not path.startswith("frames/composed/") or "_gen." not in path:
            continue
        name = path.split("/", 2)[-1]
        # frame_id_gen.png
        if "_gen." not in name:
            continue
        frame_id = name.rsplit("_gen.", 1)[0]
        by_id[frame_id] = path
    print(f"composed_assets={len(assets or [])} mapped_ids={len(by_id)}")
    if by_id:
        sample = next(iter(by_id.items()))
        print(f"sample {sample[0]} -> {sample[1]}")

    def download(logical: str) -> bytes:
        row = rest(
            "GET",
            f"/rest/v1/screenwire_project_assets?project_id=eq.{enc}"
            f"&logical_path=eq.{urllib.parse.quote(logical)}"
            "&select=storage_bucket,storage_object_path",
        )[0]
        sign = rest(
            "POST",
            f"/storage/v1/object/sign/{row['storage_bucket']}/{row['storage_object_path']}",
            {"expiresIn": 180},
        )
        signed = sign["signedURL"]
        url = signed if signed.startswith("http") else f"{sb}/storage/v1{signed}"
        with urllib.request.urlopen(url) as resp:
            return resp.read()

    graph = json.loads(download("graph/narrative_graph.v5.json").decode("utf-8"))
    frames = graph.get("frames") or []
    print(f"graph_frames={len(frames)} sample_id={(frames[0].get('frame_id') if frames else None)}")
    stamped = 0
    for frame in frames:
        if not isinstance(frame, dict):
            continue
        frame_id = str(frame.get("frame_id") or "")
        path = by_id.get(frame_id)
        if not path:
            continue
        if str(frame.get("image_artifact_id") or "").strip() == path:
            continue
        frame["image_artifact_id"] = path
        stamped += 1
    print(f"newly_stamped={stamped}")
    with_img = sum(1 for f in frames if isinstance(f, dict) and str(f.get("image_artifact_id") or "").strip())
    print(f"frames_with_image={with_img}/{len(frames)}")

    out = json.dumps(graph, indent=2, ensure_ascii=False) + "\n"
    raw = out.encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    for logical in ("graph/narrative_graph.v5.json", "graph/narrative_graph.json"):
        row = rest(
            "GET",
            f"/rest/v1/screenwire_project_assets?project_id=eq.{enc}"
            f"&logical_path=eq.{urllib.parse.quote(logical)}"
            "&select=storage_bucket,storage_object_path",
        )[0]
        rest_bytes(
            "POST",
            f"/storage/v1/object/{row['storage_bucket']}/{row['storage_object_path']}",
            raw,
            "application/json",
            {"x-upsert": "true"},
        )
        rest(
            "PATCH",
            f"/rest/v1/screenwire_project_assets?project_id=eq.{enc}"
            f"&logical_path=eq.{urllib.parse.quote(logical)}",
            {
                "byte_size": len(raw),
                "checksum_sha256": sha,
                "content_type": "application/json",
            },
            {"Prefer": "return=minimal"},
        )
        print(f"uploaded {logical}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
