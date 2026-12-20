from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.database import Base
from app.llm.validator import normalize_persian_text


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    normalized_name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    default_unit: Mapped[str | None] = mapped_column(String(20), nullable=True)

    @validates("name")
    def _sync_normalized_name(self, _key: str, value: str) -> str:
        self.normalized_name = normalize_persian_text(value)
        return value
