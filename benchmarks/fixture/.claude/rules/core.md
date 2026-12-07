# Kural: core (hizmetler ve komut satırı)
## Yasaklar
| Yasak | Zorlayan |
|---|---|
| Yüzde hesabı `pricing.percent_of` dışında yazılmaz | `inceleme` |
| Hizmet katmanı `ui` ya da `sqlite3` içe aktarmaz | `inceleme` |
## Test kuralı
- Hata düzeltmesi, hatayı yeniden üreten bir testle gelir; para mantığı testsiz birleşmez.
- Testler `tests/unit/` altında, `python3 -m unittest` ile koşar.
