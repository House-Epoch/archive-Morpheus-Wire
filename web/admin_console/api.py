"""Shared Team Console API router."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/team", tags=["team-console"])

