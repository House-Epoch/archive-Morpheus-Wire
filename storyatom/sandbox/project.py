"""Project sandbox: disk isolation for intake, agents, graph, wiki."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storyatom.sandbox import paths as P


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-").lower()
    return s[:64] or "project"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SandboxError(RuntimeError):
    pass


class SandboxProject:
    """A single job workspace rooted under sandboxes/<id>/."""

    def __init__(self, root: Path, project_id: str):
        self.root = root.resolve()
        self.project_id = project_id
        self._ensure_layout()

    @classmethod
    def create(
        cls,
        sandbox_root: Path,
        name: str,
        *,
        creative_freedom: str = "balanced",
        scope: str = "full-feature",
        project_mode: str = "extraction",
        target_length: dict[str, Any] | None = None,
        density: str = "standard",
        advanced: dict[str, Any] | None = None,
        ordered_phases: list[str] | None = None,
        project_id: str | None = None,
    ) -> "SandboxProject":
        sandbox_root = sandbox_root.resolve()
        sandbox_root.mkdir(parents=True, exist_ok=True)
        pid = project_id or f"{_slug(name)}-{uuid.uuid4().hex[:10]}"
        root = sandbox_root / pid
        if root.exists():
            raise SandboxError(f"Project already exists: {pid}")
        root.mkdir(parents=True)
        proj = cls(root, pid)
        from storyatom.v12.contracts import compile_project_contract

        advanced = dict(advanced or {})
        scope_input = dict(advanced.get("scope") or {})
        scope_input.setdefault("deliverable", scope)
        scope_input.setdefault("story_density", density)
        if target_length is not None:
            scope_input["target_length"] = target_length
        contract = compile_project_contract(
            pid,
            project_mode=project_mode,
            creative_freedom=creative_freedom,
            creative_overrides=advanced.get("creative_overrides"),
            mandatory_anchor_ids=advanced.get("mandatory_anchor_ids"),
            locks=advanced.get("locks"),
            scope=scope_input,
        )
        proj.write_json("graph/project_contract.json", contract)
        proj.write_json("graph/scope_plan.json", contract["scope_plan"])
        proj.write_json("graph/budget_ledger.json", contract["budget_ledger"])
        proj.write_json(
            P.STATUS,
            {
                "project_id": pid,
                "name": name,
                "status": "created",
                "phase": "intake",
                "progress_pct": 0,
                "creative_freedom": creative_freedom,
                "scope": scope,
                "project_mode": project_mode,
                "project_contract_hash": contract["contract_hash"],
                "compiled_contract_summary": {
                    "project_mode": project_mode,
                    "creative_policy": {
                        "preset": contract["creative_policy"]["preset"],
                        "customized": contract["creative_policy"]["customized"],
                    },
                    "scope": {
                        "narrative_span": contract["scope_contract"]["narrative_span"],
                        "deliverable": contract["scope_contract"]["deliverable"],
                        "medium": contract["scope_contract"]["medium"],
                        "target_length": contract["scope_contract"]["target_length"],
                    },
                    # Structural planning units only. Dollar cost is LLM usage only
                    # (see usage_summary / usage.json after provider calls).
                    "planning_nodes": contract["scope_contract"]["generation_budget"]["nodes"],
                    "frame_allocation": (contract.get("budget_ledger") or {}).get("allocations", {}).get("frame", {}).get("allocated"),
                    "cost_model": "llm_usage_only",
                },
                "ordered_phases": ordered_phases or ["world", "story", "enrich", "scenes", "beats", "frames", "package"],
                "created_at": _now(),
                "updated_at": _now(),
                "error": None,
            },
        )
        proj.write_json(
            P.USAGE,
            {
                "format": "storyatom.usage/v4",
                "calls": [],
                "totals": {
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "input_cost_usd": 0.0,
                    "output_cost_usd": 0.0,
                    "total_cost_usd": 0.0,
                    "invoice_total_usd": 0.0,
                    "invoice_line_count": 0,
                    "currency": "USD",
                },
                "by_provider": {},
                "by_model": {},
                "by_role": {},
                "invoice": {
                    "currency": "USD",
                    "line_count": 0,
                    "grand_total_usd": 0.0,
                    "lines": [],
                    "by_sku": {},
                    "sku_totals": [],
                    "by_category": {},
                },
            },
        )
        return proj

    @classmethod
    def open(cls, sandbox_root: Path, project_id: str) -> "SandboxProject":
        root = (sandbox_root.resolve() / project_id).resolve()
        if not root.is_dir():
            # allow name prefix match (latest)
            matches = sorted(sandbox_root.glob(f"{project_id}*"), key=lambda p: p.stat().st_mtime, reverse=True)
            if len(matches) == 1 or (matches and matches[0].name == project_id):
                root = matches[0].resolve()
                project_id = root.name
            elif matches:
                root = matches[0].resolve()
                project_id = root.name
            else:
                raise SandboxError(f"Project not found: {project_id}")
        if not str(root).startswith(str(sandbox_root.resolve())):
            raise SandboxError("Sandbox path escape rejected")
        proj = cls(root, project_id)
        proj.ensure_contract_defaults()
        return proj

    def ensure_contract_defaults(self) -> dict[str, Any]:
        """Backfill compiled_contract_summary and contract files for legacy sandboxes.

        Must run before any caller indexes status['compiled_contract_summary'].
        """
        status: dict[str, Any] = {}
        if self.exists(P.STATUS):
            try:
                status = self.read_json(P.STATUS)
            except Exception:
                status = {}
        summary = status.get("compiled_contract_summary")
        contract: dict[str, Any] | None = None
        if self.exists("graph/project_contract.json"):
            try:
                contract = self.read_json("graph/project_contract.json")
            except Exception:
                contract = None
        if not isinstance(summary, dict) or not summary:
            if isinstance(contract, dict):
                summary = {
                    "project_mode": contract.get("project_mode") or status.get("project_mode") or "extraction",
                    "creative_policy": {
                        "preset": (contract.get("creative_policy") or {}).get("preset")
                        or status.get("creative_freedom")
                        or "balanced",
                        "customized": bool((contract.get("creative_policy") or {}).get("customized")),
                    },
                    "scope": {
                        "narrative_span": (contract.get("scope_contract") or {}).get("narrative_span") or "complete_source",
                        "deliverable": (contract.get("scope_contract") or {}).get("deliverable")
                        or status.get("scope")
                        or "feature_film",
                        "medium": (contract.get("scope_contract") or {}).get("medium") or "cinematic_storyboard",
                        "target_length": (contract.get("scope_contract") or {}).get("target_length"),
                    },
                    "planning_nodes": ((contract.get("scope_contract") or {}).get("generation_budget") or {}).get("nodes"),
                    "frame_allocation": ((contract.get("budget_ledger") or {}).get("allocations") or {})
                    .get("frame", {})
                    .get("allocated"),
                    "cost_model": "llm_usage_only",
                }
            else:
                # Minimal defaults so resume never KeyErrors.
                summary = {
                    "project_mode": status.get("project_mode") or "extraction",
                    "creative_policy": {
                        "preset": status.get("creative_freedom") or "balanced",
                        "customized": False,
                    },
                    "scope": {
                        "narrative_span": "complete_source",
                        "deliverable": status.get("scope") or "feature_film",
                        "medium": "cinematic_storyboard",
                        "target_length": None,
                    },
                    "planning_nodes": None,
                    "frame_allocation": None,
                    "cost_model": "llm_usage_only",
                    "legacy_defaults": True,
                }
            status["compiled_contract_summary"] = summary
            if "project_mode" not in status:
                status["project_mode"] = summary["project_mode"]
            self.write_json(P.STATUS, status)
        return summary

    @classmethod
    def list_projects(cls, sandbox_root: Path) -> list[dict[str, Any]]:
        """List sandboxes under root (newest first) for project selection surface."""
        root = sandbox_root.resolve()
        if not root.is_dir():
            return []
        rows: list[dict[str, Any]] = []
        for path in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if not path.is_dir():
                continue
            status_path = path / "status.json"
            if not status_path.is_file():
                continue
            try:
                status = json.loads(status_path.read_text(encoding="utf-8"))
            except Exception:
                status = {"project_id": path.name, "status": "unknown"}
            rows.append(
                {
                    "project_id": path.name,
                    "name": status.get("name") or path.name,
                    "status": status.get("status"),
                    "phase": status.get("phase"),
                    "progress_pct": status.get("progress_pct"),
                    "creative_freedom": status.get("creative_freedom"),
                    "scope": status.get("scope"),
                    "updated_at": status.get("updated_at"),
                    "has_graph": bool((status.get("package_publication") or {}).get("allowed"))
                    and ((path / "graph" / "project_graph.json").is_file()
                    or (path / "graph" / "story_atom.json").is_file()),
                    "has_wiki": bool((status.get("package_publication") or {}).get("allowed"))
                    and (path / "wiki" / "project_wiki.pdf").is_file(),
                }
            )
        return rows

    def _ensure_layout(self) -> None:
        for rel in (
            P.INTAKE_RAW,
            P.SOURCE_ASSETS,
            "agents",
            "graph",
            "wiki",
            *P.PHASE_DIRS.values(),
            f"{P.PHASE_DIRS['enrich']}/cast",
            f"{P.PHASE_DIRS['enrich']}/locations",
            f"{P.PHASE_DIRS['enrich']}/props",
            f"{P.PHASE_DIRS['beats']}/by_scene",
            f"{P.PHASE_DIRS['frames']}/by_event",
        ):
            (self.root / rel).mkdir(parents=True, exist_ok=True)

    def resolve(self, rel: str) -> Path:
        if not P.is_under_sandbox(rel):
            raise SandboxError(f"Illegal path (traversal): {rel}")
        full = (self.root / rel).resolve()
        if not str(full).startswith(str(self.root)):
            raise SandboxError(f"Path escapes sandbox: {rel}")
        return full

    def write_bytes(self, rel: str, data: bytes) -> Path:
        path = self.resolve(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def write_text(self, rel: str, text: str, encoding: str = "utf-8") -> Path:
        path = self.resolve(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding=encoding)
        return path

    def write_json(self, rel: str, obj: Any, *, indent: int = 2) -> Path:
        return self.write_text(rel, json.dumps(obj, indent=indent, ensure_ascii=False) + "\n")

    def read_text(self, rel: str, encoding: str = "utf-8") -> str:
        return self.resolve(rel).read_text(encoding=encoding)

    def read_bytes(self, rel: str) -> bytes:
        return self.resolve(rel).read_bytes()

    def read_json(self, rel: str) -> Any:
        return json.loads(self.read_text(rel))

    def exists(self, rel: str) -> bool:
        try:
            return self.resolve(rel).is_file()
        except SandboxError:
            return False

    def update_status(
        self,
        *,
        status: str | None = None,
        phase: str | None = None,
        progress_pct: int | None = None,
        error: str | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        cur: dict[str, Any]
        if self.exists(P.STATUS):
            cur = self.read_json(P.STATUS)
        else:
            cur = {"project_id": self.project_id}
        if status is not None:
            cur["status"] = status
        if phase is not None:
            cur["phase"] = phase
        if progress_pct is not None:
            cur["progress_pct"] = progress_pct
        if error is not None:
            cur["error"] = error
        cur.update(extra)
        cur["updated_at"] = _now()
        self.write_json(P.STATUS, cur)
        return cur

    def append_usage(self, call: dict[str, Any]) -> None:
        """Append a priced call and recompute full usage/cost report from provider tokens."""
        from storyatom.usage.calculator import build_usage_report

        prev = self.read_json(P.USAGE) if self.exists(P.USAGE) else {"calls": []}
        calls = list(prev.get("calls") or [])
        calls.append(call)
        report = build_usage_report(calls)
        self.write_json(P.USAGE, report)
        # Mirror compact cost snapshot on status for UI/API (per-model in/out + total)
        from storyatom.usage.calculator import compact_usage_summary

        self.update_status(usage_summary=compact_usage_summary(report))

    def recompute_usage(self) -> dict[str, Any]:
        """Rebuild usage.json cost report from stored call token counts."""
        from storyatom.usage.calculator import build_usage_report, compact_usage_summary

        prev = self.read_json(P.USAGE) if self.exists(P.USAGE) else {"calls": []}
        report = build_usage_report(list(prev.get("calls") or []))
        self.write_json(P.USAGE, report)
        self.update_status(usage_summary=compact_usage_summary(report))
        return report

    def copy_into_intake(self, src: Path, original_name: str | None = None) -> str:
        """Copy a host file into intake/raw. Returns relative path under sandbox."""
        name = original_name or src.name
        safe = re.sub(r"[^\w.\-]+", "_", name)
        rel = f"{P.INTAKE_RAW}/{safe}"
        dest = self.resolve(rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return rel

    def write_report(self, lines: list[str]) -> None:
        self.write_text(P.REPORT, "\n".join(lines) + "\n")
