
from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from apps.db.base import Base


class Stock(Base):

    __tablename__ = "stocks"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    symbol: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False
    )

    company_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    exchange: Mapped[str] = mapped_column(
        String(10),
        nullable=False
    )
