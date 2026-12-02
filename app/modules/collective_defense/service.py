"""Service layer for F09 collective defense (lookalikes, verified IBANs, invoice check)."""

from __future__ import annotations

import asyncio
import hmac
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import dns.asyncresolver
import dns.exception
from redis.asyncio import Redis
from sqlalchemy import and_, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.collective_defense.ct_logs import CrtShClient, CrtShError
from app.modules.collective_defense.iban import (
    extract_last4,
    hmac_iban,
    validate_iban,
)
from app.modules.collective_defense.lookalike import (
    generate_lookalikes,
    is_lookalike_of,
    normalize_domain,
)
from app.modules.collective_defense.models import LookalikeFinding, VerifiedIBAN
from app.modules.collective_defense.schemas import (
    InvoiceCheckResponse,
    InvoiceCheckSignal,
)
from app.modules.notifications.service import create_notification_idempotent
from app.modules.sharing.models import ShareGrant, TenantRelationship
from app.modules.tenants.models import Tenant

logger = get_logger(__name__)

_DNS_CONCURRENCY = 20
_DNS_TIMEOUT_SECONDS = 3.0


class LookalikeNotFoundError(LookupError):
    """Raised when a lookalike finding does not exist for the tenant."""


class VerifiedIBANNotFoundError(LookupError):
    """Raised when a verified IBAN does not exist for the tenant."""


class RelationshipRequiredError(PermissionError):
    """Raised when a customer checks an invoice against an unrelated supplier."""


class DomainOwnershipRequiredError(PermissionError):
    """Raised when a tenant tries to scan lookalikes for an unverified domain."""


