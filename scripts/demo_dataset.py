"""Demo dataset for the seeded tenant: assets, scans and findings.

The landing page offers a read-only demo (the seeded viewer account). Without
data that account opens an empty product, so the seed adds a small, believable
history: a few assets of a small company, the scans run against them over the
last weeks and the findings those scans produced, some already closed.

``build_demo_dataset`` is pure (no database), so its invariants are unit
tested; ``insert_demo_dataset`` writes the rows idempotently with fixed IDs.

Rules the data keeps, because the product enforces them on real use:

- No scan is dispatched today: the daily scan quota counts ``dispatched_at``,
  and the guided demo flow still needs today's scan.
- No asset uses the value ``demo-target``: the guided flow creates it.
- Every scanned asset has a verified ownership declaration, as a real scan needs.
- Hosts use reserved names (``*.example``, RFC 2606) and private addresses.
"""

from __future__ import annotations

import base64
import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.collective_defense.models import (
    FraudIndicator,
    LookalikeFinding,
    VerifiedIBAN,
)
from app.modules.delegations.models import ProviderDelegation
from app.modules.evidence.keys import SigningKeyProvider
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService
from app.modules.remediation.models import RemediationAgreement
from app.modules.scans.models import Scan
from app.modules.sharing.models import (
    SharedProfileItem,
    ShareGrant,
    TenantRelationship,
)
from app.modules.tenants.models import Tenant
from app.modules.vulnerabilities.models import Vulnerability

# Stable namespace: the same key always yields the same ID, so a second seed run
# finds every row already present and inserts nothing.
DEMO_NAMESPACE = uuid.UUID("5e3d0c36-6c1e-4f43-9a52-7d1f0b0d3600")

# Taken by the guided demo flow in the README; the seed must leave it free.
RESERVED_ASSET_VALUES = frozenset({"demo-target"})


def demo_id(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, f"{kind}:{key}")


@dataclass(frozen=True)
class DemoDataset:
    assets: list[dict[str, Any]]
    declarations: list[dict[str, Any]]
    scans: list[dict[str, Any]]
    vulnerabilities: list[dict[str, Any]]


# key, asset_type, value, status, description
_ASSETS: tuple[tuple[str, str, str, str, str], ...] = (
    ("web", "domain", "acme.example", "active", "Web corporativa"),
    ("shop", "web_app", "https://tienda.acme.example", "active", "Tienda online"),
    ("mail", "hostname", "correo.acme.example", "active", "Servidor de correo"),
    ("nas", "ip", "192.168.10.20", "active", "NAS de la oficina"),
    ("router", "ip", "192.168.10.1", "active", "Router de la oficina"),
    ("office", "subnet", "192.168.10.0/24", "active", "Red de la oficina"),
    ("old-ftp", "hostname", "ftp.acme.example", "inactive", "FTP antiguo, apagado"),
)

# key, asset key, name, scan_type, status, days ago, minutes it ran, failure
_SCANS: tuple[tuple[str, str, str, str, str, int, int, str | None], ...] = (
    (
        "ftp-first",
        "old-ftp",
        "Revisión inicial FTP",
        "vulnerability",
        "completed",
        41,
        6,
        None,
    ),
    (
        "office-discovery",
        "office",
        "Inventario de la red",
        "discovery",
        "completed",
        38,
        12,
        None,
    ),
    ("nas-vuln", "nas", "Revisión del NAS", "vulnerability", "completed", 33, 9, None),
    (
        "mail-vuln",
        "mail",
        "Revisión del correo",
        "vulnerability",
        "completed",
        26,
        7,
        None,
    ),
    ("shop-web", "shop", "Revisión de la tienda", "web", "completed", 19, 15, None),
    (
        "router-vuln",
        "router",
        "Revisión del router",
        "vulnerability",
        "failed",
        12,
        30,
        "timeout",
    ),
    (
        "web-full",
        "web",
        "Revisión completa de la web",
        "full",
        "completed",
        8,
        21,
        None,
    ),
    (
        "nas-recheck",
        "nas",
        "Segunda revisión del NAS",
        "vulnerability",
        "completed",
        3,
        8,
        None,
    ),
)


