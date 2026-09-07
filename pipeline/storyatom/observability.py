"""Harvest Story Atom sandbox usage into Morpheus ensemble observability.

The vendor writes ``story_atom/<project_id>/usage.json`` (format
``storyatom.usage/v3``).  Ensemble agent calls otherwise stay empty for
stages 1 and 3 when Story Atom authors, so the CLI testbed and
``reports/ensemble_run.json`` under-report cost and call counts.

This module is pure I/O against the sandbox + ``reports/agent_outputs/`` â€”
it never imports ``vendors/``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pipeline.project_runtime_config import read_onboarding_config
from pipeline.storyatom.adapter import storyatom_project_id

logger = logging.getLogger(__name__)



@dataclass(frozen=True, slots=True)
class AgentCall:
    """One priced provider call harvested from a Story Atom usage file.

    Lived in the retired ensemble runner until 2026-09-03; the usage harvest is
    its only remaining consumer, so the record lives with the harvester.
    """

    sequence: int
    role: str
    schema: str
    stack_hash: str
    model: str
    attempt: int = 1
    contract_accepted: bool = True
    downstream_validation: str = "not_recorded"
    output_artifact_path: str = ""
    output_sha256: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cached_input_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    provider_reported_cost_usd: float | None = None
    cost_source: str = "unavailable"
    response_id: str = ""

def usage_path(project_dir: Path | str, *, project_id: str | None = None) -> Path:
    root = Path(project_dir).resolve()
    pid = project_id or storyatom_project_id(root, read_onboarding_config(root))
    return root / "story_atom" / pid / "usage.json"


# xAI's authoritative per-request charge is denominated in USD ticks:
# 10,000,000,000 ticks = $1.00. It already accounts for discounts, cached
# tokens and server-side tools, which is why it beats any rate-card estimate.
TICKS_PER_USD = 10_000_000_000.0


def _agent_usage_rows(sandbox_dir: Path) -> list[dict[str, Any]]:
    """Per-agent usage rows, mapped onto the aggregate's call shape.

    Story Atom writes one ``agents/<wave>/<agent>/main.usage.json`` per call
    carrying the provider's exact charge, and separately writes an aggregate
    ``usage.json``. When a run ends without that aggregate being rolled up, the
    aggregate is present but empty -- and because billing reads the aggregate,
    a run with real provider charges settles at zero and the spend is absorbed.
    Observed live: 36 calls, 676,600 tokens, $0.53 of xAI charges, 0 credits
    billed. These files are the same data before the rollup, so they are the
    honest fallback.
    """
    agents_root = sandbox_dir / "agents"
    if not agents_root.is_dir():
        return []

    rows: list[dict[str, Any]] = []
    for path in sorted(agents_root.rglob("*.usage.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        raw = payload.get("raw") if isinstance(payload.get("raw"), dict) else {}
        prompt_details = raw.get("prompt_tokens_details") or {}
        completion_details = raw.get("completion_tokens_details") or {}

        input_tokens = int(payload.get("input_tokens") or raw.get("prompt_tokens") or 0)
        output_tokens = int(payload.get("output_tokens") or raw.get("completion_tokens") or 0)

        row: dict[str, Any] = {
            "role": str(payload.get("agent") or path.parent.name),
            "wave": str(payload.get("wave") or ""),
            "provider": str(payload.get("provider") or ""),
            "model": str(payload.get("model") or payload.get("tier") or ""),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": int(raw.get("total_tokens") or (input_tokens + output_tokens)),
            "reasoning_tokens": int(
                completion_details.get("reasoning_tokens") or 0
                if isinstance(completion_details, dict)
                else 0
            ),
            "cached_input_tokens": int(
                prompt_details.get("cached_tokens") or 0
                if isinstance(prompt_details, dict)
                else 0
            ),
            "target": str(payload.get("target") or ""),
            "prefix_hash": str(payload.get("prefix_hash") or ""),
        }

        for key in ("response_id", "request_id", "id"):
            value = payload.get(key) or raw.get(key)
            if value:
                row[key] = str(value)

        ticks = raw.get("cost_in_usd_ticks")
        if ticks is not None:
            try:
                clean_ticks = max(0, int(ticks))
                row["provider_cost_ticks"] = clean_ticks
                row["provider_reported_cost_usd"] = clean_ticks / TICKS_PER_USD
            except (TypeError, ValueError):
                pass
        rows.append(row)
    return rows


def _usage_from_agent_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate reconstructed rows into the storyatom.usage payload shape."""
    costs: list[float] = []
    for row in rows:
        value = row.get("provider_reported_cost_usd")
        if value is None:
            value = row.get("total_cost_usd")
        try:
            costs.append(max(0.0, float(value)))
        except (TypeError, ValueError):
            continue
    total_usd = sum(costs)
    return {
        "format": "storyatom.usage/v4",
        "source": "agent_usage_rollup",
        "calls": rows,
        "totals": {
            "calls": len(rows),
            "input_tokens": sum(int(row.get("input_tokens") or 0) for row in rows),
            "output_tokens": sum(int(row.get("output_tokens") or 0) for row in rows),
            "total_tokens": sum(int(row.get("total_tokens") or 0) for row in rows),
            "total_cost_usd": round(total_usd, 10),
            "invoice_total_usd": round(total_usd, 10),
            "invoice_line_count": len(costs),
            "currency": "USD",
        },
    }


