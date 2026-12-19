"""Tablo tabanı: bütün modeller DeclarativeBase'ten türer; göç env.py metadata'yı buradan alır."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """İlişkisel tablo tabanı."""
