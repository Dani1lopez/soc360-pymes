"""Unit tests for the pure DNS email posture checker (T1 RED -> T2 GREEN)."""

from __future__ import annotations

import pytest

from app.modules.email_posture.checker import (
    COMMON_DKIM_SELECTORS,
    DnsNxdomainError,
    DnsTimeoutError,
    check_dmarc,
    check_dkim,
    check_domain_email_posture,
    check_mta_sts,
    check_spf,
)


class FakeResolver:
    """In-memory DNS resolver for deterministic offline tests."""

    def __init__(
        self,
        *,
        txt: dict[str, list[str] | Exception] | None = None,
        mx: dict[str, list[str] | Exception] | None = None,
        a_exists: dict[str, bool | Exception] | None = None,
    ) -> None:
        self._txt = txt or {}
        self._mx = mx or {}
        self._a_exists = a_exists or {}
        self.calls: list[tuple[str, str]] = []

    async def query_txt(self, qname: str) -> list[str]:
        key = qname.rstrip(".").lower()
        self.calls.append(("TXT", key))
        val = self._txt.get(key)
        if isinstance(val, Exception):
            raise val
        if val is None:
            raise DnsNxdomainError(key)
        return list(val)

    async def query_mx(self, domain: str) -> list[str]:
        key = domain.rstrip(".").lower()
        self.calls.append(("MX", key))
        val = self._mx.get(key)
        if isinstance(val, Exception):
            raise val
        if val is None:
            return []
        return list(val)

    async def query_a_exists(self, domain: str) -> bool:
        key = domain.rstrip(".").lower()
        self.calls.append(("A", key))
        val = self._a_exists.get(key)
        if isinstance(val, Exception):
            raise val
        return bool(val)


@pytest.mark.asyncio
async def test_spf_missing_returns_missing() -> None:
    resolver = FakeResolver(txt={"example.es": ["google-site-verification=abc"]})
    res = await check_spf("example.es", resolver=resolver)
    assert res.status == "missing"
    assert res.record is None


@pytest.mark.asyncio
async def test_spf_multiple_records_is_error() -> None:
    resolver = FakeResolver(
        txt={
            "example.es": [
                "v=spf1 include:_spf.google.com -all",
                "v=spf1 include:spf.protection.outlook.com -all",
            ]
        }
    )
    res = await check_spf("example.es", resolver=resolver)
    assert res.status == "multiple_records"


@pytest.mark.asyncio
async def test_spf_weak_all_plus_and_question() -> None:
    for qualifier in ("+all", "?all"):
        resolver = FakeResolver(txt={"example.es": [f"v=spf1 a {qualifier}"]})
        res = await check_spf("example.es", resolver=resolver)
        assert res.status == "weak_all"
        assert res.all_qualifier == qualifier


@pytest.mark.asyncio
async def test_spf_11_lookups_exceeds_rfc7208_limit_while_ip_costs_zero() -> None:
    # 11 nested includes -> too_many_lookups
    txt_map: dict[str, list[str] | Exception] = {
        "example.es": [
            "v=spf1 include:s1.ex include:s2.ex include:s3.ex include:s4.ex "
            "include:s5.ex include:s6.ex include:s7.ex include:s8.ex "
            "include:s9.ex include:s10.ex include:s11.ex ip4:192.0.2.1 -all"
        ]
    }
    for i in range(1, 12):
        txt_map[f"s{i}.ex"] = ["v=spf1 ip4:198.51.100.1 -all"]
    res_11 = await check_spf("example.es", resolver=FakeResolver(txt=txt_map))
    assert res_11.status == "too_many_lookups"
    assert res_11.lookup_count > 10

    # Exactly 10 lookups + ip4/ip6/all (0 cost) -> valid
    txt_map_10: dict[str, list[str] | Exception] = {
        "example.es": [
            "v=spf1 include:s1.ex include:s2.ex include:s3.ex include:s4.ex "
            "include:s5.ex include:s6.ex include:s7.ex include:s8.ex "
            "include:s9.ex include:s10.ex ip4:192.0.2.1 ip6:2001:db8::/32 -all"
        ]
    }
    for i in range(1, 11):
        txt_map_10[f"s{i}.ex"] = ["v=spf1 ip4:198.51.100.1 -all"]
    res_10 = await check_spf("example.es", resolver=FakeResolver(txt=txt_map_10))
    assert res_10.status == "valid"
    assert res_10.lookup_count == 10


