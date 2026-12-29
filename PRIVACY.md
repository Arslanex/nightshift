# Gizlilik

nightshift bir Claude Code eklentisidir ve sizin makinenizde çalışır. Kendi sunucusu yoktur; kullanım verisi veya telemetri toplamaz ve hiçbir yere rapor göndermez.

## Nerede ne tutulur

Bütün durum projenin kendi dizininde, düz dosyalarda durur:

| Yer | İçerik |
|---|---|
| `.nightshift/project.md`, `data.md`, `env.md`, `deploy.md` | Planın metni |
| `.nightshift/design/` | Görünüm değerleri, sayfa kayıtları ve verdiğiniz ekran görüntüleri |
| `.nightshift/jobs/` | İş kayıtları |
| `.nightshift/state.json`, `report.md`, `night.log` | Durum, rapor ve gece günlüğü; depoya girmez |

`.env` dosyası depoya girmez ve eklenti onu hiçbir yere göndermez. `env.md` yalnız anahtar adlarını tutar, değerleri tutmaz.

## Dışarı giden bağlantılar

- **Bağımlılık kurulumu.** `ns init`, arka uç ve ön yüz paketlerini ve kapsayıcı imajlarını kendi kaynaklarından indirir (PyPI, npm, Docker Hub). Proje verisi gönderilmez.
- **Context7.** Eklenti, kütüphane dokümanı sorgulamak için Context7 MCP sunucusunu (`https://mcp.context7.com/mcp`) hazır getirir. nightshift'in kendi ajanları bu sunucuyu kullanmaz; oturumda siz veya model kullanırsa giden veri kütüphane adı ve soru metnidir. Kapatmak için `claude` içinde `/mcp` veya eklentinin `.mcp.json` dosyasındaki girdiyi silin.
- **Dağıtım.** Eklenti sunucuya bağlanmaz, imaj göndermez, uzak depoya yazmaz.

Claude Code'un kendisi model sağlayıcısıyla konuşur; bu, Claude Code'un kendi gizlilik koşullarına tabidir.
