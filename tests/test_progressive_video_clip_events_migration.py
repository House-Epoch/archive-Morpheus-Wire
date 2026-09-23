from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "supabase" / "migrations" / "20260922173000_ms_progressive_video_clip_events.sql"


def test_progressive_event_constraints_and_reconciler_distinguish_clip_from_reference() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()

    assert "'video_clip'" in sql
    assert "check (kind in (" in sql
    assert "when 'frame' then 'frame'" in sql
    assert "when 'clip' then 'video_clip'" in sql
    assert "where m.run_id=p_run_id and m.target_kind in ('frame', 'clip')" in sql
    assert 'm.id::text' in sql
    assert "jsonb_build_object('target_kind', m.target_kind, 'target_id', m.target_id)" in sql
    assert "metadata->>'target_kind' = 'clip'" in sql
    assert "set kind = 'video_clip'" in sql
    assert 'after insert on public.morpheuswire_production_generated_media' in sql
    assert "else 'reference_asset'" not in sql


def test_project_stream_still_accepts_real_reference_asset_events() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "'reference_asset'" in sql
    # Generated-media reconciliation is limited to frame/clip. Reference
    # assets retain their separate explicit project-event kind.
    assert "when 'reference_asset'" not in sql
