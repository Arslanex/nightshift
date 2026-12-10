# nightshift

Claude Code için bir eklenti. Bir fikri ya da var olan bir projeyi önce konuşarak tasarlanan, sonra fazlara bölünen ve ajanlara denetimli yazdırılan bir sürece çevirir.

Akşam planı onaylarsın, gece ajanlar yazar, test eder, birbirini inceler ve yerel dala birleştirir. Sabah tek bir rapor okursun: ne bitti, ne takıldı, senden hangi karar bekleniyor.

```
  sen                      nightshift                                   sen
 ─────                    ──────                                 ─────
 /nightshift:shape   ──▶  ürün tanımı, fazlar, plan  ──▶  onay
                                                     │
 /nightshift:start planı yürüt                             ▼
                    görev ─▶ writer ─▶ tester ─▶ reviewer ─▶ kapanış kapıları ─▶ yerel dal
                      ▲                    │ düzeltme turu
                      └────────────────────┘
                    takılan iş kenara, bağımsız işler sürer
                                                     │
                                                     ▼
                                              nightshift digest  ──▶  sabah raporu ve kararların
```

## Neden

- **Önce sorar, sonra yazar.** İstek kod yazılmadan önce sorularla ürün ya da özellik tanımına ve fazlara çevrilir. Kod, onayından önce yazılmaz; ürün belgesi ve karar kaydı yalnız taslak olarak onaydan önce yazılır.
- **Mimari bilgisi projede kalır.** Paket envanteri, akışlar, kararlar ve paket kartları projenin `arch/` klasöründedir. Ajanlar dosya gezmek yerine bu haritayı okur.
- **Roller ayrıdır.** Yazan (writer, dağıtımda deployer), test koşan (tester), inceleyen (reviewer) ve belgeye yabancı gözle bakan (outsider) ayrı ajanlardır. Kimse kendi işini onaylamaz.
- **Kurallar metinde kalmaz.** Dosya kilidi, kapsam sınırı, katman ve import yönü, akış = kod = test eşleşmesi, API sözleşmesi kırılması ve kapanış kapıları script ve hook'larla zorlanır.

## Kimin için

**Uygun:** orta ölçekli SaaS backend'leri (Python, FastAPI; SQL ya da NoSQL), özellikle çok kiracılı, yetki, ödeme ya da kişisel veri içeren projeler. React + TypeScript + Vite arayüzü ve Docker Compose dağıtımı da standart içinde.

**Uygun değil:** tek dosyalık betikler, prototipler, küçük CRUD uygulamaları. Bu ölçekte nightshift'in denetimi kazandırdığından fazlasını harcatır.

## Gereksinimler

- Claude Code
- Python 3.10 ya da üstü (yalnız standart kütüphane; kurulacak paket yok)
- git (her iş ayrı bir worktree'de yürür)

## Kurulum

Terminalde:

```bash
claude plugin install nightshift --marketplace Arslanex/nightshift
```

Alternatif olarak Claude Code içinde iki adımda:

```text
/plugin marketplace add Arslanex/nightshift
/plugin install nightshift@nightshift
```

Kurulumdan sonra `/nightshift:shape`, `/nightshift:discover`, `/nightshift:start`, `/nightshift:work`, `/nightshift:health`, `/nightshift:describe` ve `/nightshift:issue` komutları görünür. Kütüphane dokümanı sunucusu (Context7) eklentiyle gelir; anahtar gerekmez.

Ayrıntılı kurulum, izin ayarı ve ilk proje: [docs/getting-started.md](docs/getting-started.md).

## Hızlı başlangıç

**Sıfırdan proje**

```text
/nightshift:shape ekip üyelerinin haftalık durum notu bıraktığı bir API
```

nightshift isteği özetler, en çok dört turda sorar, `arch/product.md` ürün belgesini yazar ve fazları önerir. Onayından sonra iskeleti kurar ve ilk fazın görevlerini çıkarır. Ardından `/nightshift:start` ile görevler yürütülür.

**Var olan proje**

```text
/nightshift:discover
```

nightshift projeyi koddan okur, cevaplayamadığını sorar ve onayınla `arch/` haritasını, mevcut ihlallerin taban listesini ve risk alanlarını yazar. Eski hatalar kabul edilir, yenileri engellenir.

**Gece yürütme**

```text
/nightshift:start planı yürüt
```

Planı `nightshift plan approve` ile onayladıysan nightshift sabaha kadar sana sormadan çalışır. Push, PR, dağıtım, plan değişikliği ve mimari karar yine sana kalır. Ön koşullar (izinler, veritabanı, `.env`) ve ajanın neyi sabaha bıraktığı: [docs/workflows/overnight.md](docs/workflows/overnight.md).

## Belgeler

| Okumak istediğin | Belge |
|---|---|
| Nereden başlamalı, okuma sırası | [docs/README.md](docs/README.md) |
| Kurulum, izinler, ilk proje | [docs/getting-started.md](docs/getting-started.md) |
| Terimler: iş, faz, görev, kapı, akış, risk sınıfı | [docs/concepts.md](docs/concepts.md) |
| Adım adım senaryolar | [docs/workflows/](docs/workflows/) |
| Bütün komutlar ve örnek çıktıları | [docs/commands/](docs/commands/) |
| Backend mimarisi: katmanlar, kurallar, kiracı ayrımı, olaylar | [docs/backend/](docs/backend/overview.md) |
| `arch/` dosyalarının biçimi | [docs/arch-files.md](docs/arch-files.md) |
| Ajanlar ve yetkileri, güvenlik | [docs/agents.md](docs/agents.md), [docs/safety.md](docs/safety.md) |
| Bir şey ters gittiğinde | [docs/troubleshooting.md](docs/troubleshooting.md) |
| nightshift'e katkı vermek | [docs/internals.md](docs/internals.md) |

Örnek projeler: [examples/projects/](examples/projects/) (kimlik servisi, indirici, React arayüzü). Değişiklikler: [CHANGELOG.md](CHANGELOG.md).

## Sürüm sözü

nightshift 1.0'dan itibaren [anlamsal sürümleme](https://semver.org/lang/tr/) izler. Kararlı sayılanlar:

- `nightshift` komutlarının adları, bayrakları ve çıkış kodları;
- `arch/` dosyalarının ve `.claude/` kayıtlarının biçimi;
- kural kodları (A1, C2, MG …).

Bunlarda geriye uyumsuz bir değişiklik yalnız ana sürümde (2.0) olur ve CHANGELOG'da geçiş notuyla gelir. Yeni bir kural ya da uyarı ikincil sürümde eklenebilir; mevcut projede yeni ihlal çıkarırsa taban listesine alınabilir.

## Gizlilik

nightshift kendi başına veri toplamaz ve göndermez; bütün durum projenin klasöründe durur. Dışarı giden iki yol var:
- writer ve deployer ajanlarının kütüphane dokümanı için kullandığı Context7 sunucusu (kapatılabilir);
- nightshift'in kendi hatası için açılan issue'lar. Metin temizlenir ve yalnız senin onayınla gönderilir.

Ayrıntı: [PRIVACY.md](PRIVACY.md).

## Lisans

[MIT](LICENSE). Üçüncü taraf bildirimleri: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
