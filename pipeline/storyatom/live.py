"""Story Atom as it lands: the graph read mid-run, and which agents have finished.

``story_context.json`` is written once the whole Story Atom run completes. While it
runs, the graph store already holds what each finished agent authored, so the studio
reads cast, places, props and moments straight from it, and reports progress from
the run's status and the agents that have written their output.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pipeline.directing.story_context import StoryContext
from pipeline.directing.story_nodes import load_nodes

# Plain names for the agents the studio shows while Story Atom works.
AGENT_LABELS = {
    "expand_prompt_agent": "Expanding the idea", "synopsis_agent": "Synopsis", "aesthetic_agent": "Look",
    "visuals_agent": "Visual language", "cultures_agent": "Cultures", "species_agent": "Species",
    "cast_agent": "Cast", "location_agent": "Places", "prop_agent": "Props", "body_roster_agent": "Extras & crowds",
    "dialogue_agent": "Dialogue", "thematic_agent": "Themes", "choreography_agent": "Choreography",
    "chrono_agent": "Moments", "relation_agent": "Relationships", "faction_agent": "Factions", "lore_agent": "Lore",
    "dlgx_agent": "Expanded dialogue", "arc_agent": "Arcs", "viewer_agent": "Viewer", "movement_action_agent": "Movement",
    "states_agent": "Wardrobe & states", "presence_agent": "Who is where",
}


def _sandbox(root: Path) -> Path | None:
    from core.storyatom_paths import find_story_atom_sandbox

    sandbox = find_story_atom_sandbox(root)
    return sandbox if sandbox is not None and (sandbox / "status.json").is_file() else None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _wave_roster() -> dict[str, list[str]]:
    """Story Atom's own wave table, read from its engine."""
    import sys

    from core.vendor_pins import story_atom_dir

    engine = str(story_atom_dir())
    if engine not in sys.path:
        sys.path.insert(0, engine)
    try:
        from storyatom.waves.spec import AGENTS
    except Exception:  # noqa: BLE001 - progress is advisory; an unreadable roster shows finished agents only
        return {}
    roster: dict[str, list[str]] = {}
    for name, spec in AGENTS.items():
        roster.setdefault(str(spec.wave), []).append(name)
    return roster


def story_progress(root: Path) -> dict[str, Any] | None:
    """The current Story Atom run: each wave with its agents, finished or not; None when there is no run."""
    sandbox = _sandbox(root)
    status = _read_json(sandbox / "status.json") if sandbox else None
    if not isinstance(status, dict):
        return None
    # Story Atom's run report names each agent as it completes, in the order it ran. Per-chunk and
    # per-scope agents write their output under other names, so the file scan is only the fallback.
    done: dict[str, set[str]] = {}
    report = _read_json(sandbox / "run_report.json")
    for wave in (report or {}).get("waves") or [] if isinstance(report, dict) else []:
        for agent in wave.get("agents") or []:
            done.setdefault(str(wave.get("wave")), set()).add(str(agent.get("agent")))
    for output in (sandbox / "agents").glob("wave_*/*/**/*.output.json"):
        agent_dir = next(parent for parent in output.parents if parent.parent.name.startswith("wave_"))
        done.setdefault(agent_dir.parent.name.removeprefix("wave_"), set()).add(agent_dir.name)
    roster = _wave_roster()
    waves = []
    for wave in [str(w) for w in status.get("waves") or []]:
        names = list(dict.fromkeys([*roster.get(wave, []), *sorted(done.get(wave, set()))]))
        waves.append({"wave": wave, "agents": [{"id": n, "label": AGENT_LABELS.get(n, n.replace("_agent", "").replace("_", " ")),
                                                "done": n in done.get(wave, set())} for n in names]})
    state = str(status.get("status") or "")
    return {"running": state == "running", "status": state, "error": str(status.get("error") or ""), "waves": waves}


def _ids(value: Any, prefix: str) -> list[str]:
    items = value if isinstance(value, list) else re.findall(r"[a-z]+_[A-Za-z0-9_]+", str(value or ""))
    return [str(item) for item in items if str(item).startswith(prefix)]


def live_context(root: Path, base: StoryContext | None) -> StoryContext | None:
    """A story context projected straight from the graph store; None when the graph is empty."""
    nodes = load_nodes(root)
    if not nodes:
        return None

    def entity(cid: str, node: dict[str, Any]) -> dict[str, Any]:
        return {**node, "cid": cid, "name": str(node.get("name") or cid), "description": str(node.get("description") or "")}

    cast = {cid: entity(cid, n) for cid, n in nodes.items() if cid.startswith("cast_")}
    locations = {cid: entity(cid, n) for cid, n in nodes.items() if cid.startswith("loc_")}
    props = {cid: entity(cid, n) for cid, n in nodes.items() if cid.startswith("prop_")}
    events = []
    for index, (cid, node) in enumerate(sorted((c, n) for c, n in nodes.items() if c.startswith("chr_")), 1):
        participants = _ids(node.get("participants"), "")
        events.append({
            "cid": cid, "seq": index, "line": str(node.get("line") or ""), "participants": participants,
            "cast_ids": [p for p in participants if p.startswith("cast_")],
            "prop_ids": [p for p in participants if p.startswith("prop_")],
            "location_id": next((p for p in participants if p.startswith("loc_")), None),
            "dialogue": [],
        })
    synopsis = next((str(n.get("synopsis") or n.get("text") or n.get("logline") or "")
                     for c, n in nodes.items() if c.startswith("syn_")), "")
    base = base or StoryContext(project_id="", name="", scope="film", media_style="live_clear", aspect_ratio="16:9")
    return StoryContext(
        project_id=base.project_id, name=base.name, scope=base.scope, media_style=base.media_style,
        aspect_ratio=base.aspect_ratio, synopsis=synopsis or base.synopsis, logline=base.logline,
        premise=base.premise, aesthetic=base.aesthetic, themes=base.themes,
        cast=cast, locations=locations, props=props, events=events)
