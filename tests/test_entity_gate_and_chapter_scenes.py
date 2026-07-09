"""Lucid-lines ports: chapter-aware scenes + deterministic entity gate."""

from __future__ import annotations

from pathlib import Path

from pipeline.graph.extract.api import run_deterministic_extract
from pipeline.graph.extract.entity_gate import (
    gate_census_candidates,
    is_ethnonym_pair,
    is_morphological_relative,
    is_prose_noise,
)
from pipeline.graph.extract.scene_parser import parse_scenes

EP1 = Path(r"C:\Users\Nikoles\Dropbox\Inter_Knotted\ep1.txt")


def test_morphological_and_noise_rules() -> None:
    assert is_morphological_relative("Mira", "Miran")
    assert is_ethnonym_pair("Valen", "Valenese")
    assert is_prose_noise("Tonight")
    assert is_prose_noise("Japanese")
    assert not is_prose_noise("Watanabe")


def test_chapter_markers_split_prose_scenes() -> None:
    text = (
        "Chapter 1: The Signal\n"
        "Watanabe sat alone. The rain fell.\n\n"
        "Chapter 2: Petey's World\n"
        "Petey sewed a suit for Mr. Tanaka.\n\n"
        "Chapter 3: Among the Stars\n"
        "Lyra paced her quarters aboard the ship.\n"
    )
    scenes = parse_scenes(text)
    assert len(scenes) >= 3
    titles = " ".join(s.get("title") or "" for s in scenes).lower()
    assert "chapter 1" in titles or "signal" in titles
    assert "chapter 2" in titles or "petey" in titles


def test_mid_paragraph_chapter_break() -> None:
    text = (
        "The universe could wait. For now. Chapter 2: Petey's World\n"
        "The scent of raw silk filled the shop."
    )
    scenes = parse_scenes(text)
    assert len(scenes) >= 2


def test_entity_gate_drops_noise_keeps_agency() -> None:
    text = (
        "Tonight Thirty Wait. Dr. Watanabe Watanabe adjusted the dial. "
        "Watanabe said, \"I shall now respond.\" "
        "Petey turned off the television. "
        "On Earth, the Magla Coalition prepared a way team. "
        "The command ship, the Starlight Weaver, exited the hangar."
    )
    raw = [
        {"id": "cast_tonight", "display_name": "Tonight", "kind_guess": "cast", "confidence": 0.7, "mention_count": 4},
        {"id": "cast_japanese", "display_name": "Japanese", "kind_guess": "cast", "confidence": 0.7, "mention_count": 3},
        {
            "id": "cast_watanabe_watanabe",
            "display_name": "Dr. Watanabe Watanabe",
            "kind_guess": "cast",
            "confidence": 0.8,
            "mention_count": 5,
        },
        {"id": "cast_petey", "display_name": "Petey", "kind_guess": "cast", "confidence": 0.8, "mention_count": 4},
        {"id": "cast_earth", "display_name": "Earth", "kind_guess": "cast", "confidence": 0.7, "mention_count": 3},
    ]
    gated = gate_census_candidates(text, raw)
    names = {str(c["display_name"]).lower() for c in gated["candidates"]}
    assert not any(n in names for n in ("tonight", "japanese"))
    assert any("watanabe" in n for n in names)
    assert any("petey" in n for n in names)
    # Earth retyped or present as location
    earth = [c for c in gated["candidates"] if "earth" in str(c["display_name"]).lower()]
    assert earth
    assert earth[0]["kind_guess"] == "location"
    # Ship discovered
    assert any("starlight" in str(c["display_name"]).lower() for c in gated["candidates"])


