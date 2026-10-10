"""Durable informational quote ledger for Higgsfield jobs.

Credits are recorded for operator visibility only. Authorization is governed by
the project's agreed duration and scope, not by a credit cap.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class HiggsfieldBudgetGuard:
    def __init__(self, receipt_path: Path, cap: float):
        self.path = receipt_path
        self.cap = float(cap)
        self.state: dict[str, Any] = {"format": "morpheus.higgsfield_budget/v1", "cap": self.cap, "charged": 0.0, "jobs": []}
        if self.path.is_file():
            self.state.update(json.loads(self.path.read_text(encoding="utf-8")))

    @property
    def charged(self) -> float:
        return float(self.state.get("charged", 0.0))

    def pre_submit(self, *, job_key: str, quote: float) -> None:
        if any(job.get("job_key") == job_key for job in self.state.get("jobs", [])):
            raise RuntimeError(f"Duplicate Higgsfield job key refused: {job_key}")
        # ``cap`` remains in the receipt format for historical compatibility
        # and reporting. It must never authorize or refuse a provider job.

    def reserve(self, *, job_key: str, model: str, quote: float) -> dict[str, Any]:
        """Persist a running reservation before a provider request begins."""
        self.pre_submit(job_key=job_key, quote=quote)
        reservation = {"job_key": job_key, "model": model, "quoted_credits": float(quote), "status": "reserved"}
        self.state["jobs"].append(reservation)
        self._save()
        return reservation

    def record(self, *, job_key: str, model: str, quote: float, result: dict[str, Any]) -> None:
        existing = next((job for job in self.state.get("jobs", []) if job.get("job_key") == job_key), None)
        if existing is None:
            self.pre_submit(job_key=job_key, quote=quote)
            existing = {"job_key": job_key, "model": model, "quoted_credits": float(quote)}
            self.state["jobs"].append(existing)
        self.state["charged"] = round(self.charged + float(quote), 6)
        existing.update({"model": model, "quoted_credits": float(quote), "result": result, "status": "completed"})
        self._save()

    def fail(self, *, job_key: str, error: str) -> None:
        existing = next((job for job in self.state.get("jobs", []) if job.get("job_key") == job_key), None)
        if existing is not None:
            existing.update({"status": "failed", "error": str(error)})
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.state, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)
