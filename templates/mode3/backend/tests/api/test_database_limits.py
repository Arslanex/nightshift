from sqlalchemy import text


async def test_uygulama_baglantisi_sinirlidir(runtime):
    """Takılan bir sorgu veya unutulan transaction bağlantı havuzunu bitirmez."""
    async with runtime.engine.connect() as conn:
        for name in ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout"):
            assert await conn.scalar(text(f"SHOW {name}")) != "0", name