async def verify_domain_owned_by_tenant(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    domain: str,
) -> None:
    """Ensure `domain` is a verified owned asset of `tenant_id`."""
    norm = normalize_domain(domain)
    row = (
        await db.execute(
            select(Asset.id)
            .join(
                AssetOwnershipDeclaration,
                AssetOwnershipDeclaration.asset_id == Asset.id,
            )
            .where(
                and_(
                    Asset.tenant_id == tenant_id,
                    func.lower(Asset.value) == norm.lower(),
                    AssetOwnershipDeclaration.status == "verified",
                    # Decision D4: editing the asset invalidates the old declaration.
                    AssetOwnershipDeclaration.declared_value == Asset.value,
                )
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        raise DomainOwnershipRequiredError(
            "Verified domain ownership is required before scanning lookalikes"
        )


@dataclass(frozen=True, slots=True)
class DnsProbeResult:
    has_a: bool
    has_mx: bool


DnsProbeFn = Callable[[str], Awaitable[DnsProbeResult]]
DmarcCheckFn = Callable[[str], Awaitable[bool]]


async def default_dns_probe(domain: str) -> DnsProbeResult:
    """Resolve A and MX records for a candidate domain using dnspython."""
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = _DNS_TIMEOUT_SECONDS
    has_a = False
    has_mx = False
    try:
        ans_a = await resolver.resolve(domain, "A")
        has_a = len(ans_a) > 0
    except (dns.exception.DNSException, OSError):
        has_a = False
    try:
        ans_mx = await resolver.resolve(domain, "MX")
        has_mx = len(ans_mx) > 0
    except (dns.exception.DNSException, OSError):
        has_mx = False
    return DnsProbeResult(has_a=has_a, has_mx=has_mx)


async def default_dmarc_check(domain: str) -> bool:
    """Return True if `_dmarc.<domain>` has a TXT record starting with v=DMARC1."""
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = _DNS_TIMEOUT_SECONDS
    try:
        answers = await resolver.resolve(f"_dmarc.{domain}", "TXT")
        for rdata in answers:
            txt = "".join(
                part.decode("utf-8", errors="ignore")
                if isinstance(part, bytes)
                else str(part)
                for part in rdata.strings
            )
            if txt.strip().lower().startswith("v=dmarc1"):
                return True
    except (dns.exception.DNSException, OSError):
        return False
    return False


async def _detect_wildcard(base_domain: str, dns_probe: DnsProbeFn) -> bool:
    """Detect wildcard DNS on the base domain's TLD or base domain itself."""
    parts = base_domain.split(".")
    if len(parts) < 2:
        return False
    tld = parts[-1]
    nonce = uuid.uuid4().hex[:12]
    probe_tld = await dns_probe(f"soc360-wc-{nonce}.{tld}")
    if probe_tld.has_a or probe_tld.has_mx:
        return True
    probe_sub = await dns_probe(f"soc360-wc-{nonce}.{base_domain}")
    return probe_sub.has_a or probe_sub.has_mx


async def _get_ct_domains_cached(
    base_domain: str,
    *,
    redis: Redis | None,
    ct_client: CrtShClient | None,
) -> tuple[set[str], bool]:
    """Query crt.sh with 24h Redis cache; return (domains, degraded)."""
    cache_key = f"cd:crtsh:{base_domain}"
    if redis is not None:
        try:
            cached = await redis.get(cache_key)
            if cached is not None:
                data = json.loads(
                    cached.decode("utf-8") if isinstance(cached, bytes) else cached
                )
                if isinstance(data, list):
                    return {str(d) for d in data}, False
        except Exception:
            logger.warning("collective_defense_crtsh_cache_read_failed")

    client = ct_client or CrtShClient(
        base_url=settings.CRTSH_BASE_URL,
        timeout_seconds=settings.CRTSH_TIMEOUT_SECONDS,
        max_response_bytes=settings.CRTSH_MAX_RESPONSE_BYTES,
        min_interval_seconds=settings.CRTSH_MIN_INTERVAL_SECONDS,
    )
    try:
        domains = await client.query_domain(base_domain)
    except CrtShError:
        logger.warning("collective_defense_crtsh_degraded", domain=base_domain)
        return set(), True

    if redis is not None:
        try:
            await redis.set(
                cache_key,
                json.dumps(sorted(domains)),
                ex=settings.CRTSH_CACHE_TTL_SECONDS,
            )
        except Exception:
            logger.warning("collective_defense_crtsh_cache_write_failed")

    return domains, False


async def _notify_impersonation_finding(
    db: AsyncSession,
    *,
    supplier_tenant_id: uuid.UUID,
    base_domain: str,
    candidate: str,
    technique: str,
) -> None:
    """Notify supplier and active customers with `impersonation_alerts` scope."""
    supplier_name = (
        await db.execute(select(Tenant.name).where(Tenant.id == supplier_tenant_id))
    ).scalar_one_or_none() or base_domain

    dedup = f"cd:lookalike:{base_domain}:{candidate}"
    await create_notification_idempotent(
        db,
        tenant_id=supplier_tenant_id,
        kind="collective_defense.lookalike_detected",
        title=f"Dominio parecido detectado: {candidate}",
        body=(
            f"Se ha detectado el dominio sospechoso {candidate} (técnica: {technique}) "
            f"que imita a tu dominio {base_domain}. "
            "Comprueba si es un registro defensivo propio; si no lo es, avisa a tus clientes "
            "y revisa tu postura DMARC."
        ),
        link="/collective-defense",
        dedup_key=dedup,
    )

    # Fan-out to active customers with `impersonation_alerts` scope
    was_superadmin = (
        await db.execute(text("SELECT current_setting('app.is_superadmin', TRUE)"))
    ).scalar_one() == "true"
    if not was_superadmin:
        await set_tenant_context(db, None, is_superadmin=True)
    try:
        customer_ids = (
            await db.execute(
                select(TenantRelationship.customer_tenant_id)
                .join(
                    ShareGrant,
                    ShareGrant.relationship_id == TenantRelationship.id,
                )
                .where(
                    and_(
                        TenantRelationship.supplier_tenant_id == supplier_tenant_id,
                        TenantRelationship.status == "active",
                        ShareGrant.revoked_at.is_(None),
                        ShareGrant.scopes.contains(["impersonation_alerts"]),
                    )
                )
            )
        ).scalars().all()

        for cust_id in set(customer_ids):
            await create_notification_idempotent(
                db,
                tenant_id=cust_id,
                kind="collective_defense.supplier_lookalike_detected",
                title=f"Aviso de suplantación potencial de {supplier_name}: {candidate}",
                body=(
                    f"El dominio sospechoso {candidate} se parece al dominio oficial "
                    f"{base_domain} de tu proveedor {supplier_name}. "
                    "Desconfía de correos o cambios de IBAN procedentes de ese dominio y "
                    "verifica cualquier factura antes de pagar."
                ),
                link="/collective-defense",
                dedup_key=dedup,
            )
    finally:
        if not was_superadmin:
            await set_tenant_context(db, supplier_tenant_id, is_superadmin=False)


async def scan_lookalikes_for_domain(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    base_domain: str,
    include_ct_logs: bool = True,
    redis: Redis | None = None,
    dns_probe: DnsProbeFn = default_dns_probe,
    ct_client: CrtShClient | None = None,
) -> tuple[list[LookalikeFinding], int, bool, bool, int]:
    """Generate lookalikes, probe DNS & CT logs, persist findings, and notify.

    Returns (findings, checked_candidates, wildcard_detected, ct_degraded, new_count).
    """
    norm_base = normalize_domain(base_domain)
    candidates = generate_lookalikes(norm_base)
    wildcard_detected = await _detect_wildcard(norm_base, dns_probe)

    ct_domains: set[str] = set()
    ct_degraded = False
    if include_ct_logs:
        ct_domains, ct_degraded = await _get_ct_domains_cached(
            norm_base, redis=redis, ct_client=ct_client
        )

    sem = asyncio.Semaphore(_DNS_CONCURRENCY)
    dns_hits: dict[str, DnsProbeResult] = {}

    if not wildcard_detected:
        async def _probe_one(domain: str) -> tuple[str, DnsProbeResult]:
            async with sem:
                return domain, await dns_probe(domain)

        results = await asyncio.gather(*(_probe_one(c.domain) for c in candidates))
        for dom, res in results:
            if res.has_a or res.has_mx:
                dns_hits[dom] = res

    now = datetime.now(UTC)
    new_count = 0
    persisted: list[LookalikeFinding] = []

    for cand in candidates:
        in_dns = cand.domain in dns_hits
        in_ct = cand.domain in ct_domains
        if not in_dns and not in_ct:
            continue

        has_a = dns_hits[cand.domain].has_a if in_dns else False
        has_mx = dns_hits[cand.domain].has_mx if in_dns else False
        source = "both" if (in_dns and in_ct) else ("dns" if in_dns else "ct_log")

        existing = (
            await db.execute(
                select(LookalikeFinding).where(
                    and_(
                        LookalikeFinding.tenant_id == tenant_id,
                        LookalikeFinding.base_domain == norm_base,
                        LookalikeFinding.candidate == cand.domain,
                    )
                )
            )
        ).scalar_one_or_none()

        if existing is None:
            stmt = (
                pg_insert(LookalikeFinding)
                .values(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    base_domain=norm_base,
                    candidate=cand.domain,
                    technique=cand.technique,
                    has_mx=has_mx,
                    has_a=has_a,
                    source=source,
                    first_seen=now,
                    last_seen=now,
                    status="new",
                )
                .on_conflict_do_nothing(
                    constraint="uq_lookalike_findings_tenant_base_candidate"
                )
                .returning(LookalikeFinding.id)
            )
            inserted_id = (await db.execute(stmt)).scalar_one_or_none()
            if inserted_id is not None:
                new_count += 1
                row = await db.get(LookalikeFinding, inserted_id)
                if row is not None:
                    persisted.append(row)
                await _notify_impersonation_finding(
                    db,
                    supplier_tenant_id=tenant_id,
                    base_domain=norm_base,
                    candidate=cand.domain,
                    technique=cand.technique,
                )
        else:
            existing.last_seen = now
            existing.has_a = existing.has_a or has_a
            existing.has_mx = existing.has_mx or has_mx
            if existing.source != source:
                existing.source = "both"
            await db.flush()
            persisted.append(existing)

    return persisted, len(candidates), wildcard_detected, ct_degraded, new_count


async def list_lookalike_findings(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    status_filter: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[LookalikeFinding], int]:
    filters = [LookalikeFinding.tenant_id == tenant_id]
    if status_filter is not None:
        filters.append(LookalikeFinding.status == status_filter)
    total = int(
        (
            await db.execute(select(func.count(LookalikeFinding.id)).where(*filters))
        ).scalar_one()
    )
    rows = (
        await db.execute(
            select(LookalikeFinding)
            .where(*filters)
            .order_by(LookalikeFinding.last_seen.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), total


async def update_lookalike_status(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    finding_id: uuid.UUID,
    new_status: str,
) -> LookalikeFinding:
    finding = (
        await db.execute(
            select(LookalikeFinding).where(
                and_(
                    LookalikeFinding.id == finding_id,
                    LookalikeFinding.tenant_id == tenant_id,
                )
            )
        )
    ).scalar_one_or_none()
    if finding is None:
        raise LookalikeNotFoundError("Lookalike finding not found")

    finding.status = new_status
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor=AuditActor(user_id=actor_user_id, actor_type="user", tenant_id=tenant_id),
        action="collective_defense.lookalike_updated",
        target_type="lookalike_finding",
        target_id=str(finding.id),
        metadata={"candidate": finding.candidate, "status": new_status},
    )
    return finding


# --- Slice B: Verified IBANs & Invoice Check ---


async def add_verified_iban(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    raw_iban: str,
    label: str | None,
) -> VerifiedIBAN:
    normalized = validate_iban(raw_iban)
    secret = settings.IBAN_HMAC_SECRET.get_secret_value()
    key_version = settings.IBAN_HMAC_KEY_VERSION
    digest = hmac_iban(normalized, secret)
    last4 = extract_last4(normalized)
    country_code = normalized[:2]

    existing = (
        await db.execute(
            select(VerifiedIBAN).where(
                and_(
                    VerifiedIBAN.tenant_id == tenant_id,
                    VerifiedIBAN.iban_hmac == digest,
                    VerifiedIBAN.key_version == key_version,
                )
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        existing.retired_at = None
        if label is not None:
            existing.label = label
        await db.flush()
        row = existing
    else:
        row = VerifiedIBAN(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            iban_hmac=digest,
            key_version=key_version,
            last4=last4,
            country_code=country_code,
            label=label,
        )
        db.add(row)
        await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor=AuditActor(user_id=actor_user_id, actor_type="user", tenant_id=tenant_id),
        action="collective_defense.iban_registered",
        target_type="verified_iban",
        target_id=str(row.id),
        metadata={"country_code": country_code, "last4": last4, "key_version": key_version},
    )
    return row


async def list_verified_ibans(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    include_retired: bool = False,
) -> list[VerifiedIBAN]:
    filters = [VerifiedIBAN.tenant_id == tenant_id]
    if not include_retired:
        filters.append(VerifiedIBAN.retired_at.is_(None))
    rows = (
        await db.execute(
            select(VerifiedIBAN)
            .where(*filters)
            .order_by(VerifiedIBAN.created_at.desc())
        )
    ).scalars().all()
    return list(rows)


async def retire_verified_iban(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    iban_id: uuid.UUID,
) -> VerifiedIBAN:
    row = (
        await db.execute(
            select(VerifiedIBAN).where(
                and_(
                    VerifiedIBAN.id == iban_id,
                    VerifiedIBAN.tenant_id == tenant_id,
                )
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise VerifiedIBANNotFoundError("Verified IBAN not found")

    if row.retired_at is None:
        row.retired_at = datetime.now(UTC)
        await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor=AuditActor(user_id=actor_user_id, actor_type="user", tenant_id=tenant_id),
        action="collective_defense.iban_retired",
        target_type="verified_iban",
        target_id=str(row.id),
        metadata={"last4": row.last4},
    )
    return row


async def check_invoice(
    db: AsyncSession,
    *,
    customer_tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    supplier_tenant_id: uuid.UUID | None,
    raw_iban: str | None,
    sender_domain: str | None,
    dmarc_check: DmarcCheckFn = default_dmarc_check,
) -> InvoiceCheckResponse:
    """Verify invoice IBAN and sender domain signals without ever storing or logging the IBAN."""
    signals: list[InvoiceCheckSignal] = []
    supplier_name: str | None = None
    iban_status: Literal["matched", "mismatch", "no_reference", "not_checked"] = "not_checked"

    if supplier_tenant_id is not None:
        # Enforce active relationship (or self-check)
        if supplier_tenant_id != customer_tenant_id:
            rel = (
                await db.execute(
                    select(TenantRelationship.id).where(
                        and_(
                            TenantRelationship.supplier_tenant_id == supplier_tenant_id,
                            TenantRelationship.customer_tenant_id == customer_tenant_id,
                            TenantRelationship.status == "active",
                        )
                    )
                )
            ).scalar_one_or_none()
            if rel is None:
                raise RelationshipRequiredError(
                    "Active supplier relationship required to check invoices against this tenant"
                )

        # After verifying active relationship, read supplier's name, active IBAN HMACs,
        # and verified domains under controlled cross-tenant read, then restore context.
        await set_tenant_context(db, None, is_superadmin=True)
        try:
            supplier_name = (
                await db.execute(
                    select(Tenant.name).where(Tenant.id == supplier_tenant_id)
                )
            ).scalar_one_or_none() or str(supplier_tenant_id)

            active_ibans = (
                (
                    await db.execute(
                        select(VerifiedIBAN).where(
                            and_(
                                VerifiedIBAN.tenant_id == supplier_tenant_id,
                                VerifiedIBAN.retired_at.is_(None),
                            )
                        )
                    )
                )
                .scalars()
                .all()
                if raw_iban is not None
                else []
            )

            supplier_domains = (
                (
                    await db.execute(
                        select(Asset.value)
                        .join(
                            AssetOwnershipDeclaration,
                            AssetOwnershipDeclaration.asset_id == Asset.id,
                        )
                        .where(
                            and_(
                                Asset.tenant_id == supplier_tenant_id,
                                AssetOwnershipDeclaration.status == "verified",
                                AssetOwnershipDeclaration.declared_value == Asset.value,
                            )
                        )
                    )
                )
                .scalars()
                .all()
                if sender_domain is not None
                else []
            )
        finally:
            await set_tenant_context(db, customer_tenant_id)

        if raw_iban is not None:
            normalized = validate_iban(raw_iban)
            candidate_hmacs = [
                hmac_iban(normalized, settings.IBAN_HMAC_SECRET.get_secret_value())
            ]
            prev_secret = settings.IBAN_HMAC_PREVIOUS_SECRET.get_secret_value()
            if prev_secret:
                candidate_hmacs.append(hmac_iban(normalized, prev_secret))

            if not active_ibans:
                iban_status = "no_reference"
                signals.append(
                    InvoiceCheckSignal(
                        code="iban_no_reference",
                        severity="info",
                        title=f"{supplier_name} no tiene IBAN verificados registrados (sin referencia)",
                        why="Tu proveedor aún no ha publicado ningún IBAN verificado en SOC360.",
                        what_to_do="Confirma el IBAN directamente con tu proveedor por un canal habitual antes de realizar el pago.",
                    )
                )
            else:
                matched = any(
                    hmac.compare_digest(row.iban_hmac, cand)
                    for row in active_ibans
                    for cand in candidate_hmacs
                )
                if matched:
                    iban_status = "matched"
                    signals.append(
                        InvoiceCheckSignal(
                            code="iban_matched",
                            severity="ok",
                            title=f"Este IBAN coincide con uno verificado por {supplier_name}",
                            why="La huella criptográfica del IBAN coincide con una cuenta vigente publicada por el proveedor.",
                            what_to_do="Puedes continuar con tu flujo habitual de aprobación de facturas.",
                        )
                    )
                else:
                    iban_status = "mismatch"
                    signals.append(
                        InvoiceCheckSignal(
                            code="iban_mismatch",
                            severity="warning",
                            title=(
                                f"NO coincide con ningún IBAN verificado de {supplier_name}; "
                                "confirma por teléfono con un número que ya tengas"
                            ),
                            why="El IBAN de la factura no coincide con ninguna cuenta bancaria vigente de este proveedor en SOC360.",
                            what_to_do="No realices el pago todavía. Llama a tu contacto habitual usando un número que ya tuvieras guardado (no el de la factura).",
                        )
                    )

        if sender_domain is not None:
            norm_sender = normalize_domain(sender_domain)

            for sup_dom in supplier_domains:
                if is_lookalike_of(norm_sender, sup_dom):
                    signals.append(
                        InvoiceCheckSignal(
                            code="sender_domain_lookalike",
                            severity="warning",
                            title=f"El dominio del remitente se parece a {supplier_name} pero no es el suyo",
                            why=f"El dominio {norm_sender} es una variación visual o tipográfica del dominio oficial {sup_dom}.",
                            what_to_do="Trata este correo como sospechoso y contacta con el proveedor por un canal alternativo.",
                        )
                    )
                    break
    else:
        if raw_iban is not None:
            validate_iban(raw_iban)
            iban_status = "no_reference"
            signals.append(
                InvoiceCheckSignal(
                    code="external_supplier_no_iban_reference",
                    severity="info",
                    title="Sin referencia de IBAN: el emisor no es tu proveedor en SOC360",
                    why="Solo podemos comprobar el IBAN frente a proveedores con relación activa en tu red.",
                    what_to_do="Revisa las señales del dominio y confirma el IBAN por teléfono si es un cambio de cuenta.",
                )
            )

    if sender_domain is not None:
        norm_sender = normalize_domain(sender_domain)
        has_dmarc = await dmarc_check(norm_sender)
        if not has_dmarc:
            signals.append(
                InvoiceCheckSignal(
                    code="sender_domain_no_dmarc",
                    severity="warning",
                    title="El dominio del remitente no tiene protección DMARC",
                    why=f"El dominio {norm_sender} no publica un registro DMARC válido, lo que facilita la suplantación de correos.",
                    what_to_do="Verifica la autenticidad de la factura por otro canal antes de autorizar el pago.",
                )
            )

    # Audit without ever storing the IBAN
    await record_audit_event(
        db,
        tenant_id=customer_tenant_id,
        actor=AuditActor(
            user_id=actor_user_id, actor_type="user", tenant_id=customer_tenant_id
        ),
        action="collective_defense.invoice_checked",
        target_type="invoice_check",
        target_id=str(supplier_tenant_id) if supplier_tenant_id else "external",
        metadata={
            "supplier_tenant_id": str(supplier_tenant_id) if supplier_tenant_id else None,
            "iban_checked": raw_iban is not None,
            "iban_status": iban_status,
            "sender_domain": normalize_domain(sender_domain) if sender_domain else None,
            "signal_codes": [s.code for s in signals],
        },
    )

    return InvoiceCheckResponse(
        supplier_tenant_id=supplier_tenant_id,
        supplier_name=supplier_name,
        iban_status=iban_status,
        signals=signals,
    )
