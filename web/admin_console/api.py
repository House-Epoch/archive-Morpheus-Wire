"""Shared Admin Console API routers."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/team", tags=["admin-console"])
admin_router = APIRouter(prefix="/api/admin", tags=["admin-console"])
