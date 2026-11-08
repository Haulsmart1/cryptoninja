from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Header, HTTPException

from config import settings

# Kept only in process memory, updated only after /auth/v1/user verifies a token.
# Background reads use this user's token too; expiry fails closed under RLS.
_user_tokens: dict[str, str] = {}


def get_user_access_token(user_id: str) -> str:
    token = _user_tokens.get(user_id)
    if not token:
        raise HTTPException(401, "Your session has expired. Please sign in again.")
    return token


async def require_user_id(authorization: Annotated[str | None, Header(alias="Authorization")] = None) -> str:
    scheme, separator, token = (authorization or "").partition(" ")
    if separator != " " or scheme.lower() != "bearer" or not token.strip() or " " in token.strip():
        raise HTTPException(401, "A valid Bearer token is required.")
    if not settings.supabase_url or not settings.supabase_service_key:
        raise HTTPException(503, "Supabase authentication is not configured.")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{settings.supabase_url.rstrip('/')}/auth/v1/user", headers={
                "apikey": settings.supabase_service_key, "Authorization": f"Bearer {token.strip()}",
            })
        if response.status_code in {400, 401, 403}:
            raise HTTPException(401, "Your session is invalid or expired. Please sign in again.")
        if response.status_code != 200:
            raise HTTPException(503, "Authentication service is unavailable.")
        user_id = str(UUID(response.json()["id"]))
    except httpx.HTTPError as error:
        raise HTTPException(503, "Authentication service is unavailable.") from error
    except (ValueError, TypeError, KeyError) as error:
        raise HTTPException(503, "Authentication service returned an invalid response.") from error
    _user_tokens[user_id] = token.strip()
    return user_id
