# Arka uç kartı (Mode 2)

**Parça nereye gider** (ilk uyan satır):
- Ortam değeri → `config/settings.py` + kök `.env.example` (`APP_`); kurulumu `bootstrap.py`
- Kayıt → `domain/<kayıt>.py`: model (alan, kural, hata) ve altında `<Kayıt>Repository(Repository[Kayıt])`; özel sorgu orada
- "Kim görür, kim yapar" → `domain/access.py`
- Dış servis sözleşmesi → `ports.py`; gerçek hali `infra/<teknoloji>/`
- İşin adımları → `features/<ad>/service.py`; In ve Out → `schema.py`
- Yol ve HTTP durumu → `interface/http/api/<ad>.py`; komut → `interface/cli/`

**Örnek:** `contacts` (kapsam, 403, 404, sürüm). Yenisini ona bakarak yaz.

**Asla kesilmez:**
- Use case `actor` alır, ilk iş `access` sorar. Göremediği kayıt 404, yapamadığı iş `Forbidden`. `actor.role` yalnız `access.py`'de okunur.
- Liste sorguda süzülür: `access.<kayıt>_scope(actor)` depoya verilir. Sahip In'den değil `actor`'dan gelir.
- Değişen kayıt `version` taşır; In'deki sürüm farklıysa `StaleRecord`.
- Girdi `InModel`, çıktı `OutModel`; metnin üst sınırı vardır; liste `items` ve `total` döner. Özet ve belirteç Out'a girmez.
- Bir use case bir `async with uow`; commit'i servis verir. Parola özeti ve dış çağrı transaction dışında.
- Değişmez, kısıt olarak da durur; şema yalnız migration ile değişir.
- Her uç kendiliğinden kapalıdır; `OPEN_ROUTES`'a ekleme.
- Test: kural ve yetki `tests/rules/` (`test_access.py` tablosu), uç `tests/api/`, komut `tests/cli/`.

**Yapma:**
- Hata fırlatmayan metot, ikinci kayıt sınıfı, `relationship`, veritabanı için `ABC`.
- Feature'dan feature veya `*Repository` import etme (`uow.<ad>`); `infra`'dan yalnız `UnitOfWork`.
- `utils.py`, `helpers/`, `*_service.py`; `os.environ`.
- Kısayol: `# shortcut: neden`.

**Bitiş:** kendi testlerini koş (`cd backend && uv run pytest tests/...`), sonra `ns done <id>`.
