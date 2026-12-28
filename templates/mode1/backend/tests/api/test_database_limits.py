async def test_uygulama_baglantisi_sinirlidir(db):
    """Takılan bir sorgu veya unutulan transaction bağlantı havuzunu bitirmez."""
    for name in ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout"):
        [(value,)] = await db(f"SHOW {name}")
        assert value != "0", name
