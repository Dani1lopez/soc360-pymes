from __future__ import annotations

import httpx
import pytest

from app.core.config import Settings
from app.modules.threat_intel.client import fetch_feed, validate_feed_url


@pytest.mark.parametrize(
    "url",
    [
        "http://www.cisa.gov/feed",
        "https://user:password@www.cisa.gov/feed",
        "https://user@www.cisa.gov/feed",
        "https://@www.cisa.gov/feed",
        "https:///feed",
        "https://:443/feed",
    ],
)
def test_validate_feed_url_requires_https_host_and_no_userinfo(url: str) -> None:
    with pytest.raises(ValueError):
        validate_feed_url(url, allowed_hosts=["www.cisa.gov"])


@pytest.mark.parametrize(
    ("authority", "host"),
    [
        ("127.0.0.1", "127.0.0.1"),
        ("10.0.0.1", "10.0.0.1"),
        ("169.254.169.254", "169.254.169.254"),
        ("[::1]", "::1"),
        ("[::ffff:127.0.0.1]", "::ffff:127.0.0.1"),
    ],
)
def test_validate_feed_url_rejects_non_global_ips_even_if_allowed(
    authority: str, host: str
) -> None:
    with pytest.raises(ValueError, match="global IP"):
        validate_feed_url(f"https://{authority}/feed", allowed_hosts=[host])


@pytest.mark.parametrize("host", ["feeds.example", "sub.www.cisa.gov", "www.cisa.gov.example"])
def test_validate_feed_url_requires_exact_allowlist_match(host: str) -> None:
    with pytest.raises(ValueError, match="allowlist"):
        validate_feed_url(f"https://{host}/feed", allowed_hosts=["www.cisa.gov"])


def test_validate_feed_url_normalizes_host_for_allowlist_matching() -> None:
    url = "https://WWW.CISA.GOV.:443/feed"
    assert validate_feed_url(url, allowed_hosts=["WWW.CISA.GOV."]) == url


def test_validate_feed_url_accepts_allowlisted_global_ip() -> None:
    url = "https://8.8.8.8/feed"
    assert validate_feed_url(url, allowed_hosts=["8.8.8.8"]) == url


@pytest.mark.parametrize("field", ["THREAT_INTEL_KEV_URL", "THREAT_INTEL_EPSS_URL"])
def test_validate_feed_url_accepts_default_urls(field: str) -> None:
    url = Settings.model_fields[field].default
    allowed_hosts = Settings.model_fields["THREAT_INTEL_ALLOWED_HOSTS"].default
    assert validate_feed_url(url, allowed_hosts=allowed_hosts) == url


async def test_fetch_feed_rejects_unlisted_host_before_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail(f"Unexpected request to {request.url}")

    with pytest.raises(ValueError, match="allowlist"):
        await fetch_feed(
            "https://feeds.example/feed",
            allowed_hosts=["www.cisa.gov"],
            transport=httpx.MockTransport(handler),
        )
