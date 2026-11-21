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
from storyatom.waves.spec import WAVE_ORDER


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
        # This project's DEFAULT frame budget, for the invocations that name
        # none. Zero means no budget, which is what every project had before the
        # knob existed. It is a default and not the answer: one project holds
        # every medium over one shared spine, so the budget that governs a run is
        # the one that run was invoked with — see `cli._resolve_policy`.
        frame_budget: int = 0,
        expand_prompt: bool = False,
        waves: list[str] | None = None,
        project_id: str | None = None,
        story_profile: str | None = None,
    ) -> "SandboxProject":
        profile_fields = {}
        if story_profile is not None:
            from storyatom.contracts.semantic_profile import semantic_profile
            selected = semantic_profile(profile=story_profile, freedom=creative_freedom,
                scope=scope, expand_prompt=expand_prompt)
            profile_fields = {'story_profile': story_profile, 'output_contract': selected['output_contract']}
            if waves is not None and waves != selected['waves']:
                raise SandboxError('Semantic-only intake waves must match the executable profile')
            waves = selected['waves']
        sandbox_root = sandbox_root.resolve()
        sandbox_root.mkdir(parents=True, exist_ok=True)
        pid = project_id or f"{_slug(name)}-{uuid.uuid4().hex[:10]}"
        root = sandbox_root / pid
        if root.exists():
            raise SandboxError(f"Project already exists: {pid}")
        root.mkdir(parents=True)
        proj = cls(root, pid)
        proj.write_json(
            P.STATUS,
            {
                "project_id": pid,
                "name": name,
                "status": "created",
                "phase": "0",
                "progress_pct": 0,
                "creative_freedom": creative_freedom,
                "scope": scope,
                "frame_budget": int(frame_budget or 0),
                "expand_prompt": bool(expand_prompt),
                **profile_fields,
                # The wave order, not a per-scope plan. Where a scope branches —
                # the exclusive wave-4 agent, the wave 5 a trailer skips, the
                # wave a STRICT tier does not call — the branch is resolved by
                # `waves.spec.agents_for` at dispatch, so a plan written here
                # would be a second answer that goes stale the moment the roster
                # changes.
                "waves": waves or list(WAVE_ORDER),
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
        return cls(root, project_id)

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
                    # One graph file under one name. v1 wrote it twice so the
                    # plan's word and the code's word could both be right, and
                    # two files that are supposed to be identical are two files
                    # that can disagree.
                    "has_graph": (path / P.PROJECT_GRAPH).is_file(),
                    "has_map": (path / P.MAP_DIR).is_dir()
                    and any((path / P.MAP_DIR).iterdir()),
                    "has_wiki": (path / P.PROJECT_WIKI_PDF).is_file(),
                }
            )
        return rows

    def _ensure_layout(self) -> None:
        for rel in P.SANDBOX_DIRS:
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
