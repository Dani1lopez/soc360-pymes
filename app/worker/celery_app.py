"""Celery application for asynchronous scan execution (F2 slice 6).

Run scans with ``celery -A app.worker.celery_app:celery_app worker -Q scans``.
Run maintenance separately with
``celery -A app.worker.celery_app:celery_app worker -Q maintenance``.
Configuration is resolved lazily on first access to ``celery_app.conf`` so
importing this module never validates settings or touches the broker.
"""

from __future__ import annotations

from typing import Any, Protocol

from celery import Celery
from celery.schedules import crontab
from pydantic import SecretStr

from app.core.config import settings
from app.modules.scans.executor import NMAP_TIMEOUT_SECONDS

# Margin between Nmap's own timeout and Celery's soft limit, and between the
# soft and hard limits, so cleanup can run before the worker is killed.
TIME_LIMIT_MARGIN_SECONDS = 300
# The broker redelivers unacknowledged messages after this delay; it must exceed
# the hard limit or a running scan would be delivered to a second worker.
VISIBILITY_TIMEOUT_MARGIN_SECONDS = 600
REAP_INTERVAL_SECONDS = 300
PUMP_INTERVAL_SECONDS = 60
PUMP_MAX_BELLS = 10
WEEKLY_EMAIL_POSTURE_INTERVAL_SECONDS = 7 * 24 * 60 * 60
TRANSPARENCY_SEAL_INTERVAL_SECONDS = 10 * 60
SCAN_QUEUE = "scans"
MAINTENANCE_QUEUE = "maintenance"
ENRICHMENT_QUEUE = "enrichment"
MAINTENANCE_SOFT_LIMIT_SECONDS = 60
MAINTENANCE_HARD_LIMIT_SECONDS = 120
BROKER_SOCKET_TIMEOUT_SECONDS = 5


def hard_time_limit_seconds() -> int:
    return int(NMAP_TIMEOUT_SECONDS) + 2 * TIME_LIMIT_MARGIN_SECONDS


STALE_SCAN_SECONDS = hard_time_limit_seconds() + TIME_LIMIT_MARGIN_SECONDS


class BrokerSettings(Protocol):
    REDIS_HOST: str
    REDIS_PORT: int
    REDIS_DB: int
    REDIS_PASSWORD: SecretStr
    CELERY_BROKER_REDIS_DB: int


def build_broker_url(config: BrokerSettings) -> str:
    """Return the broker URL; credentials travel separately, never in the URL."""
    if config.CELERY_BROKER_REDIS_DB == config.REDIS_DB:
        raise ValueError(
            "CELERY_BROKER_REDIS_DB must differ from REDIS_DB to isolate the broker"
        )
    return f"redis://{config.REDIS_HOST}:{config.REDIS_PORT}/{config.CELERY_BROKER_REDIS_DB}"


