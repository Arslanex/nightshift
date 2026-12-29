# Mimari

Bu klasör üç mimari moda ayrılır. Seçim, ürünün kaç işi olduğundan çok **kimin kullanacağına** ve **yeni bir müşteri gelince ne olacağına** bakılarak yapılır.

Katmanların içi seçilen dosyada yazılıdır. Bu README yalnızca doğru dosyayı seçmek içindir.

## Önce şu soruyu sor

Yeni bir müşteri veya kurum geldiğinde ne olacak?

- **O müşteriye ayrı kurulum verilecekse** → Mode 2  
  Her müşterinin kendi çalışan sistemi vardır. Ayşe’nin uygulaması ile Mehmet’in uygulaması ayrıdır. Veri, kurulumlar ayrı olduğu için karışmaz.

- **Tüm müşteriler aynı ürüne, aynı sisteme girecekse** → Mode 3  
  Tek site, tek API, çoğu zaman tek veritabanı. Ayşe ve Mehmet aynı yapıya girer. Veri tenant ile ayrılır: Ayşe, Mehmet’in kayıtlarını göremez.

- **Tek ürün, az iş, henüz müşteri / kurum ayrımı yoksa** → Mode 1  
  Bülten sitesi gibi. Az özellik, sade katman.

Trafik bu seçimi değiştirmez. Yoğun bir Mode 2 hâlâ Mode 2’dir. Az trafikli bir SaaS hâlâ Mode 3’tür. Uzun iş, kuyruk veya cache, seçilen modun içine eklenir.

## Karar kutuları

İlk uyan kutu seçilir.

- [ ] Birçok müşteri **aynı yapıda** yaşayacak. Tek ürün, tek sistem, her müşterinin verisi tenant ile ayrılacak.  
  → [mode3.md](mode3.md)

- [ ] Her müşteri veya kurum **kendi ayrı yapısında** yaşayacak. Yeni müşteri gelince yeni kurulum açılacak. İçeride birçok özellik, kullanıcı ve rol olabilir.  
  → [mode2.md](mode2.md)

- [ ] Tek ürün, az iş. Müşteri başına kurulum veya çok kiracılı SaaS henüz yok. Bülten sitesi gibi.  
  → [mode1.md](mode1.md)

## Mode 2 ile Mode 3 farkı

Bu iki mod en çok karışır. Fark özellik sayısı değildir. İkisi de CRM olabilir. Fark, müşterilerin aynı sistemi paylaşıp paylaşmadığıdır.

| | Mode 2 | Mode 3 |
|---|---|---|
| Kim kullanır? | Bir kurum / bir müşteri | Birçok müşteri |
| Yapı | Müşteri başına ayrı | Tüm müşterilere aynı |
| Yeni müşteri gelince | Yeni kurulum, ayrı ortam | Aynı sisteme yeni tenant |
| Veri nasıl ayrılır? | Kurulumlar ayrıdır | Aynı veritabanında `tenant_id` ve RLS |
| Örnek | Bir emlak ofisinin kendi CRM’i | Aynı CRM’in yüzlerce ofise satılması |
| Ana risk | Özellikler ve roller birbirine girer | Bir müşteri diğerinin verisini görür |
| Bakılacak dosya | [mode2.md](mode2.md) | [mode3.md](mode3.md) |

Aynı CRM örneği:

- Ofis A kendi sunucusunda CRM kullanıyorsa bu Mode 2’dir. Ofis B gelince B’ye ayrı kurulum açılır.
- Ofis A ve Ofis B `crm.ornek.com` adresine giriyorsa bu Mode 3’tür. İkisi aynı yazılımı kullanır; kayıtlar tenant ile ayrılır.

Mode 2 “müşteri yok” demek değildir. Mode 2’de de müşteri olabilir; her müşteri ayrı yapıda durur. Mode 3’te müşteriler aynı yapıdadır.

## Mode 1 nereye düşer

Mode 1, henüz bu ayrımın gerekmediği sade üründür.

- Tek site, az özellik
- Bülten, küçük içerik sitesi, dar iç araç
- Kullanıcı ve rol azdır
- Video indirici gibi küçük bir parça sonradan eklenebilir

Ürün büyüyüp tek kurum içinde birçok özellik, kullanıcı ve rol oluşursa Mode 2’ye geçilir. Aynı ürün birçok müşteriye aynı sistemden açılırsa Mode 3’e geçilir.

