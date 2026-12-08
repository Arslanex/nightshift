# Gizlilik

crew bir Claude Code eklentisidir ve senin makinende çalışır. Kendi sunucusu yoktur; kullanım verisi, telemetri ya da hata raporu toplamaz ve hiçbir yere göndermez.

## Nerede ne tutulur
Bütün durum projenin kendi klasöründe, düz dosyalarda durur:

| Yer | İçerik |
|---|---|
| `arch/` | Mimari haritası, akışlar, kararlar, ürün belgesi |
| `.claude/ownership.yaml`, `.claude/rules/` | Risk alanları ve kurallar |
| `.claude/work/`, `.claude/plan/` | İş kayıtları, olaylar, kilitler, plan |
| `.claude/discover/` | Keşif sırasında geçici dosyalar (bitince silinir) |

Bu dosyaları depoya ekleyip eklememek senin kararındır.

## Dışarı giden tek bağlantı: Context7
Eklenti, kütüphane dokümanı sorgulamak için Context7 MCP sunucusunu (`https://mcp.context7.com/mcp`, Upstash tarafından işletilir) hazır getirir. Yalnız `writer` ajanı kullanır ve yalnız kurulu paketten doğrulayamadığı bir kütüphane API'si için.

- **Giden veri:** kütüphane adı ve ajanın yazdığı soru metni. Soru metnini ajan yazar; içine proje kodundan parça koymaması istenir ama bunu engelleyen teknik bir kilit yoktur.
- **Kimlik:** API anahtarı ya da hesap bilgisi gönderilmez.
- **Koşullar:** Context7'nin kendi gizlilik politikası geçerlidir: https://context7.com

### Kapatmak
Proje ya da kullanıcı ayarlarında sunucuyu devre dışı bırak (`claude` içinde `/mcp`), ya da eklentinin `.mcp.json` dosyasındaki `context7` girdisini sil. Kapalıyken writer kurulu paketin kendisinden doğrulamaya devam eder.

## Claude Code'un kendisi
Model çağrıları Claude Code üzerinden yapılır; orada Anthropic'in koşulları geçerlidir. crew bunlara bir şey eklemez.
