"""Origin policy for the endpoints authenticated by the refresh cookie."""

from __future__ import annotations

import pytest

from app.core.cookie_origin import is_trusted_cookie_request

ALLOWED = ["http://localhost:5173"]


@pytest.mark.parametrize(
    ("origin", "sec_fetch_site", "host", "expected"),
    [
        # Modern browsers: only a same-origin request may use the cookie.
        (None, "same-origin", "app.example.com", True),
        ("https://app.example.com", "same-origin", "app.example.com", True),
        # A sibling subdomain is "same-site": SameSite=strict lets the cookie
        # through, so this check is what stops it.
        ("https://evil.example.com", "same-site", "app.example.com", False),
        ("https://evil.test", "cross-site", "app.example.com", False),
        (None, "none", "app.example.com", False),
        # An explicitly configured frontend origin is always trusted.
        ("http://localhost:5173", "same-site", "localhost", True),
        # Older browsers without Sec-Fetch-Site: Origin host must match Host.
        # The port is ignored because the nginx proxy forwards Host without it.
        ("http://localhost:8088", None, "localhost", True),
        ("https://app.example.com", None, "app.example.com:443", True),
        ("https://evil.example.com", None, "app.example.com", False),
        ("null", None, "app.example.com", False),
        ("not a url", None, "app.example.com", False),
        ("https://app.example.com", None, None, False),
        # IPv6 literals keep their brackets in Host.
        ("http://[::1]:5173", None, "[::1]:8000", True),
        # No browser header at all: not a browser, so no CSRF to stop.
        (None, None, "app.example.com", True),
        (None, None, None, True),
    ],
)
def test_is_trusted_cookie_request(
    origin: str | None,
    sec_fetch_site: str | None,
    host: str | None,
    expected: bool,
) -> None:
    assert (
        is_trusted_cookie_request(
            origin=origin,
            sec_fetch_site=sec_fetch_site,
            host=host,
            allowed_origins=ALLOWED,
        )
        is expected
    )


def test_sec_fetch_site_is_case_insensitive() -> None:
    assert is_trusted_cookie_request(
        origin=None, sec_fetch_site="Same-Origin", host="h", allowed_origins=[]
    )
