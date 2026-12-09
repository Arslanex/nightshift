"""Bileşim kökü: süreç ömürlü istemcileri ve servisleri bir kez kurar; arayüz ve worker yalnız bunu kullanır."""
from dataclasses import dataclass

from app.config.settings import Settings


@dataclass
class Container:
    settings: Settings

    async def ready(self) -> dict[str, bool]:
        """Hazırlık denetimi (/health/ready): her dış bağımlılık için ad -> ulaşılabilir mi. Kısa zaman aşımıyla;
        ör. "database": await self.db_ping(). İstemci eklendikçe buraya satır eklenir."""
        return {}


def build(settings: Settings | None = None) -> Container:
    settings = settings or Settings()
    return Container(   # her alan kendi satırında (kayıt dosyası: yalnız satır eklenir)
        settings=settings,
    )
