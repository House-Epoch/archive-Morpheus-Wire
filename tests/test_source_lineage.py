from pipeline.storyatom.source_lineage import (
    SourceLineageError,
    excerpt_sha256,
    validate_projected_graph_lineage,
    validate_source_span,
)


def _grid(n: int) -> dict:
    return {
        "format": "storyatom.grid/v1.5",
        "rows": [{"r": i, "text": f"row {i:04d}".ljust(72)} for i in range(1, n + 1)],
    }


def test_valid_range_is_accepted():
    validate_source_span(start=20, end=30, source_line_count=100)


def test_end_past_source_is_invalid_source_span():
    try:
        validate_source_span(start=95, end=110, source_line_count=100)
    except SourceLineageError as exc:
        assert exc.code == "invalid_source_span"
    else:
        raise AssertionError("expected invalid_source_span")


def test_start_past_source_is_invalid_source_span():
    try:
        validate_source_span(start=101, end=105, source_line_count=100)
    except SourceLineageError as exc:
        assert exc.code == "invalid_source_span"
    else:
        raise AssertionError("expected invalid_source_span")


def test_reversed_span_is_invalid():
    try:
        validate_source_span(start=50, end=40, source_line_count=100)
    except SourceLineageError as exc:
        assert exc.code == "invalid_source_span"
    else:
        raise AssertionError("expected invalid_source_span")


def test_different_source_revision_is_stale():
    try:
        validate_source_span(
            start=20, end=30, source_line_count=100,
            source_revision="R1", expected_source_revision="R2",
        )
    except SourceLineageError as exc:
        assert exc.code == "stale_source_revision"
    else:
        raise AssertionError("expected stale_source_revision")


def test_wrong_excerpt_hash_is_source_hash_mismatch():
    try:
        validate_source_span(
            start=20, end=30, source_line_count=100,
            excerpt_hash="aa" * 32, expected_excerpt_hash="bb" * 32,
        )
    except SourceLineageError as exc:
        assert exc.code == "source_hash_mismatch"
    else:
        raise AssertionError("expected source_hash_mismatch")


def test_cho_0006_style_claim_never_clamps():
    grid = _grid(2765)
    source = {"format": "ms.production_source/v1", "grid": grid, "source_sha256": "src-rev"}
    graph = {"nodes": [{"cid": "cho_0006", "fields": {"extent": [2782, 2790]}}]}
    try:
        validate_projected_graph_lineage(graph, source)
    except SourceLineageError as exc:
        assert exc.code == "invalid_source_span"
        assert "2782-2790" in str(exc)
        assert "2765" in str(exc)
    else:
        raise AssertionError("expected invalid_source_span")


def test_matching_excerpt_hash_is_accepted():
    grid = _grid(100)
    digest = excerpt_sha256(grid["rows"], 20, 30)
    graph = {"nodes": [{"cid": "cho_0001", "fields": {
        "extent": [20, 30],
        "source": {"revision": "rev", "excerpt_sha256": digest},
    }}]}
    validate_projected_graph_lineage(graph, {"grid": grid, "source_sha256": "rev"})
