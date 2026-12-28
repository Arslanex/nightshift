"""Her feature için geçerli sözleşme. Bu dosya korunur: gece ajanı değiştiremez.

Bir Out'un alan listesi burada değil, o feature'ın kendi test dosyasında sabitlenir.
"""


async def test_in_tanimadigi_alani_reddeder_sahiplik_govdeden_gelmez(sign_in):
    sales = await sign_in("sales")
    for extra in ({"owner_id": "x"}, {"role": "admin"}, {"tenant_id": "tenant-b"}):
        r = await sales.post("/contacts", json={"name": "Ada", **extra})
        assert r.status_code == 422 and r.json()["code"] == "validation_error"
        assert r.json()["fields"][0]["field"] == next(iter(extra))
    for query in ("owner_id=x", "tenant_id=tenant-b"):  # liste süzgeci de In'dir
        assert (await sales.get(f"/contacts?{query}")).status_code == 422


async def test_hata_cevabi_tek_bicimdedir(client, sign_in):
    sales = await sign_in("sales")
    for r in (await client.get("/contacts"), await sales.get("/contacts/yok"), await sales.post("/contacts", json={}),
              await sales.get("/members")):
        body = r.json()
        assert set(body) <= {"code", "message", "fields"} and body["code"] and body["message"]


async def test_gonderilen_parola_hata_cevabinda_geri_donmez(client):
    r = await client.post("/auth/login", json={"email": "x", "password": "gizli-parola-123" * 20})
    assert r.status_code == 422 and "gizli" not in r.text


def test_hicbir_cevap_semasinda_ozet_belirtec_veya_kurum_kimligi_yoktur(app):
    schemas = app.openapi()["components"]["schemas"]
    outs = {name: s.get("properties", {}) for name, s in schemas.items() if name.endswith("Out")}
    assert outs
    for name, fields in outs.items():
        assert not [f for f in fields if any(w in f for w in ("password", "hash", "token", "tenant_id"))], name


async def test_liste_nesnedir_toplami_ve_siniri_vardir(sign_in):
    admin = await sign_in("admin")
    for path in ("/contacts", "/members"):
        assert set((await admin.get(path)).json()) == {"items", "total"}
        assert (await admin.get(f"{path}?limit=101")).status_code == 422
