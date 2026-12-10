# Gizlilik

nightshift bir Claude Code eklentisidir ve senin makinende çalışır. Kendi sunucusu yoktur; kullanım verisi ya da telemetri toplamaz. Kendiliğinden hiçbir yere hata raporu göndermez; tek istisna aşağıdaki, yalnız senin onayınla açılan nightshift issue'larıdır.

## Nerede ne tutulur
Bütün durum projenin kendi klasöründe, düz dosyalarda durur:

| Yer | İçerik |
|---|---|
| `arch/` | Mimari haritası, akışlar, kararlar, ürün belgesi |
| `.claude/ownership.yaml`, `.claude/rules/` | Risk alanları ve kurallar |
| `.claude/work/`, `.claude/plan/` | İş kayıtları, olaylar, kilitler, plan |
| `.claude/discover/` | Keşif sırasında geçici dosyalar (bitince silinir) |
| `.claude/nightshift/issues/` | nightshift'in kendi engeli için issue taslakları (temizlenmiş metin; gönderilip gönderilmediği) |

Bu dosyaları depoya ekleyip eklememek senin kararındır.

## Dışarı giden bağlantılar

### Context7
Eklenti, kütüphane dokümanı sorgulamak için Context7 MCP sunucusunu (`https://mcp.context7.com/mcp`, Upstash tarafından işletilir) hazır getirir. Yalnız `writer` ve `deployer` ajanları kullanır; yalnız kurulu paketten ya da resmi dokümandan doğrulayamadıkları bir kütüphane ya da araç API'si için.

- **Giden veri:** kütüphane adı ve ajanın yazdığı soru metni. Soru metnini ajan yazar; içine proje kodundan parça koymaması istenir ama bunu engelleyen teknik bir kilit yoktur.
- **Kimlik:** API anahtarı ya da hesap bilgisi gönderilmez.
- **Koşullar:** Context7'nin kendi gizlilik politikası geçerlidir: https://context7.com

#### Kapatmak
Proje ya da kullanıcı ayarlarında sunucuyu devre dışı bırak (`claude` içinde `/mcp`), ya da eklentinin `.mcp.json` dosyasındaki `context7` girdisini sil. Kapalıyken writer ve deployer kurulu paketin kendisinden doğrulamaya devam eder.

### nightshift issue (yalnız senin onayınla)
nightshift'in kendi kuralı, yapısı ya da aracı bir işi yapmaya izin vermediğinde ya da yanlış davrandığında ajan bir taslak yazar ve sana "bunu nightshift deposunda issue olarak açayım mı?" diye sorar (`/nightshift:issue`).

- **Ne zaman gider:** yalnız sen o taslak için "aç" dediğinde. Gönderilen metin sana gösterilen metnin aynısıdır; gösterildikten sonra değişirse gönderim reddedilir. Alt ajanlar yalnız taslak yazar, gönderemez; `gh` ile nightshift deposuna doğrudan issue açmayı guard engeller.
- **Nereye:** eklentinin deposu (`plugin.json` → `repository`, şu an github.com/Arslanex/nightshift), **herkese açık**. Makinende `gh`'ye giriş yapmış GitHub hesabıyla açılır.
- **Giden veri:** başlık ve gövde. Gönderilmeden önce otomatik temizlenir: proje yolu ve adı, ev dizini, git uzak adresi, e-postalar, gizli anahtar biçimleri, IP adresleri, nightshift'te geçmeyen kod adları ve proje dosya yolları çıkarılır. Temizleyici bir güvenlik ağıdır; metni gönderilmeden önce yine de oku.
- **Gitmeyen:** projenin kendi hataları (bunlar projenin planına görevdir), kod parçaları, veriler.

## Claude Code'un kendisi
Model çağrıları Claude Code üzerinden yapılır; orada Anthropic'in koşulları geçerlidir. nightshift bunlara bir şey eklemez.
