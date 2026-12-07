# Kural: api alanı
Yazar (writer) ve inceleyici (reviewer) bu dosyayı okur. Her yasağın yanına onu kimin zorladığını yaz:
bir test adı ya da `inceleme`. Zorlayanı olmayan kural yazma.

## Yerleşim
- HTTP katmanı `app/routes/`, iş mantığı `app/services/`, veri erişimi `app/db/` içinde durur.

## Yasaklar
| Yasak | Zorlayan |
|---|---|
| Rota dosyası doğrudan SQL çalıştırmaz | `tests/test_layers.py::test_routes_do_not_import_db` |
| Servis, istek nesnesini (HTTP türünü) bilmez | `inceleme` |
| Sabit gizli anahtar ya da parola yazılmaz | `inceleme` |

## Test kuralı
- Hata düzeltmesi, hatayı yeniden üreten bir testle birlikte gelir.
- Para, yetki, silme ya da veri bütünlüğü mantığı testsiz birleşmez.
