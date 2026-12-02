"""Pure DNS email posture checker (SPF, DKIM, DMARC, MTA-STS) with injectable resolver."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

import dns.asyncresolver
import dns.exception
import dns.resolver

COMMON_DKIM_SELECTORS: tuple[str, ...] = (
    "google",
    "selector1",
    "selector2",
    "default",
    "k1",
)
DNS_TIMEOUT_SECONDS = 3.0
MAX_SPF_DNS_LOOKUPS = 10
MAX_QUERIES_PER_CHECK = 20
SCHEMA_VERSION = 1

# Common two-level public suffixes (without requiring an external PSL dependency).
_TWO_LEVEL_SUFFIXES: frozenset[str] = frozenset(
    {
        "com.es",
        "org.es",
        "nom.es",
        "gob.es",
        "edu.es",
        "co.uk",
        "org.uk",
        "ac.uk",
        "gov.uk",
        "com.au",
        "net.au",
        "org.au",
        "com.br",
        "com.mx",
        "com.ar",
    }
)

_SPF_LOOKUP_PREFIXES = ("include:", "exists:", "redirect=")
_SPF_LOOKUP_BARE = ("a", "mx", "ptr")
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

OverallPosture = Literal["protected", "partial", "spoofable", "unknown"]


class DnsQueryError(Exception):
    """Base DNS resolution error."""


class DnsNxdomainError(DnsQueryError):
    """Domain or record name does not exist (NXDOMAIN / NoAnswer)."""


class DnsTimeoutError(DnsQueryError):
    """DNS resolution timed out."""


class DnsBudgetExceededError(DnsQueryError):
    """Maximum DNS query budget per posture check reached."""


class DnsResolver(Protocol):
    """Injectable async DNS resolver protocol for offline unit testing."""

    async def query_txt(self, qname: str) -> list[str]: ...

    async def query_mx(self, domain: str) -> list[str]: ...

    async def query_a_exists(self, domain: str) -> bool: ...


class DnspythonResolver:
    """Production DNS resolver backed by dnspython with 3s timeout."""

    def __init__(self, *, timeout: float = DNS_TIMEOUT_SECONDS) -> None:
        self._resolver = dns.asyncresolver.Resolver()
        self._resolver.timeout = timeout
        self._resolver.lifetime = timeout

    async def query_txt(self, qname: str) -> list[str]:
        try:
            answer = await self._resolver.resolve(qname, "TXT")
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer) as exc:
            raise DnsNxdomainError(qname) from exc
        except dns.exception.Timeout as exc:
            raise DnsTimeoutError(qname) from exc
        except (dns.exception.DNSException, OSError) as exc:
            raise DnsQueryError(str(exc)) from exc

        records: list[str] = []
        for rdata in answer:
            chunks = getattr(rdata, "strings", None)
            if chunks is not None:
                joined = b"".join(chunks).decode("utf-8", errors="replace")
            else:
                joined = str(rdata).strip('"')
            records.append(joined)
        return records

    async def query_mx(self, domain: str) -> list[str]:
        try:
            answer = await self._resolver.resolve(domain, "MX")
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except dns.exception.Timeout as exc:
            raise DnsTimeoutError(domain) from exc
        except (dns.exception.DNSException, OSError) as exc:
            raise DnsQueryError(str(exc)) from exc

        hosts: list[str] = []
        for rdata in answer:
            raw_exchange = str(rdata.exchange)
            if raw_exchange == ".":
                hosts.append(".")
            else:
                exchange = raw_exchange.rstrip(".")
                if exchange:
                    hosts.append(exchange)
        return hosts

    async def query_a_exists(self, domain: str) -> bool:
        try:
            await self._resolver.resolve(domain, "A")
            return True
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return False
        except dns.exception.Timeout as exc:
            raise DnsTimeoutError(domain) from exc
        except (dns.exception.DNSException, OSError) as exc:
            raise DnsQueryError(str(exc)) from exc


class _BudgetedResolver:
    """Wraps a DnsResolver to enforce MAX_QUERIES_PER_CHECK."""

    def __init__(
        self, inner: DnsResolver, *, max_queries: int = MAX_QUERIES_PER_CHECK
    ) -> None:
        self._inner = inner
        self._max_queries = max_queries
        self.queries_used = 0

    def _consume(self) -> None:
        if self.queries_used >= self._max_queries:
            raise DnsBudgetExceededError(
                f"DNS query budget of {self._max_queries} exceeded"
            )
        self.queries_used += 1

    async def query_txt(self, qname: str) -> list[str]:
        self._consume()
        return await self._inner.query_txt(qname)

    async def query_mx(self, domain: str) -> list[str]:
        self._consume()
        return await self._inner.query_mx(domain)

    async def query_a_exists(self, domain: str) -> bool:
        self._consume()
        return await self._inner.query_a_exists(domain)


@dataclass(frozen=True)
class MxResult:
    status: Literal["present", "null_mx", "missing", "unknown"]
    hosts: list[str] = field(default_factory=list)
    has_mx: bool = False
    error: str | None = None


@dataclass(frozen=True)
class SpfResult:
    status: Literal[
        "valid",
        "softfail_all",
        "weak_all",
        "missing",
        "multiple_records",
        "too_many_lookups",
        "invalid",
        "unknown",
    ]
    record: str | None = None
    all_qualifier: str | None = None
    lookup_count: int = 0
    mechanisms: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True)
class DmarcResult:
    status: Literal[
        "enforced",
        "monitoring",
        "partial_enforcement",
        "missing",
        "invalid",
        "unknown",
    ]
    policy: str | None = None
    subdomain_policy: str | None = None
    pct: int = 100
    rua: list[str] = field(default_factory=list)
    adkim: str = "r"
    aspf: str = "r"
    record: str | None = None
    inherited_from: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class DkimSelectorResult:
    selector: str
    status: Literal["found", "revoked", "not_found", "invalid", "unknown"]
    record: str | None = None
    key_type: str | None = None


@dataclass(frozen=True)
class DkimResult:
    status: Literal["found", "not_found_in_tested_selectors", "revoked", "unknown"]
    tested_selectors: list[str] = field(default_factory=list)
    found_selectors: list[str] = field(default_factory=list)
    records: list[DkimSelectorResult] = field(default_factory=list)


@dataclass(frozen=True)
class MtaStsResult:
    status: Literal["present", "missing", "invalid", "unknown"]
    record: str | None = None
    policy_id: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class EmailPostureReport:
    domain: str
    overall: OverallPosture
    mx: MxResult
    spf: SpfResult
    dmarc: DmarcResult
    dkim: DkimResult
    mta_sts: MtaStsResult
    queries_used: int
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_domain(domain: str) -> str:
    """Normalize a domain name for DNS queries."""
    return domain.strip().rstrip(".").lower()


def organizational_domain(domain: str) -> str:
    """Return the organizational domain without an external PSL dependency.

    Uses a built-in set of common two-level suffixes (e.g. ``.com.es``,
    ``.co.uk``) and otherwise falls back to the last two DNS labels.
    """
    norm = normalize_domain(domain)
    labels = [lbl for lbl in norm.split(".") if lbl]
    if len(labels) <= 2:
        return norm
    tail_two = ".".join(labels[-2:])
    if tail_two in _TWO_LEVEL_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return tail_two


async def check_mx(domain: str, *, resolver: DnsResolver) -> MxResult:
    norm = normalize_domain(domain)
    try:
        hosts = await resolver.query_mx(norm)
    except DnsTimeoutError:
        return MxResult(status="unknown", error="dns_timeout")
    except DnsQueryError as exc:
        return MxResult(status="unknown", error=str(exc))

    if not hosts:
        return MxResult(status="missing", hosts=[], has_mx=False)
    if hosts == ["."]:
        return MxResult(status="null_mx", hosts=[], has_mx=False)
    return MxResult(status="present", hosts=hosts, has_mx=True)


def _extract_spf_records(txt_records: list[str]) -> list[str]:
    result: list[str] = []
    for rec in txt_records:
        stripped = rec.strip()
        lower = stripped.lower()
        if lower == "v=spf1" or lower.startswith("v=spf1 "):
            result.append(stripped)
    return result


def _strip_qualifier(term: str) -> tuple[str, str]:
    if term and term[0] in ("+", "-", "~", "?"):
        return term[0], term[1:]
    return "+", term


def _is_lookup_term(bare_term: str) -> bool:
    lower = bare_term.lower()
    if any(lower.startswith(prefix) for prefix in _SPF_LOOKUP_PREFIXES):
        return True
    base = lower.split(":", 1)[0].split("/", 1)[0]
    return base in _SPF_LOOKUP_BARE


def _extract_local_all_qualifier(terms: list[str]) -> str | None:
    for term in terms:
        qual, bare = _strip_qualifier(term)
        if bare.lower() == "all":
            return f"{qual}all"
    return None


async def _count_spf_lookups(
    domain: str,
    terms: list[str],
    *,
    resolver: DnsResolver,
    ancestors: frozenset[str],
) -> tuple[int, str | None, str | None]:
    lookups = 0
    local_all = _extract_local_all_qualifier(terms)
    redirect_all: str | None = None
    for term in terms:
        _, bare = _strip_qualifier(term)
        lower = bare.lower()
        if not _is_lookup_term(bare):
            continue
        lookups += 1
        if lookups > MAX_SPF_DNS_LOOKUPS:
            return lookups, None, local_all or redirect_all

        target: str | None = None
        is_redirect = False
        if lower.startswith("include:"):
            target = normalize_domain(bare.split(":", 1)[1])
        elif lower.startswith("redirect="):
            target = normalize_domain(bare.split("=", 1)[1])
            is_redirect = True

        if target:
            if target in ancestors:
                return lookups, "spf_include_loop", None
            try:
                sub_txt = await resolver.query_txt(target)
            except DnsNxdomainError:
                continue
            except DnsTimeoutError:
                return lookups, "dns_timeout", None
            except DnsBudgetExceededError:
                return lookups, "query_budget_exceeded", None
            except DnsQueryError as exc:
                return lookups, str(exc), None

            sub_spf = _extract_spf_records(sub_txt)
            if len(sub_spf) == 1:
                sub_terms = sub_spf[0].split()[1:]
                sub_count, sub_err, sub_all = await _count_spf_lookups(
                    target,
                    sub_terms,
                    resolver=resolver,
                    ancestors=ancestors | {target},
                )
                lookups += sub_count
                if is_redirect:
                    redirect_all = sub_all
                if sub_err:
                    return lookups, sub_err, None
                if lookups > MAX_SPF_DNS_LOOKUPS:
                    return lookups, None, local_all or redirect_all
    return lookups, None, local_all or redirect_all


async def check_spf(domain: str, *, resolver: DnsResolver) -> SpfResult:
    norm = normalize_domain(domain)
    try:
        txt_records = await resolver.query_txt(norm)
    except DnsNxdomainError:
        return SpfResult(status="missing")
    except DnsTimeoutError:
        return SpfResult(status="unknown", error="dns_timeout")
    except DnsQueryError as exc:
        return SpfResult(status="unknown", error=str(exc))

    spf_records = _extract_spf_records(txt_records)
    if not spf_records:
        return SpfResult(status="missing")
    if len(spf_records) > 1:
        return SpfResult(
            status="multiple_records",
            record=" | ".join(spf_records),
            error="multiple_spf_records",
        )

    record = spf_records[0]
    terms = record.split()[1:]
    lookup_count, err, all_qualifier = await _count_spf_lookups(
        norm, terms, resolver=resolver, ancestors=frozenset({norm})
    )
    if err == "dns_timeout":
        return SpfResult(
            status="unknown",
            record=record,
            lookup_count=lookup_count,
            mechanisms=terms,
            error=err,
        )
    if err == "spf_include_loop":
        return SpfResult(
            status="invalid",
            record=record,
            lookup_count=lookup_count,
            mechanisms=terms,
            error=err,
        )
    if err is not None:
        return SpfResult(
            status="unknown",
            record=record,
            lookup_count=lookup_count,
            mechanisms=terms,
            error=err,
        )
    if lookup_count > MAX_SPF_DNS_LOOKUPS:
        return SpfResult(
            status="too_many_lookups",
            record=record,
            lookup_count=lookup_count,
            mechanisms=terms,
            error="exceeds_10_dns_lookups",
        )

    if all_qualifier in ("+all", "?all"):
        return SpfResult(
            status="weak_all",
            record=record,
            all_qualifier=all_qualifier,
            lookup_count=lookup_count,
            mechanisms=terms,
        )
    if all_qualifier == "~all":
        return SpfResult(
            status="softfail_all",
            record=record,
            all_qualifier=all_qualifier,
            lookup_count=lookup_count,
            mechanisms=terms,
        )
    if all_qualifier == "-all":
        return SpfResult(
            status="valid",
            record=record,
            all_qualifier=all_qualifier,
            lookup_count=lookup_count,
            mechanisms=terms,
        )

    return SpfResult(
        status="weak_all",
        record=record,
        all_qualifier=None,
        lookup_count=lookup_count,
        mechanisms=terms,
        error="missing_all_mechanism",
    )


def _parse_tag_value_record(record: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    for part in record.split(";"):
        item = part.strip()
        if not item or "=" not in item:
            continue
        key, val = item.split("=", 1)
        tags[key.strip().lower()] = val.strip()
    return tags


def _evaluate_dmarc_record(
    record: str, *, inherited_from: str | None
) -> DmarcResult:
    tags = _parse_tag_value_record(record)
    if tags.get("v") != "DMARC1":
        return DmarcResult(
            status="invalid",
            record=record,
            inherited_from=inherited_from,
            error="invalid_dmarc_version",
        )

    policy = tags.get("p", "").lower()
    if policy not in ("none", "quarantine", "reject"):
        return DmarcResult(
            status="invalid",
            record=record,
            inherited_from=inherited_from,
            error="invalid_dmarc_policy",
        )

    sp_raw = tags.get("sp")
    subdomain_policy: str | None = None
    if sp_raw is not None:
        sp_lower = sp_raw.lower()
        if sp_lower not in ("none", "quarantine", "reject"):
            return DmarcResult(
                status="invalid",
                record=record,
                inherited_from=inherited_from,
                error="invalid_dmarc_subdomain_policy",
            )
        subdomain_policy = sp_lower

    pct = 100
    if "pct" in tags:
        try:
            pct = int(tags["pct"])
        except ValueError:
            return DmarcResult(
                status="invalid",
                record=record,
                inherited_from=inherited_from,
                error="invalid_dmarc_pct",
            )
        if not 0 <= pct <= 100:
            return DmarcResult(
                status="invalid",
                record=record,
                inherited_from=inherited_from,
                error="invalid_dmarc_pct",
            )

    adkim = tags.get("adkim", "r").lower()
    aspf = tags.get("aspf", "r").lower()
    if adkim not in ("r", "s") or aspf not in ("r", "s"):
        return DmarcResult(
            status="invalid",
            record=record,
            inherited_from=inherited_from,
            error="invalid_dmarc_alignment",
        )

    rua = [
        item.strip()
        for item in tags.get("rua", "").split(",")
        if item.strip()
    ]

    effective_policy = (
        subdomain_policy
        if inherited_from is not None and subdomain_policy is not None
        else policy
    )

    if effective_policy == "none":
        status: Literal[
            "enforced", "monitoring", "partial_enforcement", "missing", "invalid", "unknown"
        ] = "monitoring"
    elif pct < 100:
        status = "partial_enforcement"
    else:
        status = "enforced"

    return DmarcResult(
        status=status,
        policy=effective_policy,
        subdomain_policy=subdomain_policy,
        pct=pct,
        rua=rua,
        adkim=adkim,
        aspf=aspf,
        record=record,
        inherited_from=inherited_from,
    )


async def check_dmarc(domain: str, *, resolver: DnsResolver) -> DmarcResult:
    norm = normalize_domain(domain)
    candidates: list[tuple[str, str | None]] = [(f"_dmarc.{norm}", None)]
    org_domain = organizational_domain(norm)
    if org_domain != norm:
        candidates.append((f"_dmarc.{org_domain}", org_domain))

    for qname, inherited_from in candidates:
        try:
            txt_records = await resolver.query_txt(qname)
        except DnsNxdomainError:
            continue
        except DnsTimeoutError:
            return DmarcResult(status="unknown", error="dns_timeout")
        except DnsQueryError as exc:
            return DmarcResult(status="unknown", error=str(exc))

        dmarc_records = [
            rec.strip()
            for rec in txt_records
            if rec.strip().lower().startswith("v=dmarc1")
        ]
        if not dmarc_records:
            continue
        if len(dmarc_records) > 1:
            return DmarcResult(
                status="invalid",
                record=" | ".join(dmarc_records),
                inherited_from=inherited_from,
                error="multiple_dmarc_records",
            )
        return _evaluate_dmarc_record(
            dmarc_records[0], inherited_from=inherited_from
        )

    return DmarcResult(status="missing")


async def check_dkim(
    domain: str,
    *,
    selectors: tuple[str, ...] | list[str] = (),
    resolver: DnsResolver,
) -> DkimResult:
    norm = normalize_domain(domain)
    ordered_selectors: list[str] = []
    for raw in (*selectors, *COMMON_DKIM_SELECTORS):
        sel = raw.strip().lower()
        if sel and sel not in ordered_selectors and _DOMAIN_LABEL_RE.match(sel):
            ordered_selectors.append(sel)

    records: list[DkimSelectorResult] = []
    tested_selectors: list[str] = []
    found_selectors: list[str] = []
    has_revoked = False
    had_unknown = False
    budget_exceeded = False

    for sel in ordered_selectors:
        qname = f"{sel}._domainkey.{norm}"
        try:
            txt_records = await resolver.query_txt(qname)
        except DnsBudgetExceededError:
            budget_exceeded = True
            break
        except DnsNxdomainError:
            tested_selectors.append(sel)
            records.append(DkimSelectorResult(selector=sel, status="not_found"))
            continue
        except DnsTimeoutError:
            tested_selectors.append(sel)
            had_unknown = True
            records.append(DkimSelectorResult(selector=sel, status="unknown"))
            continue
        except DnsQueryError:
            tested_selectors.append(sel)
            had_unknown = True
            records.append(DkimSelectorResult(selector=sel, status="unknown"))
            continue

        tested_selectors.append(sel)

        dkim_txt = next(
            (
                rec.strip()
                for rec in txt_records
                if "p=" in rec.lower() or rec.strip().lower().startswith("v=dkim1")
            ),
            None,
        )
        if dkim_txt is None:
            records.append(DkimSelectorResult(selector=sel, status="not_found"))
            continue

        tags = _parse_tag_value_record(dkim_txt)
        key_type = tags.get("k", "rsa").lower()
        pub_key = tags.get("p", "")
        if pub_key == "":
            has_revoked = True
            records.append(
                DkimSelectorResult(
                    selector=sel,
                    status="revoked",
                    record=dkim_txt,
                    key_type=key_type,
                )
            )
        else:
            found_selectors.append(sel)
            records.append(
                DkimSelectorResult(
                    selector=sel,
                    status="found",
                    record=dkim_txt,
                    key_type=key_type,
                )
            )

    if found_selectors:
        status: Literal[
            "found", "not_found_in_tested_selectors", "revoked", "unknown"
        ] = "found"
    elif has_revoked:
        status = "revoked"
    elif had_unknown or budget_exceeded:
        status = "unknown"
    else:
        status = "not_found_in_tested_selectors"

    return DkimResult(
        status=status,
        tested_selectors=tested_selectors,
        found_selectors=found_selectors,
        records=records,
    )


async def check_mta_sts(domain: str, *, resolver: DnsResolver) -> MtaStsResult:
    norm = normalize_domain(domain)
    try:
        txt_records = await resolver.query_txt(f"_mta-sts.{norm}")
    except DnsNxdomainError:
        return MtaStsResult(status="missing")
    except DnsTimeoutError:
        return MtaStsResult(status="unknown", error="dns_timeout")
    except DnsQueryError as exc:
        return MtaStsResult(status="unknown", error=str(exc))

    sts_record = next(
        (rec.strip() for rec in txt_records if rec.strip().startswith("v=STSv1")),
        None,
    )
    if sts_record is None:
        return MtaStsResult(status="missing")
    tags = _parse_tag_value_record(sts_record)
    policy_id = tags.get("id")
    if not policy_id:
        return MtaStsResult(
            status="invalid", record=sts_record, error="missing_policy_id"
        )
    return MtaStsResult(status="present", record=sts_record, policy_id=policy_id)


def _compute_overall(
    *, mx: MxResult, spf: SpfResult, dmarc: DmarcResult, dkim: DkimResult
) -> OverallPosture:
    if (
        mx.status == "unknown"
        or spf.status == "unknown"
        or dmarc.status == "unknown"
    ):
        return "unknown"

    spf_bad = spf.status in (
        "missing",
        "multiple_records",
        "weak_all",
        "too_many_lookups",
        "invalid",
    )
    dmarc_missing_or_invalid = dmarc.status in ("missing", "invalid")

    if dmarc_missing_or_invalid or spf_bad:
        if dmarc.status == "enforced" and not spf_bad:
            return "partial"
        return "spoofable"

    if dmarc.status in ("monitoring", "partial_enforcement"):
        return "partial"

    # DMARC is enforced (quarantine/reject at 100%) and SPF is valid or softfail_all.
    if not mx.has_mx:
        return "protected" if spf.status == "valid" else "partial"

    if spf.status == "valid" and dkim.status != "revoked":
        return "protected"
    return "partial"


async def check_domain_email_posture(
    domain: str,
    *,
    selectors: tuple[str, ...] | list[str] = (),
    resolver: DnsResolver | None = None,
) -> EmailPostureReport:
    """Run all email posture checks for a domain within the 20-query budget."""
    budgeted = _BudgetedResolver(resolver or DnspythonResolver())
    mx = await check_mx(domain, resolver=budgeted)
    spf = await check_spf(domain, resolver=budgeted)
    dmarc = await check_dmarc(domain, resolver=budgeted)
    mta_sts = await check_mta_sts(domain, resolver=budgeted)
    dkim = await check_dkim(domain, selectors=selectors, resolver=budgeted)

    overall = _compute_overall(mx=mx, spf=spf, dmarc=dmarc, dkim=dkim)
    return EmailPostureReport(
        domain=normalize_domain(domain),
        overall=overall,
        mx=mx,
        spf=spf,
        dmarc=dmarc,
        dkim=dkim,
        mta_sts=mta_sts,
        queries_used=budgeted.queries_used,
    )
