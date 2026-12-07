"""Bileşim kökü: süreç ömürlü istemcileri ve servisleri bir kez kurar; arayüz ve worker yalnız bunu kullanır."""
from dataclasses import dataclass

from app.config.settings import Settings


@dataclass
class Container:
    settings: Settings


def build(settings: Settings | None = None) -> Container:
    return Container(settings=settings or Settings())
