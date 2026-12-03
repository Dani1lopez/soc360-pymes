from __future__ import annotations

import csv
import gzip
import io
import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import BinaryIO, Iterator, cast

_CVE_RE = re.compile(r"^CVE-\d{4}-\d{4,}$")
_SCORE_DATE_RE = re.compile(r"score_date:(\d{4}-\d{2}-\d{2})")
_ZERO = Decimal("0")
_ONE = Decimal("1")
MAX_EPSS_DECOMPRESSED_BYTES = 250 * 1024 * 1024  # 250 MB decompressed cap
MAX_EPSS_ROWS = 1_000_000  # hard cap on data rows


class EpssDecompressionLimitError(ValueError):
    """Raised when a gzipped EPSS stream exceeds decompressed byte or row limits."""


class _BoundedGzipStream(io.BufferedIOBase):
    """Wrap a GzipFile to enforce a hard cap on decompressed bytes read."""

    def __init__(self, gz: gzip.GzipFile, max_bytes: int) -> None:
        self._gz = gz
        self._max_bytes = max_bytes
        self._bytes_read = 0

    def readable(self) -> bool:
        return True

    def _read_bounded(self, size: int | None, *, one_shot: bool) -> bytes:
        remaining = self._max_bytes - self._bytes_read
        cap = remaining + 1
        to_read = cap if size is None or size < 0 else min(size, cap)
        chunk = self._gz.read1(to_read) if one_shot else self._gz.read(to_read)
        self._bytes_read += len(chunk)
        if self._bytes_read > self._max_bytes:
            raise EpssDecompressionLimitError(
                f"EPSS stream exceeded max decompressed size of {self._max_bytes} bytes"
            )
        return chunk

    def read(self, size: int | None = -1) -> bytes:
        return self._read_bounded(size, one_shot=False)

    def read1(self, size: int = -1) -> bytes:
        return self._read_bounded(size, one_shot=True)

    def close(self) -> None:
        try:
            self._gz.close()
        finally:
            super().close()


def normalize_cve_id(raw: str | None) -> str | None:
    """Normalize a CVE identifier to uppercase ``CVE-YYYY-NNNN+`` or return None."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip().upper()
    if not _CVE_RE.match(cleaned):
        return None
    return cleaned


@dataclass(frozen=True, slots=True)
class KevRecord:
    cve_id: str
    vendor: str
    product: str
    date_added: date
    due_date: date | None
    known_ransomware: bool


@dataclass(frozen=True, slots=True)
class KevParseResult:
    entries: list[KevRecord]
    skipped: int


@dataclass(frozen=True, slots=True)
class EpssRecord:
    cve_id: str
    score: Decimal
    percentile: Decimal


@dataclass(frozen=True, slots=True)
class EpssParseResult:
    entries: list[EpssRecord]
    score_date: date | None
    skipped: int


def _parse_iso_date(raw: object) -> date | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def parse_kev_json(payload: bytes) -> KevParseResult:
    """Parse CISA KEV JSON catalog bytes into validated records."""
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("KEV payload must be a JSON object")
    raw_items = data.get("vulnerabilities")
    if not isinstance(raw_items, list):
        raise ValueError("KEV payload missing 'vulnerabilities' list")

    entries: list[KevRecord] = []
    skipped = 0
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            skipped += 1
            continue
        cve_id = normalize_cve_id(item.get("cveID"))
        vendor = (item.get("vendorProject") or "").strip() if isinstance(item.get("vendorProject"), str) else ""
        product = (item.get("product") or "").strip() if isinstance(item.get("product"), str) else ""
        date_added = _parse_iso_date(item.get("dateAdded"))
        due_date = _parse_iso_date(item.get("dueDate"))
        if cve_id is None or not vendor or not product or date_added is None:
            skipped += 1
            continue
        if cve_id in seen:
            continue
        seen.add(cve_id)
        ransomware_raw = str(item.get("knownRansomwareCampaignUse") or "").strip().lower()
        entries.append(
            KevRecord(
                cve_id=cve_id,
                vendor=vendor[:255],
                product=product[:255],
                date_added=date_added,
                due_date=due_date,
                known_ransomware=(ransomware_raw == "known"),
            )
        )
    return KevParseResult(entries=entries, skipped=skipped)


def _parse_unit_decimal(raw: str) -> Decimal | None:
    try:
        val = Decimal(raw.strip())
    except (InvalidOperation, AttributeError):
        return None
    if val < _ZERO or val > _ONE:
        return None
    return val.quantize(Decimal("0.00001"))


def iter_epss_gzip_stream(
    stream: BinaryIO,
    *,
    max_decompressed_bytes: int = MAX_EPSS_DECOMPRESSED_BYTES,
    max_rows: int = MAX_EPSS_ROWS,
) -> tuple[date | None, Iterator[tuple[EpssRecord | None, bool]]]:
    """Stream-parse FIRST EPSS gzipped CSV with decompressed-byte and row caps.

    Returns ``(score_date, iterator)`` where each item is ``(record, is_skipped)``.
    """
    if max_decompressed_bytes <= 0:
        raise ValueError("max_decompressed_bytes must be positive")
    if max_rows <= 0:
        raise ValueError("max_rows must be positive")

    gz = gzip.GzipFile(fileobj=stream, mode="rb")
    bounded = _BoundedGzipStream(gz, max_decompressed_bytes)
    text_stream = io.TextIOWrapper(
        cast(BinaryIO, bounded), encoding="utf-8", errors="replace", newline=""
    )

    try:
        first_line = text_stream.readline()
        score_date: date | None = None
        header_line = first_line
        if first_line.startswith("#"):
            match = _SCORE_DATE_RE.search(first_line)
            if match:
                score_date = _parse_iso_date(match.group(1))
            header_line = text_stream.readline()

        header_cols = [c.strip().lower() for c in next(csv.reader([header_line]), [])]
        if header_cols[:3] != ["cve", "epss", "percentile"]:
            raise ValueError(f"Unexpected EPSS CSV header: {header_cols!r}")
    except Exception:
        text_stream.close()
        raise

    def _gen() -> Iterator[tuple[EpssRecord | None, bool]]:
        rows_seen = 0
        try:
            reader = csv.reader(text_stream)
            for row in reader:
                if not row:
                    continue
                rows_seen += 1
                if rows_seen > max_rows:
                    raise EpssDecompressionLimitError(
                        f"EPSS stream exceeded max row limit of {max_rows}"
                    )
                if len(row) < 3:
                    yield None, True
                    continue
                cve_id = normalize_cve_id(row[0])
                score = _parse_unit_decimal(row[1])
                percentile = _parse_unit_decimal(row[2])
                if cve_id is None or score is None or percentile is None:
                    yield None, True
                    continue
                yield EpssRecord(cve_id=cve_id, score=score, percentile=percentile), False
        finally:
            text_stream.close()

    return score_date, _gen()


def parse_epss_gzip_stream(
    stream: BinaryIO,
    *,
    max_decompressed_bytes: int = MAX_EPSS_DECOMPRESSED_BYTES,
    max_rows: int = MAX_EPSS_ROWS,
) -> EpssParseResult:
    """Parse a gzipped EPSS CSV stream into a list of records and skipped count."""
    score_date, iterator = iter_epss_gzip_stream(
        stream,
        max_decompressed_bytes=max_decompressed_bytes,
        max_rows=max_rows,
    )
    entries: list[EpssRecord] = []
    skipped = 0
    for record, is_skipped in iterator:
        if is_skipped or record is None:
            skipped += 1
        else:
            entries.append(record)
    return EpssParseResult(entries=entries, score_date=score_date, skipped=skipped)
