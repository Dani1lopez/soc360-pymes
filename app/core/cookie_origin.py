"""Origin check for endpoints authenticated by the refresh cookie.

The refresh cookie is ``SameSite=strict``, which stops cross-site requests but
not a sibling subdomain: ``evil.example.com`` and ``app.example.com`` are the
same *site*, so the browser still attaches the cookie. Endpoints that act on
that cookie (refresh, logout) therefore also require the browser's own
statement that the request comes from the same *origin*.

The access token travels in the ``Authorization`` header, which a browser
never adds on its own, so the other endpoints are not exposed to CSRF.
"""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def _hostname(value: str) -> str | None:
    try:
        return urlsplit(value).hostname
    except ValueError:
        return None


def is_trusted_cookie_request(
    *,
    origin: str | None,
    sec_fetch_site: str | None,
    host: str | None,
    allowed_origins: Sequence[str],
) -> bool:
    """Whether a request may act on the refresh cookie.

    1. An origin listed in ``CORS_ORIGINS`` is trusted.
    2. A browser that sends ``Sec-Fetch-Site`` (all current ones) must say
       ``same-origin``; ``same-site`` is exactly the sibling-subdomain case.
    3. An older browser sends only ``Origin``: its host must match ``Host``.
       Ports are ignored because the nginx proxy forwards ``Host`` without one.
    4. With neither header the client is not a browser, so there is no
       ambient cookie to abuse.
    """
    if origin is not None and origin in allowed_origins:
        return True
    if sec_fetch_site is not None:
        return sec_fetch_site.strip().lower() == "same-origin"
    if origin is None:
        return True
    if host is None:
        return False
    origin_host = _hostname(origin)
    request_host = _hostname(f"//{host}")
    return origin_host is not None and origin_host == request_host


async def require_trusted_cookie_origin(request: Request) -> None:
    """FastAPI dependency: 403 for cross-origin browser requests."""
    headers = request.headers
    if is_trusted_cookie_request(
        origin=headers.get("origin"),
        sec_fetch_site=headers.get("sec-fetch-site"),
        host=headers.get("host"),
        allowed_origins=settings.CORS_ORIGINS,
    ):
        return
    logger.warning(
        "cookie_origin_rejected",
        path=request.url.path,
        sec_fetch_site=headers.get("sec-fetch-site"),
    )
    raise HTTPException(status_code=403, detail="Origen no permitido")
