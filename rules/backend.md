# Arka uç kartı (Mode 1)

**Parça nereye gider** (ilk uyan satır):
- Ortam değeri → `config/settings.py` + kök `.env.example` (`APP_` önekli)
- Kayıt, durum, kural ve kuralın hatası → `domain/<kayıt>.py` (frozen dataclass; kural metot, yeni kayıt döner)
- Saklama veya dış servis arayüzü → `domain/ports.py`
- Tablo, sorgu, dış kütüphane → `infra/<teknoloji>/`; şema değişikliği yalnız migration ile
- Kullanıcının başlattığı iş → `features/<ad>/service.py`; In ve Out → `features/<ad>/schema.py`
- Yol, HTTP durumu, koruma → `interface/http/api/<ad>.py`
- Somut nesne kurulumu → `main.py`

**Yazmadan önce sor:** Gerekli mi? Depoda var mı? Standart kütüphane veya kurulu paket yapıyor mu? Var olan dosyaya sığar mı? En az kodla nasıl olur? İstenmeyeni ekleme.

**Asla kesilmez:**
- Dışarıdan gelen her veri `InModel`'den geçer; her metnin üst sınırı vardır. Dışarıya yalnız `OutModel` çıkar, alanları tek tek yazılır.
- Değişmez veritabanında kısıt olarak da durur. Repo kısıt ihlalini domain hatasına çevirir.
- Bir use case bir UoW açar; commit'i servis verir. Dış çağrı açık transaction içinde beklemez.
- Hata `AppError` alt sınıfıdır (`code`, `kind`); HTTP durumunu yalnız `interface` seçer.
- Editör uçları router düzeyinde korunur. Secret'ın varsayılanı olmaz, loglanmaz.
- Her kuralın ve her ucun testi vardır: kural `tests/rules/`, uç `tests/api/test_<feature>.py` (gerçek PostgreSQL).

**Yapma:**
- Feature başka feature'ı, `features`/`interface` de `infra`, `config`, `sqlalchemy` import etmez.
- `domain` framework import etmez. Servis içinde `if kayıt.status == ...` yazma; kural kayıttadır.
- `utils.py`, `helpers/`, `common/`, `shared/`, `*_service.py` açma. `os.environ` okuma.
- Kısayol aldıysan satıra `# shortcut: neden` yaz.

**Bitiş:** yalnız kendi testlerini koş (`cd backend && uv run pytest tests/...`), sonra `ns done <id>`. Kırmızıysa yalnız kırmızı satırı düzelt.
