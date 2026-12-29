# Arka uç kartı (Mode 2)

**Yeri:**
- Ortam değeri → `config/settings.py` + kök `.env.example` (`APP_`); kurulumu `bootstrap.py`
- Kayıt → `domain/<kayıt>.py`: model (alan, kural, hata) ve altında `<Kayıt>Repository(Repository[Kayıt])`; özel sorgu orada
- "Kim görür, kim yapar" → `domain/access.py`
- Dış servis sözleşmesi → `ports.py`; gerçek hali `infra/<teknoloji>/`
- İşin adımları → `features/<ad>/service.py`; In ve Out → `schema.py`
- Yol ve HTTP durumu → `interface/http/api/<ad>.py`; komut → `interface/cli/`
- Bekletilemeyen, yeniden denenecek iş → `JobKind` + `workers/handlers.py`; zamanlanmışsa oradaki `SCHEDULE`

**Örnek:** `contacts` (kapsam, 403, 404, sürüm).

**Asla kesilmez:**
- Use case `actor` alır, ilk iş `access` sorar. Göremediği kayıt 404, yapamadığı iş `Forbidden`. `actor.role` yalnız `access.py`'de okunur.
- Liste sorguda süzülür: `access.<kayıt>_scope(actor)` depoya verilir. Sahip In'den değil `actor`'dan gelir.
- Değişen kayıt `version` taşır; In'deki sürüm farklıysa `StaleRecord`.
- Girdi `InModel`, çıktı `OutModel`; metnin üst sınırı vardır; liste `items` ve `total` döner.
- Commit'i servis verir. Parola özeti ve dış çağrı transaction dışında.
- `Job` asıl değişiklikle aynı commit'te bırakılır, `payload` yalnız kimlik taşır; iki kez çalışınca zarar vermez, zamanlanmış iş kısa sürer.
- Kısıt veritabanında da durur; şema yalnız migration ile değişir.
- Her uç kendiliğinden kapalıdır; `OPEN_ROUTES`'a ekleme.
- Test: kural ve yetki `tests/rules/` (`test_access.py` tablosu), uç `tests/api/`, iş `tests/workers/`, komut `tests/cli/`.

**Yapma:**
- İkinci kayıt sınıfı, `relationship`, veritabanı için `ABC`.
- Feature'dan feature veya `*Repository` import etme (`uow.<ad>`); `infra`'dan yalnız `UnitOfWork`.
- `utils.py`, `helpers/`; `os.environ`.
- Kısayol: `# shortcut: ...`.

**Bitiş:** kendi testlerini koş (`cd backend && uv run pytest tests/...`), sonra `ns done <id>`.
