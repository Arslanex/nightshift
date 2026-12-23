# nightshift

Akşam planla, gece yazdır, sabah raporu oku. Küçük ürünler için bir Claude Code eklentisi.

Şu an yalnız **Mode 1** desteklenir: giriş yapan kullanıcısı ve rolü olmayan, tek ürünlü küçük projeler (bülten sitesi, küçük içerik sitesi, dar bir iç araç). Üretilen proje üç parçadır: `backend/` (FastAPI, SQLAlchemy, PostgreSQL), `frontend/` (React, TypeScript, Vite) ve `deploy/` (Docker Compose, nginx); üçü de kökteki tek `.env` ile çalışır.

## Gerekenler

Claude Code, `git`, Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Node 22+, Docker.

## Kullanım

Eklentiyi bu dizinden yükleyerek, yeni ve boş bir proje dizininde:

```
mkdir ~/Products/urunum && cd ~/Products/urunum
claude --plugin-dir /yol/nightshift
```

| Ne zaman | Komut | Ne olur |
|---|---|---|
| Akşam | `/nightshift:plan` | İskelet kurulur. Ürünü anlatırsınız; ajan formu doldurur, yalnız eksikleri sorar, iş listesini çıkarır. Siz onaylamadan hiçbir kod yazılmaz. |
| Gece | `/nightshift:run` | İşler sırayla yazılır. Her iş kendi testleriyle kapanır; her fazın sonunda tam denetim ve bir inceleme yapılır. Soru sorulmaz. |
| Sabah | `/nightshift:status` | Biten, engellenen ve sizi bekleyen işler; her satır bir commit'e veya denetim çıktısına bağlıdır. |

Geceyi oturum açık kalmadan, terminalden başlatmak için (proje dizininde):

```
/yol/nightshift/bin/ns night --hours 8 --budget 25
```

Gece hiçbir koşulda yapılmayanlar: dağıtım, uzak depoya gönderme, ana dala yazma, secret'a dokunma. İşler `nightshift/<tarih>` dalında, iş başına bir commit olarak durur; birleştirme kararı sizindir.

## Nasıl çalışır

- **İskelet kopyalanır, üretilmez.** `templates/mode1/` çalışan ve denetimleri yeşil bir projedir; ajan onun üzerine yazar.
- **Kural çalıştırılır.** Her parçanın tek komutluk denetimi vardır: `backend/scripts/check.sh`, `frontend/scripts/check.sh`, `deploy/scripts/check.sh`.
- **Ajan her işte en çok 2 KB kural okur.** Alan başına bir kart: `rules/backend.md`, `rules/frontend.md`, `rules/deploy.md`.
- **Sıra ve durum diskte.** `scripts/ns.py` sıradaki işi, kapıları ve raporu yönetir; plan ve durum projenin `.nightshift/` dizinindedir.
- **Ajan denetimi gevşetemez.** Denetim betikleri, sözleşme testi ve üretilen dosyalar gece yazmaya kapalıdır.

## Dizin

| Yol | Ne |
|---|---|
| `skills/` | `plan`, `run`, `status` |
| `agents/` | `writer` (tek işi yazar), `reviewer` (faz sonunda taze göz) |
| `rules/` | Alan başına kural kartı |
| `hooks/` | Kartı bağlama ekleyen ve korunan dosyalara yazmayı reddeden hook'lar |
| `scripts/ns.py`, `bin/ns` | Durum aracı |
| `templates/mode1/` | Çalışan iskelet |
| `architecture/` | Kuralların kaynağı olan mimari belgeler |
| `tests/` | Aracın kendi testleri |
| `PLAN.md` | Tasarım kararları ve yol haritası |

## Geliştirme

```
python3 -m unittest discover tests        # aracın testleri
```

İskeleti denemek için: `bin/ns init /tmp/deneme`, sonra o dizinde üç `check.sh`.

## Lisans

MIT. Yöntemin bir kısmı [Ponytail](https://github.com/DietrichGebert/ponytail) incelemesinden esinlenmiştir (`ponytail-analiz-raporu.md`); kod alınmamıştır.
