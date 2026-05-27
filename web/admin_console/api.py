"""Shared Admin Console API router."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/team", tags=["admin-console"])

