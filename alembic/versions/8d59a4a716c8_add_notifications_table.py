"""add notifications table

Revision ID: 8d59a4a716c8
Revises: b2d9f1e78901
Create Date: 2026-12-10 23:37:14.965492

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '8d59a4a716c8'
down_revision: Union[str, Sequence[str], None] = 'b2d9f1e78901'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        "UPDATE pantry_items SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"
    )
    with op.batch_alter_table("pantry_items") as batch_op:
        batch_op.alter_column(
            "created_at",
            existing_type=postgresql.TIMESTAMP(),
            nullable=False,
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("pantry_items") as batch_op:
        batch_op.alter_column(
            "created_at",
            existing_type=postgresql.TIMESTAMP(),
            nullable=True,
        )
