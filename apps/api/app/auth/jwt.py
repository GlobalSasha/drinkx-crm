"""JWT verification.

Supports both:
- Legacy HS256 (shared SUPABASE_JWT_SECRET) — used by older Supabase projects
- Modern asymmetric (ES256, RS256) via the project's JWKS endpoint at
  ${SUPABASE_URL}/auth/v1/.well-known/jwks.json — used by all new Supabase
  projects since they switched away from shared HS256 secrets.

Stub mode (ADR-014) is on while neither SUPABASE_JWT_SECRET nor SUPABASE_URL
is configured — every request returns a fixed dev identity. Stub mode is
never allowed in production (APP_ENV=production): if Supabase env is
missing there, requests fail loud with a 500 instead of silently
authenticating as the stub user (plan 013 / B10).
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import httpx
import structlog
from fastapi import HTTPException, status
from jose import JWTError, jwt

from app.config import get_settings

log = structlog.get_logger()


_JWKS_TTL_SECONDS = 600  # 10 min — Supabase rotates rarely
# После неудачного обновления пробуем снова через полминуты, а не на
# каждом запросе: пока Supabase недоступен, работаем по прежним ключам.
_JWKS_RETRY_AFTER_FAILURE_SEC = 30.0
_JWKS_CACHE: dict[str, Any] = {"data": None, "fetched_at": 0.0}


@dataclass(frozen=True, slots=True)
class TokenClaims:
    """Subset of JWT claims we care about."""

    sub: str  # Supabase user id (uuid)
    email: str
    name: str = ""
    is_stub: bool = False


def _is_stub_mode() -> bool:
    s = get_settings()
    if s.supabase_jwt_secret or s.supabase_url:
        return False
    if s.app_env == "production":
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="auth misconfigured: SUPABASE_URL/JWT secret unset in production",
        )
    return True


def _stub_claims() -> TokenClaims:
    return TokenClaims(
        sub="00000000-0000-0000-0000-000000000001",
        email="dev@drinkx.tech",
        name="Dev User",
        is_stub=True,
    )


async def _fetch_jwks(force: bool = False) -> dict[str, Any]:
    """Fetch the project JWKS. Cached for _JWKS_TTL_SECONDS; pass force=True
    to bypass the cache (used to recover from a Supabase key rotation that
    arrives mid-TTL — see _key_for_kid)."""
    now = time.time()
    cached = _JWKS_CACHE.get("data")
    fetched_at = _JWKS_CACHE.get("fetched_at", 0.0)
    if not force and cached is not None and (now - fetched_at) < _JWKS_TTL_SECONDS:
        return cached  # type: ignore[no-any-return]

    s = get_settings()
    if not s.supabase_url:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="SUPABASE_URL not configured",
        )

    url = f"{s.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
    except (httpx.HTTPError, ValueError) as e:
        if cached is not None:
            # Секундный сбой связи с Supabase не должен ронять вход: ключи
            # меняются редко, а при настоящей смене новый ключ подтянет
            # принудительное обновление из _key_for_kid.
            _JWKS_CACHE["fetched_at"] = now - _JWKS_TTL_SECONDS + _JWKS_RETRY_AFTER_FAILURE_SEC
            log.warning("jwks.refresh_failed_using_cached", error=str(e))
            return cached  # type: ignore[no-any-return]
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"failed to fetch JWKS: {e}",
        )

    _JWKS_CACHE["data"] = data
    _JWKS_CACHE["fetched_at"] = now
    return data


# A forced JWKS refresh is an outbound HTTPS call that any unauthenticated
# caller can trigger by sending a token with a made-up `kid`. One per minute
# is plenty for a real key rotation and useless as an amplifier.
_JWKS_FORCE_COOLDOWN_SEC = 60.0
_JWKS_FORCE_LOCK = asyncio.Lock()


def _find_key(jwks: dict[str, Any] | None, kid: str | None) -> dict[str, Any] | None:
    for k in (jwks or {}).get("keys", []):
        if k.get("kid") == kid:
            return k  # type: ignore[no-any-return]
    return None


async def _key_for_kid(kid: str | None) -> dict[str, Any] | None:
    """Look up a JWK by its `kid`. On a miss, re-fetch the JWKS once (bypass
    cache) to handle the case where Supabase has rotated keys mid-TTL —
    without this, a key rotation would 401 every request for up to 10 min.

    The forced re-fetch is serialized and rate-limited: see
    `_JWKS_FORCE_COOLDOWN_SEC`."""
    key = _find_key(await _fetch_jwks(), kid)
    if key is not None:
        return key
    async with _JWKS_FORCE_LOCK:
        # Whoever held the lock before us may have just refreshed the keys.
        key = _find_key(_JWKS_CACHE.get("data"), kid)  # type: ignore[arg-type]
        if key is not None:
            return key
        now = time.time()
        if now - _JWKS_CACHE.get("last_force_at", 0.0) < _JWKS_FORCE_COOLDOWN_SEC:
            return None
        # Stamped before the call: a failed refresh counts against the
        # cooldown too, or an outage would turn every bad token into a fetch.
        _JWKS_CACHE["last_force_at"] = now
        return _find_key(await _fetch_jwks(force=True), kid)


async def verify_token(token: str | None) -> TokenClaims:
    """Verify a Supabase access token and return claims.

    Raises HTTPException(401) on invalid/missing token. In stub mode falls
    back to a fixed dev identity (for local development before Supabase is
    configured).
    """
    if _is_stub_mode():
        return _stub_claims()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="missing token"
        )

    # Read header (without verifying) to choose verification path
    try:
        header = jwt.get_unverified_header(token)
    except JWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"invalid token header: {e}",
        )

    alg = header.get("alg", "")
    kid = header.get("kid")
    s = get_settings()

    try:
        if alg == "HS256":
            # Legacy shared-secret path
            if not s.supabase_jwt_secret:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="HS256 token but no SUPABASE_JWT_SECRET configured",
                )
            payload = jwt.decode(
                token,
                s.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
        elif alg in ("ES256", "RS256"):
            # Asymmetric path — fetch JWK by kid from JWKS
            key = await _key_for_kid(kid)
            if key is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"invalid token: no JWK matching kid={kid}",
                )
            payload = jwt.decode(
                token,
                key,
                algorithms=[alg],
                audience="authenticated",
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"invalid token: unsupported alg={alg!r}",
            )
    except JWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=f"invalid token: {e}"
        )

    sub = payload.get("sub")
    email = payload.get("email")
    if not sub or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="token missing sub/email"
        )

    return TokenClaims(
        sub=str(sub),
        email=str(email),
        name=str(
            payload.get("user_metadata", {}).get("full_name")
            or payload.get("name")
            or ""
        ),
    )
