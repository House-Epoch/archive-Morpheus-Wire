"""
Public auth-related endpoints for Project Greenlight.

These endpoints do NOT require authentication and are used
by the login page to check whitelist status before signup.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from greenlight.core.supabase_client import get_admin_client

router = APIRouter()


class CheckWhitelistRequest(BaseModel):
    email: str


@router.post("/check-whitelist")
async def check_whitelist(request: CheckWhitelistRequest):
    """
    Check if an email is in the approved whitelist.
    Public endpoint — no auth required.
    """
    client = get_admin_client()
    result = (
        client.table("approved_emails")
        .select("id")
        .ilike("email", request.email.strip())
        .maybe_single()
        .execute()
    )
    return {"approved": result.data is not None}
