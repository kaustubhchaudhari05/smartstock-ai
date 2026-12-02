"""add stockout risk alert type

Predictive alert raised by the hourly sales check: stock is still above the reorder point,
but demand during the supplier lead time exceeds it.

Revision ID: e33bed27f647
Revises: c1b5c748c98d
Create Date: 2026-12-02 14:45:00

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'e33bed27f647'
down_revision: Union[str, None] = 'c1b5c748c98d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CONSTRAINT = "ck_inventory_alerts_alert_type_valid"


def upgrade() -> None:
    op.drop_constraint(op.f(CONSTRAINT), "inventory_alerts", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "inventory_alerts",
        "alert_type IN ('LOW_STOCK', 'OUT_OF_STOCK', 'STOCKOUT_RISK')",
    )


def downgrade() -> None:
    # Fails loudly (constraint violation) if STOCKOUT_RISK alerts exist, instead of deleting them.
    op.drop_constraint(op.f(CONSTRAINT), "inventory_alerts", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT), "inventory_alerts", "alert_type IN ('LOW_STOCK', 'OUT_OF_STOCK')"
    )
