# nightshift

**Claude Code için denetimli yazılım geliştirme eklentisi.** İsteğini bir iş kaydına çevirir, kodu ayrı bir çalışma kopyasında yazdırır, testlerini koşturur, gerekiyorsa başka bir ajana inceletir ve ancak kurallar sağlanınca kapatır. Hangi dosyaya dokunulacağına, riskli değişikliği kimin onaylayacağına ve işin ne zaman bittiğine sen karar verirsin; nightshift bu kararları script ve hook'larla korur.

Planı onaylayıp bırakırsan gece de çalışır: görevleri sırayla yazdırır, test eder, inceletir ve yerel dalda birleştirir. Sabah tek bir rapor okursun: ne bitti, ne takıldı, senden hangi karar bekleniyor.

```text
istek ──▶ iş kaydı ──▶ yazar ──▶ tester ──▶ inceleyici ──▶ kapanış kapıları ──▶ nightshift/W-xxxx dalı
           (dosyalar,     ▲                      │
            risk, kilit)  └── düzeltme turu ◀────┘        riskli işte: senin onayın
```

## Ne kazandırır

- **Kapsam dışına çıkılmaz.** Her iş hangi dosyalara dokunacağını baştan yazar. Yazar ajan (writer) başka bir dosyaya yazamaz; kapanışta kayıt dışı bir değişiklik varsa iş kapanmaz.
- **Kimse kendi işini onaylamaz.** Yazan, test koşan ve inceleyen ayrı ajanlardır. Tester ve inceleyici dosya değiştiremez.
- **Riskli değişiklik sana gelir.** Ödeme, yetki, veri şeması gibi alanlar projenin sahiplik dosyasında risk sınıfıyla işaretlenir; bu işler senin onayın olmadan kapanmaz.
- **Ana kopyan bozulmaz.** Her iş kendi git worktree'sinde ve kendi dalında yürür. Birleştirme, push ve PR senin kararındır.
- **İz kalır.** Her işin neden açıldığı, hangi testle geçtiği, kimin onayladığı `.claude/work/` altında kayıtlıdır.
- **Mimari bilgisi projede durur.** Paketler, akışlar ve kararlar `arch/` klasöründedir; ajanlar dosya gezmek yerine bu haritayı okur.

## Ne zaman kullanmalı

| Uygun | Uygun değil |
|---|---|
| Katmanlı bir backend'de (Python, FastAPI; SQL ya da NoSQL) birkaç dosyalık özellik ve düzeltmeler | Tek satırlık düzeltme, metin değişikliği: düz Claude Code daha hızlı ve ucuz |
| Ödeme, yetki, kişisel veri, çok kiracılı yapı gibi hata pahalı alanlar | Prototip, tek dosyalık betik, deneme projesi |
| Fazlara bölünmüş, gece yürüyecek bir plan | Canlı sunucu, dağıtım, veritabanı işlemleri: nightshift bunlara dokunmaz |
| Kimin neyi onayladığının kayda geçmesi gereken ekip | Mimari düzeni olmayan ve keşfedilmemiş kod tabanı (önce `/nightshift:discover`) |

**Maliyet.** Ayrı yazar, tester ve inceleyici ajanları ek token harcar. Kendi ölçümümüzde (tek bir gerçek proje, üç orta boy iş) nightshift düz Claude Code'a göre yaklaşık 1,5 kat token harcadı. Karşılığında kapsam denetimi, ayrı inceleme ve onay kaydı alırsın; küçük işlerde bu fark karşılığını vermez.

## Gereksinimler

- Claude Code
- Python 3.10 ya da üstü (yalnız standart kütüphane; kurulacak paket yok)
- git
- Projen veritabanı kullanıyorsa Docker (testler için)

## Kurulum

```bash
claude plugin install nightshift --marketplace Arslanex/nightshift
```

ya da Claude Code içinde:

```text
/plugin marketplace add Arslanex/nightshift
/plugin install nightshift@nightshift
```

Claude Code'u yeniden başlat. `/nightshift:` ile başlayan komutlar görünür. Güncellemek için önce kataloğu, sonra eklentiyi güncelle ve Claude Code'u yeniden başlat:

```bash
claude plugin marketplace update nightshift
```

```bash
claude plugin update nightshift@nightshift
```

İzin ayarı, veritabanı ve `.env` hazırlığı: [docs/before-you-start.md](docs/before-you-start.md).

## İlk kullanım

**Kodu olan bir proje** (çoğu kullanıcının başladığı yer):

```text
/nightshift:discover
```

nightshift kodu okur, anlayamadığını sorar ve onayınla `arch/` haritasını ve `.claude/ownership.yaml` sahiplik dosyasını yazar. Var olan kural ihlalleri taban listesine alınır: eski kod seni engellemez, yalnız yenileri engellenir. Dosyaları gözden geçirip commit'le.

**Boş bir klasör:**

```text
/nightshift:shape ekip üyelerinin haftalık durum notu bıraktığı bir API
```

nightshift en çok 5 turda (tur başına 4, toplam 20 soru) sorar, ürün belgesini ve fazları önerir; onaylarsan iskeleti kurar ve ilk fazın görevlerini çıkarır.

**Sonra bir iş:**

```text
/nightshift:start Program listesinde kapanış günü de açık sayılsın
```

nightshift etkilenen dosyaları bulur, işi açar, yazdırır, test ettirir, risk sınıfı gerektiriyorsa inceletir. Onay gereken yerde durup sana sorar. Biten iş `nightshift/W-xxxx` dalında bekler; birleştirmek senin kararın.

