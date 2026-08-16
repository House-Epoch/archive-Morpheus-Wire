from __future__ import annotations

from pathlib import Path

from pipeline.storyatom.v15_graph import find_sandbox_dir


def test_find_sandbox_dir_ignores_a_graph_file_removed_during_hydration(
    tmp_path: Path,
    monkeypatch,
) -> None:
    stable = tmp_path / "story_atom" / "stable"
    stable_graph = stable / "graph"
    stable_graph.mkdir(parents=True)
    (stable_graph / "project_graph.json").write_text("{}", encoding="utf-8")

    hydrating = tmp_path / "story_atom" / "hydrating"
    hydrating_graph = hydrating / "graph"
    hydrating_graph.mkdir(parents=True)
    replaced_file = hydrating_graph / "generation_packages.json"
    replaced_file.write_text("{}", encoding="utf-8")

    original_stat = Path.stat
    replaced_stat_calls = 0

    def stat_with_hydration_race(self: Path, *args, **kwargs):
        nonlocal replaced_stat_calls
        if self == replaced_file:
            replaced_stat_calls += 1
            if replaced_stat_calls >= 2:
                raise FileNotFoundError(str(self))
        return original_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat_with_hydration_race)

    assert find_sandbox_dir(tmp_path) == stable
    assert replaced_stat_calls >= 2
