"""Per-call observability tracer for the Ripple Protocol.

Writes one JSONL line per LLM call to `<run_dir>/llm_calls.jsonl`:

    {
      "ts": ISO-8601,
      "worker": "entity_rep" | "aggregator" | ...,
      "round_index": int,
      "model": "grok-...",
      "system_prompt_chars": int,
      "user_message_chars": int,
      "prompt_tokens": int,
      "completion_tokens": int,
      "latency_ms": int,
      "response_chars": int,
      "raw_dir": "<relative path to dumped prompt/response>"  // optional
    }

Each call also dumps the full system prompt, user message, and raw response
text to a forensic subdirectory `<run_dir>/raw_calls/<round>_<worker>_<seq>/`
so the prompt/response can be inspected after the fact.

Best-effort: if the tracer is None, every method is a noop. Coordinator
passes a single Tracer instance to all workers and the aggregator.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("ripple_protocol.trace")


class Tracer:
    """Per-run observability sink. Thread-safe via a single lock."""

    def __init__(self, run_dir: Path, *, capture_raw: bool = True) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl_path = self.run_dir / "llm_calls.jsonl"
        self.raw_dir = self.run_dir / "raw_calls"
        self.capture_raw = capture_raw
        self._lock = threading.Lock()
        self._seq = 0
        if self.capture_raw:
            self.raw_dir.mkdir(parents=True, exist_ok=True)

    def _next_seq(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def record(
        self,
        *,
        worker: str,
        round_index: int,
        model: str,
        system_prompt: str,
        user_message: str,
        response_text: str,
        prompt_tokens: int,
        completion_tokens: int,
        latency_ms: int,
        extra: Optional[dict[str, Any]] = None,
    ) -> None:
        seq = self._next_seq()
        raw_subdir: Optional[str] = None
        if self.capture_raw:
            sub = self.raw_dir / f"r{round_index:02d}_{worker}_{seq:03d}"
            sub.mkdir(parents=True, exist_ok=True)
            (sub / "system_prompt.md").write_text(system_prompt, encoding="utf-8")
            (sub / "user_message.md").write_text(user_message, encoding="utf-8")
            (sub / "response.txt").write_text(response_text or "", encoding="utf-8")
            raw_subdir = str(sub.relative_to(self.run_dir))

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "seq": seq,
            "worker": worker,
            "round_index": round_index,
            "model": model,
            "system_prompt_chars": len(system_prompt),
            "user_message_chars": len(user_message),
            "response_chars": len(response_text or ""),
            "prompt_tokens": int(prompt_tokens or 0),
            "completion_tokens": int(completion_tokens or 0),
            "total_tokens": int((prompt_tokens or 0) + (completion_tokens or 0)),
            "latency_ms": int(latency_ms or 0),
            "raw_dir": raw_subdir,
        }
        if extra:
            record["extra"] = extra

        with self._lock:
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, default=str) + "\n")

    def summarize(self) -> dict[str, Any]:
        """Aggregate the jsonl into a summary used by the run_summary.json.

        Surfaces cached_tokens (from each call's `extra.cached_tokens`) so the
        coordinator's run_summary can report per-worker + per-round cache rates.
        """
        if not self.jsonl_path.exists():
            return {"calls": 0}
        total_calls = 0
        total_prompt = 0
        total_completion = 0
        total_cached = 0
        total_latency = 0
        by_worker: dict[str, dict[str, int]] = {}
        by_round: dict[str, dict[str, int]] = {}
        for line in self.jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            total_calls += 1
            total_prompt += entry["prompt_tokens"]
            total_completion += entry["completion_tokens"]
            total_latency += entry["latency_ms"]
            cached = int((entry.get("extra") or {}).get("cached_tokens", 0) or 0)
            total_cached += cached
            w = entry["worker"]
            r = f"round_{entry['round_index']:02d}"
            for bucket, key in ((by_worker, w), (by_round, r)):
                slot = bucket.setdefault(key, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "latency_ms": 0})
                slot["calls"] += 1
                slot["prompt_tokens"] += entry["prompt_tokens"]
                slot["completion_tokens"] += entry["completion_tokens"]
                slot["cached_tokens"] += cached
                slot["latency_ms"] += entry["latency_ms"]

        # cache_hit_rate per worker + per round, computed at summarize-time
        def _with_rate(bucket: dict) -> dict:
            for slot in bucket.values():
                pt = slot.get("prompt_tokens") or 0
                slot["cache_hit_rate"] = round((slot.get("cached_tokens", 0) / pt) if pt else 0.0, 4)
            return bucket

        return {
            "calls": total_calls,
            "total_prompt_tokens": total_prompt,
            "total_completion_tokens": total_completion,
            "total_cached_tokens": total_cached,
            "total_tokens": total_prompt + total_completion,
            "cache_hit_rate": round((total_cached / total_prompt) if total_prompt else 0.0, 4),
            "total_latency_ms": total_latency,
            "by_worker": _with_rate(by_worker),
            "by_round": _with_rate(by_round),
        }


__all__ = ["Tracer"]
