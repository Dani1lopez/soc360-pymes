"""Orientative regulatory deadline calculations for declared incidents (F08b)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

_LEGAL_DISCLAIMER = (
    "Plazo orientativo: no constituye asesoramiento legal ni afirma aplicabilidad."
)


@dataclass(frozen=True, slots=True)
class OrientativeDeadline:
    """Single orientative regulatory milestone."""

    key: str
    framework: str
    title: str
    due_at: datetime
    remaining_seconds: int
    is_overdue: bool
    informational_note: str
    source_url: str


def compute_orientative_deadlines(
    *,
    declared_at: datetime,
    affects_personal_data: bool,
    chile_applies: bool,
    now: datetime | None = None,
) -> list[OrientativeDeadline]:
    """Compute orientative deadlines from declared_at without asserting applicability."""
    ref = now or datetime.now(UTC)
    base = declared_at if declared_at.tzinfo else declared_at.replace(tzinfo=UTC)
    items: list[OrientativeDeadline] = []

    def _add(
        *,
        key: str,
        framework: str,
        title: str,
        delta: timedelta,
        note: str,
        source_url: str,
    ) -> None:
        due = base + delta
        remaining = int((due - ref).total_seconds())
        items.append(
            OrientativeDeadline(
                key=key,
                framework=framework,
                title=title,
                due_at=due,
                remaining_seconds=remaining,
                is_overdue=remaining < 0,
                informational_note=note,
                source_url=source_url,
            )
        )

    if affects_personal_data:
        _add(
            key="rgpd_aepd_72h",
            framework="RGPD",
            title="RGPD art. 33 — Notificación orientativa a la AEPD (72 h)",
            delta=timedelta(hours=72),
            note=f"Si la brecha entraña riesgo para derechos y libertades. {_LEGAL_DISCLAIMER}",
            source_url="https://www.aepd.es/areas-de-actuacion/brechas-de-seguridad-de-datos-personales",
        )

    _add(
        key="nis2_early_24h",
        framework="NIS2",
        title="NIS2 art. 23 (si aplica a tu empresa) — Alerta temprana (24 h)",
        delta=timedelta(hours=24),
        note=(
            "Referencia europea (transposición española en trámite). "
            f"{_LEGAL_DISCLAIMER}"
        ),
        source_url="https://eur-lex.europa.eu/eli/dir/2022/2555/oj",
    )
    _add(
        key="nis2_notification_72h",
        framework="NIS2",
        title="NIS2 art. 23 (si aplica a tu empresa) — Notificación formal (72 h)",
        delta=timedelta(hours=72),
        note=f"Evaluación inicial de gravedad e impacto. {_LEGAL_DISCLAIMER}",
        source_url="https://eur-lex.europa.eu/eli/dir/2022/2555/oj",
    )
    _add(
        key="nis2_final_1m",
        framework="NIS2",
        title="NIS2 art. 23 (si aplica a tu empresa) — Informe final (1 mes)",
        delta=timedelta(days=30),
        note=f"Informe detallado tras la notificación inicial. {_LEGAL_DISCLAIMER}",
        source_url="https://eur-lex.europa.eu/eli/dir/2022/2555/oj",
    )

    if chile_applies:
        _add(
            key="cl_anci_3h",
            framework="Ley 21.663 (Chile)",
            title="Ley 21.663 (ANCI) — Alerta temprana orientativa (3 h)",
            delta=timedelta(hours=3),
            note=f"Referencia ANCI para incidentes significativos. {_LEGAL_DISCLAIMER}",
            source_url="https://www.anci.gob.cl/",
        )
        _add(
            key="cl_anci_72h",
            framework="Ley 21.663 (Chile)",
            title="Ley 21.663 (ANCI) — Actualización orientativa (72 h)",
            delta=timedelta(hours=72),
            note=f"Actualización formal ante el CSIRT Nacional. {_LEGAL_DISCLAIMER}",
            source_url="https://www.anci.gob.cl/",
        )

    return items
