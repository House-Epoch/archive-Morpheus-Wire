from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_electron_default_caller_forwards_authorization_and_cli_preserves_order():
    preload = (ROOT / "apps/morpheus-studio/electron/preload.cjs").read_text(encoding="utf-8")
    main = (ROOT / "apps/morpheus-studio/electron/main.cjs").read_text(encoding="utf-8")
    local_pipeline = (ROOT / "apps/morpheus-studio/electron/local-pipeline.cjs").read_text(encoding="utf-8")
    cli = (ROOT / "cli/morpheus_cli.py").read_text(encoding="utf-8")
    channels = (ROOT / "apps/morpheus-studio/electron/studio-channels.cjs").read_text(encoding="utf-8")
    # The renderer's `authorized` flag becomes mediaAuthorized, then the CLI's --authorize-media.
    assert "'pipeline:runStage'" in preload and "mediaAuthorized: authorized === true" in channels
    assert "createStudioChannels" in main
    assert "--authorize-media" in local_pipeline and "args.authorize_media" in cli
    assert "run_render_references" in str((ROOT / "pipeline/local_runner.py").read_text(encoding="utf-8"))
    runner = (ROOT / "pipeline/local_runner.py").read_text(encoding="utf-8")
    assert runner.index("run_render_references") < runner.index("run_render_frames") < runner.index("run_render_video")
