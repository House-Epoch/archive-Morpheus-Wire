"""Charge-rate console is super-admin only."""

from __future__ import annotations

from fastapi import HTTPException

from web.admin_console import rates


def test_list_rates_rejects_non_super_admin(monkeypatch) -> None:
    async def deny(_request):
        raise HTTPException(status_code=403, detail="super_admin_required")

    monkeypatch.setattr(rates, "_require_super_admin_viewer", deny)

    import asyncio

    from starlette.requests import Request

    scope = {"type": "http", "method": "GET", "path": "/", "headers": []}
    request = Request(scope)
    try:
        asyncio.run(rates.list_charge_rates("team", request))
    except HTTPException as exc:
        assert exc.status_code == 403
        assert exc.detail == "super_admin_required"
    else:
        raise AssertionError("expected 403")


def test_create_rate_requires_reason(monkeypatch) -> None:
    async def allow(_request):
        return {"email": "a@b.com", "role": "super_admin"}

    monkeypatch.setattr(rates, "_require_super_admin_viewer", allow)

    class _Req:
        async def json(self):
            return {"slot": "image_frame", "rateKind": "derived_markup"}

    import asyncio

    try:
        asyncio.run(rates.create_charge_rate("team", _Req()))  # type: ignore[arg-type]
    except HTTPException as exc:
        assert exc.status_code == 400
        assert exc.detail == "reason_required"
    else:
        raise AssertionError("expected 400")
