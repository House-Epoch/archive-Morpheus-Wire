from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from web.admin_console import auth
from web import gateway_app


@pytest.mark.asyncio
@pytest.mark.parametrize('role', ['basic', 'premium', 'promoter', 'admin', 'super_admin'])
async def test_console_authorizes_only_admin_roles(monkeypatch, role):
    monkeypatch.setattr(auth, '_require_bearer', lambda request: 'test-session')
    monkeypatch.setattr(gateway_app, 'SUPER_ADMIN_EMAILS', set())
    monkeypatch.setattr(gateway_app, 'fetch_supabase_user', AsyncMock(return_value={
        'id': 'test-user', 'email': 'test@example.com'}))
    monkeypatch.setattr(gateway_app, 'fetch_access_grants', AsyncMock(return_value=[{'role': role}]))
    request = Request({'type': 'http', 'method': 'GET', 'path': '/api/team/teams', 'headers': []})
    if role in {'admin', 'super_admin'}:
        assert (await auth._fetch_viewer(request))['role'] == role
    else:
        with pytest.raises(HTTPException) as failure:
            await auth._fetch_viewer(request)
        assert failure.value.status_code == 403