def build_celery_config(config: BrokerSettings) -> dict[str, Any]:
    """Celery settings for at-least-once, JSON-only scan delivery."""
    soft_limit = int(NMAP_TIMEOUT_SECONDS) + TIME_LIMIT_MARGIN_SECONDS
    hard_limit = hard_time_limit_seconds()
    material = config.REDIS_PASSWORD.get_secret_value()
    return {
        "broker_url": build_broker_url(config),
        "broker_password": material or None,
        "broker_connection_retry_on_startup": True,
        "broker_transport_options": {
            "visibility_timeout": hard_limit + VISIBILITY_TIMEOUT_MARGIN_SECONDS,
            "socket_timeout": BROKER_SOCKET_TIMEOUT_SECONDS,
            "socket_connect_timeout": BROKER_SOCKET_TIMEOUT_SECONDS,
        },
        "task_default_queue": SCAN_QUEUE,
        "task_routes": {
            "scans.pump": {"queue": MAINTENANCE_QUEUE},
            "scans.reap": {"queue": MAINTENANCE_QUEUE},
            "email_posture.check_all_verified": {"queue": MAINTENANCE_QUEUE},
            "enrichment.vulnerability": {"queue": ENRICHMENT_QUEUE},
            "threat_intel.sync_kev": {"queue": MAINTENANCE_QUEUE},
            "threat_intel.sync_epss": {"queue": MAINTENANCE_QUEUE},
            "transparency.seal_tree": {"queue": MAINTENANCE_QUEUE},
            "collective_defense.scan_lookalikes": {"queue": MAINTENANCE_QUEUE},
            "evidence.collect": {"queue": MAINTENANCE_QUEUE},
            "evidence.kev_sweep": {"queue": MAINTENANCE_QUEUE},
            "notifications.process_kev_cascade_batch": {"queue": MAINTENANCE_QUEUE},
            "remediation.refresh_projections": {"queue": MAINTENANCE_QUEUE},
        },
        "task_serializer": "json",
        "result_serializer": "json",
        "accept_content": ["json"],
        "task_ignore_result": True,
        "result_backend": None,
        "task_acks_late": True,
        "task_reject_on_worker_lost": True,
        "worker_prefetch_multiplier": 1,
        "task_soft_time_limit": soft_limit,
        "task_time_limit": hard_limit,
        "beat_schedule": {
            "scans.reap": {"task": "scans.reap", "schedule": REAP_INTERVAL_SECONDS},
            "scans.pump": {"task": "scans.pump", "schedule": PUMP_INTERVAL_SECONDS},
            "threat_intel.sync_kev": {
                "task": "threat_intel.sync_kev",
                "schedule": crontab(minute=0, hour="*/6"),
            },
            "threat_intel.sync_epss": {
                "task": "threat_intel.sync_epss",
                "schedule": crontab(minute=15, hour=3),
            },
            "email_posture.check_all_verified": {
                "task": "email_posture.check_all_verified",
                "schedule": WEEKLY_EMAIL_POSTURE_INTERVAL_SECONDS,
            },
            "transparency.seal_tree": {
                "task": "transparency.seal_tree",
                "schedule": TRANSPARENCY_SEAL_INTERVAL_SECONDS,
            },
            "collective_defense.scan_lookalikes": {
                "task": "collective_defense.scan_lookalikes",
                "schedule": crontab(minute=30, hour=4),
            },
            "remediation.refresh_projections": {
                "task": "remediation.refresh_projections",
                "schedule": crontab(minute=45, hour=2),
            },
            "questionnaires.purge_expired": {
                "task": "questionnaires.purge_expired",
                "schedule": crontab(minute=15, hour=5),
            },
        },
        "timezone": "UTC",
        "enable_utc": True,
    }


def create_celery_app(config: BrokerSettings) -> Celery:
    app = Celery(
        "soc360", set_as_current=False,
        include=[
            "app.worker.tasks",
            "app.worker.enrichment_tasks",
            "app.modules.threat_intel.tasks",
            "app.modules.email_posture.tasks",
            "app.modules.transparency.tasks",
            "app.modules.collective_defense.tasks",
            "app.modules.evidence.tasks",
            "app.modules.notifications.consumer",
            "app.modules.remediation.tasks",
            "app.modules.questionnaires.tasks",
        ],
    )
    app.add_defaults(lambda: build_celery_config(config))
    return app


celery_app = create_celery_app(settings)


def validate_worker_evidence_signing_key() -> None:
    """Fail closed at worker startup when evidence signing key is required or misconfigured (#69)."""
    from app.modules.evidence.service import EvidenceService

    has_key_config = bool(
        settings.EVIDENCE_SIGNING_KEY_ID
        or settings.EVIDENCE_SIGNING_PRIVATE_KEY
        or settings.EVIDENCE_SIGNING_KEY_FILE
    )
    if settings.ENVIRONMENT == "production" or has_key_config:
        EvidenceService.from_settings()


try:
    from celery.signals import worker_init

    @worker_init.connect
    def _on_worker_init(**_kwargs: Any) -> None:
        validate_worker_evidence_signing_key()
except Exception:  # pragma: no cover - defensive import guard
    pass
