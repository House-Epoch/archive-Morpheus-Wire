"""Judge a finished sandbox against what its scope's form actually requires.

Scope adherence (`storyatom/graph/adherence.py`) answers "is this the right
size?". This answers a harder question: "is this the right *kind of thing*?"

A trailer and a short film cut from the same source can both sit perfectly
inside their density bands and still fail as trailers and short films, because
each form is defined by properties density cannot express — acceleration and
withholding for one, concentration and contrast for the other.

Each check is scored PASS / WARN / FAIL with the evidence that produced it.
Checks marked `proxy` measure something adjacent to the real property, because
"is this image arresting?" is not decidable from a graph — those are reported
as evidence for a human, not as verdicts.

    python scripts/judge_scope_fitness.py sandboxes/live-trailer
    python scripts/judge_scope_fitness.py --glob "sandboxes/live-*"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storyatom.graph.pacing import pacing_flags, pacing_profile  # noqa: E402

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


def load(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        # A corrupt file must not read as an absent one — that would show up as
        # "no atmosphere" rather than "could not load".
        print(f"warning: failed to load {path}: {exc}", file=sys.stderr)
        return None


def _check(name: str, verdict: str, evidence: str, proxy: bool = False) -> dict:
    return {"check": name, "verdict": verdict, "evidence": evidence, "proxy": proxy}


def _beats(scenes, beats_doc):
    by_scene = (beats_doc or {}).get("by_scene") or {}
    out = []
    for s in scenes:
        for b in (by_scene.get(str(s.get("id"))) or {}).get("beats") or []:
            out.append(b)
    return out


def _dialogue_lines(beats):
    return sum(len(b.get("dialogue_block") or []) for b in beats)


# --------------------------------------------------------------------------
# What makes a trailer a trailer
# --------------------------------------------------------------------------

def judge_trailer(scenes, beats, frames, world, profile, scenes_doc) -> list[dict]:
    checks = []
    ev = profile.get("events_per_beat") or {}
    pace = profile.get("pace") or {}

    # 1. Tone and genre clarity — the trailer's first job.
    atm = (world.get("world") or {}).get("atmosphere") or {}
    has_tone = bool(atm.get("genre")) and bool(atm.get("tone"))
    checks.append(_check(
        "tone_and_genre_clarity",
        PASS if has_tone else FAIL,
        f"genre={atm.get('genre')!r} tone={atm.get('tone')!r}",
    ))

    # 2. Acceleration — the defining rhythm of the form.
    trend = pace.get("trend", 0.0)
    checks.append(_check(
        "accelerates",
        PASS if trend > 0.3 else (WARN if trend > 0 else FAIL),
        f"pace trend across thirds = {trend} (want > 0.3)",
    ))

    # 3. Montage — compression into runs of images.
    checks.append(_check(
        "montage_compression",
        PASS if ev.get("max", 0) >= 2 else FAIL,
        f"max events on any beat = {ev.get('max')} (want >= 2 somewhere)",
    ))

    # 4. Withholding — a trailer raises questions, it does not converse.
    lines = _dialogue_lines(beats)
    per_beat = round(lines / len(beats), 2) if beats else 0
    checks.append(_check(
        "withholds_dialogue",
        PASS if per_beat <= 0.6 else (WARN if per_beat <= 1.2 else FAIL),
        f"{lines} lines across {len(beats)} beats = {per_beat}/beat (want <= 0.6)",
    ))

    # 5. Residue — the last thing seen has to land.
    last = frames[-1] if frames else None
    shot = (last or {}).get("shot_description") or ""
    checks.append(_check(
        "final_image_residue",
        PASS if len(shot) > 120 else WARN,
        f"final frame shot_description = {len(shot)} chars",
        proxy=True,
    ))

    # 6. Reordering — the one property that separates a trailer from a synopsis.
    #
    # This used to count movements, which measured nothing: the movement count
    # is fixed by the act shape, so it passed whatever the cut did. Every check
    # above passes on a plain chronological retelling too — the act shape is
    # there, the pace accelerates, a montage exists. Only the order tells them
    # apart, so the cut records which key event each shot was drawn from.
    chron = scenes_doc.get("chronology") or {}
    forward = chron.get("forward_ratio")
    traced, total = chron.get("shots_traced") or 0, chron.get("shots_total") or 0
    if forward is None or (total and traced < total * 0.6):
        state, detail = WARN, f"only {traced}/{total} shots name a source event — cannot judge order"
    elif forward >= 0.9:
        state, detail = FAIL, f"{forward:.0%} of consecutive shots move forward — this is the story in order"
    elif forward >= 0.75:
        state, detail = WARN, f"{forward:.0%} of consecutive shots move forward (want < 0.75)"
    else:
        state, detail = PASS, f"{forward:.0%} of consecutive shots move forward, {chron.get('backward_jumps')} jumps back"
    checks.append(_check("reorders_not_recounts", state, detail))

    # 7. The hook comes from somewhere unanswerable, not from the story's opening.
    hook = chron.get("hook_position")
    if hook is None:
        checks.append(_check("hook_not_from_opening", WARN, "no traceable opening shot"))
    else:
        checks.append(_check(
            "hook_not_from_opening",
            PASS if hook > 0.15 else FAIL,
            f"opening image drawn from {hook:.0%} through the story (want > 15%)",
        ))
    return checks


# --------------------------------------------------------------------------
# What makes a short film a short film
# --------------------------------------------------------------------------

def judge_short_film(scenes, beats, frames, world, profile, scenes_doc) -> list[dict]:
    checks = []
    pace = profile.get("pace") or {}

    # 1. A single named center — the scope's own segmentation rule.
    assumptions = " ".join(str(a) for a in (scenes_doc.get("assumptions") or []))
    named = "center" in assumptions.lower()
    checks.append(_check(
        "center_declared",
        PASS if named else FAIL,
        f"assumptions={assumptions[:120]!r}" if assumptions else "no assumptions recorded",
    ))

    # 2. Concentration — depth inside containers, not more containers.
    per_scene = round(len(beats) / len(scenes), 2) if scenes else 0
    checks.append(_check(
        "concentration",
        PASS if per_scene >= 4 else WARN,
        f"{per_scene} beats/scene across {len(scenes)} scenes (depth over sprawl)",
    ))

    # 3. Contrast — the turn needs something to break against.
    variance = pace.get("variance", 0.0)
    checks.append(_check(
        "pace_contrast",
        PASS if variance >= 1.0 else (WARN if variance >= 0.5 else FAIL),
        f"pace variance = {variance} (want >= 1.0: stillness against compression)",
    ))

    # 4. A held moment — stillness is the short's signature tool.
    slowest = min((b for b in profile.get("_weights", []) if b is not None), default=None)
    checks.append(_check(
        "has_held_moment",
        PASS if slowest is not None and slowest <= 2 else WARN,
        f"slowest beat weight = {slowest} (want a 'still'/'suspended'/'slow' beat)",
    ))

    # 5. Completeness — compression cuts bridges, not the ending.
    checks.append(_check(
        "complete_arc",
        PASS if len(scenes) >= 3 else FAIL,
        f"{len(scenes)} scenes (beginning, turn, end must all exist)",
        proxy=True,
    ))

    # 6. No sprawl — a short carries one line, not subplots.
    checks.append(_check(
        "single_throughline",
        PASS if len(scenes) <= 18 else WARN,
        f"{len(scenes)} scenes",
        proxy=True,
    ))
    return checks


JUDGES = {"trailer": judge_trailer, "short-film": judge_short_film}


def judge(project: Path) -> dict:
    st = load(project / "status.json") or {}
    scope = st.get("scope")
    scenes_doc = load(project / "graph" / "scenes.json") or {}
    scenes = scenes_doc.get("scenes") or []
    beats_doc = load(project / "graph" / "beats.json") or {}
    frames = (load(project / "graph" / "frames.json") or {}).get("frames") or []
    world = load(project / "graph" / "world.json") or {}

    profile = pacing_profile(scenes, beats_doc)
    from storyatom.graph.pacing import pace_weight

    beats = _beats(scenes, beats_doc)
    profile["_weights"] = [pace_weight((b.get("tension") or {}).get("pace")) for b in beats]

    checks: list[dict] = []
    if scope == "trailer":
        checks = judge_trailer(scenes, beats, frames, world, profile, scenes_doc)
    elif scope == "short-film":
        checks = judge_short_film(scenes, beats, frames, world, profile, scenes_doc)
    else:
        # Distinguish "no judge for this form" from a genuine 0-of-0 result.
        checks = [
            _check(
                "scope_form_judge",
                WARN,
                f"no form judge implemented for scope={scope!r}; only pacing was measured",
                proxy=True,
            )
        ]

    pflags = pacing_flags(profile, str(scope))
    verdicts = [c["verdict"] for c in checks if not c["proxy"]]
    return {
        "project": project.name,
        "scope": scope,
        "checks": checks,
        "pacing_flags": pflags,
        "score": f"{verdicts.count(PASS)}/{len(verdicts)}",
        "failed": [c["check"] for c in checks if c["verdict"] == FAIL],
        "profile": {k: v for k, v in profile.items() if not k.startswith("_")},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("projects", nargs="*", type=Path)
    ap.add_argument("--glob", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    paths = sorted(Path().glob(args.glob)) if args.glob else []
    paths += list(args.projects)
    dirs = [p for p in paths if p.is_dir()]
    if not dirs:
        print("No projects found", file=sys.stderr)
        return 2

    reports = [judge(d) for d in dirs]
    if args.json:
        print(json.dumps(reports, indent=2))
        return 0

    for r in reports:
        print(f"\n===== {r['project']}  scope={r['scope']}  score={r['score']}")
        for c in r["checks"]:
            mark = {PASS: "PASS", WARN: "WARN", FAIL: "FAIL"}[c["verdict"]]
            tag = " (proxy)" if c["proxy"] else ""
            print(f"  [{mark}] {c['check']}{tag}")
            print(f"         {c['evidence']}")
        for f in r["pacing_flags"]:
            print(f"  [{f['severity'].upper():<7}] {f['code']}: {f['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