@dataclass(frozen=True)
class _Finding:
    key: str
    scan: str
    title: str
    description: str
    cvss: float | None
    cve: str | None
    script_id: str
    host: str
    port: int | None
    status: str = "open"
    closed_days_ago: int | None = None


_FINDINGS: tuple[_Finding, ...] = (
    _Finding(
        "ftp-backdoor",
        "ftp-first",
        "Puerta trasera en el servidor FTP (vsftpd 2.3.4)",
        "La versión de vsftpd instalada contiene una puerta trasera que da acceso remoto "
        "sin contraseña. Se apagó el servidor y se migraron los archivos.",
        9.8,
        "CVE-2011-2523",
        "ftp-vsftpd-backdoor",
        "ftp.acme.example",
        21,
        status="fixed",
        closed_days_ago=39,
    ),
    _Finding(
        "smb-v1",
        "nas-vuln",
        "El NAS acepta SMBv1",
        "SMBv1 es un protocolo antiguo explotado por ransomware como WannaCry. "
        "Desactívalo en el panel del NAS y usa SMBv3.",
        8.1,
        "CVE-2017-0143",
        "smb-vuln-ms17-010",
        "192.168.10.20",
        445,
        status="fixed",
        closed_days_ago=4,
    ),
    _Finding(
        "nas-admin-http",
        "nas-vuln",
        "Panel del NAS sin HTTPS",
        "El panel de administración del NAS se abre por HTTP: la contraseña viaja sin cifrar "
        "por la red de la oficina.",
        5.3,
        None,
        "http-security-headers",
        "192.168.10.20",
        5000,
    ),
    _Finding(
        "nas-sweet32",
        "nas-recheck",
        "Cifrado débil 3DES en el NAS (SWEET32)",
        "El NAS sigue aceptando cifrados de 64 bits. Un atacante con mucho tráfico capturado "
        "podría descifrar parte de la sesión.",
        7.5,
        "CVE-2016-2183",
        "ssl-enum-ciphers",
        "192.168.10.20",
        5001,
    ),
    _Finding(
        "mail-terrapin",
        "mail-vuln",
        "SSH del servidor de correo vulnerable a Terrapin",
        "La configuración SSH permite el ataque Terrapin, que rebaja la seguridad de la "
        "conexión. Actualiza OpenSSH o desactiva chacha20-poly1305.",
        5.9,
        "CVE-2023-48795",
        "ssh2-enum-algos",
        "correo.acme.example",
        22,
    ),
    _Finding(
        "mail-tls10",
        "mail-vuln",
        "El correo acepta TLS 1.0",
        "TLS 1.0 está obsoleto. Los clientes actuales usan TLS 1.2 o superior; desactivarlo "
        "no corta el servicio.",
        4.3,
        None,
        "ssl-enum-ciphers",
        "correo.acme.example",
        465,
        status="fixed",
        closed_days_ago=15,
    ),
    _Finding(
        "mail-open-relay",
        "mail-vuln",
        "Comprobación de relé abierto en SMTP",
        "El escáner marcó un posible relé abierto. Revisado a mano: el servidor exige "
        "autenticación y el aviso era un falso positivo.",
        5.0,
        None,
        "smtp-open-relay",
        "correo.acme.example",
        25,
        status="false_positive",
        closed_days_ago=24,
    ),
    _Finding(
        "shop-apache-range",
        "shop-web",
        "Apache vulnerable a denegación de servicio (Range)",
        "La versión de Apache de la tienda permite tumbar el servidor con cabeceras Range "
        "manipuladas. Actualiza Apache.",
        7.8,
        "CVE-2011-3192",
        "http-vuln-cve2011-3192",
        "tienda.acme.example",
        443,
    ),
    _Finding(
        "shop-cookies",
        "shop-web",
        "Cookies de sesión sin el atributo Secure",
        "Las cookies de sesión de la tienda se pueden enviar por HTTP. Márcalas como Secure "
        "y HttpOnly.",
        4.7,
        None,
        "http-cookie-flags",
        "tienda.acme.example",
        443,
    ),
    _Finding(
        "shop-csp",
        "shop-web",
        "Falta la cabecera Content-Security-Policy",
        "Sin CSP, un fallo de XSS en la tienda tendría más impacto. Añadir la cabecera "
        "limita qué scripts pueden ejecutarse.",
        3.1,
        None,
        "http-security-headers",
        "tienda.acme.example",
        443,
    ),
    _Finding(
        "web-cert-expiring",
        "web-full",
        "El certificado de la web caduca en 12 días",
        "Si el certificado caduca, los navegadores mostrarán un aviso y los clientes no "
        "entrarán. Renueva o activa la renovación automática.",
        4.0,
        None,
        "ssl-cert",
        "acme.example",
        443,
    ),
    _Finding(
        "web-server-banner",
        "web-full",
        "La web muestra la versión del servidor",
        "La cabecera Server revela la versión exacta de nginx. No es un fallo por sí solo, "
        "pero ayuda a un atacante a elegir exploits.",
        0.0,
        None,
        "http-server-header",
        "acme.example",
        443,
    ),
    _Finding(
        "web-http-redirect",
        "web-full",
        "La web no redirige de HTTP a HTTPS",
        "Quien entra por http:// navega sin cifrar. Añade una redirección permanente a HTTPS.",
        3.7,
        None,
        "http-security-headers",
        "acme.example",
        80,
    ),
    _Finding(
        "office-mysql",
        "office-discovery",
        "MySQL accesible desde toda la red de la oficina",
        "La base de datos de facturación escucha en toda la red. Se decidió aceptar el riesgo "
        "porque solo la usa el equipo de administración y la red está aislada.",
        5.0,
        None,
        "mysql-info",
        "192.168.10.30",
        3306,
        status="accepted_risk",
        closed_days_ago=30,
    ),
    _Finding(
        "office-printer-telnet",
        "office-discovery",
        "Impresora con Telnet abierto",
        "La impresora acepta Telnet, sin cifrado y con la contraseña de fábrica. "
        "Desactívalo en la configuración de la impresora.",
        6.5,
        None,
        "telnet-ntlm-info",
        "192.168.10.45",
        23,
    ),
    _Finding(
        "office-upnp",
        "office-discovery",
        "Dispositivo anuncia servicios por UPnP",
        "Un equipo de la red anuncia servicios por UPnP. Es informativo: revisa que no "
        "abra puertos del router sin permiso.",
        None,
        None,
        "upnp-info",
        "192.168.10.61",
        1900,
    ),
)