@pytest.mark.asyncio
async def test_spf_include_loop_is_guarded_and_bounded() -> None:
    resolver = FakeResolver(
        txt={
            "a.es": ["v=spf1 include:b.es -all"],
            "b.es": ["v=spf1 include:a.es -all"],
        }
    )
    res = await check_spf("a.es", resolver=resolver)
    assert res.status in ("invalid", "too_many_lookups")
    assert len(resolver.calls) <= 20


@pytest.mark.asyncio
async def test_dmarc_missing_none_partial_pct_and_invalid() -> None:
    res_missing = await check_dmarc("example.es", resolver=FakeResolver())
    assert res_missing.status == "missing"

    res_none = await check_dmarc(
        "example.es",
        resolver=FakeResolver(
            txt={"_dmarc.example.es": ["v=DMARC1; p=none; rua=mailto:d@example.es"]}
        ),
    )
    assert res_none.status == "monitoring"
    assert res_none.policy == "none"

    res_pct = await check_dmarc(
        "example.es",
        resolver=FakeResolver(
            txt={"_dmarc.example.es": ["v=DMARC1; p=reject; pct=50"]}
        ),
    )
    assert res_pct.status == "partial_enforcement"
    assert res_pct.pct == 50

    res_invalid = await check_dmarc(
        "example.es",
        resolver=FakeResolver(txt={"_dmarc.example.es": ["v=DMARC1; p=bogus"]}),
    )
    assert res_invalid.status == "invalid"


@pytest.mark.asyncio
async def test_dmarc_subdomain_inherits_organizational_domain_and_sp() -> None:
    resolver = FakeResolver(
        txt={
            "_dmarc.example.es": ["v=DMARC1; p=reject; sp=quarantine; rua=mailto:d@example.es"]
        }
    )
    res = await check_dmarc("mail.example.es", resolver=resolver)
    assert res.status == "enforced"
    assert res.policy == "quarantine"
    assert res.inherited_from == "example.es"


@pytest.mark.asyncio
async def test_dkim_found_revoked_and_not_found_in_tested_selectors() -> None:
    resolver_found = FakeResolver(
        txt={"google._domainkey.example.es": ["v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAA=="]}
    )
    res_found = await check_dkim("example.es", resolver=resolver_found)
    assert res_found.status == "found"
    assert "google" in res_found.found_selectors
    assert set(COMMON_DKIM_SELECTORS).issubset(set(res_found.tested_selectors))

    resolver_none = FakeResolver()
    res_none = await check_dkim("example.es", selectors=["custom1"], resolver=resolver_none)
    assert res_none.status == "not_found_in_tested_selectors"
    assert "custom1" in res_none.tested_selectors

    resolver_revoked = FakeResolver(
        txt={"s1._domainkey.example.es": ["v=DKIM1; k=rsa; p="]}
    )
    res_revoked = await check_dkim("example.es", selectors=["s1"], resolver=resolver_revoked)
    assert res_revoked.status == "revoked"


@pytest.mark.asyncio
async def test_mta_sts_present_and_missing() -> None:
    res_ok = await check_mta_sts(
        "example.es",
        resolver=FakeResolver(txt={"_mta-sts.example.es": ["v=STSv1; id=20261201T000000Z"]}),
    )
    assert res_ok.status == "present"
    assert res_ok.policy_id == "20261201T000000Z"

    res_missing = await check_mta_sts("example.es", resolver=FakeResolver())
    assert res_missing.status == "missing"


@pytest.mark.asyncio
async def test_nxdomain_and_timeout_never_return_protected() -> None:
    # NXDOMAIN across all lookups -> spoofable (missing SPF/DMARC) or unknown, never protected
    report_nx = await check_domain_email_posture("nonexistent.example.es", resolver=FakeResolver())
    assert report_nx.overall != "protected"

    # Timeout on SPF/DMARC -> unknown, never protected
    timeout_resolver = FakeResolver(
        txt={"example.es": DnsTimeoutError("timed out"), "_dmarc.example.es": DnsTimeoutError("timed out")},
        mx={"example.es": ["mail.example.es"]},
    )
    report_to = await check_domain_email_posture("example.es", resolver=timeout_resolver)
    assert report_to.overall == "unknown"


