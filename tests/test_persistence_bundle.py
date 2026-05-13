from persistence import (
    PersistenceBundle,
    bundle_from_client,
    get_assets_persistence,
    get_persistence_bundle,
    get_usage_persistence,
)
from persistence.alpha import Alpha
from persistence.assets import Assets
from persistence.usage import Usage
from supabase_persistence import SupabasePersistence, SupabaseSettings


def _client() -> SupabasePersistence:
    return SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )


def test_persistence_bundle_exposes_domain_views_over_same_client():
    client = _client()

    bundle = bundle_from_client(client)

    assert isinstance(bundle, PersistenceBundle)
    assert bundle.client is client
    assert bundle.projects is client
    assert bundle.usage is client
    assert bundle.assets is client
    assert bundle.alpha is client
    assert isinstance(bundle.usage, Usage)
    assert isinstance(bundle.assets, Assets)
    assert isinstance(bundle.alpha, Alpha)


def test_persistence_bundle_rejects_incomplete_client():
    class Partial:
        pass

    try:
        PersistenceBundle.from_client(Partial())  # type: ignore[arg-type]
    except TypeError as exc:
        assert "projects domain" in str(exc)
    else:
        raise AssertionError("expected TypeError for incomplete persistence client")


def test_runtime_domain_accessors_return_bundle_domains(monkeypatch):
    import supabase_persistence

    client = _client()
    monkeypatch.setattr(supabase_persistence, "get_supabase_persistence", lambda http_client=None: client)

    bundle = get_persistence_bundle()

    assert bundle is not None
    assert bundle.client is client
    assert get_usage_persistence() is client
    assert get_assets_persistence() is client
