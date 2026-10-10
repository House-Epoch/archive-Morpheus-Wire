"""Contract coverage for the stable Story Atom graph envelope."""

from __future__ import annotations

from pipeline.storyatom.v15_graph import graph_from_store_nodes


def test_graph_envelope_is_stable_for_empty_small_and_large_collections():
    expected_keys = {"format", "counts", "nodes", "edges"}
    samples = [
        [],
        [{"cid": "chr_0001", "type": "chr", "run": "run-a"}],
        [
            {"cid": f"chr_{index:04d}", "type": "chr", "run": "run-b"}
            for index in range(1, 101)
        ],
    ]

    for nodes in samples:
        graph = graph_from_store_nodes(nodes)
        assert set(graph) == expected_keys
        assert graph["format"] == "storyatom.graph/v1.5"
        assert graph["nodes"] == nodes
        assert graph["counts"]["nodes"] == len(nodes)
        assert graph["edges"] == []
    assert graph_from_store_nodes([])["counts"]["by_type"] == {}
    assert graph_from_store_nodes(samples[1])["counts"]["by_type"] == {"chr": 1}
    assert graph_from_store_nodes(samples[2])["counts"]["by_type"] == {"chr": 100}
