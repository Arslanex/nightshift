# Arka uç kartı (Mode 1)

**Parça nereye gider** (ilk uyan satır):
- Ortam değeri → `config/settings.py` + kök `.env.example` (`APP_` önekli)
- Kayıt → `domain/<kayıt>.py`: model sınıfı (alan, durum, kural, hata) ve altında `<Kayıt>Repository(Repository[Kayıt])`. Tabanlar `infra/database/base.py`.
- Tablo olmayan değer (para, aralık) → `domain/` altında saf sınıf
- Tabloya özel sorgu → o dosyadaki depo sınıfı
- Dış servis sözleşmesi → `ports.py`; gerçek hali `infra/<teknoloji>/`
- İşin adımları → `features/<ad>/service.py`; In ve Out → `schema.py`
- Yol, HTTP durumu, koruma → `interface/http/api/<ad>.py`

**Önce sor:** Gerekli mi? Tabandaki `get/add/delete/first/list/count/exists` yetiyor mu? Var olana sığar mı?

**Asla kesilmez:**
- Dışarıdan gelen her veri `InModel`'den geçer; her metnin üst sınırı vardır. Dışarıya yalnız `OutModel` çıkar.
- Değişmez veritabanında kısıt olarak da durur; şema yalnız migration ile değişir.
- Bir use case bir `async with uow` açar; commit'i servis verir. Durum değiştirirken `get(id, for_update=True)`; "kaydet" yoktur, commit yazar. Dış çağrı açık transaction içinde beklemez.
- Hata `AppError` alt sınıfıdır; HTTP durumunu yalnız `interface` seçer.
- Metodu olan her kaydın `tests/rules/test_<kayıt>.py` testi, her ucun `tests/api/test_<feature>.py` testi vardır.

**Yapma:**
- Domain'e hata fırlatmayan metot yazma; alanı servis atar.
- Kaydı ikinci sınıfa kopyalama; veritabanı için sözleşme (`ABC`) yazma.
- Sorguyu depo sınıfı dışında yazma; model sınıfı veritabanı bilmez, depo kural yazmaz. `relationship` yok.
- Feature başka feature'ı ya da `*Repository` sınıfını import etme (`uow.<ad>` kullan); `infra`'dan yalnız `UnitOfWork`.
- `utils.py`, `helpers/`, `*_service.py` açma. `os.environ` okuma.
- Kısayol: `# shortcut: neden`.

**Bitiş:** yalnız kendi testlerini koş (`cd backend && uv run pytest tests/...`), sonra `ns done <id>`.
