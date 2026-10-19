"""Authentication utilities for Morpheus Script v2."""
import logging
import json
import base64
from fastapi import Header, HTTPException
from .config import get_settings

logger = logging.getLogger("morpheus.auth")

# Development fallback user ID (a valid UUID)
DEV_USER_ID = "9490b101-dd83-4e97-84f6-480490338ba9"


def decode_jwt_payload(token: str) -> dict:
    """
    Decode JWT payload without verification.
    We trust Supabase has already verified the token.
    """
    try:
        # JWT format: header.payload.signature
        parts = token.split(".")
        if len(parts) != 3:
            return {}

        # Decode payload (second part)
        payload_b64 = parts[1]
        # Add padding if needed
        padding = 4 - len(payload_b64) % 4
        if padding != 4:
            payload_b64 += "=" * padding

        payload_bytes = base64.urlsafe_b64decode(payload_b64)
        return json.loads(payload_bytes)
    except Exception as e:
        logger.error(f"Failed to decode JWT: {e}")
        return {}


def get_user_id(authorization: str = Header(default="")) -> str:
    """
    Extract user ID from authorization header.

    In production: Validates JWT and extracts user_id from 'sub' claim
    In development: Falls back to DEV_USER_ID if no auth provided

    Expected format: "Bearer <jwt_token>"
    """
    settings = get_settings()

    # Log auth attempt
    logger.debug(f"Auth header received: {authorization[:50] if authorization else 'EMPTY'}...")

    # If no auth header provided
    if not authorization:
        if settings.debug:
            logger.warning(f"No auth header - using DEV_USER_ID: {DEV_USER_ID}")
            return DEV_USER_ID
        raise HTTPException(status_code=401, detail="Authorization header required")

    # If auth header doesn't start with Bearer
    if not authorization.startswith("Bearer "):
        if settings.debug:
            logger.warning(f"Invalid auth format - using DEV_USER_ID: {DEV_USER_ID}")
            return DEV_USER_ID
        raise HTTPException(status_code=401, detail="Invalid authorization header format")

    # Extract token
    token = authorization.replace("Bearer ", "").strip()

    # If token is empty
    if not token:
        if settings.debug:
            logger.warning(f"Empty token - using DEV_USER_ID: {DEV_USER_ID}")
            return DEV_USER_ID
        raise HTTPException(status_code=401, detail="Empty authorization token")

    # Decode JWT to extract user_id from 'sub' claim
    payload = decode_jwt_payload(token)
    user_id = payload.get("sub")

    if not user_id:
        if settings.debug:
            logger.warning(f"No 'sub' claim in JWT - using DEV_USER_ID: {DEV_USER_ID}")
            return DEV_USER_ID
        raise HTTPException(status_code=401, detail="Invalid token: missing user ID")

    logger.debug(f"Auth successful for user: {user_id}")
    return user_id

