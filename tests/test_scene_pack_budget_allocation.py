from __future__ import annotations

from pipeline.graph.scene_map.pack_builder import _allocated_budget


def test_scene_pack_budget_never_exceeds_total_when_budget_is_below_scene_count() -> None:
    allocations = [
        _allocated_budget(scene_number, 5, 3, {})
        for scene_number in range(1, 6)
    ]

    assert sum(value or 0 for value in allocations) == 3
    assert set(allocations) <= {0, 1}


def test_scene_pack_explicit_values_are_normalized_as_weights() -> None:
    explicit = {1: 10, 2: 1, 3: 1}
    allocations = [
        _allocated_budget(scene_number, 3, 6, explicit)
        for scene_number in range(1, 4)
    ]

    assert sum(value or 0 for value in allocations) == 6
    assert allocations[0] > allocations[1]
    assert allocations[0] > allocations[2]
