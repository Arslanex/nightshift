"""Bileşim kökü: süreç ömürlü istemcileri ve servisleri bir kez kurar; arayüz ve worker yalnız bunu kullanır."""

from dataclasses import dataclass
from typing import ClassVar

from app.config.checks import ensure_production
from app.config.settings import Settings
from app.core.clock import SystemClock
from app.features.identity import IdentityService
from app.infra.telemetry import configure_logging


@dataclass
class Container:
    settings: Settings
    identity: IdentityService
    queue: object
    outbox: object
    # Yokluğu trafiği durdurmayan bağımlılıklar (ör. "email"): /health/ready raporlar ama 503 vermez; kullanan iş
    # bağımlılık yokken kendi hatasını döner ya da işi kuyrukta bekletir. Veritabanı her zaman kritiktir.
    OPTIONAL: ClassVar[frozenset[str]] = frozenset()

    async def ready(self) -> dict[str, bool]:
        """
        Hazırlık denetimi (/health/ready): her dış bağımlılık için ad -> ulaşılabilir mi. Kısa zaman aşımıyla;
        ör. "database": await self.db_ping(). İstemci eklendikçe buraya satır eklenir.
        """
        return {}


def start() -> Container:
    """Süreç girişi (main): ayarları ortamdan bir kez yükler, kaydı yapılandırır, üretim denetimini koşar, kapsayıcıyı kurar."""
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    ensure_production(settings)   # production'da zayıf sır varsa süreç açılmaz
    return build(settings)


def build(settings: Settings | None = None) -> Container:
    settings = settings or Settings()
    clock = SystemClock()
    identity, queue, outbox = _wire(settings, clock)
    return Container(   # her alan kendi satırında (kayıt dosyası: yalnız satır eklenir)
        settings=settings,
        identity=identity,
        queue=queue,
        outbox=outbox,
    )


def _wire(settings: Settings, clock: SystemClock):
    """Profile göre kimlik, kuyruk ve outbox. SQL: sessionmaker; NoSQL: belge deposu."""
    try:
        from app.infra.database import JobQueue, OutboxPublisher, make_engine, make_session_factory
        from app.infra.database.base import Base
        import app.infra.database.models  # noqa: F401  tablolar metadata'ya yazılsın
        engine = make_engine(getattr(settings, "database_url", "") or "sqlite://")
        if engine.dialect.name == "sqlite":
            Base.metadata.create_all(engine)
        factory = make_session_factory(engine)
        queue = JobQueue(factory, clock)
        return IdentityService(factory, clock), queue, OutboxPublisher(factory, queue, clock)
    except ModuleNotFoundError:
        from app.infra.store import JobLease, OutboxStore, SessionsRepo, StoreClient, UsersRepo
        store = StoreClient()
        queue = JobLease(store, clock)
        return IdentityService(UsersRepo(store), SessionsRepo(store), clock), queue, OutboxStore(store)
