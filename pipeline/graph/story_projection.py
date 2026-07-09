"""S3 — Pure story-projection checks (lucid story-projection.ts spirit).

No LLM. Runs after claim graph build and after gate edits.
Findings are advisory first.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence

from pipeline.graph.narrative_tracking import check_entry_exit_continuity


def project_story(
    *,
    beats: Sequence[Mapping[str, Any]],
    threads: Sequence[Mapping[str, Any]] | None = None,
    presence: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Run all projection checks; return advisory findings list."""
    findings: list[dict[str, Any]] = []
    beat_rows = [dict(b) for b in beats if isinstance(b, Mapping)]
    beat_ids = [str(b.get("id") or b.get("beat_id") or "") for b in beat_rows]
    beat_ids = [b for b in beat_ids if b]

    findings.extend(check_entry_exit_continuity(beat_rows))
    findings.extend(_thread_gap(beat_ids, threads or []))
    findings.extend(_pacing_domination(beat_ids, threads or []))
    findings.extend(_thread_convergence(beat_ids, threads or []))
    findings.extend(_unfulfilled_promise(beat_ids, threads or []))
    # presence unused for now but kept for future density checks
    _ = presence
    return findings


def _thread_tags_by_beat(threads: Sequence[Mapping[str, Any]]) -> dict[str, list[tuple[str, float]]]:
    by_beat: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for th in threads:
        tid = str(th.get("thread_id") or th.get("name") or "thread")
        for tag in th.get("beat_tags") or []:
            if not isinstance(tag, Mapping):
                continue
            bid = str(tag.get("beat_id") or "").strip()
            if not bid:
                continue
            try:
                intensity = float(tag.get("intensity") or 0.5)
            except (TypeError, ValueError):
                intensity = 0.5
            by_beat[bid].append((tid, intensity))
    return by_beat


def _main_thread_ids(threads: Sequence[Mapping[str, Any]]) -> list[str]:
    mains = [
        str(t.get("thread_id") or "")
        for t in threads
        if t.get("is_main_plot") or t.get("narrative_type") == "main_plot"
    ]
    return [m for m in mains if m]


def _thread_gap(beat_ids: list[str], threads: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Main thread skips 2+ consecutive beats without tag."""
    findings: list[dict[str, Any]] = []
    if not beat_ids or not threads:
        return findings
    by_beat = _thread_tags_by_beat(threads)
    for mid in _main_thread_ids(threads) or [str(threads[0].get("thread_id") or "thread_main")]:
        gap_run: list[str] = []
        for bid in beat_ids:
            tags = by_beat.get(bid) or []
            if any(tid == mid for tid, _ in tags):
                if len(gap_run) >= 2:
                    findings.append(
                        {
                            "id": f"thread_gap:{mid}:{gap_run[0]}",
                            "kind": "thread_gap",
                            "severity": "advisory",
                            "threadId": mid,
                            "beatIds": list(gap_run),
                            "message": (
                                f"Main thread {mid} skips {len(gap_run)} consecutive beats "
                                f"({gap_run[0]}…{gap_run[-1]})."
                            ),
                            "advisory": True,
                        }
                    )
                gap_run = []
            else:
                gap_run.append(bid)
        if len(gap_run) >= 2:
            findings.append(
                {
                    "id": f"thread_gap:{mid}:{gap_run[0]}",
                    "kind": "thread_gap",
                    "severity": "advisory",
                    "threadId": mid,
                    "beatIds": list(gap_run),
                    "message": (
                        f"Main thread {mid} skips {len(gap_run)} consecutive beats "
                        f"at end ({gap_run[0]}…{gap_run[-1]})."
                    ),
                    "advisory": True,
                }
            )
    return findings


def _pacing_domination(beat_ids: list[str], threads: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if not beat_ids or not threads:
        return findings
    by_beat = _thread_tags_by_beat(threads)
    # For each thread, find 3+ consecutive beats where it is the sole/high tag
    for th in threads:
        tid = str(th.get("thread_id") or "")
        if not tid:
            continue
        run: list[str] = []
        for bid in beat_ids:
            tags = by_beat.get(bid) or []
            owns = any(t == tid and intensity >= 0.5 for t, intensity in tags)
            sole = owns and len(tags) == 1
            if sole or (owns and all(t == tid for t, _ in tags)):
                run.append(bid)
            else:
                if len(run) >= 3:
                    findings.append(
                        {
                            "id": f"pacing_domination:{tid}:{run[0]}",
                            "kind": "pacing_domination",
                            "severity": "info",
                            "threadId": tid,
                            "beatIds": list(run),
                            "message": (
                                f"Thread {tid} dominates {len(run)} consecutive beats "
                                f"({run[0]}…{run[-1]})."
                            ),
                            "advisory": True,
                        }
                    )
                run = []
        if len(run) >= 3:
            findings.append(
                {
                    "id": f"pacing_domination:{tid}:{run[0]}",
                    "kind": "pacing_domination",
                    "severity": "info",
                    "threadId": tid,
                    "beatIds": list(run),
                    "message": (
                        f"Thread {tid} dominates {len(run)} consecutive beats "
                        f"({run[0]}…{run[-1]})."
                    ),
                    "advisory": True,
                }
            )
    return findings


def _thread_convergence(beat_ids: list[str], threads: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    by_beat = _thread_tags_by_beat(threads)
    for bid in beat_ids:
        tags = by_beat.get(bid) or []
        thread_ids = sorted({t for t, _ in tags})
        if len(thread_ids) >= 2:
            findings.append(
                {
                    "id": f"thread_convergence:{bid}",
                    "kind": "thread_convergence",
                    "severity": "info",
                    "beatId": bid,
                    "threadIds": thread_ids,
                    "message": f"Beat {bid} converges threads: {', '.join(thread_ids)}.",
                    "advisory": True,
                }
            )
    return findings


def _unfulfilled_promise(beat_ids: list[str], threads: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Setup beat tagged high intensity without later higher/equal payoff (heuristic)."""
    findings: list[dict[str, Any]] = []
    by_beat = _thread_tags_by_beat(threads)
    index = {bid: i for i, bid in enumerate(beat_ids)}
    for th in threads:
        tid = str(th.get("thread_id") or "")
        tags = []
        for bid, pairs in by_beat.items():
            for t, intensity in pairs:
                if t == tid:
                    tags.append((bid, intensity, index.get(bid, 10**9)))
        tags.sort(key=lambda x: x[2])
        for i, (bid, intensity, pos) in enumerate(tags):
            if intensity < 0.7:
                continue
            later = [x for x in tags[i + 1 :] if x[1] >= intensity * 0.9]
            if not later and pos < len(beat_ids) - 2:
                findings.append(
                    {
                        "id": f"unfulfilled_promise:{tid}:{bid}",
                        "kind": "unfulfilled_promise",
                        "severity": "advisory",
                        "threadId": tid,
                        "beatId": bid,
                        "message": (
                            f"Thread {tid} setup at {bid} (intensity={intensity}) "
                            f"has no later payoff tag."
                        ),
                        "advisory": True,
                    }
                )
    return findings


__all__ = ["project_story"]
