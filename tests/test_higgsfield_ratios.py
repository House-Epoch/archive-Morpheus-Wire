import pytest

from pipeline.media.higgsfield_ratios import select_reference_ratio


def test_cast_ratio_falls_back_deterministically():
    assert select_reference_ratio("cast", ["1:1", "3:4", "2:3"]) == {
        "asset_kind": "cast", "requested_order": ["9:16", "3:4", "2:3"],
        "selected": "3:4", "fallback_index": 1,
    }


@pytest.mark.parametrize(("kind", "supported", "selected"), [
    ("cast", ["9:16"], "9:16"), ("prop", ["1:1"], "1:1"), ("location", ["16:9"], "16:9"),
])
def test_reference_asset_defaults(kind, supported, selected):
    assert select_reference_ratio(kind, supported)["selected"] == selected


def test_ratio_refuses_unsupported_request():
    with pytest.raises(ValueError, match="supports none"):
        select_reference_ratio("cast", ["1:1"])
