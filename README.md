# nightshift

Akşam planla, gece yazdır, sabah raporu oku. Bir Claude Code eklentisi.

Planlama aşaması projenin mimarisini seçer:

| Mimari | Ne için | Durum |
|---|---|---|
| `mode1` | Giriş yapan kullanıcısı olmayan küçük siteler ve araçlar | Hazır |
| `mode2` | Tek kurum, kullanıcılar ve roller | Hazır: giriş, parola sıfırlama, roller, yetki, arka plan işleri |
| `mode2-onprem` | Aynı ürünün müşterinin kendi sunucusuna kurulan hali | Hazır: internetsiz kurulum paketi, yükseltme, yedek, geri dönüş |
| `mode3` | Bütün müşteriler aynı sistemde (multitenant) | Hazır: hesap açma, kurum, üyelik, davet; her kurumun verisi veritabanında ayrılır |
| `ozel` | Kendi klasör yapınız, diliniz ve kurallarınız; var olan depoya da kurulur | Hazır |

Mimari projenin içine, `.nightshift/arch/` altına kopyalanır; hazır modda bile klasör yapısını ve kuralları değiştirebilirsiniz ([arch.md](skills/plan/arch.md)). `ns arch-check` değişikliği dener: denetimler temiz projede yeşil olmalı, bilerek yapılan her ihlal yakalanmalı. Bu geçmeden gece başlamaz.

Mode 1 projesi üç parçadır: `backend/` (FastAPI, SQLAlchemy, PostgreSQL), `frontend/` (React, TypeScript, Vite) ve `deploy/` (Docker Compose, nginx); üçü de kökteki tek `.env` ile çalışır.

## Gerekenler

Claude Code, `git`, Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Node 24+, Docker.

## Kurulum

Terminalde:

```
claude plugin marketplace add Arslanex/nightshift
claude plugin install nightshift@nightshift
```

Kurulu bir sürümü güncellemek için:

```
claude plugin marketplace update nightshift
claude plugin update nightshift@nightshift
```

### 1.x kullananlar

2.0 baştan yazıldı; 1.x'in komutları, ajanları ve iş kayıtları (`.claude/work/`) kullanılmaz, projedeki dosyalarına da dokunulmaz. 1.x ile süren bir işiniz varsa güncellemeden önce bitirin. Eski sürüm [`v1.40.0`](https://github.com/Arslanex/nightshift/tree/v1.40.0) etiketinde durur. Var olan bir projede 2.0'a `ozel` mimariyle başlanır.

## Kullanım

Yeni ve boş bir proje dizininde:

```
mkdir ~/Products/urunum && cd ~/Products/urunum
claude
```

| Ne zaman | Komut | Ne olur |
|---|---|---|
| Akşam | `/nightshift:plan` | İskelet kurulur. Ürünü anlatırsınız; ajan formu doldurur, yalnız eksikleri sorar, iş listesini çıkarır. Siz onaylamadan hiçbir kod yazılmaz. |
| Gece | `/nightshift:run` | İşler sırayla yazılır. Her iş kendi testleriyle kapanır; her fazın sonunda tam denetim ve bir inceleme yapılır. Soru sorulmaz. |
| Sabah | `/nightshift:status` | Biten, engellenen ve sizi bekleyen işler; her satır bir commit'e veya denetim çıktısına bağlıdır. |

Geceyi oturum açık kalmadan, terminalden başlatmak için bu depoyu klonlayın ve proje dizininde:

```
/yol/nightshift/bin/ns night --hours 8 --budget 25
```

Gece hiçbir koşulda yapılmayanlar: dağıtım, uzak depoya gönderme, ana dala yazma, secret'a dokunma. İşler `nightshift/<tarih>` dalında, iş başına bir commit olarak durur; birleştirme kararı sizindir.

## Canlıya çıkarmak

Gece dağıtım yapılmaz; bunu siz yaparsınız. Docker kurulu bir Linux sunucuda, proje dizininde:

```
cp .env.example .env && chmod 600 .env   # değerleri doldurun
deploy/scripts/release.sh                # ilk kurulum ve her güncelleme
```

`release.sh` önce `.env` dosyasına bakar (örnek parola, HTTPS olmayan adres, eksik ayar), sonra derler, yedek alır, veritabanını günceller ve yeni sürümü açar. Uygulama yalnız sunucunun kendi içinden açılır; önüne HTTPS sağlayan bir katman (tünel veya ters vekil) koyarsınız.

| Komut | Ne yapar |
|---|---|
| `deploy/scripts/backup.sh` | Yedek alır. Günlük çalışması için `crontab`'a ekleyin ve yedekleri başka bir yere kopyalayın |
| `deploy/scripts/restore.sh backups/<dosya>.dump` | Yedeğe döner; o andaki hal de önce yedeklenir |

`mode2-onprem` için kurulum müşteri paketindedir (`deploy/onprem/KURULUM.md`). İskeletin hangi güvenlik ölçülerini karşıladığı ve neyi içermediği: [standartlar.md](architecture/standartlar.md).

## Nasıl çalışır

- **İskelet kopyalanır, üretilmez.** `templates/mode1/` çalışan ve denetimleri yeşil bir projedir; ajan onun üzerine yazar.
- **Kural çalıştırılır.** Her parçanın tek komutluk denetimi vardır: `backend/scripts/check.sh`, `frontend/scripts/check.sh`, `deploy/scripts/check.sh`.
- **Ajan her işte en çok 2 KB kural okur.** Alan başına bir kart (`.nightshift/arch/rules/`), istenirse projenin kendi kuralları için bir kart daha (`proje.md`).
- **Sıra ve durum diskte.** `scripts/ns.py` sıradaki işi, kapıları ve raporu yönetir; plan ve durum projenin `.nightshift/` dizinindedir.
- **Ajan denetimi gevşetemez.** Mimari dosyaları, denetim betikleri ve üretilen dosyalar gece yazmaya kapalıdır.

## Dizin

| Yol | Ne |
|---|---|
| `skills/` | `plan`, `run`, `status` |
| `agents/` | `writer` (tek işi yazar), `reviewer` (faz sonunda taze göz) |
| `hooks/` | Kartı bağlama ekleyen ve korunan dosyalara yazmayı reddeden hook'lar |
| `scripts/ns.py`, `bin/ns` | Durum aracı |
| `templates/mode1/` | Çalışan iskelet; mimarisi `.nightshift/arch/` içinde |
| `templates/mode2/` | Mode 1'in üstüne binen fark; `overlay.json` tabanı ve çıkarılanları söyler |
| `templates/mode2-onprem/` | Mode 2'nin üstüne binen müşteri kurulumu |
| `templates/mode3/` | Mode 2'nin üstüne binen kurum ayrımı |
| `templates/ozel/` | Boş mimari taslağı |
| `architecture/` | Kuralların kaynağı olan mimari belgeler |
| `tests/` | Aracın kendi testleri |
| `PLAN.md` | Tasarım kararları ve yol haritası |

## Geliştirme

```
python3 -m unittest discover tests        # aracın testleri
```

Eklentiyi kurmadan bu dizinden yüklemek için: `claude --plugin-dir /yol/nightshift`. İskeleti denemek için: `bin/ns init /tmp/deneme`, sonra o dizinde üç `check.sh`.

## Lisans

MIT. Yöntemin bir kısmı [Ponytail](https://github.com/DietrichGebert/ponytail) incelemesinden esinlenmiştir; kod alınmamıştır.
