#!/usr/bin/env python3
"""Run a redacted live pipeline probe against localhost.

The probe is intentionally mechanical: every network contact, Supabase table
read, graph/prompt/media file read, and reference-path consistency check is
captured into a JSON report that can be reviewed after a real API run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from PIL import Image
except Exception:  # pragma: no cover - PIL is optional for live diagnostics
    Image = None  # type: ignore[assignment]


SECRET_KEY_RE = re.compile(
    r"(password|passwd|secret|token|authorization|apikey|api_key|service_role|anon_key|jwt|refresh)",
    re.IGNORECASE,
)
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\b")
LONG_SECRETISH_RE = re.compile(r"^[A-Za-z0-9_\-]{80,}$")
SENSITIVE_PARAM_RE = re.compile(
    r"((?:access_token|refresh_token|id_token|token|apikey|api_key|password)=)[^&\s]+",
    re.IGNORECASE,
)
BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".avif"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm"}
REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class ContactLog:
    api: list[dict[str, Any]] = field(default_factory=list)
    supabase: list[dict[str, Any]] = field(default_factory=list)
    repbox: list[dict[str, Any]] = field(default_factory=list)
    graph: list[dict[str, Any]] = field(default_factory=list)


def redact_for_report(value: Any, key_hint: str = "") -> Any:
    if SECRET_KEY_RE.search(key_hint) and isinstance(value, str):
        return "[redacted]"
    if isinstance(value, dict):
        return {str(k): redact_for_report(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_for_report(item, key_hint) for item in value]
    if isinstance(value, str):
        text = JWT_RE.sub("[redacted-jwt]", value)
        text = SENSITIVE_PARAM_RE.sub(r"\1[redacted]", text)
        text = BEARER_RE.sub(r"\1[redacted]", text)
        if LONG_SECRETISH_RE.match(text):
            return "[redacted]"
        return text
    return value


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if not key:
            continue
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        values[key] = val
    return values


def _apply_env_values(values: dict[str, str], *, override: bool) -> None:
    for key, value in values.items():
        if override or not os.environ.get(key):
            os.environ[key] = value


def load_probe_env(env_file: Path | None) -> dict[str, str]:
    loaded: dict[str, str] = {}
    if env_file is not None:
        if not env_file.exists():
            raise FileNotFoundError(f"env file does not exist: {env_file}")
        loaded = parse_env_file(env_file)
        _apply_env_values(loaded, override=True)
    else:
        for path, override in ((REPO_ROOT / ".env", False), (REPO_ROOT / ".env.local", True)):
            if not path.exists():
                continue
            values = parse_env_file(path)
            loaded.update(values)
            _apply_env_values(values, override=override)

    aliases = {
        "SUPABASE_URL": ("MORPHEUSWIRE_SUPABASE_URL", "VITE_SUPABASE_URL"),
        "SUPABASE_ANON_KEY": ("MORPHEUSWIRE_SUPABASE_ANON_KEY", "VITE_SUPABASE_ANON_KEY"),
        "SUPABASE_SERVICE_ROLE_KEY": ("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY",),
        "TEST_ACCOUNT_USER": ("MORPHEUSWIRE_DEV_USER_EMAIL", "TEST_USER_EMAIL"),
        "TEST_USER_PASSWORD": ("MORPHEUSWIRE_DEV_USER_PASSWORD", "TEST_ACCOUNT_PASSWORD"),
    }
    for canonical, fallback_names in aliases.items():
        if os.environ.get(canonical):
            continue
        for fallback in fallback_names:
            if os.environ.get(fallback):
                os.environ[canonical] = str(os.environ[fallback])
                break
    return loaded


def require_env(names: list[str]) -> dict[str, str]:
    missing = [name for name in names if not str(os.environ.get(name) or "").strip()]
    if missing:
        raise RuntimeError(f"missing required env vars: {', '.join(missing)}")
    return {name: str(os.environ[name]) for name in names}


def now_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


class ProbeHTTP:
    def __init__(self, contacts: ContactLog):
        self.contacts = contacts

    def request(
        self,
        method: str,
        url: str,
        *,
        label: str,
        headers: dict[str, str] | None = None,
        json_body: Any | None = None,
        timeout: float = 30.0,
        contact_kind: str = "api",
        store_response_sample: bool = False,
    ) -> tuple[int, Any, dict[str, str]]:
        body: bytes | None = None
        req_headers = dict(headers or {})
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        started = time.monotonic()
        status = 0
        parsed: Any = None
        response_headers: dict[str, str] = {}
        error: str | None = None
        try:
            req = urllib.request.Request(url, data=body, headers=req_headers, method=method.upper())
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(resp.status)
                response_headers = dict(resp.headers.items())
                raw = resp.read()
                parsed = parse_response_body(raw, response_headers.get("content-type", ""))
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            response_headers = dict(exc.headers.items())
            raw = exc.read()
            parsed = parse_response_body(raw, response_headers.get("content-type", ""))
            error = short_text(parsed)
        except Exception as exc:  # noqa: BLE001 - transport diagnostics
            error = f"{type(exc).__name__}: {exc}"

        entry = {
            "label": label,
            "method": method.upper(),
            "url": redact_url(url),
            "status": status,
            "ok": 200 <= status < 300,
            "duration_ms": elapsed_ms(started),
            "request_bytes": len(body or b""),
            "response_shape": response_shape(parsed),
        }
        if error:
            entry["error"] = redact_for_report(error)
        if store_response_sample:
            entry["response_sample"] = redact_for_report(response_sample(parsed))

        getattr(self.contacts, contact_kind).append(entry)
        return status, parsed, response_headers


def parse_response_body(raw: bytes, content_type: str) -> Any:
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    if "json" in content_type.lower():
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text[:1000]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text[:1000]


def response_shape(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return {"type": "object", "keys": sorted(str(k) for k in value.keys())[:30]}
    if isinstance(value, list):
        return {"type": "array", "count": len(value), "item_keys": response_shape(value[0]) if value else None}
    if value is None:
        return {"type": "null"}
    return {"type": type(value).__name__, "chars": len(str(value))}


def response_sample(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: response_sample(v) for k, v in list(value.items())[:20] if k not in {"screenshot_base64", "html"}}
    if isinstance(value, list):
        return [response_sample(item) for item in value[:5]]
    if isinstance(value, str):
        return value[:500]
    return value


def short_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(redact_for_report(value), ensure_ascii=False)[:800]
    return str(value or "")[:800]


def redact_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    safe_query = [
        (k, "[redacted]" if SECRET_KEY_RE.search(k) else v)
        for k, v in query
    ]
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(safe_query), parsed.fragment)
    )


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def supabase_headers(key: str) -> dict[str, str]:
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def supabase_get(
    http: ProbeHTTP,
    *,
    base_url: str,
    service_key: str,
    table: str,
    params: dict[str, str],
    label: str,
) -> list[dict[str, Any]]:
    url = f"{base_url.rstrip('/')}/rest/v1/{table}?{urllib.parse.urlencode(params)}"
    status, data, _ = http.request(
        "GET",
        url,
        label=label,
        headers=supabase_headers(service_key),
        timeout=45,
        contact_kind="supabase",
    )
    if status >= 400 or not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def sign_in(http: ProbeHTTP, env: dict[str, str]) -> dict[str, Any]:
    url = f"{env['SUPABASE_URL'].rstrip('/')}/auth/v1/token?grant_type=password"
    status, data, _ = http.request(
        "POST",
        url,
        label="supabase.auth.password_sign_in",
        headers={"apikey": env["SUPABASE_ANON_KEY"], "Content-Type": "application/json"},
        json_body={"email": env["TEST_ACCOUNT_USER"], "password": env["TEST_USER_PASSWORD"]},
        timeout=45,
        contact_kind="supabase",
    )
    if status >= 400 or not isinstance(data, dict) or not data.get("access_token"):
        raise RuntimeError("Supabase password sign-in failed; see report api/supabase contacts")
    return data


def normalize_base_url(value: str) -> str:
    return value.rstrip("/")


# Base story for the local smoke / live pipeline run.
# Priority:
#   1. MORPHEUSWIRE_SMOKE_BASE_STORY=/path/to/story.md
#   2. User Downloads STORY_DOCUMENT.md (Orchid and the Stone)
#   3. In-repo fixture tests/fixtures/stories/the_orchid_and_the_stone.md
#   4. Legacy Linux path
# If none are readable, fall back to the built-in diagnostic seed so the probe still runs.
_DEFAULT_SMOKE_STORY_CANDIDATES = (
    Path(r"C:\Users\Nikoles\Downloads\STORY_DOCUMENT.md"),
    REPO_ROOT / "tests" / "fixtures" / "stories" / "the_orchid_and_the_stone.md",
    Path("/home/nikoles16/Documents/scripts/the_orchid_and_the_florist.md"),
)


def _resolve_smoke_base_story_path() -> Path | None:
    env_path = str(os.getenv("MORPHEUSWIRE_SMOKE_BASE_STORY") or "").strip()
    if env_path:
        p = Path(env_path).expanduser()
        if p.is_file():
            return p
    for candidate in _DEFAULT_SMOKE_STORY_CANDIDATES:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


SMOKE_BASE_STORY_PATH = _resolve_smoke_base_story_path()


def _load_smoke_base_story(path: Path | None = None) -> str | None:
    target = path if path is not None else SMOKE_BASE_STORY_PATH
    if target is None:
        return None
    try:
        text = Path(target).read_text(encoding="utf-8", errors="replace").strip()
    except Exception:  # noqa: bare-except-ok - fall back to the built-in diagnostic seed
        return None
    return text or None


def create_seed_description(
    frame_budget: int | str | None = "auto",
    *,
    story_path: Path | None = None,
    max_frames: int | None = None,
) -> str:
    """Build the project description / seed for bridge create.

    *frame_budget*:
      - ``\"auto\"`` / None → story-driven density (preferred for quality).
      - int → hard exact shell count for gates.
    *max_frames*: harness-only gen stop (does not force Stage 1 topology).
    Story defaults to the Orchid document when present.
    """
    story = _load_smoke_base_story(story_path)
    is_auto = frame_budget is None or str(frame_budget).strip().lower() in {"", "auto"}
    budget_label = "auto" if is_auto else str(frame_budget)
    cap_note = ""
    if max_frames is not None and int(max_frames) > 0:
        cap_note = (
            f"\n\nTEST HARNESS NOTE: creative frameBudget={budget_label}. "
            f"The runner may stop image generation after {int(max_frames)} frames "
            f"(MORPHEUSWIRE_TEST_MAX_FRAMES / testMaxFrames) without changing story "
            f"density planning."
        )
    if story:
        if is_auto:
            return (
                "Adapt the following story at full cinematic density "
                "(GLOBAL FRAME BUDGET: auto). "
                "Choose beat count and per-beat camera density from the story — "
                "do not force a fixed frame total. Prefer multiple cameras only where "
                "coverage matters (establish + reaction, max ~3/beat). "
                "Keep ids lower_snake_case. Preserve characters, locations, "
                "wardrobe/state changes, and beat order; expand into distinct "
                "renderable moments rather than summarizing.\n\n"
                f"{story}"
                f"{cap_note}"
            )
        return (
            f"Adapt the following story into exactly {budget_label} cinematic frames "
            f"(GLOBAL FRAME BUDGET: {budget_label}). "
            "Emit exactly that many renderable frames — no more, no fewer. "
            "Keep ids lower_snake_case. Preserve the story's characters, locations, "
            "wardrobe/state changes, and beat order; expand it into distinct "
            "renderable frames rather than summarizing. Cover the full arc across "
            "the budget (setup → tension → climax → resolution).\n\n"
            f"{story}"
            f"{cap_note}"
        )
    if is_auto:
        return f"""
