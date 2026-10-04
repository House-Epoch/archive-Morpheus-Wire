import httpx
import pytest

from persistence.client import SupabaseClient, SupabaseSettings, _database_code, _postgrest_code
from core.cloud_errors import SupabaseRequestError


@pytest.mark.parametrize("code", [None, 205, {}, "PGRST20", "PGRST205secret", "PGRST2\u0660\u0665", "pgrst205", "PGRST2_5"])
def test_invalid_postgrest_codes_are_not_trusted(code):
    response = httpx.Response(404, json={"code": code})
    assert _postgrest_code(response) is None
    assert SupabaseRequestError("private", postgrest_code=code).postgrest_code is None


@pytest.mark.asyncio
async def test_table_cache_failure_carries_typed_code_through_real_transport():
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(404, json={"code": "PGRST205", "message": "private"}, request=request)
    client = SupabaseClient(SupabaseSettings("https://example.supabase.co", "synthetic", "assets", "exports", 3600),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    try:
        with pytest.raises(SupabaseRequestError) as caught:
            await client.select_rows("morpheuswire_human_edit_policy", filters={})
        assert caught.value.status_code == 404
        assert caught.value.postgrest_code == "PGRST205"
        assert caught.value.database_code is None
        assert len(requests) == 1
    finally:
        await client.aclose()


def test_postgrest_code_does_not_replace_sqlstate_recovery_contract():
    response = httpx.Response(409, json={"code": "55P03"})
    assert _database_code(response) == "55P03"
    assert _postgrest_code(response) is None
    assert _postgrest_code(httpx.Response(404, text="PGRST205")) is None

