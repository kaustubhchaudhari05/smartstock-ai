"""Automatic AI recommendations for serious alerts (Phase 8, user decision: option A).

After each monitoring run, ask the AI about every unresolved CRITICAL or HIGH alert that
    - belongs to an active product,
    - has never had a recommendation itself (one AI call per alert), and
    - whose product has no recommendation waiting for review.
Results are saved as PENDING_REVIEW, exactly like a manual request: nothing is ordered and
stock is never changed. Calls are limited per UTC day (AI_AUTO_DAILY_LIMIT, counted in Redis
across workers, failed calls included because they use provider quota too).
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

import redis
from sqlalchemy.orm import Session

from app.ai import recommendation_service
from app.ai.client import LLMClient, LLMError, LLMNotConfiguredError, LLMRateLimitError
from app.core.config import get_settings
from app.core.redis import get_redis
from app.repositories import recommendation_repository
from app.services.exceptions import ServiceError

logger = logging.getLogger(__name__)

AUTO_SEVERITIES = ["CRITICAL", "HIGH"]


class DailyBudget(Protocol):
    def try_consume(self) -> bool:
        """Reserve one call for today; False when today's limit is reached."""
        ...


class RedisDailyBudget:
    """Atomic per-UTC-day counter shared by all workers."""

    def __init__(self, limit: int, client: redis.Redis | None = None):
        self.limit = limit
        self.client = client or get_redis()

    def key(self) -> str:
        return f"smartstock:ai_auto_calls:{datetime.now(timezone.utc):%Y-%m-%d}"

    def try_consume(self) -> bool:
        key = self.key()
        used = self.client.incr(key)
        if used == 1:
            self.client.expire(key, 2 * 24 * 3600)
        return used <= self.limit


@dataclass
class AutoRecommendationSummary:
    eligible: int = 0
    generated: int = 0
    failed: int = 0
    skipped: int = 0
    # disabled | not_configured | daily_limit | rate_limited | None (ran to the end)
    stopped: str | None = None


def run_auto_recommendations(
    db: Session, *, llm: LLMClient | None = None, budget: DailyBudget | None = None
) -> AutoRecommendationSummary:
    settings = get_settings()
    summary = AutoRecommendationSummary()
    if not settings.ai_auto_enabled:
        summary.stopped = "disabled"
        return summary

    alerts = recommendation_repository.alerts_needing_ai(
        db, AUTO_SEVERITIES, limit=max(settings.ai_auto_daily_limit, 1)
    )
    summary.eligible = len(alerts)
    if not alerts:
        return summary
    try:
        llm = llm or recommendation_service.get_llm_client()
    except LLMNotConfiguredError:
        summary.stopped = "not_configured"
        return summary
    budget = budget or RedisDailyBudget(settings.ai_auto_daily_limit)

    handled_products: set[int] = set()
    for alert in alerts:
        alert_id, product_id = alert.id, alert.product_id
        if product_id in handled_products:  # one new recommendation per product per run
            summary.skipped += 1
            continue
        if not budget.try_consume():
            summary.stopped = "daily_limit"
            break
        try:
            rec = recommendation_service.generate_recommendation(db, product_id, alert_id=alert_id, llm=llm)
        except LLMRateLimitError:
            summary.failed += 1
            summary.stopped = "rate_limited"  # more calls now would fail too
            break
        except LLMNotConfiguredError:
            summary.failed += 1
            summary.stopped = "not_configured"
            break
        except LLMError as exc:
            summary.failed += 1
            logger.warning("auto recommendation failed for alert %s: %s", alert_id, type(exc).__name__)
            continue
        except ServiceError as exc:  # e.g. the alert was resolved meanwhile
            summary.skipped += 1
            logger.info("auto recommendation skipped for alert %s: %s", alert_id, exc)
            continue
        handled_products.add(product_id)
        summary.generated += 1
        logger.info("auto recommendation %s created for alert %s (product %s)", rec.id, alert_id, product_id)
    return summary
