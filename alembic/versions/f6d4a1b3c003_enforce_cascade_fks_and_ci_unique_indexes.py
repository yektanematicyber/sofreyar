"""enforce ON DELETE CASCADE on pantry_items, case-insensitive user unique indexes, and ingredient normalized_name

Revision ID: f6d4a1b3c003
Revises: e5c3f0a2b002
Create Date: 2026-12-20 15:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.llm.validator import normalize_persian_text


# revision identifiers, used by Alembic.
revision: str = "f6d4a1b3c003"
down_revision: Union[str, Sequence[str], None] = "e5c3f0a2b002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _drop_user_fk_on_pantry_items() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for fk in inspector.get_foreign_keys("pantry_items"):
        if fk.get("referred_table") == "users" and fk.get("constrained_columns") == ["user_id"]:
            if fk.get("name"):
                op.drop_constraint(fk["name"], "pantry_items", type_="foreignkey")


def upgrade() -> None:
    """Upgrade schema non-destructively on PostgreSQL."""
    # 1. Recreate pantry_items.user_id FK with ON DELETE CASCADE
    _drop_user_fk_on_pantry_items()
    op.create_foreign_key(
        "fk_pantry_items_user_id_users",
        "pantry_items",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # 2. Case-insensitive unique indexes on users.email and users.username
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email_lower "
        "ON users (lower(email))"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username_lower "
        "ON users (lower(username)) WHERE username IS NOT NULL"
    )

    # 3. Add normalized_name to ingredients and backfill existing rows without deleting data
    op.add_column(
        "ingredients",
        sa.Column("normalized_name", sa.String(length=150), nullable=True),
    )
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, name FROM ingredients")).fetchall()
    for row_id, raw_name in rows:
        norm = normalize_persian_text(raw_name or "") or (raw_name or "").strip().lower()
        bind.execute(
            sa.text("UPDATE ingredients SET normalized_name = :norm WHERE id = :id"),
            {"norm": norm, "id": row_id},
        )
    op.alter_column("ingredients", "normalized_name", nullable=False)
    op.create_index(
        op.f("ix_ingredients_normalized_name"),
        "ingredients",
        ["normalized_name"],
        unique=False,
    )


def downgrade() -> None:
    """Revert schema cleanly without data loss."""
    op.drop_index(op.f("ix_ingredients_normalized_name"), table_name="ingredients")
    op.drop_column("ingredients", "normalized_name")

    op.execute("DROP INDEX IF EXISTS ix_users_username_lower")
    op.execute("DROP INDEX IF EXISTS ix_users_email_lower")

    _drop_user_fk_on_pantry_items()
    op.create_foreign_key(
        "pantry_items_user_id_fkey",
        "pantry_items",
        "users",
        ["user_id"],
        ["id"],
    )
