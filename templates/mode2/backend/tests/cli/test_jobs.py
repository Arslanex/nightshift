from app.interface.cli import app as cli


async def test_tukenen_isler_yeniden_siraya_konur(runtime, client, db, capsys):
    await client.post("/auth/forgot-password", json={"email": "ada@example.com"})
    await db("UPDATE jobs SET status = 'failed', attempts = 5, error = 'ConnectionError'")
    assert await cli.run(["retry-failed-jobs"], runtime.uow_factory(), runtime.hasher) == 0
    out = capsys.readouterr().out
    assert "password_link" in out and "ConnectionError" in out and "1 iş" in out
    assert await db("SELECT status, attempts FROM jobs") == [("pending", 0)]
