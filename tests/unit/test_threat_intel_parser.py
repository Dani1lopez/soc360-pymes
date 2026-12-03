"""Unit tests for KEV JSON and EPSS CSV.gz parsers (F02 T1)."""

from __future__ import annotations

import gzip
import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.threat_intel.parser import (
    EpssDecompressionLimitError,
    normalize_cve_id,
    parse_epss_gzip_stream,
    parse_kev_json,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "threat_intel"


def test_normalize_cve_id_handles_case_whitespace_and_invalid() -> None:
    assert normalize_cve_id("  cve-2024-21762 ") == "CVE-2024-21762"
    assert normalize_cve_id("CVE-2026-1234567") == "CVE-2026-1234567"
    assert normalize_cve_id("not-a-cve") is None
    assert normalize_cve_id("CVE-24-1234") is None
    assert normalize_cve_id("CVE-2024-123") is None
    assert normalize_cve_id(None) is None


def test_parse_kev_json_fixture() -> None:
    raw = (FIXTURES / "kev_sample.json").read_bytes()
    result = parse_kev_json(raw)
    assert len(result.entries) == 20
    assert result.skipped == 0
    first = result.entries[0]
    assert first.cve_id == "CVE-2021-44228"
    assert first.vendor == "Apache"
    assert first.product == "Log4j2"
    assert first.date_added == date(2021, 12, 10)
    assert first.due_date == date(2021, 12, 24)
    assert first.known_ransomware is True


def test_parse_kev_json_skips_missing_fields_and_invalid_cves() -> None:
    payload = {
        "vulnerabilities": [
            {
                "cveID": " cve-2025-11111 ",
                "vendorProject": "Vendor",
                "product": "Prod",
                "dateAdded": "2025-01-01",
                "dueDate": "2025-01-22",
                "knownRansomwareCampaignUse": "Unknown",
            },
            {"cveID": "BAD-CVE", "vendorProject": "X", "product": "Y"},
            {"vendorProject": "MissingCVE", "product": "Y"},
            {
                "cveID": "CVE-2025-22222",
                "vendorProject": "",
                "product": "Prod",
                "dateAdded": "not-a-date",
            },
        ]
    }
    result = parse_kev_json(json.dumps(payload).encode("utf-8"))
    assert len(result.entries) == 1
    assert result.entries[0].cve_id == "CVE-2025-11111"
    assert result.entries[0].known_ransomware is False
    assert result.skipped == 3


def test_parse_epss_gzip_fixture_streaming() -> None:
    raw = (FIXTURES / "epss_sample.csv.gz").read_bytes()
    result = parse_epss_gzip_stream(io.BytesIO(raw))
    assert result.score_date == date(2026, 11, 30)
    assert len(result.entries) == 20
    assert result.skipped == 0
    first = result.entries[0]
    assert first.cve_id == "CVE-2021-44228"
    assert first.score == Decimal("0.97565")
    assert first.percentile == Decimal("0.99999")


def test_parse_epss_gzip_skips_bad_rows_and_comment_header() -> None:
    csv_text = (
        "#model_version:v2025.03.14,score_date:2026-11-30T00:00:00+0000\n"
        "cve,epss,percentile\n"
        " cve-2025-99999 ,0.50000,0.90000\n"
        "INVALID-ID,0.10000,0.20000\n"
        "CVE-2025-88888,1.50000,0.90000\n"
        "CVE-2025-77777,notanumber,0.50000\n"
        "CVE-2025-66666\n"
    )
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write(csv_text.encode("utf-8"))
    buf.seek(0)

    result = parse_epss_gzip_stream(buf)
    assert result.score_date == date(2026, 11, 30)
    assert len(result.entries) == 1
    assert result.entries[0].cve_id == "CVE-2025-99999"
    assert result.skipped == 4


def test_parse_epss_gzip_rejects_decompression_bomb() -> None:
    lines = ["#score_date:2026-11-30\n", "cve,epss,percentile\n"]
    lines.extend(
        f"CVE-2026-{i:05d},0.12345,0.54321\n" for i in range(1, 500)
    )
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write("".join(lines).encode("utf-8"))
    buf.seek(0)

    with pytest.raises(EpssDecompressionLimitError, match="decompressed size"):
        parse_epss_gzip_stream(buf, max_decompressed_bytes=2048)


def test_parse_epss_gzip_rejects_excessive_row_count() -> None:
    lines = ["#score_date:2026-11-30\n", "cve,epss,percentile\n"]
    lines.extend(
        f"CVE-2026-{i:05d},0.10000,0.20000\n" for i in range(1, 7)
    )
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write("".join(lines).encode("utf-8"))
    buf.seek(0)

    with pytest.raises(EpssDecompressionLimitError, match="row limit"):
        parse_epss_gzip_stream(buf, max_rows=5)
