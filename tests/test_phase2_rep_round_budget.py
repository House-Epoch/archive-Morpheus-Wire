from pipeline import legacy_runner as run_pipeline


def test_phase2_schema_rep_defaults_to_one_clean_wave():
    min_rounds, round_limit = run_pipeline._schema_rep_round_budget(None, None)

    assert min_rounds == 1
    assert round_limit == 7


def test_phase2_schema_rep_min_rounds_are_separate_from_cap():
    min_rounds, round_limit = run_pipeline._schema_rep_round_budget("7", "2")

    assert min_rounds == 2
    assert round_limit == 7


def test_phase2_schema_rep_min_rounds_raise_lower_cap():
    min_rounds, round_limit = run_pipeline._schema_rep_round_budget("1", "3")

    assert min_rounds == 3
    assert round_limit == 3


def test_phase2_schema_rep_unlimited_keeps_minimum_clean_waves():
    min_rounds, round_limit = run_pipeline._schema_rep_round_budget("unlimited", "2")

    assert min_rounds == 2
    assert round_limit is None
