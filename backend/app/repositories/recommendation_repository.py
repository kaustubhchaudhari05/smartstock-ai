from collections.abc import Sequence

from sqlalchemy import case, exists, select
from sqlalchemy.orm import Session, joinedload

from app.models import AIRecommendation, AlertStatus, InventoryAlert, Product, RecommendationStatus


def list_recommendations(
    db: Session,
    *,
    product_id: int | None = None,
    status: str | None = None,
    risk_level: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> Sequence[AIRecommendation]:
    stmt = select(AIRecommendation).options(joinedload(AIRecommendation.product))
    if product_id is not None:
        stmt = stmt.where(AIRecommendation.product_id == product_id)
    if status:
        stmt = stmt.where(AIRecommendation.status == status)
    if risk_level:
        stmt = stmt.where(AIRecommendation.risk_level == risk_level)
    stmt = stmt.order_by(AIRecommendation.created_at.desc(), AIRecommendation.id.desc())
    return db.scalars(stmt.offset(skip).limit(limit)).all()


def get_recommendation(db: Session, recommendation_id: int) -> AIRecommendation | None:
    stmt = (
        select(AIRecommendation)
        .options(joinedload(AIRecommendation.product))
        .where(AIRecommendation.id == recommendation_id)
    )
    return db.scalars(stmt).one_or_none()


def alerts_needing_ai(db: Session, severities: list[str], limit: int) -> Sequence[InventoryAlert]:
    """Unresolved alerts of the given severities for active products, that never had a
    recommendation and whose product has no PENDING_REVIEW recommendation.
    Most severe first (CRITICAL before HIGH), then oldest first."""
    has_own_rec = exists().where(AIRecommendation.alert_id == InventoryAlert.id)
    product_has_pending = exists().where(
        AIRecommendation.product_id == InventoryAlert.product_id,
        AIRecommendation.status == RecommendationStatus.PENDING_REVIEW.value,
    )
    severity_rank = case({s: i for i, s in enumerate(["CRITICAL", "HIGH", "MEDIUM", "LOW"])},
                         value=InventoryAlert.severity)
    stmt = (
        select(InventoryAlert)
        .join(Product, Product.id == InventoryAlert.product_id)
        .where(
            InventoryAlert.status != AlertStatus.RESOLVED.value,
            InventoryAlert.severity.in_(severities),
            Product.is_active.is_(True),
            ~has_own_rec,
            ~product_has_pending,
        )
        .order_by(severity_rank, InventoryAlert.created_at, InventoryAlert.id)
        .limit(limit)
    )
    return db.scalars(stmt).all()