Build a compact diagnostic story for validating cast state, prop state, sublocation, and frame rendering fidelity.

Use frameBudget=auto (story-driven density). Keep ids lower_snake_case.
{cap_note}
""".strip() + "\n\n" + """
Project intent: every visible state change must become a distinct renderable state, not a note folded into a base cast identity.

World aesthetic: late-1990s public transit mystery, rain-wet concrete, fluorescent maintenance rooms, brass station details, analog radios, no futuristic additions.

Cast:
- cast_mara, human, age 17. Identity is constant across the story. She must appear in three visible states: school_uniform (navy blazer, white shirt, muddy knee socks, wet satchel), rain_jacket (yellow rain jacket over the uniform, wet hair plastered to cheek), mechanic_coveralls (oversized gray coveralls over the uniform, oil on sleeves, hair tucked under cap).
- cast_ion, synth person, species synth_human. Identity includes translucent ear seams and matte ceramic fingers. States: dry_formal (black station attendant coat, polished gloves), scorched_rescue (same coat torn at shoulder, one glove missing, soot on ceramic fingers).

Props:
- prop_brass_locket states closed, open_photo_visible, glowing_blue.
- prop_field_radio states intact, cracked_sparking.

Locations:
- loc_central_station root location with sublocations loc_central_station_platform, loc_central_station_locker_room, loc_central_station_service_tunnel.
- loc_greenhouse_terminal root location with sublocation loc_greenhouse_terminal_north_bench.

Beat requirements:
1. Platform: Mara in school_uniform holds prop_brass_locket closed while Ion is dry_formal near the tiled timetable wall.
2. Locker room: Mara changes to rain_jacket, opens the locket, and Ion notices the photo.
3. Service tunnel: Mara changes to mechanic_coveralls, field radio is cracked_sparking, Ion becomes scorched_rescue.
4. Greenhouse terminal: locket becomes glowing_blue while both characters are visible, with the sublocation north bench clearly driving the background.
""".strip()
    return f"""
Build a compact diagnostic story for validating cast state, prop state, sublocation, and frame rendering fidelity.

Use exactly {budget_label} frames. Keep ids lower_snake_case.
{cap_note}
""".strip() + "\n\n" + """

Project intent: every visible state change must become a distinct renderable state, not a note folded into a base cast identity.

World aesthetic: late-1990s public transit mystery, rain-wet concrete, fluorescent maintenance rooms, brass station details, analog radios, no futuristic additions.

Cast:
- cast_mara, human, age 17. Identity is constant across the story. She must appear in three visible states: school_uniform (navy blazer, white shirt, muddy knee socks, wet satchel), rain_jacket (yellow rain jacket over the uniform, wet hair plastered to cheek), mechanic_coveralls (oversized gray coveralls over the uniform, oil on sleeves, hair tucked under cap).
- cast_ion, synth person, species synth_human. Identity includes translucent ear seams and matte ceramic fingers. States: dry_formal (black station attendant coat, polished gloves), scorched_rescue (same coat torn at shoulder, one glove missing, soot on ceramic fingers).

Props:
- prop_brass_locket states closed, open_photo_visible, glowing_blue.
- prop_field_radio states intact, cracked_sparking.

Locations:
- loc_central_station root location with sublocations loc_central_station_platform, loc_central_station_locker_room, loc_central_station_service_tunnel.
- loc_greenhouse_terminal root location with sublocation loc_greenhouse_terminal_north_bench.

