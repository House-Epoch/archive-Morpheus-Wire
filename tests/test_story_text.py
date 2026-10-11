from pipeline.directing.story_text import entity_names, humanize


def test_ids_become_names_or_plain_words() -> None:
    names = entity_names({"cast": {"cast_courier": {"name": "The Courier"}}, "props": {"prop_core": {"name": "the AI core"}}})
    line = "cast_courier lifts prop_core in mode_core_active at subloc_night_market_stall past xtr_stall_keeper"
    assert humanize(line, names) == "The Courier lifts the AI core in core active at night market stall past stall keeper"


def test_moment_ids_read_as_moments() -> None:
    assert humanize("from chr_0001 -> chr_0011 and chr_0004") == "from moments 1–11 and moment 4"
