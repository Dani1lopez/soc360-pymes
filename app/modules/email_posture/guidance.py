"""Plain-Spanish remediation guidance for email posture findings (Invariante 4 compliant)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

from app.modules.email_posture.checker import EmailPostureReport, normalize_domain

INCIBE_GUIDE_URL = (
    "https://www.incibe.es/empresas/blog/"
    "protege-el-correo-electronico-de-tu-empresa-con-spf-dkim-y-dmarc"
)
GOOGLE_YAHOO_CONTEXT = (
    "Desde 2024, Google y Yahoo exigen SPF, DKIM y DMARC para aceptar correo "
    "de remitentes con volumen alto y reducen la entrega si faltan."
)


@dataclass(frozen=True)
class GuidanceItem:
    code: str
    protocol: Literal["spf", "dmarc", "dkim", "mta_sts", "general"]
    severity: Literal["high", "medium", "info"]
    title: str
    what_it_means: str
    steps: list[str]
    suggested_record: str | None = None
    suggested_record_host: str | None = None
    reference_url: str = INCIBE_GUIDE_URL

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_guidance(report: EmailPostureReport) -> list[dict[str, Any]]:
    """Build actionable plain-Spanish guidance items from a posture report.

    All texts avoid prohibited claims ("seguro", "certificado", "aprobado")
    and global numeric scores per product Invariant 4.
    """
    domain = normalize_domain(report.domain)
    items: list[GuidanceItem] = []

    if report.overall == "unknown":
        items.append(
            GuidanceItem(
                code="dns_unknown",
                protocol="general",
                severity="medium",
                title="No se pudo completar la consulta DNS",
                what_it_means=(
                    "El servidor DNS del dominio no respondió a tiempo o devolvió un "
                    "error temporal. No podemos verificar si el dominio está protegido "
                    "frente a suplantación."
                ),
                steps=[
                    "Espera unos minutos y pulsa «Comprobar ahora» de nuevo.",
                    "Si el fallo persiste, revisa que los servidores DNS autoritativos de tu dominio respondan con normalidad.",
                ],
            )
        )
        return [item.to_dict() for item in items]

    # SPF guidance
    spf = report.spf
    if spf.status == "missing":
        suggested_spf = "v=spf1 -all" if not report.mx.has_mx else "v=spf1 include:<tu_proveedor> -all"
        what = (
            "Este dominio no tiene servidores de correo (MX), pero sin un registro SPF "
            "cualquiera puede enviar mensajes simulando ser este dominio."
            if not report.mx.has_mx
            else "Sin registro SPF, los buzones receptores no saben qué servidores tienen "
            "permiso para enviar correo en nombre de tu empresa."
        )
        steps = (
            [
                "Publica un registro TXT en la raíz del dominio que rechace cualquier envío.",
                "Guarda el cambio en tu panel DNS y vuelve a comprobar el dominio.",
            ]
            if not report.mx.has_mx
            else [
                "Identifica todos los servicios que envían correo con tu dominio (Google Workspace, Microsoft 365, facturación, CRM).",
                "Añade un único registro TXT en la raíz del dominio con esos remitentes y termina en -all o ~all.",
                GOOGLE_YAHOO_CONTEXT,
            ]
        )
        items.append(
            GuidanceItem(
                code="spf_missing",
                protocol="spf",
                severity="high",
                title="Falta el registro SPF",
                what_it_means=what,
                steps=steps,
                suggested_record=suggested_spf,
                suggested_record_host=domain,
            )
        )
    elif spf.status == "multiple_records":
        items.append(
            GuidanceItem(
                code="spf_multiple_records",
                protocol="spf",
                severity="high",
                title="Hay más de un registro SPF publicado",
                what_it_means=(
                    "La norma RFC 7208 prohíbe tener dos registros TXT con v=spf1. "
                    "Cuando hay más de uno, los receptores anulan la validación SPF."
                ),
                steps=[
                    "Combina todos los mecanismos include: e ip4:/ip6: en un único registro TXT v=spf1.",
                    "Elimina el registro duplicado en tu panel DNS.",
                ],
                suggested_record="v=spf1 include:<proveedor_1> include:<proveedor_2> -all",
                suggested_record_host=domain,
            )
        )
    elif spf.status == "weak_all":
        items.append(
            GuidanceItem(
                code="spf_weak_all",
                protocol="spf",
                severity="high",
                title="El registro SPF permite envíos desde cualquier origen",
                what_it_means=(
                    "Tu SPF termina en +all, ?all o no incluye un mecanismo all restrictivo. "
                    "En la práctica, no bloquea a quien intente suplantar tu dominio."
                ),
                steps=[
                    "Revisa la lista de servidores autorizados en tu registro SPF.",
                    "Cambia el final del registro a ~all (transición) o -all (rechazo estricto).",
                ],
                suggested_record="v=spf1 -all" if not report.mx.has_mx else None,
                suggested_record_host=domain if not report.mx.has_mx else None,
            )
        )
    elif spf.status == "too_many_lookups":
        items.append(
            GuidanceItem(
                code="spf_too_many_lookups",
                protocol="spf",
                severity="high",
                title=f"El registro SPF supera el límite de 10 consultas DNS ({spf.lookup_count})",
                what_it_means=(
                    "RFC 7208 fija un máximo de 10 consultas DNS al evaluar SPF. "
                    "Al superarlo, los servidores receptores devuelven PermError y el correo puede acabar en spam."
                ),
                steps=[
                    "Retira servicios que ya no envíen correo en nombre de tu empresa.",
                    "Sustituye mecanismos include: por rangos ip4:/ip6: fijos cuando tu proveedor lo permita.",
                ],
            )
        )
    elif spf.status == "softfail_all":
        items.append(
            GuidanceItem(
                code="spf_softfail_all",
                protocol="spf",
                severity="info",
                title="SPF configurado con ~all (fallo suave)",
                what_it_means=(
                    "Los envíos no autorizados se marcan como sospechosos (~all). Es válido junto a DMARC, "
                    "aunque -all expresa una política más estricta."
                ),
                steps=[
                    "Cuando confirmes que todos tus remitentes legítimos están en el SPF, valora pasar a -all.",
                ],
            )
        )

    # DMARC guidance
    dmarc = report.dmarc
    if dmarc.status == "missing":
        if not report.mx.has_mx:
            suggested_dmarc = "v=DMARC1; p=reject; sp=reject; adkim=s; aspf=s"
            steps = [
                "Como este dominio no envía correo, publica directamente una política de rechazo total.",
                "Publica el registro TXT en _dmarc." + domain + ".",
            ]
        else:
            suggested_dmarc = (
                f"v=DMARC1; p=none; rua=mailto:dmarc@{domain}; adkim=r; aspf=r"
            )
            steps = [
                "Empieza en modo observación (p=none) con buzón rua para no interrumpir correo legítimo.",
                "Revisa durante 2 a 4 semanas qué servicios envían en tu nombre y corrige SPF/DKIM.",
                "Sube después la política a p=quarantine y finalmente a p=reject.",
                GOOGLE_YAHOO_CONTEXT,
            ]
        items.append(
            GuidanceItem(
                code="dmarc_missing",
                protocol="dmarc",
                severity="high",
                title="Falta la política DMARC",
                what_it_means=(
                    "Sin DMARC, los proveedores de correo de tus clientes no tienen instrucciones "
                    "para frenar mensajes que suplanten la dirección «De:» de tu empresa."
                ),
                steps=steps,
                suggested_record=suggested_dmarc,
                suggested_record_host=f"_dmarc.{domain}",
            )
        )
    elif dmarc.status == "invalid":
        items.append(
            GuidanceItem(
                code="dmarc_invalid",
                protocol="dmarc",
                severity="high",
                title="El registro DMARC tiene sintaxis inválida",
                what_it_means=(
                    "El registro publicado en _dmarc no cumple RFC 7489 (versión, política o porcentaje incorrectos) "
                    "y los receptores lo ignoran."
                ),
                steps=[
                    "Corrige el registro TXT en _dmarc." + domain + " empezando por v=DMARC1; p=none; ...",
                    "Comprueba que no haya más de un registro TXT DMARC en el mismo nombre.",
                ],
                suggested_record=f"v=DMARC1; p=none; rua=mailto:dmarc@{domain}; adkim=r; aspf=r",
                suggested_record_host=f"_dmarc.{domain}",
            )
        )
    elif dmarc.status == "monitoring":
        items.append(
            GuidanceItem(
                code="dmarc_monitoring",
                protocol="dmarc",
                severity="medium",
                title="DMARC está en modo observación (p=none)",
                what_it_means=(
                    "Tu dominio publica DMARC, pero con p=none los correos fraudulentos se siguen "
                    "entregando sin bloquearse."
                ),
                steps=[
                    "Verifica que tus remitentes legítimos pasan SPF y DKIM correctamente.",
                    "Cambia p=none a p=quarantine y, cuando sea estable, a p=reject.",
                ],
                suggested_record=f"v=DMARC1; p=quarantine; rua=mailto:dmarc@{domain}; adkim=r; aspf=r",
                suggested_record_host=f"_dmarc.{domain}",
            )
        )
    elif dmarc.status == "partial_enforcement":
        items.append(
            GuidanceItem(
                code="dmarc_partial_pct",
                protocol="dmarc",
                severity="medium",
                title=f"DMARC solo se aplica al {dmarc.pct}% del correo (pct={dmarc.pct})",
                what_it_means=(
                    "El resto de mensajes que fallan la validación no reciben la política configurada, "
                    "dejando margen para intentos de suplantación."
                ),
                steps=[
                    "Sube gradualmente pct hasta 100 (o retira pct, ya que DMARCbis lo considera obsoleto).",
                ],
            )
        )

    if dmarc.status in ("enforced", "monitoring", "partial_enforcement") and not dmarc.rua and report.mx.has_mx:
        items.append(
            GuidanceItem(
                code="dmarc_no_rua",
                protocol="dmarc",
                severity="info",
                title="DMARC sin dirección de informes agregados (rua)",
                what_it_means=(
                    "Sin etiqueta rua=, los proveedores receptores no envían resúmenes sobre "
                    "quién está enviando correo con tu dominio."
                ),
                steps=[
                    f"Añade rua=mailto:dmarc@{domain} a tu registro DMARC para recibir visibilidad.",
                ],
            )
        )

    # DKIM guidance
    dkim = report.dkim
    if dkim.status == "not_found_in_tested_selectors" and report.mx.has_mx:
        tested = ", ".join(dkim.tested_selectors)
        items.append(
            GuidanceItem(
                code="dkim_not_found_tested",
                protocol="dkim",
                severity="medium",
                title="No se encontró clave DKIM en los selectores probados",
                what_it_means=(
                    f"Se consultaron los selectores ({tested}) y ninguno devolvió una clave pública DKIM. "
                    "Es posible que tu proveedor use otro selector distinto."
                ),
                steps=[
                    "Consulta en tu proveedor de correo (Google Workspace, Microsoft 365, etc.) qué selector DKIM utiliza.",
                    "Introduce ese selector en «Selectores DKIM» y pulsa «Comprobar ahora».",
                    "Si aún no has activado DKIM, genera la clave en tu proveedor y publica el registro TXT/CNAME.",
                ],
            )
        )
    elif dkim.status == "revoked":
        items.append(
            GuidanceItem(
                code="dkim_revoked",
                protocol="dkim",
                severity="high",
                title="Se detectó un selector DKIM con clave revocada (p= vacío)",
                what_it_means=(
                    "Un registro DKIM con p= vacío indica que la clave fue revocada. "
                    "Los mensajes firmados con ese selector fallarán la verificación."
                ),
                steps=[
                    "Publica una nueva clave DKIM activa desde tu proveedor de correo y actualiza el selector.",
                ],
            )
        )

    # MTA-STS informational guidance
    if report.mta_sts.status == "missing" and report.mx.has_mx:
        items.append(
            GuidanceItem(
                code="mta_sts_missing",
                protocol="mta_sts",
                severity="info",
                title="Sin registro informativo MTA-STS",
                what_it_means=(
                    "MTA-STS (RFC 8461) refuerza el cifrado TLS entre servidores de correo "
                    "para evitar degradaciones de conexión en tránsito."
                ),
                steps=[
                    f"Opcional: publica _mta-sts.{domain} y aloja la política en https://mta-sts.{domain}/.well-known/mta-sts.txt.",
                ],
                suggested_record="v=STSv1; id=20261201T000000Z",
                suggested_record_host=f"_mta-sts.{domain}",
            )
        )

    return [item.to_dict() for item in items]