def test_cast_alias_merge_commander_alsire() -> None:
    from pipeline.graph.graph_edit_agent import (
        _dedupe_entity_aliases,
        _should_merge_cast_names,
        purge_dropped_entities,
    )
    from pipeline.graph.schema import CastNode, NarrativeGraph, ProjectNode, StorySpine
    from pipeline.graph.schema_support import Provenance

    assert _should_merge_cast_names("Commander Alsire", "Commander Lyron Alsire")
    assert _should_merge_cast_names("Lyron", "Commander Lyron Alsire")
    assert not _should_merge_cast_names("Lyra", "Lyron")

    g = NarrativeGraph(
        project=ProjectNode(project_id="t", title="t"),
        story_spine=StorySpine(),
    )
    prov = Provenance(source_prose_chunk="x", generated_by="t")
    g.cast["cast_commander_alsire"] = CastNode(
        cast_id="cast_commander_alsire",
        name="Commander Alsire",
        display_name="Commander Alsire",
        sketch_status="dropped",
        provenance=prov,
    )
    g.cast["cast_commander_lyron_alsire"] = CastNode(
        cast_id="cast_commander_lyron_alsire",
        name="Commander Lyron Alsire",
        display_name="Commander Lyron Alsire",
        sketch_status="confirmed",
        provenance=prov,
    )
    from pipeline.graph.schema import BeatNode

    g.beats["beat_001"] = BeatNode(
        beat_id="beat_001",
        cast_present=["cast_commander_alsire", "cast_commander_lyron_alsire"],
        frame_ids=[],
    )
    rep = _dedupe_entity_aliases(g)
    assert rep["merged"] >= 1
    assert "cast_commander_alsire" not in g.cast
    assert "cast_commander_lyron_alsire" in g.cast
    assert g.beats["beat_001"].cast_present == ["cast_commander_lyron_alsire"]


def test_ep1_extract_multi_scene_and_gated_cast() -> None:
    # Prefer Dropbox gold path; fall back to local project source
    paths = [
        EP1,
        Path(r"C:\Users\Nikoles\.morpheuswire-local-data\projects")
        / "interknotted_ep1_20260709141848"
        / "source_files"
        / "ep1.txt",
    ]
    raw = ""
    for p in paths:
        if p.is_file():
            raw = p.read_text(encoding="utf-8", errors="replace")
            break
    if not raw:
        return  # skip if unavailable
    # strip discord footer if present
    cut = raw.find("Next Episode Hello World")
    if cut > 0:
        raw = raw[:cut]
    proposal = run_deterministic_extract(raw)
    # Structural chapters ≈ scenes (not dozens of force-window shells)
    n_scenes = int(proposal["counts"]["scenes"])
    n_beats = int(proposal["counts"]["beats"])
    assert 4 <= n_scenes <= 12, proposal["counts"]
    # Beats subdivide chapters but stay human-scale for Stage 1 / Studio
    assert n_scenes <= n_beats <= n_scenes * 6, proposal["counts"]
    assert n_beats <= 40, proposal["counts"]
    # Chapter titles present on scenes
    titles = " ".join(str(s.get("title") or "") for s in proposal.get("scenes") or []).lower()
    assert "chapter" in titles
    cast = [
        c for c in proposal["candidates"]
        if c.get("kind_guess") == "cast"
    ]
    cast_names = " ".join(str(c.get("display_name") or "") for c in cast).lower()
    # Core cast present
    for name in ("watanabe", "petey", "lyra"):
        assert name in cast_names, cast_names
    # Noise largely gone; aliases collapsed
    assert len(cast) < 20, len(cast)
    noise = {"tonight", "thirty", "wait", "japanese", "hello"}
    surface = {str(c.get("display_name") or "").lower() for c in cast}
    assert not (noise & surface), surface & noise
    # No double-surname Watanabe shell
    assert not any("watanabe watanabe" in n for n in surface)
    # Places harvested for later chapters
    locs = " ".join(
        str(c.get("display_name") or "").lower()
        for c in proposal["candidates"]
        if c.get("kind_guess") == "location"
    )
    for place in ("market", "hotel", "park", "hangar", "convention"):
        assert place in locs, (place, locs)


def test_long_chapter_stays_one_scene_beats_subdivide() -> None:
    """Chapters stay one scene each; long bodies subdivide as beats only."""
    from pipeline.graph.extract.beats import extract_beats_for_scene

    body = " ".join(
        f"Sentence number {i} about Petey walking through the market toward the hotel."
        for i in range(400)
    )
    text = f"Chapter 1: Dense\n{body}\n\nChapter 2: Next\nShort follow-up."
    scenes = parse_scenes(text)
    assert len(scenes) == 2, [(s.get("title"), len(s.get("source_span") or "")) for s in scenes]
    titles = " ".join(str(s.get("title") or "") for s in scenes).lower()
    assert "chapter 1" in titles and "chapter 2" in titles
    # Long chapter produces multiple beats but stays capped
    beats = extract_beats_for_scene(scenes[0])
    assert 2 <= len(beats) <= 6, len(beats)