## Üç modda ortak olan

Üç mod aynı iskeleti kullanır. Klasör adları, import yönü ve kurallar değişmez; her mod bir öncekinin üzerine ekler. Bu yüzden moddan moda geçiş yeniden yazım değildir.

```
interface ─┐
           ├─→ features ─→ domain ─→ core
workers  ──┘       ├─→ ports ─→ core
                   ├─→ infra/database (yalnız UnitOfWork)
                   └─→ (modules) ─→ domain

infra ─→ domain, ports, core
domain ─→ infra/database/base.py (yalnız ortak tabanlar)
```

Ok, "import edebilir" demektir. `infra` ve `config`'i kurulum yeri kurar. `features`, `interface` ve `workers` `infra`'dan yalnız `UnitOfWork` sınıfını alır ve depolara onun üzerinden ulaşır; dış servisleri (mail, parola özeti, ödeme) `ports.py` içindeki sözleşmeyle görür. `workers` Mode 2'de, `modules` tetikleyicisi oluşunca gelir.

| | Mode 1 | Mode 2 | Mode 3 |
|---|---|---|---|
| Kurulum yeri | `main.py` | `bootstrap.py`; giriş `main.py` | Aynı |
| Kimlik | Tek editör belirteci | Kullanıcı, oturum, rol | Kullanıcı, üyelik, kurum başına rol |
| İşlemi yapan | — | `Actor(user_id, role)` | `Actor(user_id, tenant_id, role)` |
| Yetki | Router koruması | `domain/access.py` | `domain/access.py` ve RLS |
| Arayüz türleri | `http/api` | `http/api`, `cli` | Aynı; uçlar açık, kullanıcı, tenant düzeyinde |
| Arka plan | İstekten sonra aynı süreçte | `jobs` tablosu ve `workers/` | Aynı; her iş tek tenant'ta |
| Veritabanı | Kısıtlar | Kısıtlar ve `version` | Ayrıca `tenant_id`, RLS, iki rol |
| Testler | `rules`, `api` | Ayrıca `workers`, `cli` | Ayrıca `isolation` |

Her modda aynı olanlar:

- Feature iki dosyayla başlar: `service.py` ve `schema.py`. Feature'lar birbirini import etmez.
- Dış dünya ile her veri alışverişi In ve Out tipinden geçer.
- Kayıt tek model sınıfıdır: `domain/<kayıt>.py` içindeki tablo modeli. Alanları bir kez yazılır, kuralı onun metodudur. Ayrı tablo sınıfı ve çeviri yoktur. Aynı dosyada, altında o kaydın depo sınıfı durur: `<Kayıt>Repository`.
- Domain'e yalnız kural girer: kayıt kaydedilmeden doğru ya da yanlış denebilen, birden çok uçta geçerli olan ve ihlali hata olan şey. Hata fırlatmayan metot yazılmaz.
- Sınır dosyada değil sınıftadır: model sınıfı sorgu yazmaz ve async metodu yoktur; depo sınıfı kural yazmaz, hata fırlatmaz. `domain`, `infra`'dan yalnız `infra/database/base.py` dosyasını import eder.
- Depolar ortak tabandan türer; tabanlar (`Base`, `Repository`) `infra/database/base.py` dosyasındadır. Depo yalnız tabloya özel sorguyu yazar. Koşul yalnız depoda yazılır; `features` ve `interface` depoya yalnız `uow.<ad>` ile erişir.
- Veritabanı için sözleşme yazılmaz. Sözleşme (`ports.py`), ikinci bir uygulaması olan dış servis içindir.
- Commit kararını servis verir; değişen kaydı commit yazar.
- Parça, tetikleyicisi oluşunca eklenir. Her modun "Ne zaman ne eklenir" tablosu vardır.
- Kurallar `backend/scripts/check.sh` ile denetlenir.

## Dosyalar

| Durum | Dosya |
|---|---|
| Tek ürün, az iş | [mode1.md](mode1.md) |
| Mode 1 ön yüzü | [mode1-frontend.md](mode1-frontend.md) |
| Proje düzeni, kök `.env`, dağıtım | [deploy.md](deploy.md) |
| Müşteri / kurum başına ayrı yapı | [mode2.md](mode2.md) |
| Tüm müşteriler aynı yapıda | [mode3.md](mode3.md) |
