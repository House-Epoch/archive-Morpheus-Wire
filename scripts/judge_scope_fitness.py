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
from itertools import pairwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storyatom.graph.pacing import pacing_flags, pacing_profile  # noqa: E402

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


def load(path: Path):
    """Read a graph artifact, distinguishing corrupt from absent."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        # A corrupt file must not read as an absent one — that would show up as
        # "no atmosphere" rather than "could not load".
        print(f"warning: failed to load {path}: {exc}", file=sys.stderr)
        return None


def _check(name: str, verdict: str, evidence: str, proxy: bool = False) -> dict:
    """One judged property, carrying the evidence that produced the verdict.

    `proxy` marks a check that measures something adjacent to the real
    property, because "is this image arresting?" is not decidable from a
    graph. Those are reported as evidence for a human, not as verdicts.
    """
    return {"check": name, "verdict": verdict, "evidence": evidence, "proxy": proxy}


def _beats(scenes, beats_doc):
    """Every beat in scene order, flattened out of the by_scene index."""
    by_scene = (beats_doc or {}).get("by_scene") or {}
    out = []
    for s in scenes:
        for b in (by_scene.get(str(s.get("id"))) or {}).get("beats") or []:
            out.append(b)
    return out


def _dialogue_lines(beats):
    """Total spoken lines across these beats."""
    return sum(len(b.get("dialogue_block") or []) for b in beats)


# --------------------------------------------------------------------------
# What makes a trailer a trailer
# --------------------------------------------------------------------------

def judge_trailer(scenes, beats, frames, world, profile, scenes_doc) -> list[dict]:
    """Score a cut against what the trailer form actually requires.

    Tone clarity, acceleration, montage compression, withholding, residue —
    and, decisively, whether it reorders. A chronological retelling passes
    every other check here while being a synopsis in trailer vocabulary.
    """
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
    """Score a short against its form: a declared center, concentration, contrast.

    A short film is not a compressed feature — it carries one line and earns
    its turn by holding still somewhere.
    """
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



# --------------------------------------------------------------------------
# What makes a comic a comic
# --------------------------------------------------------------------------

def judge_comic(scenes, beats, frames, world, profile, beats_doc) -> list[dict]:
    """A comic is read as a physical object, so its form checks are physical.

    Everything here needs the whole issue at once, which is why none of it can
    be judged from inside a single sequence — and why the issue is authored in
    one pass. Read from `beat.layout`, which the pages phase stamps per page.
    """
    checks = []
    pages = sorted(
        (b.get("layout") or {} for b in beats if isinstance(b.get("layout"), dict)),
        key=lambda x: x.get("page") or 0,
    )
    if not pages:
        return [_check("pages_recorded", FAIL, "no page layout on any beat")]

    counts = [p.get("panels") or 0 for p in pages]

    # 1. Page rhythm — the failure the scope names for itself.
    runs, run = [], 1
    for a, b in pairwise(counts):
        run = run + 1 if a == b else 1
        runs.append(run)
    longest = max(runs, default=1)
    checks.append(_check(
        "page_rhythm_varies",
        PASS if longest < 3 else (WARN if longest == 3 else FAIL),
        f"longest run of identical panel counts = {longest} page(s) across {len(pages)}",
    ))

    # 2. The turn — a reveal on a recto faces its own setup and withholds nothing.
    turns = [p for p in pages if p.get("carries_turn")]
    protected = [p for p in turns if p.get("turn_protected")]
    checks.append(_check(
        "turns_land_after_the_fold",
        PASS if turns and len(protected) == len(turns) else (WARN if protected else FAIL),
        f"{len(protected)}/{len(turns)} page turns land on a verso, where the reveal is withheld",
    ))

    # 3. Range — fewer panels means more importance, so an issue with no page
    #    under three has no peaks in it.
    lo, hi = min(counts), max(counts)
    spreads = [p for p in pages if (p.get("spans") or 1) > 1]
    checks.append(_check(
        "uses_the_page_as_a_unit",
        PASS if lo <= 2 and hi >= 5 else WARN,
        f"panels per page range {lo}-{hi}, {len(pages) - len([c for c in counts if c > 2])} "
        f"page(s) at two or fewer, {len(spreads)} spread(s)",
    ))

    # 4. Page count — a printed issue has an extent, it is not an outcome.
    checks.append(_check(
        "issue_length",
        PASS if 8 <= len(pages) <= 33 else WARN,
        f"{len(pages)} pages" + (f" (+{sum((p.get('spans') or 1) - 1 for p in pages)} for spreads)"
                                 if spreads else ""),
    ))

    # 5. Lettering — a comic without captions or thoughts is a screenplay in boxes.
    styles = {
        str(line.get("style") or "").strip().lower()
        for b in beats
        for line in (b.get("dialogue_block") or [])
        if isinstance(line, dict)
    } - {""}
    checks.append(_check(
        "lettering_styles_used",
        PASS if len(styles) >= 3 else (WARN if styles else FAIL),
        f"styles in use: {sorted(styles) or 'none'} (balloon/caption/thought/whisper/burst/off_panel)",
    ))
    return checks


JUDGES = {"trailer": judge_trailer, "short-film": judge_short_film, "comic": judge_comic}


def judge(project: Path) -> dict:
    """Judge one finished sandbox, dispatching on the scope it was built under.

    A scope with no form judge reports that explicitly rather than scoring
    zero of zero, which would read as a pass.
    """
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
    elif scope == "comic":
        checks = judge_comic(scenes, beats, frames, world, profile, beats_doc)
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
    """CLI entry: judge one sandbox or every sandbox matching a glob."""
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
