# Kural: db (veri katmanı ve göçler)
## Yasaklar
| Yasak | Zorlayan |
|---|---|
| Uygulanmış göç dosyası değiştirilmez; değişiklik yeni numaralı göçle yapılır | `inceleme` |
| Göç dosyası mevcut satırları korur | `inceleme` |
## Test kuralı
- Her göç için, önceki şemadaki veriyi koruduğunu gösteren bir test yazılır (`tests/db/`).