def _usage_call_fingerprint(raw: dict[str, Any]) -> str:
    """Representation-independent fingerprint for one provider call.

    Aggregate and per-agent records describe the same request with different
    cost fields. Cost is excluded so provider ticks can enrich the rate-card
    row without manufacturing a second billable call.
    """
    request_meta = (
        raw.get("request_meta")
        if isinstance(raw.get("request_meta"), dict)
        else {}
    )
    provider = str(raw.get("provider") or "").strip().lower()
    model = str(raw.get("model") or raw.get("tier") or "").strip().lower()
    if "/" in model:
        model_provider, _, model_name = model.partition("/")
        provider = provider or model_provider.strip().lower()
        model = model_name.strip().lower() or model
    fields = {
        "role": str(raw.get("role") or raw.get("agent") or "").strip().lower(),
        "wave": str(raw.get("wave") or request_meta.get("wave") or "").strip(),
        "provider": provider,
        "model": model,
        "input_tokens": int(
            raw.get("input_tokens") or raw.get("prompt_tokens") or 0
        ),
        "output_tokens": int(
            raw.get("output_tokens") or raw.get("completion_tokens") or 0
        ),
        "target": str(
            raw.get("target") or request_meta.get("target") or ""
        ).strip(),
        "prefix_hash": str(
            raw.get("prefix_hash") or request_meta.get("prefix_hash") or ""
        ).strip(),
    }
    encoded = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _usage_call_core_fingerprint(raw: dict[str, Any]) -> str:
    """Fingerprint fields shared by vendor aggregate and per-agent receipts.

    Older Story Atom aggregate rows omit ``target`` and ``prefix_hash`` while
    the durable ``agents/**/main.usage.json`` receipt contains both.  Requiring
    those optional fields made one provider call look like two after a timeout
    checkpoint was hydrated, which in turn made the resumed invocation appear
    to have replayed every completed wave.  This reduced key is used only when
    it selects exactly one remaining receipt, so genuinely repeated calls keep
    their multiplicity and cannot be collapsed accidentally.
    """
    provider = str(raw.get("provider") or "").strip().lower()
    model = str(raw.get("model") or raw.get("tier") or "").strip().lower()
    if "/" in model:
        model_provider, _, model_name = model.partition("/")
        provider = provider or model_provider.strip().lower()
        model = model_name.strip().lower() or model
    fields = {
        "role": str(raw.get("role") or raw.get("agent") or "").strip().lower(),
        "wave": _storyatom_call_wave(raw),
        "provider": provider,
        "model": model,
        "input_tokens": int(raw.get("input_tokens") or raw.get("prompt_tokens") or 0),
        "output_tokens": int(raw.get("output_tokens") or raw.get("completion_tokens") or 0),
    }
    encoded = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _reconcile_usage_calls(
    aggregate_calls: list[dict[str, Any]],
    agent_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Merge exact agent charges into aggregate calls and append unrolled calls."""
    def _external_id(row: dict[str, Any]) -> str:
        return str(
            row.get("response_id") or row.get("request_id") or row.get("id") or ""
        )

    available = list(agent_rows)

    merged: list[dict[str, Any]] = []
    for aggregate in aggregate_calls:
        aggregate_external = _external_id(aggregate)
        match_index: int | None = None
        if aggregate_external:
            match_index = next(
                (
                    index
                    for index, row in enumerate(available)
                    if _external_id(row) == aggregate_external
                ),
                None,
            )
        if match_index is None:
            fingerprint = _usage_call_fingerprint(aggregate)
            match_index = next(
                (
                    index
                    for index, row in enumerate(available)
                    if _usage_call_fingerprint(row) == fingerprint
                    and not (aggregate_external and _external_id(row))
                ),
                None,
            )
        if match_index is None:
            # Story Atom v3 aggregate rows did not carry target/prefix_hash.
            # Fall back to the common provider/token identity only when the
            # match is unambiguous; repeated identical calls remain separate.
            core = _usage_call_core_fingerprint(aggregate)
            core_matches = [
                index
                for index, row in enumerate(available)
                if _usage_call_core_fingerprint(row) == core
                and not (
                    aggregate_external
                    and _external_id(row)
                    and _external_id(row) != aggregate_external
                )
            ]
            if len(core_matches) == 1:
                match_index = core_matches[0]
        agent = available.pop(match_index) if match_index is not None else None
        if agent is None:
            merged.append(dict(aggregate))
            continue
        combined = {**agent, **aggregate}
        for key in ("target", "prefix_hash"):
            if not aggregate.get(key) and agent.get(key):
                combined[key] = agent[key]
        for key in (
            "response_id",
            "request_id",
            "id",
            "provider_cost_ticks",
            "provider_reported_cost_usd",
        ):
            if agent.get(key) is not None:
                combined[key] = agent[key]
        merged.append(combined)

    merged.extend(available)
    return merged, len(available)


def load_usage(
    project_dir: Path | str,
    *,
    project_id: str | None = None,
) -> dict[str, Any] | None:
    path = usage_path(project_dir, project_id=project_id)
    payload: dict[str, Any] | None = None
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            payload = loaded if isinstance(loaded, dict) else None
        except (OSError, UnicodeError, json.JSONDecodeError):
            payload = None

    totals = (
        (payload or {}).get("totals")
        if isinstance((payload or {}).get("totals"), dict)
        else {}
    )
    aggregate_calls = (
        [dict(row) for row in (payload or {}).get("calls", []) if isinstance(row, dict)]
        if isinstance((payload or {}).get("calls"), list)
        else []
    )

    # Always reconcile the aggregate with per-call files. A failed wave can
    # leave a valid older aggregate in place while its new provider call exists
    # only under agents/**.usage.json.
    rows = _agent_usage_rows(path.parent)
    if not rows:
        return payload

    merged_calls, unrolled = _reconcile_usage_calls(aggregate_calls, rows)
    rebuilt = _usage_from_agent_rows(merged_calls)
    if payload:
        rebuilt = {**payload, **rebuilt}
        rebuilt["format"] = str(payload.get("format") or rebuilt["format"])
    rebuilt["source"] = (
        "aggregate_plus_agent_usage" if aggregate_calls else "agent_usage_rollup"
    )
    if unrolled or not aggregate_calls:
        logger.warning(
            "storyatom_usage_reconciled_from_agent_rows sandbox=%s calls=%d "
            "unrolled=%d cost_usd=%.6f (aggregate usage.json reported %d calls)",
            path.parent,
            len(merged_calls),
            unrolled,
            float(rebuilt["totals"]["total_cost_usd"]),
            int(totals.get("calls") or 0),
        )
    return rebuilt


def _atomic_write_usage(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def persist_reconciled_usage_at(
    sandbox_dir: Path | str,
    *,
    project_id: str | None = None,
) -> dict[str, Any] | None:
    """Write the in-memory agent-row rollup back to ``usage.json``.

    ``load_usage`` must stay read-only while Story Atom is alive: the vendor
    ``append_usage`` path would duplicate those rows on a clean exit. After a
    SIGKILL / timeout the vendor never rolls up, so Wire has to persist.
    """
    del project_id
    root = Path(sandbox_dir)
    path = root / "usage.json"
    payload: dict[str, Any] | None = None
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            payload = loaded if isinstance(loaded, dict) else None
        except (OSError, UnicodeError, json.JSONDecodeError):
            payload = None
    rows = _agent_usage_rows(root)
    if not rows:
        return payload
    aggregate_calls = (
        [dict(row) for row in (payload or {}).get("calls", []) if isinstance(row, dict)]
        if isinstance((payload or {}).get("calls"), list)
        else []
    )
    merged_calls, unrolled = _reconcile_usage_calls(aggregate_calls, rows)
    rebuilt = _usage_from_agent_rows(merged_calls)
    if payload:
        rebuilt = {**payload, **rebuilt}
        rebuilt["format"] = str(payload.get("format") or rebuilt["format"])
    rebuilt["source"] = (
        "aggregate_plus_agent_usage" if aggregate_calls else "agent_usage_rollup"
    )
    disk_calls = int(
        ((payload or {}).get("totals") or {}).get("calls") or 0
    ) if isinstance((payload or {}).get("totals"), dict) else 0
    if unrolled or disk_calls != len(merged_calls):
        _atomic_write_usage(path, rebuilt)
        logger.info(
            "storyatom_usage_persisted_from_agent_rows sandbox=%s calls=%d "
            "unrolled=%d cost_usd=%.6f (aggregate usage.json reported %d calls)",
            root,
            len(merged_calls),
            unrolled,
            float(rebuilt["totals"]["total_cost_usd"]),
            disk_calls,
        )
    return rebuilt


def persist_reconciled_usage(
    project_dir: Path | str,
    *,
    project_id: str | None = None,
) -> dict[str, Any] | None:
    """Persist the reconciled rollup for a Morpheus project directory."""
    return persist_reconciled_usage_at(
        usage_path(project_dir, project_id=project_id).parent,
        project_id=project_id,
    )


def persist_storyatom_failure_artifacts(
    project_dir: Path | str,
    *,
    error: str,
) -> dict[str, Any]:
    """Durable Story Atom status + usage after the worker records a fail."""
    from pipeline.storyatom.adapter import mark_sandbox_status_terminal

    root = Path(project_dir).resolve()
    usage = persist_reconciled_usage(root)
    sandbox = usage_path(root).parent
    status: dict[str, Any] = {}
    if sandbox.is_dir():
        status = mark_sandbox_status_terminal(sandbox, error=error)
    return {"usage": usage, "status": status}


def _safe_slug(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(value or "").strip()).strip("._-")
    return (cleaned or "call")[:80].lower()


def _role_and_schema(raw_role: str) -> tuple[str, str]:
    role = str(raw_role or "storyatom").strip() or "storyatom"
    head = role.split(":", 1)[0].strip().lower()
    mapping = {
        "world": ("world", "storyatom.world"),
        "story": ("story", "storyatom.story"),
        "cast_enrich": ("cast", "storyatom.cast_enrich"),
        "loc_enrich": ("location", "storyatom.location_enrich"),
        "prop_enrich": ("prop", "storyatom.prop_enrich"),
        "scene": ("scene", "storyatom.scenes"),
        "beat": ("beat", "storyatom.beats"),
        "frame": ("frame", "storyatom.frames"),
    }
    if head in mapping:
        return mapping[head]
    if head.startswith("cast"):
        return "cast", "storyatom.cast_enrich"
    if head.startswith("loc"):
        return "location", "storyatom.location_enrich"
    if head.startswith("prop"):
        return "prop", "storyatom.prop_enrich"
    return "storyatom", f"storyatom.{_safe_slug(head)}"


def call_to_agent_call(
    raw: dict[str, Any],
    *,
    sequence: int,
    stage: str,
    index: int,
    identity: str | None = None,
) -> Any:
    """Map one storyatom.usage/v3 call row to an ensemble :class:`AgentCall`."""


    raw_role = str(raw.get("role") or f"storyatom_{index}")
    role, schema = _role_and_schema(raw_role)
    model = str(raw.get("model") or "storyatom")
    provider = str(raw.get("provider") or "")
    input_tokens = int(raw.get("input_tokens") or 0)
    output_tokens = int(raw.get("output_tokens") or 0)
    reasoning_tokens = int(raw.get("reasoning_tokens") or 0)
    cached = int(raw.get("cache_hit_tokens") or raw.get("cached_input_tokens") or 0)
    total_tokens = int(raw.get("total_tokens") or (input_tokens + output_tokens))
    cost = float(raw.get("total_cost_usd") or 0.0)
    # Story Atom rates are list-price estimates unless a provider reports a charge.
    provider_reported: float | None = None
    if raw.get("provider_reported_cost_usd") is not None:
        try:
            provider_reported = float(raw["provider_reported_cost_usd"])
        except (TypeError, ValueError):
            provider_reported = None
    if provider_reported is not None:
        cost_source = "provider_reported"
        estimated = 0.0
    elif cost > 0:
        cost_source = "rate_card_estimate"
        estimated = cost
    else:
        cost_source = "unavailable"
        estimated = 0.0
    response_id = str(
        raw.get("response_id")
        or raw.get("request_id")
        or raw.get("id")
        or f"storyatom-{stage}-{index:03d}"
    )
    # Native Story Atom stages run in short-lived processes whose local call
    # sequence starts at one each time.  A sequence-only filename therefore
    # lets a retry overwrite (or be mistaken for) an earlier attempt.  Bind
    # the durable envelope to the provider-call identity so failed-attempt
    # settlement can never match a new call to an old uploaded envelope.
    artifact_identity = str(identity or response_id).strip()
    identity_suffix = hashlib.sha256(artifact_identity.encode("utf-8")).hexdigest()[
        :16
    ]
    artifact = (
        f"reports/agent_outputs/storyatom_{stage}_{sequence:03d}_"
        f"{_safe_slug(raw_role)}_{identity_suffix}.json"
    )
    stack_material = {
        "engine": "storyatom",
        "stage": stage,
        "role": raw_role,
        "provider": provider,
        "model": model,
    }
    stack_hash = hashlib.sha256(
        json.dumps(stack_material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return AgentCall(
        sequence=sequence,
        role=role,
        schema=schema,
        stack_hash=stack_hash,
        model=model if not provider else f"{provider}/{model}",
        attempt=1,
        contract_accepted=True,
        downstream_validation="storyatom_ingested",
        output_artifact_path=artifact,
        output_sha256=hashlib.sha256(
            json.dumps(raw, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest(),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        reasoning_tokens=reasoning_tokens,
        cached_input_tokens=cached,
        total_tokens=total_tokens,
        estimated_cost_usd=estimated,
        provider_reported_cost_usd=provider_reported,
        cost_source=cost_source,
        response_id=response_id,
    )


def write_agent_output_envelope(
    project_dir: Path | str,
    call: Any,
    *,
    raw_call: dict[str, Any],
    stage: str,
    usage_rel: str,
) -> Path:
    """Persist a content-free metrics envelope under ``reports/agent_outputs/``."""

    root = Path(project_dir).resolve()
    target = root / call.output_artifact_path
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schemaVersion": 1,
        "source": "storyatom",
        "stage": stage,
        "usageSource": usage_rel,
        "call": asdict(call),
        "promptModules": [
            {
                "path": f"vendors/story_atom/agent_prompts/agents/{call.role}",
                "sha256": call.stack_hash,
            }
        ],
        "validation": {
            "schema": call.schema,
            "contractAccepted": call.contract_accepted,
            "downstream": {"status": call.downstream_validation},
            "exactSourceEvidenceChecked": False,
            "note": "Story Atom authored this call in a subprocess; metrics harvested from usage.json",
        },
        "outputRetention": "content_free_metrics",
        "outputMetrics": {
            "sha256": call.output_sha256,
            "serializedBytes": len(
                json.dumps(raw_call, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
            ),
            "topLevelKeys": sorted(str(k) for k in raw_call.keys()),
            "provider": str(raw_call.get("provider") or ""),
            "vendorRole": str(raw_call.get("role") or ""),
        },
    }
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def _split_provider_model(raw: dict[str, Any]) -> tuple[str, str]:
    """Story Atom writes model as ``xai/grok-4.3``; billing wants them apart."""
    model = str(raw.get("model") or "").strip()
    provider = str(raw.get("provider") or "").strip().lower()
    if "/" in model:
        prefix, _, suffix = model.partition("/")
        provider = provider or prefix.strip().lower()
        model = suffix.strip() or model
    return (provider or "xai"), model


def usage_call_identity(raw: dict[str, Any], index: int) -> str:
    """Stable key base for one call; ``index`` preserves the public API."""
    external = raw.get("response_id") or raw.get("request_id") or raw.get("id")
    if external:
        return str(external)
    return f"storyatom:{_usage_call_fingerprint(raw)}"


def _usage_call_identities_for_calls(calls: list[Any]) -> list[str]:
    """Identity list that preserves duplicate-call multiplicity across ordering."""
    occurrences: dict[str, int] = {}
    identities: list[str] = []
    for index, raw in enumerate(calls):
        if not isinstance(raw, dict):
            identities.append("")
            continue
        base = usage_call_identity(raw, index)
        external = raw.get("response_id") or raw.get("request_id") or raw.get("id")
        if external:
            identities.append(base)
            continue
        occurrences[base] = occurrences.get(base, 0) + 1
        identities.append(f"{base}:occurrence:{occurrences[base]}")
    return identities


def usage_call_identities(
    project_dir: Path | str,
    *,
    project_id: str | None = None,
) -> set[str]:
    """Identity snapshot used to bill only calls made by this invocation.

    ``usage.json`` is cumulative across Story Atom waves. A short-lived native
    CLI process snapshots it before running, then harvests only the delta after
    the vendor exits. This prevents stage 3 from billing stage 1 again without
    needing local persistent state.
    """
    usage = load_usage(project_dir, project_id=project_id)
    calls = usage.get("calls") if isinstance(usage, dict) else None
    if not isinstance(calls, list):
        return set()
    return {identity for identity in _usage_call_identities_for_calls(calls) if identity}


def _storyatom_call_wave(raw: dict[str, Any]) -> str:
    request_meta = raw.get("request_meta")
    if not isinstance(request_meta, dict):
        request_meta = {}
    return str(raw.get("wave") or request_meta.get("wave") or "")


def _record_storyatom_billing_row(
    raw: dict[str, Any],
    *,
    identity: str,
    stage: str,
    project_id: str | None = None,
    output_asset_path: str | None = None,
) -> None:
    """Emit one morpheuswire_token_usage row for a harvested Story Atom call.

    Story Atom keeps its own complete, per-call, rate-card-priced accounting in
    ``story_atom/<pid>/usage.json`` -- and it stopped there. Nothing bridged it
    into the billing tables, so every outline was free: a live 4-beat comic
    outline measured 12 xai/grok-4.3 calls, 77,704 tokens and $0.039746 across
    36 invoice lines, while the wallet and admin console both read $0.

    Called once per NEWLY harvested call. Rows already in
    ``already_response_ids`` never reach here, so a resumed run cannot bill the
    same call twice.
    """
    try:
        from core.usage_tracking import record_token_usage_sync
    except Exception:  # noqa: BLE001 - billing is advisory, never break a harvest
        return

    provider, model = _split_provider_model(raw)
    if not model:
        return

    provider_ticks: int | None = None
    for key in ("provider_cost_ticks", "cost_in_usd_ticks"):
        if raw.get(key) is None:
            continue
        try:
            provider_ticks = max(0, int(raw[key]))
        except (TypeError, ValueError):
            continue
        break
    provider_reported: float | None = None
    if raw.get("provider_reported_cost_usd") is not None:
        try:
            provider_reported = max(0.0, float(raw["provider_reported_cost_usd"]))
        except (TypeError, ValueError):
            pass
    if provider_reported is None and provider_ticks is not None:
        provider_reported = provider_ticks / TICKS_PER_USD
    # Story Atom's own estimate is kept as metadata only. Morpheus re-prices
    # every harvested row from its rate card (estimated_cost_usd=None below):
    # the vendor's calculator has no OpenAI table and reported gpt-5.6-sol
    # calls at $0.00 with a "no rate table" note, and it prices every Grok
    # call at the env-configured model's rate whatever model actually
    # answered (2026-09-04 Production Audit, M-2 / M-3). A 0.0 estimate was
    # indistinguishable from a priced row, so the unpriced warning never fired.
    vendor_estimate: float | None = None
    if raw.get("total_cost_usd") is not None:
        try:
            vendor_estimate = max(0.0, float(raw["total_cost_usd"]))
        except (TypeError, ValueError):
            vendor_estimate = None
    vendor_pricing_note = str(raw.get("pricing_note") or "").strip() or None

    def _int(key: str, *alts: str) -> int:
        for candidate in (key, *alts):
            try:
                value = int(raw.get(candidate) or 0)
            except (TypeError, ValueError):
                continue
            if value:
                return value
        return 0

    provider_usage = raw.get("usage_raw") or (raw.get("provider_usage") or {}).get("raw") or {}
    details = provider_usage.get("prompt_tokens_details") or provider_usage.get("input_tokens_details") or {}
    cache_writes = int(raw.get("cache_write_tokens") or details.get("cache_write_tokens") or 0)
    try:
        record_token_usage_sync(
            provider=provider,
            model=model,
            request_kind="chat",
            input_tokens=_int("input_tokens"),
            output_tokens=_int("output_tokens"),
            reasoning_tokens=_int("reasoning_tokens"),
            cached_input_tokens=_int("cache_hit_tokens", "cached_input_tokens"),
            cache_write_tokens=cache_writes,
            project_id=str(project_id or "").strip() or None,
            request_id=identity,
            # None: Morpheus prices the row from its own rate card (M-2/M-3).
            estimated_cost_usd=None,
            provider_reported_cost_usd=provider_reported,
            provider_cost_ticks=provider_ticks,
            metadata={
                "source": "storyatom_harvest",
                "stage": stage,
                "role": str(raw.get("role") or ""),
                "wave": _storyatom_call_wave(raw),
                "story_atom_estimate_usd": vendor_estimate,
                "story_atom_pricing_note": vendor_pricing_note,
                # Failed-attempt settlement charges only provider calls whose
                # outputs survived in durable Storage.  Story Atom's harvested
                # call produces this content-free metrics envelope; without the
                # path the durable-output matcher cannot connect the call to
                # the uploaded artifact and refunds real provider spend.
                "output_asset_path": str(output_asset_path or "").strip(),
            },
        )
    except Exception:  # noqa: BLE001 - never fail the pipeline on cost tracking
        return


def harvest_storyatom_usage(
    project_dir: Path | str,
    *,
    stage: str,
    next_sequence: int,
    project_id: str | None = None,
    already_response_ids: set[str] | None = None,
    allowed_waves: set[str] | tuple[str, ...] | list[str] | None = None,
) -> tuple[list[Any], dict[str, Any]]:
    """Ingest new Story Atom usage rows into ensemble call envelopes.

    Returns ``(new_calls, summary)``.  Rows already present in
    ``already_response_ids`` (or matching existing response_ids) are skipped so
    resume runs do not double-count.
    """


    root = Path(project_dir).resolve()
    usage = load_usage(root, project_id=project_id)
    summary: dict[str, Any] = {
        "harvested": 0,
        "skipped": 0,
        "usagePath": "",
        "totals": {},
        "stage": stage,
        "frontierViolations": [],
    }
    if usage is None:
        summary["status"] = "missing"
        return [], summary

    pid = project_id or storyatom_project_id(root, read_onboarding_config(root))
    usage_rel = f"story_atom/{pid}/usage.json"
    summary["usagePath"] = usage_rel
    summary["totals"] = usage.get("totals") if isinstance(usage.get("totals"), dict) else {}
    summary["format"] = str(usage.get("format") or "")
    summary["status"] = "ok"

    seen = set(already_response_ids or ())
    calls_out: list[Any] = []
    pending_billing: list[tuple[dict[str, Any], str, Any]] = []
    raw_calls = usage.get("calls") if isinstance(usage.get("calls"), list) else []
    identities = _usage_call_identities_for_calls(raw_calls)
    sequence = int(next_sequence)
    allowed = (
        {str(wave) for wave in allowed_waves}
        if allowed_waves is not None
        else None
    )
    for index, raw in enumerate(raw_calls):
        if not isinstance(raw, dict):
            summary["skipped"] += 1
            continue
        # Stable identity for de-dupe across repeated stage 1/3/4 harvests.
        identity = identities[index]
        if identity in seen:
            summary["skipped"] += 1
            continue
        seen.add(identity)
        sequence += 1
        call = call_to_agent_call(
            raw,
            sequence=sequence,
            stage=stage,
            index=index,
            identity=identity,
        )
        # Force response_id to identity so resume de-dupe works even when vendor
        # omits ids.
        call = AgentCall(**{**asdict(call), "response_id": identity})
        write_agent_output_envelope(
            root, call, raw_call=raw, stage=stage, usage_rel=usage_rel
        )
        calls_out.append(call)
        summary["harvested"] += 1
        wave = _storyatom_call_wave(raw)
        if allowed is not None and wave not in allowed:
            # The provider call remains in operational observability, but it is
            # not eligible for wallet settlement. A checkpointed retry may not
            # charge work from behind its durable semantic frontier.
            summary["frontierViolations"].append(
                {"identity": identity, "wave": wave, "role": str(raw.get("role") or "")}
            )
        else:
            pending_billing.append((raw, identity, call))

    # Settlement is all-or-nothing for an invocation. A mixed usage delta must
    # not charge its authorized rows and then fail the gate on a replayed row.
    if not summary["frontierViolations"]:
        for raw, identity, call in pending_billing:
            _record_storyatom_billing_row(
                raw,
                identity=identity,
                stage=stage,
                project_id=root.name,
                output_asset_path=call.output_artifact_path,
            )

    # Copy usage snapshot into reports for testbed field inventory.
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    snapshot = reports / f"storyatom_usage_{stage}.json"
    snapshot.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "stage": stage,
                "source": usage_rel,
                "format": summary.get("format"),
                "totals": summary.get("totals"),
                "harvestedCalls": summary["harvested"],
                "skippedCalls": summary["skipped"],
                "calls": [
                    {
                        "sequence": item.sequence,
                        "role": item.role,
                        "schema": item.schema,
                        "model": item.model,
                        "total_tokens": item.total_tokens,
                        "estimated_cost_usd": item.estimated_cost_usd,
                        "provider_reported_cost_usd": item.provider_reported_cost_usd,
                        "cost_source": item.cost_source,
                        "response_id": item.response_id,
                        "output_artifact_path": item.output_artifact_path,
                    }
                    for item in calls_out
                ],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    summary["snapshotPath"] = snapshot.relative_to(root).as_posix()
    return calls_out, summary


def attach_harvest_to_pipeline(
    pipeline: Any,
    *,
    stage: str,
) -> dict[str, Any]:
    """Append harvested Story Atom calls onto an :class:`EnsemblePipeline`."""

    existing_ids = {str(item.response_id) for item in getattr(pipeline, "agent_calls", []) if item.response_id}
    next_seq = int(getattr(pipeline, "_call_sequence", 0) or 0)
    if getattr(pipeline, "agent_calls", None):
        next_seq = max(next_seq, max(item.sequence for item in pipeline.agent_calls))
    new_calls, summary = harvest_storyatom_usage(
        pipeline.project_dir,
        stage=stage,
        next_sequence=next_seq,
        already_response_ids=existing_ids,
    )
    if new_calls:
        pipeline.agent_calls.extend(new_calls)
        pipeline._call_sequence = max(item.sequence for item in pipeline.agent_calls)
    # Stash last harvest for the ensemble report.
    harvests = getattr(pipeline, "_storyatom_harvests", None)
    if not isinstance(harvests, list):
        harvests = []
        pipeline._storyatom_harvests = harvests
    harvests.append(summary)
    return summary


__all__ = [
    "attach_harvest_to_pipeline",
    "call_to_agent_call",
    "harvest_storyatom_usage",
    "load_usage",
    "persist_reconciled_usage",
    "persist_reconciled_usage_at",
    "persist_storyatom_failure_artifacts",
    "usage_call_identities",
    "usage_call_identity",
    "usage_path",
    "write_agent_output_envelope",
]