@pytest.mark.asyncio
async def test_multi_chunk_txt_record_joined_correctly() -> None:
    # dnspython / resolver may return joined chunks; ensure long split TXT works
    resolver = FakeResolver(
        txt={
            "example.es": ["v=spf1 ip4:192.0.2.1 " + "ip4:198.51.100.1 -all"],
            "_dmarc.example.es": ["v=DMARC1; p=reject; rua=mailto:dmarc@example.es"],
            "google._domainkey.example.es": ["v=DKIM1; k=rsa; p=MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQ"],
        },
        mx={"example.es": ["mail.example.es"]},
    )
    report = await check_domain_email_posture("example.es", resolver=resolver)
    assert report.spf.status == "valid"
    assert report.dmarc.status == "enforced"
    assert report.dkim.status == "found"
    assert report.overall == "protected"


@pytest.mark.asyncio
async def test_no_mx_domain_case_is_distinguished() -> None:
    resolver = FakeResolver(
        txt={
            "parked.es": ["v=spf1 -all"],
            "_dmarc.parked.es": ["v=DMARC1; p=reject"],
        },
        mx={"parked.es": []},
    )
    report = await check_domain_email_posture("parked.es", resolver=resolver)
    assert report.mx.has_mx is False
    assert report.overall == "protected"


@pytest.mark.asyncio
async def test_query_budget_never_exceeds_20_queries() -> None:
    resolver = FakeResolver(
        txt={"example.es": ["v=spf1 include:s1.ex -all"]},
        mx={"example.es": ["mail.example.es"]},
    )
    report = await check_domain_email_posture(
        "example.es",
        selectors=["a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", "n"],
        resolver=resolver,
    )
    assert len(resolver.calls) <= 20
    assert report.queries_used <= 20


@pytest.mark.asyncio
async def test_guidance_never_uses_prohibited_invariant4_terms() -> None:
    from app.modules.email_posture.guidance import build_guidance

    prohibited = ("seguro", "certificado", "aprobado")
    scenarios = [
        FakeResolver(),  # missing SPF/DMARC/MX
        FakeResolver(
            txt={
                "a.es": ["v=spf1 +all"],
                "_dmarc.a.es": ["v=DMARC1; p=none"],
                "google._domainkey.a.es": ["v=DKIM1; k=rsa; p="],
            },
            mx={"a.es": ["mx.a.es"]},
        ),
        FakeResolver(
            txt={
                "a.es": ["v=spf1 ~all"],
                "_dmarc.a.es": ["v=DMARC1; p=quarantine; pct=50"],
            },
            mx={"a.es": ["mx.a.es"]},
        ),
        FakeResolver(txt={"a.es": DnsTimeoutError("a.es")}, mx={"a.es": ["mx.a.es"]}),
    ]
    for resolver in scenarios:
        report = await check_domain_email_posture("a.es", resolver=resolver)
        for item in build_guidance(report):
            text = " ".join(
                [item["title"], item["what_it_means"], *item["steps"]]
            ).lower()
            for word in prohibited:
                assert word not in text


@pytest.mark.asyncio
async def test_dkim_budget_exceeded_reports_only_queried_selectors_and_unknown() -> None:
    """When DNS query budget stops DKIM checks, only queried selectors are reported and status is unknown (#66)."""
    includes = " ".join(f"include:s{i}.example.net" for i in range(1, 10))
    txt: dict[str, list[str]] = {
        "example.com": [f"v=spf1 {includes} -all"],
        "_dmarc.example.com": ["v=DMARC1; p=reject"],
    }
    for i in range(1, 10):
        txt[f"s{i}.example.net"] = ["v=spf1 ip4:1.2.3.4 ~all"]

    resolver = FakeResolver(txt=txt, mx={"example.com": ["mail.example.com"]})
    declared = ["custom1", "custom2", "custom3", "custom4", "custom5"]
    report = await check_domain_email_posture(
        "example.com", selectors=declared, resolver=resolver
    )
    assert report.queries_used == 20
    # 1 MX + 1 SPF + 9 includes + 1 DMARC + 1 MTA-STS = 13 queries -> 7 DKIM queries left out of 10 selectors
    assert len(report.dkim.tested_selectors) == 7
    assert len(report.dkim.records) == 7
    assert report.dkim.status == "unknown"


