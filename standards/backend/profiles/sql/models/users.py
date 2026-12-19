from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.infra.database.base import Base


class User(Base):
    """users tablosu: kimlik feature'ının hesabı."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
