"""add user allergies, saved recipes, and notification preferences tables

Revision ID: e5c3f0a2b002
Revises: d4b2e9f1a001
Create Date: 2026-12-16 13:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e5c3f0a2b002"
down_revision: Union[str, Sequence[str], None] = "d4b2e9f1a001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "user_allergies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("ingredient_name", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "ingredient_name",
            name="uq_user_allergies_user_ingredient",
        ),
    )
    op.create_index(op.f("ix_user_allergies_id"), "user_allergies", ["id"], unique=False)
    op.create_index(
        op.f("ix_user_allergies_user_id"), "user_allergies", ["user_id"], unique=False
    )

    op.create_table(
        "saved_recipes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("recipe_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "recipe_id", name="uq_saved_recipes_user_recipe"
        ),
    )
    op.create_index(op.f("ix_saved_recipes_id"), "saved_recipes", ["id"], unique=False)
    op.create_index(
        op.f("ix_saved_recipes_user_id"), "saved_recipes", ["user_id"], unique=False
    )
    op.create_index(
        op.f("ix_saved_recipes_recipe_id"),
        "saved_recipes",
        ["recipe_id"],
        unique=False,
    )

    op.create_table(
        "user_notification_preferences",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "expiry_alert_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "days_before_expiry",
            sa.Integer(),
            nullable=False,
            server_default="3",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "days_before_expiry >= 1 AND days_before_expiry <= 7",
            name="ck_notification_pref_days_range",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("user_notification_preferences")

    op.drop_index(op.f("ix_saved_recipes_recipe_id"), table_name="saved_recipes")
    op.drop_index(op.f("ix_saved_recipes_user_id"), table_name="saved_recipes")
    op.drop_index(op.f("ix_saved_recipes_id"), table_name="saved_recipes")
    op.drop_table("saved_recipes")

    op.drop_index(op.f("ix_user_allergies_user_id"), table_name="user_allergies")
    op.drop_index(op.f("ix_user_allergies_id"), table_name="user_allergies")
    op.drop_table("user_allergies")