Beat requirements:
1. Platform: Mara in school_uniform holds prop_brass_locket closed while Ion is dry_formal near the tiled timetable wall.
2. Locker room: Mara changes to rain_jacket, opens the locket, and Ion notices the photo.
3. Service tunnel: Mara changes to mechanic_coveralls, field radio is cracked_sparking, Ion becomes scorched_rescue.
4. Greenhouse terminal: locket becomes glowing_blue while both characters are visible, with the sublocation north bench clearly driving the background.
""".strip()


def project_id_from_summary(summary: dict[str, Any], project_name: str) -> str:
    return str(summary.get("id") or summary.get("projectId") or slugify_project_id(project_name))


def slugify_project_id(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or f"project_{now_id().lower()}"


def find_project_dir(projects_root: Path, owner_user_id: str, project_id: str, contacts: ContactLog) -> Path | None:
    candidates = [
        projects_root / owner_user_id / project_id,
        projects_root / project_id,
    ]
    found: list[Path] = []
    for candidate in candidates:
        record_graph_contact(contacts, "project_dir_candidate", candidate)
        if candidate.exists() and candidate.is_dir():
            found.append(candidate.resolve())
    if projects_root.exists():
        for owner_dir in projects_root.iterdir():
            candidate = owner_dir / project_id
            record_graph_contact(contacts, "project_dir_search_candidate", candidate)
            if candidate.exists() and candidate.is_dir():
                found.append(candidate.resolve())
    if not found:
        return None
    unique = list(dict.fromkeys(found))
    ranked = sorted(unique, key=project_dir_activity_score, reverse=True)
    for idx, candidate in enumerate(ranked):
        record_graph_contact(
            contacts,
            "project_dir_ranked_candidate",
            candidate,
            {"rank": idx + 1, "activity_score": project_dir_activity_score(candidate)},
        )
    return ranked[0]


def project_dir_activity_score(project_dir: Path) -> float:
    score = 0.0
    interesting = [
        project_dir / "graph" / "narrative_graph.json",
        project_dir / "project_manifest.json",
        project_dir / "logs" / "pipeline" / "phase_4_report.json",
        project_dir / "logs" / "pipeline" / "phase_5_report.json",
    ]
    interesting.extend(project_dir.glob("cast/variants/*.png"))
    interesting.extend(project_dir.glob("props/variants/*.png"))
    interesting.extend(project_dir.glob("locations/primary/*.png"))
    interesting.extend(project_dir.glob("frames/composed/*_gen.png"))
    for path in interesting:
        try:
            if path.exists():
                stat = path.stat()
                score += stat.st_mtime
                score += min(stat.st_size, 10_000_000) / 10_000_000
        except OSError:
            continue
    return score


def record_graph_contact(contacts: ContactLog, label: str, path: Path, extra: dict[str, Any] | None = None) -> None:
    entry = {
        "label": label,
        "path": str(path),
        "exists": path.exists(),
        "is_file": path.is_file(),
        "is_dir": path.is_dir(),
    }
    if path.exists() and path.is_file():
        try:
            entry["bytes"] = path.stat().st_size
        except OSError:
            pass
    if extra:
        entry.update(extra)
    contacts.graph.append(entry)


def load_json_file(path: Path, contacts: ContactLog, label: str) -> Any:
    record_graph_contact(contacts, label, path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        contacts.graph[-1]["parse_error"] = f"{type(exc).__name__}: {exc}"
        return None


def phase_status(project_dir: Path | None, phase: int, contacts: ContactLog) -> str:
    if project_dir is None:
        return "unknown"
    manifest = load_json_file(project_dir / "project_manifest.json", contacts, f"manifest_phase_{phase}") or {}
    if not isinstance(manifest, dict):
        return "unknown"
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    phase_row = phases.get(f"phase_{phase}") if isinstance(phases, dict) else {}
    return str((phase_row or {}).get("status") or "unknown").strip().lower() or "unknown"


def wait_for_phase(
    http: ProbeHTTP,
    *,
    gateway_url: str,
    project_id: str,
    token: str,
    project_dir: Path | None,
    phase: int,
    timeout_seconds: int,
    poll_interval: float,
    contacts: ContactLog,
) -> str:
    deadline = time.monotonic() + timeout_seconds
    last_status = "unknown"
    while time.monotonic() < deadline:
        http.request(
            "GET",
            f"{gateway_url}/api/projects/{project_id}/workspace",
            label=f"gateway.runtime.workspace.poll.phase_{phase}",
            headers=auth_headers(token),
            timeout=120,
        )
        http.request(
            "GET",
            f"{gateway_url}/api/projects/{project_id}/workers",
            label=f"gateway.runtime.workers.poll.phase_{phase}",
            headers=auth_headers(token),
            timeout=60,
            store_response_sample=True,
        )
        last_status = phase_status(project_dir, phase, contacts)
        if last_status == "complete":
            return last_status
        if last_status == "blocked":
            return last_status
        latest_jobs = [
            entry
            for entry in contacts.api[-8:]
            if entry.get("label") == f"gateway.runtime.workers.poll.phase_{phase}"
        ]
        if latest_jobs and "error" in latest_jobs[-1]:
            time.sleep(min(poll_interval, 5.0))
        else:
            time.sleep(poll_interval)
    return f"timeout:{last_status}"


def approve_gate(http: ProbeHTTP, *, gateway_url: str, project_id: str, token: str, gate: str) -> None:
    http.request(
        "POST",
        f"{gateway_url}/api/projects/{project_id}/approve",
        label=f"gateway.runtime.approve.{gate}",
        headers=auth_headers(token),
        json_body={"gate": gate},
        timeout=180,
        store_response_sample=True,
    )


def drive_pipeline(
    http: ProbeHTTP,
    *,
    gateway_url: str,
    project_id: str,
    token: str,
    project_dir: Path | None,
    target_phase: int,
    timeout_seconds: int,
    poll_interval: float,
    contacts: ContactLog,
) -> dict[str, str]:
    phase_results: dict[str, str] = {}
    per_phase_timeout = max(180, timeout_seconds // max(1, min(target_phase, 5)))

    phase_results["phase_1"] = wait_for_phase(
        http,
        gateway_url=gateway_url,
        project_id=project_id,
        token=token,
        project_dir=project_dir,
        phase=1,
        timeout_seconds=per_phase_timeout,
        poll_interval=poll_interval,
        contacts=contacts,
    )
    if phase_results["phase_1"] != "complete" or target_phase <= 1:
        return phase_results

    approve_gate(http, gateway_url=gateway_url, project_id=project_id, token=token, gate="skeleton")
    phase_results["phase_3"] = wait_for_phase(
        http,
        gateway_url=gateway_url,
        project_id=project_id,
        token=token,
        project_dir=project_dir,
        phase=3,
        timeout_seconds=per_phase_timeout,
        poll_interval=poll_interval,
        contacts=contacts,
    )
    if phase_results["phase_3"] != "complete" or target_phase <= 3:
        return phase_results

    approve_gate(http, gateway_url=gateway_url, project_id=project_id, token=token, gate="pre_assets")
    phase_results["phase_4"] = wait_for_phase(
        http,
        gateway_url=gateway_url,
        project_id=project_id,
        token=token,
        project_dir=project_dir,
        phase=4,
        timeout_seconds=per_phase_timeout,
        poll_interval=poll_interval,
        contacts=contacts,
    )
    if phase_results["phase_4"] != "complete" or target_phase <= 4:
        return phase_results

    approve_gate(http, gateway_url=gateway_url, project_id=project_id, token=token, gate="references")
    phase_results["phase_5"] = wait_for_phase(
        http,
        gateway_url=gateway_url,
        project_id=project_id,
        token=token,
        project_dir=project_dir,
        phase=5,
        timeout_seconds=per_phase_timeout,
        poll_interval=poll_interval,
        contacts=contacts,
    )
    return phase_results


def collect_supabase_rows(
    http: ProbeHTTP,
    *,
    supabase_url: str,
    service_key: str,
    project_id: str,
) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {}
    table_queries = {
        "morpheuswire_pipeline_jobs": {
            "select": "id,project_id,job_key,status,progress,message,active_phase,target_phase,attempt_count,worker_name,payload,created_at,updated_at",
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": "100",
        },
        "morpheuswire_pipeline_events": {
            "select": "id,project_id,level,event,message,run_id,details,created_at",
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": "300",
        },
        "morpheuswire_usage_jobs": {
            "select": "id,project_id,team_id,job_type,phase,frame_id,asset_id,handler,status,duration_ms,estimated_cost_usd,metadata,created_at,updated_at",
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": "500",
        },
        "morpheuswire_token_usage": {
            "select": "id,project_id,team_id,user_id,usage_job_id,provider,model,request_kind,input_tokens,output_tokens,reasoning_tokens,cached_input_tokens,estimated_cost_usd,request_id,metadata,created_at",
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": "1000",
        },
        "morpheuswire_project_assets": {
            "select": "project_id,logical_path,storage_bucket,storage_object_path,asset_kind,file_name,content_type,byte_size,metadata,created_at,updated_at",
            "project_id": f"eq.{project_id}",
            "order": "logical_path.asc",
            "limit": "1000",
        },
        "morpheuswire_projects": {
            "select": "id,manifest_project_id,name,status,team_id,owner_user_id,created_at,updated_at",
            "id": f"eq.{project_id}",
            "limit": "1",
        },
        "user_projects": {
            "select": "id,name,description,status,progress,concept,manifest_summary,cover_image_url,current_gate,created_at,updated_at",
            "id": f"eq.{project_id}",
            "limit": "1",
        },
    }
    for table, params in table_queries.items():
        rows[table] = supabase_get(
            http,
            base_url=supabase_url,
            service_key=service_key,
            table=table,
            params=params,
            label=f"supabase.rest.{table}",
        )
    return rows


def summarize_costs(rows: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    token_rows = rows.get("morpheuswire_token_usage", [])
    usage_jobs = rows.get("morpheuswire_usage_jobs", [])
    by_provider: dict[str, dict[str, Any]] = {}
    by_kind: dict[str, dict[str, Any]] = {}
    totals = {
        "token_rows": len(token_rows),
        "usage_jobs": len(usage_jobs),
        "estimated_cost_usd": 0.0,
        "input_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "cached_input_tokens": 0,
        "media_generation_calls": 0,
        "image_generations": 0,
        "video_generations": 0,
    }
    for row in token_rows:
        cost = float(row.get("estimated_cost_usd") or 0)
        provider = str(row.get("provider") or "unknown")
        kind = str(row.get("request_kind") or "unknown").lower()
        for bucket, key in ((by_provider, provider), (by_kind, kind)):
            entry = bucket.setdefault(key, {"calls": 0, "estimated_cost_usd": 0.0})
            entry["calls"] += 1
            entry["estimated_cost_usd"] += cost
        totals["estimated_cost_usd"] += cost
        for token_key in ("input_tokens", "output_tokens", "reasoning_tokens", "cached_input_tokens"):
            totals[token_key] += int(row.get(token_key) or 0)
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        generation_kind = str(metadata.get("generation_kind") or kind).lower()
        if bool(metadata.get("media_generation")) or kind in {"image", "video"}:
            totals["media_generation_calls"] += 1
            if generation_kind == "video" or kind == "video":
                totals["video_generations"] += 1
            else:
                totals["image_generations"] += 1
    for bucket in (by_provider, by_kind):
        for entry in bucket.values():
            entry["estimated_cost_usd"] = round(float(entry["estimated_cost_usd"]), 6)
    totals["estimated_cost_usd"] = round(float(totals["estimated_cost_usd"]), 6)
    return {"totals": totals, "by_provider": by_provider, "by_kind": by_kind}


def summarize_trace_coverage(rows: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    event_rows = rows.get("morpheuswire_pipeline_events", [])
    token_rows = rows.get("morpheuswire_token_usage", [])
    event_with_correlation = 0
    event_with_trace = 0
    event_with_run = 0
    event_with_trace_context = 0
    for row in event_rows:
        row_dict = as_dict(row)
        details = as_dict(row_dict.get("details"))
        has_correlation = bool(details.get("correlation_id"))
        has_trace = bool(details.get("trace_id") or details.get("traceparent"))
        has_run = bool(row_dict.get("run_id") or details.get("run_id"))
        if has_correlation:
            event_with_correlation += 1
        if has_trace:
            event_with_trace += 1
        if has_run:
            event_with_run += 1
        if has_correlation or has_trace or has_run:
            event_with_trace_context += 1

    token_with_correlation = 0
    token_with_trace = 0
    token_with_run = 0
    token_with_request = 0
    token_with_usage_job = 0
    token_with_attribution = 0
    token_with_trace_context = 0
    for row in token_rows:
        row_dict = as_dict(row)
        metadata = as_dict(row_dict.get("metadata"))
        has_correlation = bool(metadata.get("correlation_id"))
        has_trace = bool(metadata.get("trace_id") or metadata.get("traceparent"))
        has_run = bool(metadata.get("run_id"))
        has_request = bool(row_dict.get("request_id"))
        has_usage_job = bool(row_dict.get("usage_job_id"))
        has_attribution = bool(row_dict.get("project_id") or row_dict.get("team_id") or row_dict.get("user_id"))
        if has_correlation:
            token_with_correlation += 1
        if has_trace:
            token_with_trace += 1
        if has_run:
            token_with_run += 1
        if has_request:
            token_with_request += 1
        if has_usage_job:
            token_with_usage_job += 1
        if has_attribution:
            token_with_attribution += 1
        if has_correlation or has_trace or has_run or has_request or has_usage_job:
            token_with_trace_context += 1

    return {
        "events": {
            "sampled_rows": len(event_rows),
            "with_correlation_id": event_with_correlation,
            "with_otel_trace": event_with_trace,
            "with_run_id": event_with_run,
            "with_trace_context": event_with_trace_context,
        },
        "token_usage": {
            "sampled_rows": len(token_rows),
            "with_correlation_id": token_with_correlation,
            "with_otel_trace": token_with_trace,
            "with_run_id": token_with_run,
            "with_request_id": token_with_request,
            "with_usage_job_id": token_with_usage_job,
            "with_attribution": token_with_attribution,
            "with_trace_context": token_with_trace_context,
        },
    }


def summarize_assets(rows: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    asset_rows = rows.get("morpheuswire_project_assets", [])
    by_kind: dict[str, dict[str, Any]] = {}
    by_root: dict[str, dict[str, Any]] = {}
    frame_images: list[dict[str, Any]] = []
    media_asset_count = 0
    media_bytes = 0
    total_bytes = 0
    for row in asset_rows:
        logical_path = str(row.get("logical_path") or "")
        asset_kind = str(row.get("asset_kind") or "unknown")
        content_type = str(row.get("content_type") or "")
        byte_size = int(row.get("byte_size") or 0)
        total_bytes += byte_size
        root = logical_path.split("/", 1)[0] if logical_path else "unknown"
        for bucket, key in ((by_kind, asset_kind), (by_root, root)):
            entry = bucket.setdefault(key, {"count": 0, "bytes": 0})
            entry["count"] += 1
            entry["bytes"] += byte_size
        is_media = content_type.startswith(("image/", "video/")) or Path(logical_path).suffix.lower() in IMAGE_SUFFIXES | VIDEO_SUFFIXES
        if is_media:
            media_asset_count += 1
            media_bytes += byte_size
        if asset_kind == "frame_image" or logical_path.startswith("frames/composed/"):
            frame_images.append(
                {
                    "logical_path": logical_path,
                    "asset_kind": asset_kind,
                    "content_type": content_type,
                    "byte_size": byte_size,
                    "storage_bucket": row.get("storage_bucket"),
                    "storage_object_path": row.get("storage_object_path"),
                }
            )
    return {
        "total_assets": len(asset_rows),
        "total_bytes": total_bytes,
        "media_asset_count": media_asset_count,
        "media_bytes": media_bytes,
        "frame_image_count": len(frame_images),
        "frame_image_bytes": sum(int(row.get("byte_size") or 0) for row in frame_images),
        "by_kind": by_kind,
        "by_root": by_root,
        "frame_images": frame_images,
    }


def summarize_onboarding_input(rows: dict[str, list[dict[str, Any]]], seed_description: str | None = None) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    if seed_description is not None:
        summary["submitted_description_chars"] = len(seed_description)
        summary["submitted_description_bytes"] = len(seed_description.encode("utf-8"))
    user_project = rows.get("user_projects", [{}])
    row = user_project[0] if user_project and isinstance(user_project[0], dict) else {}
    description = str(row.get("description") or "")
    concept = row.get("concept")
    manifest_summary = row.get("manifest_summary")
    if description:
        summary["stored_description_chars"] = len(description)
        summary["stored_description_bytes"] = len(description.encode("utf-8"))
    if isinstance(concept, (dict, list)):
        concept_text = json.dumps(concept, ensure_ascii=False, sort_keys=True)
        summary["stored_concept_json_chars"] = len(concept_text)
        summary["stored_concept_json_bytes"] = len(concept_text.encode("utf-8"))
    if isinstance(manifest_summary, (dict, list)):
        manifest_text = json.dumps(manifest_summary, ensure_ascii=False, sort_keys=True)
        summary["stored_manifest_summary_json_chars"] = len(manifest_text)
        summary["stored_manifest_summary_json_bytes"] = len(manifest_text.encode("utf-8"))
    return summary


def derive_observability_failures(report: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    costs = (report.get("costs") or {}).get("totals") or {}
    assets = report.get("asset_breakdown") or {}
    graph = report.get("graph_analysis") or {}
    render = graph.get("rendering_breakdown") or {}
    usage_jobs = ((report.get("supabase_samples") or {}).get("morpheuswire_usage_jobs") or [])
    trace = report.get("trace_coverage") or {}
    trace_events = trace.get("events") or {}
    trace_usage = trace.get("token_usage") or {}
    repbox = report.get("repbox") or {}
    browser_logs = repbox.get("browser_logs") or {}

    if int(costs.get("token_rows") or 0) == 0:
        failures.append("cost_observability_no_token_usage_rows")
    if int(assets.get("media_asset_count") or 0) > 0 and int(costs.get("media_generation_calls") or 0) == 0:
        failures.append(f"cost_observability_media_assets_without_cost_rows:{assets.get('media_asset_count')}")
    if int(assets.get("frame_image_count") or 0) > 0 and int(render.get("composed_image_ready_count") or 0) == 0:
        failures.append(f"rendering_outputs_storage_only_local_missing:{assets.get('frame_image_count')}")

    unlinked = 0
    for row in usage_jobs:
        metadata = as_dict(as_dict(row).get("metadata"))
        unlinked += int(metadata.get("local_files_unlinked") or 0)
    if unlinked:
        failures.append(f"worker_cleanup_unlinked_local_artifacts:{unlinked}")
    if int(trace_events.get("sampled_rows") or 0) > 0 and int(
        trace_events.get("with_trace_context") or trace_events.get("with_correlation_id") or 0
    ) == 0:
        failures.append("trace_observability_events_missing_trace_context")
    if int(trace_usage.get("sampled_rows") or 0) > 0 and int(
        trace_usage.get("with_trace_context")
        or max(
            int(trace_usage.get("with_correlation_id") or 0),
            int(trace_usage.get("with_run_id") or 0),
        )
    ) == 0:
        failures.append("trace_observability_token_usage_missing_trace_context")
    if int(browser_logs.get("error_count") or 0) > 0:
        failures.append(f"repbox_browser_console_errors:{browser_logs.get('error_count')}")
    return failures


def analyze_project_graph(
    project_dir: Path | None,
    contacts: ContactLog,
    storage_asset_paths: set[str] | None = None,
) -> dict[str, Any]:
    if project_dir is None:
        return {"available": False, "failure_points": ["local_project_dir_not_found"]}
    storage_asset_paths = storage_asset_paths or set()

    manifest = load_json_file(project_dir / "project_manifest.json", contacts, "project_manifest") or {}
    graph = load_json_file(project_dir / "graph" / "narrative_graph.json", contacts, "narrative_graph") or {}
    workspace = load_json_file(project_dir / "ui_workspace_state.json", contacts, "ui_workspace_state") or {}
    prompt_files = sorted((project_dir / "frames" / "prompts").glob("*_image.json")) if (project_dir / "frames" / "prompts").exists() else []
    for prompt_file in prompt_files[:200]:
        record_graph_contact(contacts, "frame_image_prompt", prompt_file)

    if not isinstance(graph, dict):
        return {"available": False, "failure_points": ["narrative_graph_missing_or_invalid"]}

    prompt_payloads = {
        path.stem.replace("_image", ""): load_json_file(path, contacts, f"prompt_json.{path.name}") or {}
        for path in prompt_files
    }
    analysis = {
        "available": True,
        "project_dir": str(project_dir),
        "manifest": summarize_manifest(manifest),
        "workspace": summarize_workspace(workspace),
        "files": summarize_files(project_dir),
        "cast_state_breakdown": analyze_cast_states(project_dir, graph, storage_asset_paths),
        "prop_state_breakdown": analyze_prop_states(project_dir, graph, storage_asset_paths),
        "sublocation_breakdown": analyze_sublocations(project_dir, graph, storage_asset_paths),
        "frame_reference_breakdown": analyze_frame_references(project_dir, graph, prompt_payloads, storage_asset_paths),
        "rendering_breakdown": analyze_rendering(project_dir, graph, manifest, storage_asset_paths),
    }
    analysis["failure_points"] = derive_failure_points(analysis)
    return analysis


def summarize_manifest(manifest: Any) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        return {"valid": False}
    phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
    frames = manifest.get("frames") if isinstance(manifest.get("frames"), list) else []
    return {
        "valid": True,
        "phase_statuses": {
            key: (value or {}).get("status")
            for key, value in sorted(phases.items())
            if isinstance(value, dict)
        },
        "frame_count": len(frames),
        "status": manifest.get("status"),
        "progress": manifest.get("progress"),
    }


def summarize_workspace(workspace: Any) -> dict[str, Any]:
    if not isinstance(workspace, dict):
        return {"valid": False}
    approvals = workspace.get("approvals") if isinstance(workspace.get("approvals"), dict) else {}
    invalidations = workspace.get("pipelineInvalidations") if isinstance(workspace.get("pipelineInvalidations"), dict) else {}
    return {
        "valid": True,
        "approvals": sorted(approvals.keys()),
        "invalidations": sorted(invalidations.keys()),
    }


def summarize_files(project_dir: Path) -> dict[str, int]:
    counters = {
        "frame_prompt_json": 0,
        "video_prompt_json": 0,
        "reference_images": 0,
        "composed_images": 0,
        "videos": 0,
    }
    for path in project_dir.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(project_dir).as_posix()
        suffix = path.suffix.lower()
        if rel.startswith("frames/prompts/") and rel.endswith("_image.json"):
            counters["frame_prompt_json"] += 1
        elif rel.startswith("video/prompts/") and rel.endswith("_video.json"):
            counters["video_prompt_json"] += 1
        elif suffix in IMAGE_SUFFIXES and rel.startswith(("cast/", "locations/", "props/", "references/", "reference_pack/")):
            counters["reference_images"] += 1
        elif suffix in IMAGE_SUFFIXES and rel.startswith("frames/composed/"):
            counters["composed_images"] += 1
        elif suffix in VIDEO_SUFFIXES:
            counters["videos"] += 1
    return counters


def analyze_cast_states(project_dir: Path, graph: dict[str, Any], storage_asset_paths: set[str]) -> dict[str, Any]:
    cast_nodes = as_dict(graph.get("cast"))
    frames = as_dict(graph.get("frames"))
    prompt_nodes = as_dict(graph.get("frame_prompt_nodes"))
    breakdown: dict[str, Any] = {}
    for cast_id, cast_node in cast_nodes.items():
        default_states = state_variant_records(cast_node.get("state_variants"), default_age="default")
        age_states: list[dict[str, Any]] = []
        for age_tag, age in as_dict(cast_node.get("age_variants")).items():
            for record in state_variant_records(as_dict(age).get("states"), default_age=age_tag):
                age_states.append(record)
        declared = default_states + age_states
        appearances: list[dict[str, Any]] = []
        for frame_id, frame in sorted(frames.items()):
            frame_cast = [item for item in as_list(as_dict(frame).get("cast_visible")) if as_dict(item).get("cast_id") == cast_id]
            prompt_node = as_dict(prompt_nodes.get(frame_id))
            for item_raw in frame_cast:
                item = as_dict(item_raw)
                state_tag = norm_tag(item.get("active_state_tag") or item.get("state") or item.get("clothing_state") or "base")
                active_age = norm_tag(item.get("active_age") or cast_node.get("age") or "default")
                media_path = str(item.get("media_path") or "").strip()
                prompt_media = str(as_dict(prompt_node.get("cast_media_paths")).get(cast_id) or "").strip()
                chosen = prompt_media or media_path
                appearances.append(
                    {
                        "frame_id": frame_id,
                        "age_tag": active_age,
                        "state_tag": state_tag,
                        "media_path": media_path,
                        "prompt_media_path": prompt_media,
                        "chosen_media_path": chosen,
                        "media_exists": media_exists(project_dir, chosen, storage_asset_paths),
                        "uses_base_composite": bool(
                            chosen
                            and (
                                "/composites/" in chosen
                                or chosen == str(cast_node.get("composite_path") or "")
                            )
                            and (state_tag != "base" or active_age not in {"", "default", "base"})
                        ),
                    }
                )
        state_counts = Counter(f"{item['age_tag']}:{item['state_tag']}" for item in appearances)
        missing_declared = [
            item
            for item in declared
            if not item["media_path"] or not media_exists(project_dir, item["media_path"], storage_asset_paths)
        ]
        missing_frame = [item for item in appearances if not item["chosen_media_path"] or not item["media_exists"]]
        fallback = [item for item in appearances if item["uses_base_composite"]]
        breakdown[cast_id] = {
            "display_name": cast_node.get("display_name") or cast_node.get("name") or cast_id,
            "species": cast_node.get("species") or as_dict(cast_node.get("identity")).get("species") or "human",
            "declared_state_count": len(declared),
            "declared_states": declared,
            "frame_appearance_count": len(appearances),
            "used_state_counts": dict(sorted(state_counts.items())),
            "unique_frame_media_count": len({item["chosen_media_path"] for item in appearances if item["chosen_media_path"]}),
            "missing_declared_media": missing_declared,
            "missing_frame_media": missing_frame,
            "base_composite_fallbacks": fallback,
            "appearances": appearances,
        }
    return breakdown


def state_variant_records(value: Any, *, default_age: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for state_tag, state in as_dict(value).items():
        state_dict = as_dict(state)
        tag = norm_tag(state_dict.get("state_tag") or state_tag or "base")
        media = str(state_dict.get("media_path") or state_dict.get("image_path") or "").strip()
        records.append(
            {
                "age_tag": norm_tag(default_age or "default"),
                "state_tag": tag,
                "media_path": media,
                "description_chars": len(
                    " ".join(
                        str(state_dict.get(key) or "")
                        for key in ("description", "clothing", "top", "bottom", "condition", "appearance", "operation")
                    ).strip()
                ),
            }
        )
    return records


def analyze_prop_states(project_dir: Path, graph: dict[str, Any], storage_asset_paths: set[str]) -> dict[str, Any]:
    prop_nodes = as_dict(graph.get("props"))
    frames = as_dict(graph.get("frames"))
    prompt_nodes = as_dict(graph.get("frame_prompt_nodes"))
    breakdown: dict[str, Any] = {}
    for prop_id, prop_node in prop_nodes.items():
        declared = state_variant_records(prop_node.get("state_variants"), default_age="")
        appearances: list[dict[str, Any]] = []
        for frame_id, frame in sorted(frames.items()):
            frame_props = [item for item in as_list(as_dict(frame).get("prop_visible")) if as_dict(item).get("prop_id") == prop_id]
            prompt_node = as_dict(prompt_nodes.get(frame_id))
            for item_raw in frame_props:
                item = as_dict(item_raw)
                state_tag = norm_tag(item.get("active_state_tag") or item.get("state") or "base")
                media_path = str(item.get("media_path") or "").strip()
                prompt_media = str(as_dict(prompt_node.get("prop_media_paths")).get(prop_id) or "").strip()
                chosen = prompt_media or media_path
                appearances.append(
                    {
                        "frame_id": frame_id,
                        "state_tag": state_tag,
                        "holder_cast_id": item.get("holder_cast_id"),
                        "condition_or_action": item.get("condition_or_action") or item.get("condition"),
                        "media_path": media_path,
                        "prompt_media_path": prompt_media,
                        "chosen_media_path": chosen,
                        "media_exists": media_exists(project_dir, chosen, storage_asset_paths),
                        "uses_base_prop_image": bool(
                            chosen
                            and (
                                "/generated/" in chosen
                                or chosen == str(prop_node.get("image_path") or "")
                            )
                            and state_tag != "base"
                        ),
                    }
                )
        state_counts = Counter(item["state_tag"] for item in appearances)
        breakdown[prop_id] = {
            "name": prop_node.get("name") or prop_id,
            "declared_state_count": len(declared),
            "declared_states": declared,
            "frame_appearance_count": len(appearances),
            "used_state_counts": dict(sorted(state_counts.items())),
            "unique_frame_media_count": len({item["chosen_media_path"] for item in appearances if item["chosen_media_path"]}),
            "missing_declared_media": [
                item
                for item in declared
                if not item["media_path"] or not media_exists(project_dir, item["media_path"], storage_asset_paths)
            ],
            "missing_frame_media": [item for item in appearances if not item["chosen_media_path"] or not item["media_exists"]],
            "base_prop_fallbacks": [item for item in appearances if item["uses_base_prop_image"]],
            "appearances": appearances,
        }
    return breakdown


def analyze_sublocations(project_dir: Path, graph: dict[str, Any], storage_asset_paths: set[str]) -> dict[str, Any]:
    locations = as_dict(graph.get("locations"))
    sublocations = as_dict(graph.get("sublocations"))
    frames = as_dict(graph.get("frames"))
    prompt_nodes = as_dict(graph.get("frame_prompt_nodes"))
    used = Counter(str(as_dict(frame).get("location_id") or "") for frame in frames.values())
    records: dict[str, Any] = {}
    for sub_id, sub in sublocations.items():
        media = str(as_dict(sub).get("media_path") or as_dict(sub).get("primary_image_path") or "").strip()
        frame_ids = [fid for fid, frame in frames.items() if as_dict(frame).get("location_id") == sub_id]
        prompt_media = {
            fid: str(as_dict(as_dict(prompt_nodes.get(fid)).get("location_media_paths")).get(sub_id) or "").strip()
            for fid in frame_ids
        }
        records[sub_id] = {
            "name": as_dict(sub).get("name") or sub_id,
            "parent_location_id": as_dict(sub).get("parent_location_id"),
            "media_path": media,
            "media_exists": media_exists(project_dir, media, storage_asset_paths),
            "frame_count": len(frame_ids),
            "frame_ids": frame_ids,
            "prompt_media_paths": prompt_media,
            "missing_prompt_media_frames": [
                fid for fid, path in prompt_media.items() if not path or not media_exists(project_dir, path, storage_asset_paths)
            ],
        }
    root_location_usage = {
        loc_id: int(used.get(loc_id, 0))
        for loc_id in locations
        if used.get(loc_id, 0)
    }
    return {
        "sublocation_count": len(records),
        "used_sublocation_count": sum(1 for item in records.values() if item["frame_count"] > 0),
        "root_location_frame_usage": root_location_usage,
        "sublocations": records,
    }


def analyze_frame_references(
    project_dir: Path,
    graph: dict[str, Any],
    prompt_payloads: dict[str, Any],
    storage_asset_paths: set[str],
) -> dict[str, Any]:
    frames = as_dict(graph.get("frames"))
    prompt_nodes = as_dict(graph.get("frame_prompt_nodes"))
    frame_rows: dict[str, Any] = {}
    aggregate = {
        "frame_count": len(frames),
        "frames_with_prompt_node": 0,
        "frames_with_prompt_json": 0,
        "missing_cast_prompt_media": 0,
        "missing_prop_prompt_media": 0,
        "missing_location_prompt_media": 0,
        "reference_images_missing_on_disk": 0,
    }
    for frame_id, frame in sorted(frames.items()):
        prompt_node = as_dict(prompt_nodes.get(frame_id))
        prompt_json = as_dict(prompt_payloads.get(frame_id))
        cast_media = as_dict(prompt_node.get("cast_media_paths"))
        prop_media = as_dict(prompt_node.get("prop_media_paths"))
        location_media = as_dict(prompt_node.get("location_media_paths"))
        reference_images = [str(item) for item in as_list(prompt_json.get("reference_images"))]
        cast_missing = [cid for cid in as_list(prompt_node.get("visible_cast_ids")) if not cast_media.get(cid)]
        prop_missing = [pid for pid in as_list(prompt_node.get("visible_prop_ids")) if not prop_media.get(pid)]
        location_id = str(prompt_node.get("location_id") or as_dict(frame).get("location_id") or "")
        location_missing = bool(location_id and not location_media.get(location_id))
        ref_missing = [path for path in reference_images if not media_exists(project_dir, path, storage_asset_paths)]

        aggregate["frames_with_prompt_node"] += 1 if prompt_node else 0
        aggregate["frames_with_prompt_json"] += 1 if prompt_json else 0
        aggregate["missing_cast_prompt_media"] += len(cast_missing)
        aggregate["missing_prop_prompt_media"] += len(prop_missing)
        aggregate["missing_location_prompt_media"] += 1 if location_missing else 0
        aggregate["reference_images_missing_on_disk"] += len(ref_missing)
        frame_rows[frame_id] = {
            "visible_cast_ids": list(as_list(prompt_node.get("visible_cast_ids"))),
            "visible_prop_ids": list(as_list(prompt_node.get("visible_prop_ids"))),
            "location_id": location_id,
            "cast_media_paths": cast_media,
            "prop_media_paths": prop_media,
            "location_media_paths": location_media,
            "prompt_json_reference_count": len(reference_images),
            "prompt_json_reference_images": reference_images,
            "missing_cast_prompt_media": cast_missing,
            "missing_prop_prompt_media": prop_missing,
            "missing_location_prompt_media": location_missing,
            "reference_images_missing_on_disk": ref_missing,
        }
    return {"aggregate": aggregate, "frames": frame_rows}


def analyze_rendering(
    project_dir: Path,
    graph: dict[str, Any],
    manifest: Any,
    storage_asset_paths: set[str],
) -> dict[str, Any]:
    frames = as_dict(graph.get("frames"))
    rows: dict[str, Any] = {}
    ready_count = 0
    storage_ready_count = 0
    for frame_id, frame in sorted(frames.items()):
        rel = str(as_dict(frame).get("composed_image_path") or f"frames/composed/{frame_id}_gen.png").strip()
        video_rel = str(as_dict(frame).get("video_path") or "").strip()
        image_info = image_file_info(project_dir / rel) if rel else {"exists": False}
        image_info["storage_exists"] = bool(rel and rel in storage_asset_paths)
        video_exists = bool(video_rel and (project_dir / video_rel).exists())
        ready_count += 1 if image_info.get("exists") else 0
        storage_ready_count += 1 if image_info.get("storage_exists") else 0
        rows[frame_id] = {
            "composed_image_path": rel,
            "image": image_info,
            "video_path": video_rel,
            "video_exists": video_exists,
            "refs_used": as_dict(frame).get("refs_used"),
            "status": as_dict(frame).get("status"),
        }
    manifest_frames = as_list(as_dict(manifest).get("frames")) if isinstance(manifest, dict) else []
    return {
        "graph_frame_count": len(frames),
        "manifest_frame_count": len(manifest_frames),
        "composed_image_ready_count": ready_count,
        "storage_composed_image_ready_count": storage_ready_count,
        "frames": rows,
    }


def image_file_info(path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"exists": path.exists(), "path": str(path)}
    if not path.exists():
        return info
    try:
        info["bytes"] = path.stat().st_size
    except OSError:
        pass
    if Image is not None:
        try:
            with Image.open(path) as img:
                info["width"], info["height"] = img.size
                info["mode"] = img.mode
        except Exception as exc:  # noqa: BLE001
            info["image_error"] = f"{type(exc).__name__}: {exc}"
    return info


def media_exists(project_dir: Path, rel_path: str | None, storage_asset_paths: set[str] | None = None) -> bool:
    if not rel_path:
        return False
    path = Path(str(rel_path))
    if path.is_absolute():
        return path.exists()
    rel = path.as_posix()
    return (project_dir / path).exists() or rel in (storage_asset_paths or set())


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def norm_tag(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text or "base"


def derive_failure_points(analysis: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    for cast_id, item in (analysis.get("cast_state_breakdown") or {}).items():
        if (
            item.get("declared_state_count", 0) > 1
            and item.get("frame_appearance_count", 0) > 1
            and len(item.get("used_state_counts") or {}) <= 1
        ):
            failures.append(f"cast_state_not_diversified:{cast_id}")
        if item.get("missing_declared_media"):
            failures.append(f"cast_declared_state_media_missing:{cast_id}:{len(item['missing_declared_media'])}")
        if item.get("missing_frame_media"):
            failures.append(f"cast_frame_state_media_missing:{cast_id}:{len(item['missing_frame_media'])}")
        if item.get("base_composite_fallbacks"):
            failures.append(f"cast_state_base_composite_fallback:{cast_id}:{len(item['base_composite_fallbacks'])}")
    for prop_id, item in (analysis.get("prop_state_breakdown") or {}).items():
        if (
            item.get("declared_state_count", 0) > 1
            and item.get("frame_appearance_count", 0) > 1
            and len(item.get("used_state_counts") or {}) <= 1
        ):
            failures.append(f"prop_state_not_diversified:{prop_id}")
        if item.get("missing_declared_media"):
            failures.append(f"prop_declared_state_media_missing:{prop_id}:{len(item['missing_declared_media'])}")
        if item.get("missing_frame_media"):
            failures.append(f"prop_frame_state_media_missing:{prop_id}:{len(item['missing_frame_media'])}")
        if item.get("base_prop_fallbacks"):
            failures.append(f"prop_state_base_image_fallback:{prop_id}:{len(item['base_prop_fallbacks'])}")
    sub = analysis.get("sublocation_breakdown") or {}
    for sub_id, item in (sub.get("sublocations") or {}).items():
        if item.get("frame_count", 0) and item.get("missing_prompt_media_frames"):
            failures.append(f"sublocation_prompt_media_missing:{sub_id}:{len(item['missing_prompt_media_frames'])}")
    ref_agg = ((analysis.get("frame_reference_breakdown") or {}).get("aggregate") or {})
    for key in (
        "missing_cast_prompt_media",
        "missing_prop_prompt_media",
        "missing_location_prompt_media",
        "reference_images_missing_on_disk",
    ):
        if int(ref_agg.get(key) or 0) > 0:
            failures.append(f"frame_reference_{key}:{ref_agg[key]}")
    render = analysis.get("rendering_breakdown") or {}
    if (
        int(render.get("graph_frame_count") or 0)
        and int(render.get("composed_image_ready_count") or 0) == 0
        and int(render.get("storage_composed_image_ready_count") or 0) == 0
    ):
        failures.append("rendering_no_composed_images_ready")
    return failures


def run_repbox_probe(
    http: ProbeHTTP,
    *,
    repbox_url: str,
    studio_url: str,
    supabase_url: str,
    auth_session: dict[str, Any],
    project_id: str,
) -> dict[str, Any]:
    repbox_url = repbox_url.rstrip("/")
    result: dict[str, Any] = {"enabled": True, "session_id": None, "issues": []}
    status, health, _ = http.request(
        "GET",
        f"{repbox_url}/health",
        label="repbox.health",
        timeout=15,
        contact_kind="repbox",
        store_response_sample=True,
    )
    if status >= 400:
        result["enabled"] = False
        result["issues"].append("repbox_health_unavailable")
        return result

    browser_studio_url = studio_url.replace("127.0.0.1", "host.docker.internal").replace("localhost", "host.docker.internal")
    start_url = f"{browser_studio_url.rstrip('/')}/"
    session_name = f"morpheus-live-probe-{project_id}"

    def create_session() -> tuple[int, Any]:
        status_code, payload, _ = http.request(
            "POST",
            f"{repbox_url}/browser/sessions",
            label="repbox.browser.create_session",
            json_body={"name": session_name, "start_url": start_url, "viewport_width": 1440, "viewport_height": 900},
            timeout=60,
            contact_kind="repbox",
        )
        return status_code, payload

    status, created = create_session()
    if status == 429:
        result["closed_stale_sessions"] = close_repbox_probe_sessions(http, repbox_url=repbox_url, project_id=project_id)
        status, created = create_session()

    session_id = str(as_dict(as_dict(created).get("session")).get("session_id") or as_dict(created).get("session_id") or "")
    result["session_id"] = session_id or None
    if status >= 400 or not session_id:
        result["issues"].append("repbox_session_create_failed")
        return result

    project_ref = supabase_project_ref(supabase_url)
    storage_key = f"sb-{project_ref}-auth-token"
    safe_session = {
        key: auth_session.get(key)
        for key in ("access_token", "refresh_token", "expires_in", "expires_at", "token_type", "user")
        if key in auth_session
    }
    inline_script = (
        "() => {"
        f"localStorage.setItem({json.dumps(storage_key)}, JSON.stringify({json.dumps(safe_session)}));"
        "return {ok:true};"
        "}"
    )
    http.request(
        "POST",
        f"{repbox_url}/browser/sessions/{session_id}/action",
        label="repbox.browser.inject_supabase_session",
        json_body={"action": "evaluate", "script": inline_script, "timeout_ms": 10000},
        timeout=30,
        contact_kind="repbox",
    )

    http.request(
        "POST",
        f"{repbox_url}/browser/sessions/{session_id}/navigate",
        label="repbox.browser.navigate.project",
        json_body={"url": f"{start_url}projects/{project_id}", "wait_until": "networkidle", "timeout_ms": 60000},
        timeout=75,
        contact_kind="repbox",
    )
    status, observed, _ = http.request(
        "POST",
        f"{repbox_url}/browser/sessions/{session_id}/observe",
        label="repbox.browser.observe.project",
        json_body={"include_screenshot": True, "include_dom": True, "full_page": False, "max_text_length": 30000, "max_html_length": 50000, "max_elements": 400},
        timeout=60,
        contact_kind="repbox",
    )
    observation = as_dict(as_dict(observed).get("observation"))
    dom = as_dict(observation.get("dom"))
    result["observe"] = {
        "status": status,
        "text_chars": len(str(dom.get("text") or "")),
        "text_sample": str(dom.get("text") or "")[:1500],
        "interactive_count": len(as_list(dom.get("interactive"))),
        "has_screenshot": bool(observation.get("screenshot_base64")),
        "url": as_dict(observation.get("session")).get("url"),
    }
    status, logs, _ = http.request(
        "GET",
        f"{repbox_url}/browser/sessions/{session_id}/logs?limit=200",
        label="repbox.browser.logs",
        timeout=30,
        contact_kind="repbox",
        store_response_sample=True,
    )
    events = as_list(as_dict(logs).get("events"))
    result["browser_logs"] = {
        "status": status,
        "event_count": len(events),
        "error_count": sum(1 for event in events if str(as_dict(event).get("level") or "").lower() == "error"),
        "warning_count": sum(1 for event in events if str(as_dict(event).get("level") or "").lower() == "warning"),
        "errors": [
            {
                "type": as_dict(event).get("type"),
                "message": str(as_dict(event).get("message") or "")[:500],
            }
            for event in events
            if str(as_dict(event).get("level") or "").lower() == "error"
        ][:20],
        "warnings": [
            {
                "type": as_dict(event).get("type"),
                "message": str(as_dict(event).get("message") or "")[:500],
            }
            for event in events
            if str(as_dict(event).get("level") or "").lower() == "warning"
        ][:20],
    }
    http.request(
        "POST",
        f"{repbox_url}/operations/log",
        label="repbox.operations.log_probe_complete",
        json_body={
            "source": "morpheus_live_pipeline_probe",
            "level": "info",
            "message": "Morpheus live pipeline probe completed browser observation",
            "data": {"project_id": project_id},
            "session_id": session_id,
        },
        timeout=15,
        contact_kind="repbox",
    )
    status, _, _ = http.request(
        "DELETE",
        f"{repbox_url}/browser/sessions/{session_id}",
        label="repbox.browser.close_session",
        timeout=30,
        contact_kind="repbox",
    )
    result["closed_session"] = 200 <= status < 300
    return result


def close_repbox_probe_sessions(http: ProbeHTTP, *, repbox_url: str, project_id: str) -> int:
    status, payload, _ = http.request(
        "GET",
        f"{repbox_url}/browser/sessions",
        label="repbox.browser.list_sessions_for_cleanup",
        timeout=30,
        contact_kind="repbox",
    )
    if status >= 400:
        return 0
    closed = 0
    for session in as_list(as_dict(payload).get("sessions")):
        session_dict = as_dict(session)
        name = str(session_dict.get("name") or "")
        session_id = str(session_dict.get("session_id") or "")
        if not session_id or not name.startswith("morpheus-live-probe-"):
            continue
        if project_id not in name:
            continue
        close_status, _, _ = http.request(
            "DELETE",
            f"{repbox_url}/browser/sessions/{session_id}",
            label="repbox.browser.close_stale_probe_session",
            timeout=30,
            contact_kind="repbox",
        )
        if 200 <= close_status < 300:
            closed += 1
    return closed


def supabase_project_ref(url: str) -> str:
    host = urllib.parse.urlsplit(url).netloc
    return host.split(".", 1)[0]


def maybe_query_admin_console(
    http: ProbeHTTP,
    *,
    gateway_url: str,
    token: str,
    project_id: str,
) -> dict[str, Any]:
    result: dict[str, Any] = {"available": False}
    status, teams_payload, _ = http.request(
        "GET",
        f"{gateway_url}/api/team/teams",
        label="gateway.admin_console.teams",
        headers=auth_headers(token),
        timeout=45,
        store_response_sample=True,
    )
    teams = as_list(as_dict(teams_payload).get("teams"))
    if status >= 400 or not teams:
        result["status"] = status
        return result
    result["available"] = True
    result["team_count"] = len(teams)
    team_id = str(as_dict(teams[0]).get("id") or "")
    result["team_id"] = team_id
    if team_id:
        status, costs, _ = http.request(
            "GET",
            f"{gateway_url}/api/team/{team_id}/costs/overview",
            label="gateway.admin_console.costs_overview",
            headers=auth_headers(token),
            timeout=90,
            store_response_sample=True,
        )
        project_costs = [
            row for row in as_list(as_dict(costs).get("project_costs"))
            if as_dict(row).get("project_id") == project_id
        ]
        result["costs_overview_status"] = status
        result["project_cost_rows"] = redact_for_report(project_costs)
        result["mechanical_totals"] = redact_for_report(as_dict(costs).get("mechanical_totals"))
    return result


def write_report(out_dir: Path, run_id: str, report: dict[str, Any]) -> tuple[Path, Path]:
    target_dir = out_dir / run_id
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "report.json"
    md_path = target_dir / "summary.md"
    json_path.write_text(json.dumps(redact_for_report(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown_summary(report), encoding="utf-8")
    return json_path, md_path


def redis_degradation_profile(*, requested: bool = False) -> dict[str, Any]:
    redis_url = str(os.getenv("REDIS_URL") or os.getenv("VALKEY_URL") or "").strip()
    feature_flag = str(os.getenv("MORPHEUSWIRE_FEATURE_REDIS_CONTROL_PLANE") or "").strip()
    configured = bool(redis_url)
    profile = "redis_absent" if requested or not configured else "redis_configured"
    return {
        "profile": profile,
        "requested": bool(requested),
        "redis_configured": configured,
        "feature_flag": feature_flag or None,
        "expected_behavior": (
            "Redis-backed paths must fall back to in-process behavior without failing the live probe."
            if profile == "redis_absent"
            else "Redis-backed paths may be exercised by the deployed service."
        ),
    }


def render_markdown_summary(report: dict[str, Any]) -> str:
    project_id = report.get("project_id") or ""
    phase_results = report.get("phase_results") or {}
    graph = report.get("graph_analysis") or {}
    costs = (report.get("costs") or {}).get("totals") or {}
    assets = report.get("asset_breakdown") or {}
    onboarding = report.get("onboarding_input") or {}
    trace = report.get("trace_coverage") or {}
    trace_events = trace.get("events") or {}
    trace_usage = trace.get("token_usage") or {}
    failures = report.get("failure_points") or graph.get("failure_points") or []
    lines = [
        f"# Live Pipeline Probe: {project_id}",
        "",
        f"- Run id: `{report.get('run_id')}`",
        f"- Target phase: `{report.get('target_phase')}`",
        f"- Redis degradation profile: `{((report.get('degradation_profiles') or {}).get('redis') or {}).get('profile', 'not_recorded')}`",
        f"- Phase results: `{phase_results}`",
        f"- Estimated API cost: `${float(costs.get('estimated_cost_usd') or 0):.6f}`",
        f"- LLM calls/token rows: `{costs.get('token_rows', 0)}`",
        f"- Image generations: `{costs.get('image_generations', 0)}`",
        f"- Video generations: `{costs.get('video_generations', 0)}`",
        f"- Storage media assets: `{assets.get('media_asset_count', 0)}`",
        f"- Storage frame images: `{assets.get('frame_image_count', 0)}`",
        (
            "- Trace coverage: "
            f"`events {trace_events.get('with_trace_context', trace_events.get('with_correlation_id', 0))}/"
            f"{trace_events.get('sampled_rows', 0)} contextualized, usage "
            f"{trace_usage.get('with_trace_context', max(trace_usage.get('with_correlation_id', 0), trace_usage.get('with_run_id', 0)))}/"
            f"{trace_usage.get('sampled_rows', 0)} contextualized`"
        ),
        f"- Onboarding input chars: `{onboarding.get('submitted_description_chars') or onboarding.get('stored_concept_json_chars') or onboarding.get('stored_description_chars') or 0}`",
        "",
        "## Failure Points",
    ]
    if failures:
        lines.extend(f"- `{item}`" for item in failures)
    else:
        lines.append("- None detected by the mechanical probe.")
    render = graph.get("rendering_breakdown") or {}
    refs = (graph.get("frame_reference_breakdown") or {}).get("aggregate") or {}
    lines.extend(
        [
            "",
            "## Rendering",
            f"- Graph frames: `{render.get('graph_frame_count', 0)}`",
            f"- Composed images ready: `{render.get('composed_image_ready_count', 0)}`",
            f"- Storage-composed images ready: `{render.get('storage_composed_image_ready_count', 0)}`",
            f"- Supabase frame image assets: `{assets.get('frame_image_count', 0)}`",
            f"- Frames with prompt JSON: `{refs.get('frames_with_prompt_json', 0)}`",
            f"- Missing reference images on disk: `{refs.get('reference_images_missing_on_disk', 0)}`",
            "",
            "## Contacts",
            f"- API contacts: `{len((report.get('contacts') or {}).get('api') or [])}`",
            f"- Supabase contacts: `{len((report.get('contacts') or {}).get('supabase') or [])}`",
            f"- Graph contacts: `{len((report.get('contacts') or {}).get('graph') or [])}`",
            f"- REP-Box contacts: `{len((report.get('contacts') or {}).get('repbox') or [])}`",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a live Morpheus pipeline probe with redacted mechanical reporting.")
    parser.add_argument("--env-file", type=Path, default=None)
    parser.add_argument("--gateway-url", default="http://127.0.0.1:3000")
    parser.add_argument("--sidecar-url", default="http://127.0.0.1:8000")
    parser.add_argument("--studio-url", default="http://127.0.0.1:5173")
    parser.add_argument("--repbox-url", default="http://127.0.0.1:8010")
    parser.add_argument("--projects-root", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path(".test-artifacts/live_pipeline_probe"))
    parser.add_argument("--run-id", default=now_id())
    parser.add_argument("--project-name", default="")
    parser.add_argument("--existing-project-id", default="")
    parser.add_argument("--analyze-only", action="store_true", help="Skip phase driving and report on an existing project state.")
    # Default: Orchid story + creative frameBudget=auto + test stop after 12
    # composed frames (MORPHEUSWIRE_TEST_MAX_FRAMES). Override with flags/env.
    parser.add_argument(
        "--seed-file",
        type=Path,
        default=None,
        help="Story markdown to use as source (default: STORY_DOCUMENT / orchid fixture).",
    )
    parser.add_argument(
        "--frame-budget",
        default="auto",
        help="Creative frameBudget: 'auto' (default, story-driven density) or a positive int hard count.",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=12,
        help=(
            "Test/harness generation stop (default 12). Sets MORPHEUSWIRE_TEST_MAX_FRAMES "
            "and onboarding testMaxFrames. Does not force Stage 1 to author exactly N frames."
        ),
    )
    parser.add_argument(
        "--target-phase",
        type=int,
        choices=[1, 3, 4, 5],
        default=5,
        help="Drive pipeline through this phase (default 5 = composed frames).",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=7200,
        help="Overall wall-clock budget for phase waits (default 2h).",
    )
    parser.add_argument("--poll-interval", type=float, default=10.0)
    parser.add_argument("--skip-repbox", action="store_true")
    parser.add_argument("--cleanup", action="store_true")
    parser.add_argument(
        "--creativity-level",
        default="balanced",
        choices=["strict", "balanced", "creative", "unbounded"],
        help="Onboarding creative freedom tier (default balanced).",
    )
    parser.add_argument(
        "--redis-absent-degradation",
        action="store_true",
        help="Record a Redis-absent degradation profile for hybrid-path validation.",
    )
    args = parser.parse_args(argv)

    contacts = ContactLog()
    http = ProbeHTTP(contacts)
    # Normalize frame budget: "auto" or int
    raw_budget = str(args.frame_budget).strip().lower()
    if raw_budget in {"", "auto"}:
        frame_budget_value: int | str = "auto"
    else:
        try:
            frame_budget_value = int(raw_budget)
        except ValueError as exc:
            raise SystemExit(f"Invalid --frame-budget {args.frame_budget!r}") from exc
        if frame_budget_value <= 0:
            raise SystemExit("--frame-budget must be positive or 'auto'")
    max_frames = int(args.max_frames) if args.max_frames and int(args.max_frames) > 0 else None
    if max_frames is not None:
        os.environ["MORPHEUSWIRE_TEST_MAX_FRAMES"] = str(max_frames)

    report: dict[str, Any] = {
        "run_id": args.run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "target_phase": args.target_phase,
        "frame_budget": frame_budget_value,
        "max_frames": max_frames,
        "degradation_profiles": {
            "redis": redis_degradation_profile(requested=args.redis_absent_degradation),
        },
        "failure_points": [],
    }
    if args.redis_absent_degradation and report["degradation_profiles"]["redis"]["redis_configured"]:
        report["failure_points"].append("redis_absent_degradation_requested_but_redis_url_present")
    project_id = ""
    token = ""
    seed_description: str | None = None
    try:
        loaded_env = load_probe_env(args.env_file)
        env = require_env(
            [
                "SUPABASE_URL",
                "SUPABASE_ANON_KEY",
                "SUPABASE_SERVICE_ROLE_KEY",
                "TEST_ACCOUNT_USER",
                "TEST_USER_PASSWORD",
            ]
        )
        gateway_url = normalize_base_url(args.gateway_url)
        sidecar_url = normalize_base_url(args.sidecar_url)

        auth_session = sign_in(http, env)
        token = str(auth_session.get("access_token") or "")
        user = as_dict(auth_session.get("user"))
        owner_user_id = str(user.get("id") or "")
        report["auth"] = {
            "signed_in": True,
            "user_id": owner_user_id,
            "email": user.get("email"),
            "env_file_loaded": bool(loaded_env),
            "env_file_source": "custom" if args.env_file else "repo-defaults",
        }

        http.request("GET", f"{gateway_url}/health", label="gateway.health", timeout=20, store_response_sample=True)
        http.request("GET", f"{gateway_url}/auth/config", label="gateway.auth.config", timeout=20)
        http.request("GET", f"{gateway_url}/auth/bootstrap", label="gateway.auth.bootstrap", headers=auth_headers(token), timeout=45, store_response_sample=True)
        http.request("GET", f"{sidecar_url}/health", label="sidecar.health", timeout=20, store_response_sample=True)

        if args.existing_project_id:
            project_id = args.existing_project_id
            report["project_created"] = False
        else:
            project_name = args.project_name or f"orchid_auto_{args.run_id.lower()}"
            seed_path = Path(args.seed_file).expanduser() if args.seed_file else SMOKE_BASE_STORY_PATH
            seed_description = create_seed_description(
                frame_budget_value,
                story_path=seed_path,
                max_frames=max_frames,
            )
            report["onboarding_input"] = summarize_onboarding_input({}, seed_description)
            report["seed_file"] = str(seed_path) if seed_path else None
            report["smoke_story_resolved"] = str(SMOKE_BASE_STORY_PATH) if SMOKE_BASE_STORY_PATH else None
            create_body: dict[str, Any] = {
                "name": project_name,
                "description": seed_description,
                "creativityLevel": args.creativity_level,
                "frameBudget": frame_budget_value,
                "mediaStyle": "live_clear",
            }
            if max_frames is not None:
                # Bridge may ignore unknown fields; also written to onboarding after create.
                create_body["testMaxFrames"] = max_frames
            status, summary, _ = http.request(
                "POST",
                f"{gateway_url}/bridge/projects",
                label="gateway.bridge.create_project",
                headers=auth_headers(token),
                json_body=create_body,
                timeout=180,
                store_response_sample=True,
            )
            if status >= 400 or not isinstance(summary, dict):
                raise RuntimeError("Project creation failed; see gateway.bridge.create_project contact")
            project_id = project_id_from_summary(summary, project_name)
            report["project_created"] = True
            report["project_summary"] = redact_for_report(summary)

        report["project_id"] = project_id
        http.request(
            "POST",
            f"{gateway_url}/bridge/projects/{project_id}/select",
            label="gateway.bridge.select_project",
            headers=auth_headers(token),
            timeout=120,
            store_response_sample=True,
        )

        if args.projects_root is not None:
            projects_root = args.projects_root
        elif str(os.environ.get("MORPHEUSWIRE_PROJECTS_ROOT") or "").strip():
            projects_root = Path(str(os.environ["MORPHEUSWIRE_PROJECTS_ROOT"]))
        else:
            projects_root = Path(os.environ.get("MORPHEUSWIRE_LOCAL_DATA_DIR", "/data")) / "projects"
        project_dir = find_project_dir(projects_root.expanduser(), owner_user_id, project_id, contacts)
        report["project_dir"] = str(project_dir) if project_dir else None

        # Persist creative auto budget + harness gen stop on disk (bridge may ignore extras).
        if project_dir is not None:
            try:
                onboard_path = project_dir / "source_files" / "onboarding_config.json"
                if onboard_path.is_file():
                    onboard = json.loads(onboard_path.read_text(encoding="utf-8"))
                    if isinstance(onboard, dict):
                        onboard["frameBudget"] = frame_budget_value
                        if max_frames is not None:
                            onboard["testMaxFrames"] = max_frames
                        onboard_path.write_text(
                            json.dumps(onboard, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8",
                        )
                        report["onboarding_patched"] = {
                            "frameBudget": frame_budget_value,
                            "testMaxFrames": max_frames,
                        }
            except Exception as patch_exc:  # noqa: BLE001
                report["onboarding_patch_error"] = str(patch_exc)

        if not args.analyze_only:
            report["phase_results"] = drive_pipeline(
                http,
                gateway_url=gateway_url,
                project_id=project_id,
                token=token,
                project_dir=project_dir,
                target_phase=args.target_phase,
                timeout_seconds=args.timeout_seconds,
                poll_interval=args.poll_interval,
                contacts=contacts,
            )
        else:
            report["phase_results"] = {"existing_project": "analysis_only"}

        supabase_rows = collect_supabase_rows(
            http,
            supabase_url=env["SUPABASE_URL"],
            service_key=env["SUPABASE_SERVICE_ROLE_KEY"],
            project_id=project_id,
        )
        report["supabase_row_counts"] = {table: len(rows) for table, rows in supabase_rows.items()}
        report["costs"] = summarize_costs(supabase_rows)
        report["trace_coverage"] = summarize_trace_coverage(supabase_rows)
        report["asset_breakdown"] = summarize_assets(supabase_rows)
        report["onboarding_input"] = {
            **as_dict(report.get("onboarding_input")),
            **summarize_onboarding_input(supabase_rows, seed_description),
        }
        report["supabase_samples"] = redact_for_report({table: rows[:10] for table, rows in supabase_rows.items()})

        report["admin_console"] = maybe_query_admin_console(
            http,
            gateway_url=gateway_url,
            token=token,
            project_id=project_id,
        )

        storage_asset_paths = {
            str(row.get("logical_path") or "")
            for row in supabase_rows.get("morpheuswire_project_assets", [])
            if str(row.get("logical_path") or "")
        }
        report["graph_analysis"] = analyze_project_graph(project_dir, contacts, storage_asset_paths)
        if not args.skip_repbox:
            report["repbox"] = run_repbox_probe(
                http,
                repbox_url=args.repbox_url,
                studio_url=args.studio_url,
                supabase_url=env["SUPABASE_URL"],
                auth_session=auth_session,
                project_id=project_id,
            )
        else:
            report["repbox"] = {"enabled": False, "skipped": True}

        report["failure_points"] = list(report.get("graph_analysis", {}).get("failure_points") or [])
        report["failure_points"].extend(derive_observability_failures(report))
        if any(str(value).startswith("timeout") or value == "blocked" for value in (report.get("phase_results") or {}).values()):
            report["failure_points"].append("pipeline_phase_timeout_or_blocked")
        report["failure_points"] = list(dict.fromkeys(report["failure_points"]))

        if args.cleanup and report.get("project_created") and project_id:
            http.request(
                "DELETE",
                f"{gateway_url}/bridge/projects/{project_id}",
                label="gateway.bridge.delete_project.cleanup",
                headers=auth_headers(token),
                timeout=180,
                store_response_sample=True,
            )

        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        report["contacts"] = {
            "api": contacts.api,
            "supabase": contacts.supabase,
            "repbox": contacts.repbox,
            "graph": contacts.graph,
        }
        json_path, md_path = write_report(args.out_dir, args.run_id, report)
        # Canonical Test_report (HTML/Chromium) for every local pipeline run,
        # written to docs/tests/ (gitignored artifact). Fail-safe: an observability
        # failure must never fail the probe itself.
        try:
            from scripts.generate_test_report import generate_test_report, DEFAULT_TEST_REPORTS_DIR

            report_out = DEFAULT_TEST_REPORTS_DIR / f"Test_report_{project_id or 'probe'}_{args.run_id}.pdf"
            test_report = generate_test_report(
                output=report_out,
                project_dir=Path(project_dir) if project_dir else None,
                project_id=project_id,
                job_key=f"probe:{args.run_id}",
            )
            print(f"[observability] Test_report ({test_report.get('render_engine')}, "
                  f"{test_report.get('frame_count')} frames) -> {report_out}")
        except Exception as exc:  # noqa: bare-except-ok - observability must never break the probe
            print(f"[observability] Test_report skipped: {exc}")
        print(json.dumps({"report_json": str(json_path), "summary_md": str(md_path), "project_id": project_id, "failure_points": report["failure_points"]}, indent=2))
        return 0 if not report["failure_points"] else 2
    except Exception as exc:  # noqa: BLE001 - write partial report for debugging
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["project_id"] = project_id
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        report["contacts"] = {
            "api": contacts.api,
            "supabase": contacts.supabase,
            "repbox": contacts.repbox,
            "graph": contacts.graph,
        }
        json_path, md_path = write_report(args.out_dir, args.run_id, report)
        print(json.dumps({"report_json": str(json_path), "summary_md": str(md_path), "error": report["error"]}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
