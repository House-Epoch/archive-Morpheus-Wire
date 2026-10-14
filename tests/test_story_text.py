from pipeline.directing.story_text import entity_names, humanize


def test_ids_become_names_or_plain_words() -> None:
    names = entity_names({"cast": {"cast_courier": {"name": "The Courier"}}, "props": {"prop_core": {"name": "the AI core"}}})
    line = "cast_courier lifts prop_core in mode_core_active at subloc_night_market_stall past xtr_stall_keeper"
    assert humanize(line, names) == "The Courier lifts the AI core in core active at night market stall past stall keeper"


def test_moment_ids_read_as_moments() -> None:
    assert humanize("from chr_0001 -> chr_0011 and chr_0004") == "from moments 1–11 and moment 4"


def test_humanize_does_not_repeat_words_the_sentence_already_says() -> None:
    from pipeline.directing.story_text import humanize

    names = {"prop_glass_bottle": "the glowing glass bottle", "loc_lighthouse": "the lighthouse"}
    assert humanize("looking down at the glowing prop_glass_bottle below the loc_lighthouse", names) == (
        "looking down at the glowing glass bottle below the lighthouse")
    assert humanize("he lifts prop_glass_bottle", names) == "he lifts the glowing glass bottle"
