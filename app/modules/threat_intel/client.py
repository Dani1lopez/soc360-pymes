from __future__ import annotations

import asyncio
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 50 MB hard cap
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RETRIES = 3


class ThreatIntelFetchError(Exception):
    """Raised when downloading a threat-intel feed fails."""


class DownloadSizeExceededError(ThreatIntelFetchError):
    """Raised when a threat-intel feed exceeds the 50 MB safety limit."""


@dataclass(frozen=True, slots=True)
class FetchResult:
    not_modified: bool
    content: bytes
    etag: str | None
    last_modified: str | None


def validate_feed_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Threat-intel feed URL must use HTTPS with a valid host: {url!r}")
    return url


async def fetch_feed(
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_retries: int = DEFAULT_MAX_RETRIES,
    backoff_base_seconds: float = 0.5,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FetchResult:
    """Download a feed over HTTPS without cross-host redirects, with retries and size cap."""
    validate_feed_url(url)
    headers: dict[str, str] = {"User-Agent": "SOC360-ThreatIntel/1.0"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(
                timeout=timeout_seconds,
                follow_redirects=False,
                transport=transport,
            ) as client:
                async with client.stream("GET", url, headers=headers) as response:
                    if response.status_code == 304:
                        return FetchResult(
                            not_modified=True,
                            content=b"",
                            etag=response.headers.get("etag") or etag,
                            last_modified=response.headers.get("last-modified") or last_modified,
                        )
                    if 300 <= response.status_code < 400:
                        raise ThreatIntelFetchError(
                            f"Redirects are forbidden for threat-intel feeds (HTTP {response.status_code})"
                        )
                    response.raise_for_status()

                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise DownloadSizeExceededError(
                                f"Feed exceeded max size of {max_bytes} bytes"
                            )
                        chunks.append(chunk)
                    return FetchResult(
                        not_modified=False,
                        content=b"".join(chunks),
                        etag=response.headers.get("etag"),
                        last_modified=response.headers.get("last-modified"),
                    )
        except DownloadSizeExceededError:
            raise
        except (httpx.HTTPError, ThreatIntelFetchError) as exc:
            last_exc = exc
            if attempt + 1 < max_retries:
                await asyncio.sleep(backoff_base_seconds * (2**attempt))

    raise ThreatIntelFetchError(f"Failed to fetch {url} after {max_retries} attempts: {last_exc}") from last_exc
