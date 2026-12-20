"""Add preferred alert locale to devices.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20 12:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the nullable per-device alert locale preference."""
    op.add_column(
        "devices",
        sa.Column("preferred_locale", sa.String(length=8), nullable=True),
    )


def downgrade() -> None:
    """Drop the per-device alert locale preference."""
    op.drop_column("devices", "preferred_locale")
