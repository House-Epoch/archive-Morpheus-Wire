from core.local_execution import local_generation_disabled
from web.workspace_phase_status import resolve_clean_phase_status


def test_local_dev_flag_does_not_disable_generation(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_ALLOW_GENERATION", raising=False)
    assert local_generation_disabled() is False


def test_submitted_concept_is_generating_on_the_production_status_ladder(monkeypatch) -> None:
    args = dict(
        has_skeleton=False,
        has_reference_assets=False,
        phase_2_complete=False,
        phase_3_complete=False,
        pre_assets_approved=False,
        has_submitted_concept=True,
    )
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")
    assert resolve_clean_phase_status({}, {}, **args) == "generating_assets"
    assert resolve_clean_phase_status({}, {}, phase_1_started=True, **args) == "generating_assets"
