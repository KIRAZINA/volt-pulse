"""Add internal_resistance_ohms override to battery profiles.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19 21:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the nullable internal resistance override column."""
    op.add_column(
        "battery_profiles",
        sa.Column("internal_resistance_ohms", sa.Float(), nullable=True),
    )
    op.create_check_constraint(
        "internal_resistance_range",
        "battery_profiles",
        "internal_resistance_ohms IS NULL OR "
        "(internal_resistance_ohms >= 0 AND internal_resistance_ohms <= 10)",
    )


def downgrade() -> None:
    """Drop the internal resistance override column."""
    op.drop_constraint(
        "internal_resistance_range",
        "battery_profiles",
        type_="check",
    )
    op.drop_column("battery_profiles", "internal_resistance_ohms")
