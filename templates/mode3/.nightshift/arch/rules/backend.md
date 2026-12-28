# Arka uç kartı (Mode 3)

**Yeri:**
- Ortam değeri → `config/settings.py` + kök `.env.example` (`APP_`); kurulumu `bootstrap.py`
- Kayıt → `domain/<kayıt>.py`: `class X(TenantMixin, Base)` ve altında `XRepository(Repository[X])`; depo `infra/database/uow.py` içinde `UnitOfWork`'e eklenir
- "Kim görür, kim yapar" → `domain/access.py`
- Adımlar → `features/<ad>/service.py`; In, Out → `schema.py`; yol → `interface/http/api/<ad>.py`
- Yeniden denenecek iş → `JobKind` + `workers/handlers.py` (`TENANT_HANDLERS`, `TENANT_SCHEDULE`)

**Örnek:** `contacts`.

**Yeni kurum tablosu, aynı migration'da:** `tenant_id` boş olamaz; `UNIQUE (tenant_id, id)`; tekillik ve yabancı anahtar `tenant_id` ile; indeks `tenant_id` ile başlar; `protect_tenant_table("x")`. Sonra `tests/isolation/records.py`'ye satır.

**Asla kesilmez:**
- Kurum `actor.tenant_id`'dir: yoldan, In'den, `payload`'dan alınmaz, Out'a yazılmaz. Yalnız yeni kayda verilir; sorguya süzgeç yazılmaz, veritabanı ayırır.
- `PlatformUnitOfWork` ve platform tablosu ekleme; `UnitOfWork` kullan.
- Use case `actor` alır, ilk iş `access` sorar; kayıt alan yetki fonksiyonu önce kurumu karşılaştırır. Göremediği 404, yapamadığı `Forbidden`.
- Liste sorguda süzülür (`access.<kayıt>_scope`); `items` ve `total` döner. Sahip o kurumun üyesidir.
- Değişen kayıt `version` taşır; farklıysa `StaleRecord`.
- Commit'i servis verir, sonra aynı blokta sorgu yazmaz. Dış çağrı transaction dışında.
- `uow.jobs.add(...)` asıl değişiklikle aynı commit'te; iş iki kez çalışınca zarar vermez.
- Uç kendiliğinden kapalıdır; `OPEN_ROUTES`, `USER_ROUTES` değişmez.
- Test: `rules/` (yetki tablosunda başka kurum satırı), `api/`, `workers/`.

**Yapma:** `relationship`, veritabanı için `ABC`, feature'dan feature, `utils.py`, `os.environ`.

**Bitiş:** kendi testlerin (`cd backend && uv run pytest tests/...`), sonra `ns done <id>`.
