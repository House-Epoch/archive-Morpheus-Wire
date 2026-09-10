from unittest.mock import AsyncMock, Mock
import threading

import pytest

import web.gateway_app as gateway


@pytest.mark.asyncio
async def test_leftover_local_dev_flag_does_not_skip_shared_maintenance(monkeypatch, tmp_path):
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")
    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.setattr(gateway, name, "configured-for-test")
    monkeypatch.setattr(gateway, "get_http_client", Mock())
    monkeypatch.setattr(gateway, "get_supabase_http_client", Mock())
    main_thread = threading.get_ident()
    warmed = []

    def warm_payment_client():
        assert threading.get_ident() != main_thread
        warmed.append(True)

    def install_watchdog(_service):
        assert warmed == [True]

    monkeypatch.setattr("core.payments.get_payment_gateway", warm_payment_client)
    monkeypatch.setattr("core.loop_watchdog.install_loop_watchdog", install_watchdog)
    sink = Mock()
    monkeypatch.setattr(gateway, "install_pipeline_event_sink", sink)
    bucket = AsyncMock()
    prune = AsyncMock(return_value=0)
    monkeypatch.setattr(gateway.media_mirror, "ensure_bucket_exists", bucket)
    monkeypatch.setattr(gateway, "prune_expired_idempotency_cache", prune)
    monkeypatch.setattr(gateway.asyncio, "create_task", Mock())
    monkeypatch.setattr(gateway, "_attach_alerts_to_registered_breakers", lambda: 0)
    await gateway.startup_event()
    sink.assert_called_once()
    bucket.assert_awaited()
    prune.assert_awaited()


@pytest.mark.asyncio
async def test_loopback_mode_still_requires_real_cloud_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")
    monkeypatch.delenv(gateway.ALLOW_UNCONFIGURED_SUPABASE_ENV, raising=False)
    monkeypatch.setattr(gateway, "SUPABASE_URL", "")
    monkeypatch.setattr(gateway, "get_http_client", Mock())
    monkeypatch.setattr(gateway, "get_supabase_http_client", Mock())
    with pytest.raises(SystemExit):
        await gateway.startup_event()