def severity_for(score: float | None) -> str:
    """The nmap ingestion thresholds; a finding without a score is informational."""
    if score is None:
        return "info"
    if score >= 9:
        return "critical"
    if score >= 7:
        return "high"
    if score >= 4:
        return "medium"
    return "low" if score > 0 else "info"


def build_demo_dataset(
    *,
    tenant_id: uuid.UUID,
    now: datetime,
    declared_by_user_id: uuid.UUID | None,
    approved_by_user_id: uuid.UUID | None,
) -> DemoDataset:
    """Rows for the demo history, dated relative to ``now`` (timezone-aware)."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")

    assets = []
    asset_ids: dict[str, uuid.UUID] = {}
    asset_values: dict[str, str] = {}
    for key, asset_type, value, status, description in _ASSETS:
        asset_ids[key] = demo_id("asset", key)
        asset_values[key] = value
        created = now - timedelta(days=45)
        assets.append(
            {
                "id": asset_ids[key],
                "tenant_id": tenant_id,
                "value": value,
                "asset_type": asset_type,
                "status": status,
                "asset_metadata": {"description": description},
                "created_at": created,
                "updated_at": created,
            }
        )

    scanned = {asset for _, asset, *_ in _SCANS}
    declarations = []
    for key in sorted(scanned):
        verified = now - timedelta(days=44)
        declarations.append(
            {
                "id": demo_id("declaration", key),
                "tenant_id": tenant_id,
                "asset_id": asset_ids[key],
                "declared_value": asset_values[key],
                "declared_by_user_id": declared_by_user_id,
                "method": "declaration",
                "token": f"demo-{key}",
                "status": "verified",
                "verified_at": verified,
                "approved_by_user_id": approved_by_user_id,
                "created_at": verified - timedelta(hours=2),
                "updated_at": verified,
            }
        )

    scans = []
    scan_ids: dict[str, uuid.UUID] = {}
    scan_end: dict[str, datetime] = {}
    for key, asset, name, scan_type, status, days_ago, minutes, failure in _SCANS:
        dispatched = (now - timedelta(days=days_ago)).replace(
            hour=9, minute=30, second=0, microsecond=0
        )
        started = dispatched + timedelta(seconds=20)
        completed = started + timedelta(minutes=minutes)
        scan_ids[key] = demo_id("scan", key)
        scan_end[key] = completed
        scans.append(
            {
                "id": scan_ids[key],
                "tenant_id": tenant_id,
                "asset_id": asset_ids[asset],
                "name": name,
                "scan_type": scan_type,
                "status": status,
                "config": None,
                "dispatched_at": dispatched,
                "started_at": started,
                "completed_at": completed,
                "failure_reason": failure,
                "raw_output": None,
                "created_at": dispatched - timedelta(minutes=5),
                "updated_at": completed,
            }
        )

    vulnerabilities = []
    for finding in _FINDINGS:
        created = scan_end[finding.scan]
        closed = (
            None
            if finding.closed_days_ago is None
            else (now - timedelta(days=finding.closed_days_ago)).replace(
                hour=12, minute=0, second=0, microsecond=0
            )
        )
        vulnerabilities.append(
            {
                "id": demo_id("vulnerability", finding.key),
                "tenant_id": tenant_id,
                "scan_id": scan_ids[finding.scan],
                "title": finding.title,
                "description": finding.description,
                "severity": severity_for(finding.cvss),
                "status": finding.status,
                "closed_at": closed,
                "cve_id": finding.cve,
                "cvss_score": finding.cvss,
                "vulnerability_metadata": {
                    "source": "nmap",
                    "script_id": finding.script_id,
                    "host": finding.host,
                    "port": finding.port,
                    "protocol": "tcp" if finding.port != 1900 else "udp",
                    "severity_source": "cvss"
                    if finding.cvss is not None
                    else "default",
                },
                "created_at": created,
                "updated_at": closed or created,
            }
        )

    return DemoDataset(assets, declarations, scans, vulnerabilities)


async def insert_demo_dataset(session: AsyncSession, dataset: DemoDataset) -> int:
    """Insert every row that is not there yet; returns how many were created.

    Any conflict skips the row, so a demo row the user edited in the app is left
    as it is. Parents go first because of the composite foreign keys.
    """
    created = 0
    for model, rows in (
        (Asset, dataset.assets),
        (AssetOwnershipDeclaration, dataset.declarations),
        (Scan, dataset.scans),
        (Vulnerability, dataset.vulnerabilities),
    ):
        for row in rows:
            result = await session.execute(
                pg_insert(model)
                .values(**row)
                .on_conflict_do_nothing()
                .returning(model.id)
            )
            if result.scalar_one_or_none() is not None:
                created += 1
    return created


DEMO_CLIENT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
DEMO_SUPPLIER_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")
DEMO_IT_PROVIDER_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000003")


@dataclass(frozen=True)
class NetworkDemoDataset:
    tenants: list[dict[str, Any]]
    relationships: list[dict[str, Any]]
    grants: list[dict[str, Any]]
    delegations: list[dict[str, Any]]
    lookalikes: list[dict[str, Any]]
    verified_ibans: list[dict[str, Any]]
    fraud_indicators: list[dict[str, Any]]
    agreements: list[dict[str, Any]]
    shared_profile_items: list[dict[str, Any]]
    client_tenant_id: uuid.UUID
    observed_at: datetime


def build_network_demo_dataset(
    *,
    client_tenant_id: uuid.UUID = DEMO_CLIENT_TENANT_ID,
    now: datetime | None = None,
) -> NetworkDemoDataset:
    """Build deterministic multi-tenant network demo rows (client, supplier, IT provider)."""
    ref = now or datetime.now(UTC)
    rel_id = demo_id("relationship", "gestoria-supermercado")
    ag_id = demo_id("agreement", "gestoria-sla")
    legit_iban_hmac = hashlib.sha256(b"demo-legit-iban:ES9121000418450200051332").hexdigest()
    fraud_iban_hmac = hashlib.sha256(b"demo-fraud-iban:ES7921000813610123456789").hexdigest()
    return NetworkDemoDataset(
        client_tenant_id=client_tenant_id,
        observed_at=ref - timedelta(days=2),
        tenants=[
            {
                "id": client_tenant_id,
                "name": "Supermercado La Plaza",
                "slug": "supermercado-la-plaza",
                "plan": "starter",
                "max_assets": 25,
                "is_active": True,
            },
            {
                "id": DEMO_SUPPLIER_TENANT_ID,
                "name": "Gestoría Norte",
                "slug": "gestoria-norte",
                "plan": "starter",
                "max_assets": 25,
                "is_active": True,
            },
            {
                "id": DEMO_IT_PROVIDER_TENANT_ID,
                "name": "Soporte IT PyME",
                "slug": "soporte-it-pyme",
                "plan": "pro",
                "max_assets": 100,
                "is_active": True,
            },
        ],
        relationships=[
            {
                "id": rel_id,
                "supplier_tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "customer_tenant_id": client_tenant_id,
                "status": "active",
                "activated_at": ref - timedelta(days=15),
            }
        ],
        grants=[
            {
                "id": demo_id("share-grant", "gestoria-supermercado"),
                "relationship_id": rel_id,
                "scopes": [
                    "email_posture",
                    "vulnerability_summary",
                    "kev_exposure",
                    "remediation_metrics",
                ],
                "expires_at": ref + timedelta(days=180),
            }
        ],
        delegations=[
            {
                "id": demo_id("delegation", "soporte-it-supermercado"),
                "provider_tenant_id": DEMO_IT_PROVIDER_TENANT_ID,
                "client_tenant_id": client_tenant_id,
                "permissions": ["read", "manage_assets"],
                "status": "active",
                "expires_at": ref + timedelta(days=90),
            }
        ],
        lookalikes=[
            {
                "id": demo_id("lookalike", "gest0ria-norte"),
                "tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "base_domain": "gestoria-norte.example",
                "candidate": "gest0ria-norte.example",
                "technique": "homoglyph",
                "has_mx": True,
                "has_a": True,
                "source": "ct_log",
                "status": "new",
            }
        ],
        verified_ibans=[
            {
                "id": demo_id("verified-iban", "gestoria-principal"),
                "tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "iban_hmac": legit_iban_hmac,
                "key_version": 1,
                "last4": "1332",
                "country_code": "ES",
                "label": "Cuenta principal facturación (demo)",
            }
        ],
        fraud_indicators=[
            {
                "id": demo_id("fraud-indicator", "gestoria-invoice-iban-mismatch"),
                "kind": "iban_hmac",
                "value": fraud_iban_hmac,
                "reported_by_tenant_id": client_tenant_id,
                "target_tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "reason": "Factura recibida con IBAN distinto al verificado de Gestoría Norte (demo)",
                "weight": 0.6,
                "status": "suspected",
                "expires_at": ref + timedelta(days=90),
            }
        ],
        agreements=[
            {
                "id": ag_id,
                "relationship_id": rel_id,
                "supplier_tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "customer_tenant_id": client_tenant_id,
                "proposed_by_tenant_id": client_tenant_id,
                "accepted_by_tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "rules": [
                    {"match": "kev", "days": 14},
                    {"match": "severity:critical", "days": 7},
                    {"match": "severity:high", "days": 30},
                ],
                "effective_from": ref - timedelta(days=10),
                "status": "active",
                "accepted_at": ref - timedelta(days=10),
            }
        ],
        shared_profile_items=[
            {
                "id": demo_id("shared-profile", "gestoria-email-posture"),
                "supplier_tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "scope": "email_posture",
                "summary": {
                    "domain": "gestoria-norte.example",
                    "overall": "protected",
                    "spf": "pass",
                    "dkim": "pass",
                    "dmarc": "reject",
                },
                "observed_at": ref - timedelta(days=2),
                "valid_until": ref + timedelta(days=88),
            },
            {
                "id": demo_id("shared-profile", "gestoria-remediation-metrics"),
                "supplier_tenant_id": DEMO_SUPPLIER_TENANT_ID,
                "scope": "remediation_metrics",
                "summary": {
                    "relationships": {
                        str(rel_id): {
                            "agreement_id": str(ag_id),
                            "has_sufficient_data": True,
                            "status_label": "ok",
                            "fixed_in_sla": 3,
                            "fixed_out_of_sla": 0,
                            "open_in_sla": 1,
                            "open_overdue": 0,
                            "excluded_count": 0,
                            "overall_mttr_days": 4.5,
                            "mttr_by_category": {"critical": 3.0, "high": 6.0},
                            "excluded_items": [],
                            "computed_at": (ref - timedelta(hours=6)).isoformat(),
                        }
                    }
                },
                "observed_at": ref - timedelta(hours=6),
                "valid_until": None,
            },
        ],
    )


async def insert_network_demo_dataset(
    session: AsyncSession, dataset: NetworkDemoDataset
) -> int:
    """Insert multi-tenant network demo rows idempotently (requires superadmin RLS)."""
    created = 0
    for model, rows in (
        (Tenant, dataset.tenants),
        (TenantRelationship, dataset.relationships),
        (ShareGrant, dataset.grants),
        (ProviderDelegation, dataset.delegations),
        (LookalikeFinding, dataset.lookalikes),
        (VerifiedIBAN, dataset.verified_ibans),
        (FraudIndicator, dataset.fraud_indicators),
        (RemediationAgreement, dataset.agreements),
        (SharedProfileItem, dataset.shared_profile_items),
    ):
        for row in rows:
            res = await session.execute(
                pg_insert(model)
                .values(**row)
                .on_conflict_do_nothing()
                .returning(model.id)
            )
            if res.scalar_one_or_none() is not None:
                created += 1

    # Deterministic demo-only signing key (never reused in production; always
    # matches the public key registered under key_id='demo-only-key').
    demo_seed = hashlib.sha256(
        b"soc360-demo-only-ed25519-key-never-use-in-production"
    ).digest()
    priv = Ed25519PrivateKey.from_private_bytes(demo_seed)
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    ev_svc = EvidenceService(
        SigningKeyProvider.from_base64(key_id="demo-only-key", private_key_b64=priv_b64)
    )
    await ev_svc.ensure_key_registered(session)
    for target_tenant, prefix, domain in (
        (dataset.client_tenant_id, "demo-network-ev", "acme.example"),
        (DEMO_SUPPLIER_TENANT_ID, "demo-supplier-ev", "gestoria-norte.example"),
    ):
        for idx, kind in enumerate(
            ("ownership_verified", "email_posture_checked"),
            start=1,
        ):
            idem_key = f"{prefix}-{idx}"
            already = (
                await session.execute(
                    select(EvidenceRecord.id).where(
                        EvidenceRecord.tenant_id == target_tenant,
                        EvidenceRecord.idempotency_key == idem_key,
                    )
                )
            ).scalar_one_or_none()
            if already is not None:
                continue
            await ev_svc.record_evidence(
                session,
                tenant_id=target_tenant,
                kind=kind,
                subject=domain,
                observed_at=dataset.observed_at + timedelta(hours=idx),
                valid_until=dataset.observed_at + timedelta(days=90),
                payload={"demo_only": True, "subject": domain},
                idempotency_key=idem_key,
            )
            created += 1
    return created
