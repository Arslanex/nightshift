from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

# Milisaniye. Takılan tek sorgu veya unutulan transaction bütün bağlantıları tüketemez. Migration bu sınırların dışındadır.
_LIMITS = {"statement_timeout": "30000", "lock_timeout": "10000", "idle_in_transaction_session_timeout": "60000"}


def make_engine(url: str) -> AsyncEngine:
    # Bağlantı ilk sorguda kurulur; uygulama veritabanı kapalıyken de import edilebilir.
    return create_async_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,  # sorgudaki değerler (e-posta, özet) hata metnine ve loga girmez
        connect_args={"server_settings": _LIMITS},
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
