"""Certificate Transparency log client for crt.sh (F09).

Implements:
- Global rate-limiting interval (default 1 req/s)
- Exponential backoff on HTTP 429 / 5xx / transient timeouts
- Strict response size cap (streaming read, never buffers unbounded bodies)
- Graceful error reporting via CrtShError so callers can degrade to DNS-only
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable

import httpx

DEFAULT_CRTSH_BASE_URL = "https://crt.sh"
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MiB
DEFAULT_MIN_INTERVAL_SECONDS = 1.0


class CrtShError(RuntimeError):
    """Raised when querying crt.sh fails or returns unusable data."""


class CrtShClient:
    """Async client for crt.sh JSON API with backoff and size cap."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_CRTSH_BASE_URL,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max(1, max_retries)
        self._max_response_bytes = max_response_bytes
        self._min_interval = max(0.0, min_interval_seconds)
        self._transport = transport
        self._sleep = sleep_fn
        self._last_request_at: float = 0.0
        self._lock = asyncio.Lock()

    async def _throttle(self) -> None:
        if self._min_interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_request_at
            if self._last_request_at > 0 and elapsed < self._min_interval:
                await self._sleep(self._min_interval - elapsed)
            self._last_request_at = time.monotonic()

    async def query_domain(self, domain: str) -> set[str]:
        """Query crt.sh for certificates matching `%<stem>%` and return hostnames."""
        cleaned = domain.strip().lower().rstrip(".")
        stem = cleaned.split(".")[0] or cleaned
        url = f"{self._base_url}/"
        params = {"q": f"%{stem}%", "output": "json"}
        last_error: str = "crt.sh request failed"

        async with httpx.AsyncClient(
            timeout=self._timeout,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            for attempt in range(self._max_retries):
                await self._throttle()
                try:
                    async with client.stream("GET", url, params=params) as response:
                        if response.status_code == 429 or response.status_code >= 500:
                            last_error = (
                                f"crt.sh returned HTTP {response.status_code}"
                            )
                            if attempt + 1 < self._max_retries:
                                delay = self._compute_backoff(
                                    attempt, response.headers.get("Retry-After")
                                )
                                await self._sleep(delay)
                                continue
                            raise CrtShError(last_error)

                        if response.status_code != 200:
                            raise CrtShError(
                                f"crt.sh returned unexpected HTTP {response.status_code}"
                            )

                        raw = await self._read_bounded(response)
                        return self._parse_domains(raw)
                except CrtShError:
                    raise
                except httpx.TimeoutException as exc:
                    last_error = f"crt.sh timeout: {exc}"
                    if attempt + 1 < self._max_retries:
                        await self._sleep(self._compute_backoff(attempt, None))
                        continue
                    raise CrtShError(last_error) from exc
                except httpx.HTTPError as exc:
                    last_error = f"crt.sh HTTP error: {exc}"
                    if attempt + 1 < self._max_retries:
                        await self._sleep(self._compute_backoff(attempt, None))
                        continue
                    raise CrtShError(last_error) from exc

        raise CrtShError(last_error)

    def _compute_backoff(self, attempt: int, retry_after: str | None) -> float:
        base = float(2**attempt)
        if retry_after is not None:
            try:
                parsed = float(retry_after)
                if parsed > 0:
                    return max(base, min(parsed, 60.0))
            except ValueError:
                pass
        return base

    async def _read_bounded(self, response: httpx.Response) -> bytes:
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > self._max_response_bytes:
                raise CrtShError(
                    f"crt.sh response exceeded max size of {self._max_response_bytes} bytes"
                )
            chunks.append(chunk)
        return b"".join(chunks)

    @staticmethod
    def _parse_domains(raw: bytes) -> set[str]:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CrtShError(f"crt.sh returned invalid JSON: {exc}") from exc

        if not isinstance(payload, list):
            raise CrtShError("crt.sh returned invalid JSON: expected list")

        domains: set[str] = set()
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            name_value = entry.get("name_value")
            if not isinstance(name_value, str):
                continue
            for line in name_value.splitlines():
                host = line.strip().lower().rstrip(".")
                if host.startswith("*."):
                    host = host[2:]
                if host and "." in host and " " not in host:
                    domains.add(host)
        return domains