Adım adım gerçek proje rehberi: [docs/user-guide.md](docs/user-guide.md).

## Hangi durumda hangi komut

| Durum | Komut |
|---|---|
| Var olan projeyi ilk kez bağlamak | `/nightshift:discover` |
| Yeni ürün ya da büyük özellik: önce konuşup tasarlamak | `/nightshift:shape <istek>` |
| Bir işi yazdırmak (yazdırmadan görmek için sonuna `--plan`) | `/nightshift:start <istek>` |
| Onaylı planı sona kadar yürütmek (gece) | `/nightshift:start planı yürüt` |
| Açık işler, kilitler, bekleyen onaylar | `/nightshift:work` |
| Özelliklerin sağlığı: akış tamam mı, testler geçiyor mu | `/nightshift:health [özellik]` |
| Bir özelliğin akışlarına düz dille açıklama yazmak | `/nightshift:describe <özellik>` |
| nightshift'in kendi hatasını bildirmek | `/nightshift:issue` |

Bütün komutlar ve terminal komutları (`nightshift status`, `nightshift digest`, `nightshift approve` …): [docs/commands/README.md](docs/commands/README.md).

## Neyi sen, neyi nightshift yapar

| Senin kararın | nightshift'in işi |
|---|---|
| Ürün tanımını ve planı onaylamak | Soruları sormak, planı ve görevleri çıkarmak |
| Riskli işi onaylamak ya da reddetmek (`nightshift approve`) | Riski dosyalardan hesaplamak, onaysız kapatmamak |
| Dalı birleştirmek, push, PR, sürüm | Her işi ayrı dalda ve worktree'de yürütmek |
| Dağıtım, sunucu, veritabanı, `.env` değerleri | Dağıtım dosyalarını yazıp yerelde doğrulamak, `.env`'i değer görmeden denetlemek |
| Mimari kararlar (`arch/decisions.yaml`) | Karara aykırı değişikliği durdurup sana sormak |
| İşi iptal etmek (`nightshift cancel`) | Takılan işi kenara alıp bağımsız işlere devam etmek |

## Projende ne oluşur

```text
arch/                      mimari harita: paketler, akışlar, kararlar, ürün belgesi (commit'lenir)
.claude/ownership.yaml     dosya alanları, risk sınıfları, test ve lint komutları (commit'lenir)
.claude/rules/             alan başına kurallar ve inceleme maddeleri (commit'lenir)
.claude/plan/              fazlar ve görevler (commit'lenir)
.claude/work/              iş kayıtları ve raporlar (commit'lenir; kilitler git dışında)
.gitattributes             kayıt dosyalarının birleştirme kuralı (commit'lenir)
../<proje>-wt/W-xxxx/      her işin kendi çalışma kopyası (iş kapanınca silinebilir)
```

Ayrıntı: [docs/arch-files.md](docs/arch-files.md), [docs/concepts.md](docs/concepts.md).

## Belgeler

| Konu | Belge |
|---|---|
| Başlamadan önce: kurulum, izinler, veritabanı, `.env` | [docs/before-you-start.md](docs/before-you-start.md) |
| Kullanım rehberi: gerçek projede adım adım | [docs/user-guide.md](docs/user-guide.md) |
| Proje planlama (boş klasör) | [docs/planning/new-project.md](docs/planning/new-project.md) |
| Var olan projeye bağlama | [docs/planning/existing-project.md](docs/planning/existing-project.md) |
| Özellik planlama | [docs/planning/feature-planning.md](docs/planning/feature-planning.md) |
| Özellik uygulama | [docs/execution/feature-implementation.md](docs/execution/feature-implementation.md) |
| Test ve tester | [docs/execution/testing.md](docs/execution/testing.md) |
| Gece yürütme | [docs/execution/overnight.md](docs/execution/overnight.md) |
| Özelliklerin sağlığı | [docs/execution/health.md](docs/execution/health.md) |
| Komut listesi (backend ve frontend) | [docs/commands/README.md](docs/commands/README.md) |
| Backend ve frontend standardı | [docs/backend/overview.md](docs/backend/overview.md), [docs/frontend/overview.md](docs/frontend/overview.md) |
| Dağıtım | [docs/deploy/overview.md](docs/deploy/overview.md) |
| Beceri mimarisi: beceri, ajan, CLI, hook | [docs/architecture/skills.md](docs/architecture/skills.md) |
| Sorun giderme | [docs/troubleshooting.md](docs/troubleshooting.md) |
| Terimler | [docs/concepts.md](docs/concepts.md) |
| Bütün belgelerin haritası | [docs/README.md](docs/README.md) |

Örnek projeler: [examples/projects/](examples/projects/). Değişiklikler: [CHANGELOG.md](CHANGELOG.md).

## Sürüm güvencesi

nightshift [anlamsal sürümleme](https://semver.org/lang/tr/) izler. Komut adları, bayrakları ve çıkış kodları, `arch/` ve `.claude/` dosyalarının biçimi ve kural kodları kararlıdır; geriye uyumsuz değişiklik yalnız ana sürümde ve geçiş notuyla gelir.

## Gizlilik

nightshift veri toplamaz; bütün durum projenin klasöründedir. Dışarı giden iki yol vardır: yazar ve deployer ajanlarının kütüphane dokümanı için kullandığı Context7 sunucusu (kapatılabilir) ve yalnız senin onayınla, temizlenmiş metinle açılan nightshift issue'ları. Ayrıntı: [PRIVACY.md](PRIVACY.md).

## Lisans

[MIT](LICENSE). Üçüncü taraf bildirimleri: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