@pytest.mark.asyncio
async def test_dnspython_resolver_preserves_null_mx_root_dot() -> None:
    """Null MX (MX 0 .) is preserved as '.' so check_mx reports status='null_mx' (#66)."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.modules.email_posture.checker import DnspythonResolver, check_mx

    dns_resolver = DnspythonResolver()
    dns_resolver._resolver.resolve = AsyncMock(  # type: ignore[method-assign]
        return_value=[SimpleNamespace(exchange=".")]
    )
    mx = await check_mx("no-mail.example.com", resolver=dns_resolver)
    assert mx.status == "null_mx"
    assert mx.has_mx is False


@pytest.mark.asyncio
async def test_spf_diamond_include_is_valid_and_counts_lookups() -> None:
    """Two sibling branches reaching the same include are a diamond, not a loop (#64)."""
    resolver = FakeResolver(
        txt={
            "example.com": [
                "v=spf1 include:_spf.google.com include:_netblocks.google.com -all"
            ],
            "_spf.google.com": ["v=spf1 include:_netblocks.google.com ~all"],
            "_netblocks.google.com": ["v=spf1 ip4:1.2.3.4 ~all"],
            "_dmarc.example.com": ["v=DMARC1; p=reject"],
            "google._domainkey.example.com": ["v=DKIM1; k=rsa; p=MIIBIjAN"],
        },
        mx={"example.com": ["mail.example.com"]},
    )
    report = await check_domain_email_posture("example.com", resolver=resolver)
    assert report.spf.status == "valid"
    assert report.spf.error is None
    assert report.spf.lookup_count == 3
    assert report.overall == "protected"


@pytest.mark.asyncio
async def test_spf_real_include_cycle_remains_invalid() -> None:
    """A true cycle (A -> B -> A) is still rejected as spf_include_loop (#64)."""
    resolver = FakeResolver(
        txt={
            "a.example.com": ["v=spf1 include:b.example.com -all"],
            "b.example.com": ["v=spf1 include:a.example.com -all"],
            "_dmarc.a.example.com": ["v=DMARC1; p=reject"],
        },
        mx={"a.example.com": ["mail.a.example.com"]},
    )
    report = await check_domain_email_posture("a.example.com", resolver=resolver)
    assert report.spf.status == "invalid"
    assert report.spf.error == "spf_include_loop"
    assert report.overall == "spoofable"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target_record", "expected_spf_status", "expected_qualifier", "expected_overall"),
    [
        ("v=spf1 ip4:1.2.3.4 -all", "valid", "-all", "protected"),
        ("v=spf1 ip4:1.2.3.4 ~all", "softfail_all", "~all", "partial"),
        ("v=spf1 ip4:1.2.3.4 ?all", "weak_all", "?all", "spoofable"),
        ("v=spf1 ip4:1.2.3.4 +all", "weak_all", "+all", "spoofable"),
        ("v=spf1 ip4:1.2.3.4", "weak_all", None, "spoofable"),
    ],
)
async def test_spf_redirect_evaluates_target_all_qualifier(
    target_record: str,
    expected_spf_status: str,
    expected_qualifier: str | None,
    expected_overall: str,
) -> None:
    """SPF redirect= evaluates the target's all qualifier instead of assuming -all (#65)."""
    resolver = FakeResolver(
        txt={
            "example.com": ["v=spf1 redirect=_spf.example.net"],
            "_spf.example.net": [target_record],
            "_dmarc.example.com": ["v=DMARC1; p=reject"],
            "google._domainkey.example.com": ["v=DKIM1; k=rsa; p=MIIBIjAN"],
        },
        mx={"example.com": ["mail.example.com"]},
    )
    report = await check_domain_email_posture("example.com", resolver=resolver)
    assert report.spf.status == expected_spf_status
    assert report.spf.all_qualifier == expected_qualifier
    assert report.overall == expected_overall

