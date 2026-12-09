# `crew` komut başvurusu

Bu belge `bin/crew` içindeki bütün alt komutları anlatır: iş açma, kilit, tur, engel, rapor, onay, kapanış kapıları, durum okuma ve plan yürütme komutları. Çıkış kodlarını, iş ve engel durumlarını, hangi rolün hangi komutu çalıştırabildiğini de burada bulursun. `crew`'u ilk kez kuran geliştirici de, ajanların ne yaptığını denetleyen kişi de okumalı. `crew layout`, `crew plan`, `crew discover`, `crew issue` ve `crew env` kendi belgelerindedir; burada yalnız kısa giriş ve bağlantı var.

İçindekiler: [Genel bilgiler](#genel-bilgiler) · [Bir işin yaşam döngüsü](#bir-işin-yaşam-döngüsü) · [Okuma komutları](#okuma-komutları) · [Plan yürütme](#plan-yürütme) · [Başka belgede anlatılanlar](#başka-belgede-anlatılanlar)

## Genel bilgiler

### Ne işe yarar

`crew`, birden çok ajanın aynı depoda birbirini ezmeden çalışmasını sağlayan komut satırı aracıdır. Her iş için ayrı bir **worktree** (aynı depodan ikinci bir çalışma klasörü) ve ayrı bir dal açar, işin dosyalarına kilit koyar, ajanların raporlarını kaydeder ve işi yalnız kapılar geçilince kapatır. Yalnız Python standart kütüphanesi kullanır.

```bash
crew [--version] <komut> [seçenekler]
```

```text
$ crew --version
crew 1.0.0
```

(Sürüm numarası yayın sürümüne göre değişir.)

Her alt komut `--who <ad>` kabul eder (olayı kimin yazdığı; varsayılan `CREW_WHO` ortam değişkeni, o da yoksa `main-session`). Bu değişkeni crew'un kendisi ya da hook'lar atamaz; ajanlar kimliklerini `--who` ile vermeli, vermezlerse olay `main-session` adıyla yazılır. `--who` alt komuttan sonra yazılır (`crew status --who w`); alt komuttan önce verilirse (`crew --who w status`) argparse hatası olur. Devreden komut ailelerinde (`plan`, `layout`, `discover`, `env`, `issue`) ise aile adından hemen sonra, kendi alt komutundan önce yazılır: `crew plan --who w tasks` çalışır, `crew plan tasks --who w` hata verir.

### Kayıtlar nerede

Proje kökü `CLAUDE_PROJECT_DIR` değişkeninden, yoksa çalışma klasörünün git kökünden bulunur. İş worktree'sinden çağrılsa bile kayıtlar ana checkout'taki `.claude/work/` altındadır:

| Yol | İçerik |
|---|---|
| `.claude/work/W-0001-<başlık>.yaml` | İş kaydı: durum, risk, dosyalar, kapılar, tur sayısı, dal, taban commit'i, worktree yolu |
| `.claude/work/events.jsonl` | Her olay bir satır: `created`, `status`, `report`, `approved`, `rejected`, `note`, `plan` |
| `.claude/work/locks/W-0001.lock` | İşin kilidi ve yaşam sinyali; git'e girmez (klasörde `*` yazan bir `.gitignore` var) |
| `.claude/work/archive/<yıl>.jsonl` | `crew archive` ile arşivlenen kapalı işler |
| `<proje>-wt/W-0001/` | İşin worktree'si (proje klasörünün yanında) |
| `crew/W-0001` | İşin dalı |

Kayıt dosyalarını elle düzenleme. `.claude/work/` ve `.claude/plan/` yazarı yalnız `crew` komutlarıdır; guard bunu ajanlara kapatır ([../safety.md](../safety.md)).

Bir plan görevinden (`crew take`) açılmış gerçek bir iş kaydı:

```yaml
id: W-0001
title: "P1-L01 Parola özeti kütüphanesi"
status: in_progress
owner: main-session
area: sensitive
risk: C3
files:
  - src/app/lib/passwords/
  - tests/unit/lib/passwords/
  - src/app/__init__.py
  - src/app/lib/__init__.py
  - tests/__init__.py
  - tests/unit/__init__.py
  - tests/unit/lib/__init__.py
  - src/app/bootstrap.py
  - src/app/main.py
locks: []
gates:
  - lint
  - test
requires:
  review: true
  approval: true
rounds: 0
max_rounds: 2
branch: crew/W-0001
base: 7b0a91b4b29c4b0b3f58cab0f76a4e96fcfba324
worktree: <proje>-wt/W-0001
opened: 2026-12-09T21:26:35
deadline: 2026-12-09T22:26:35
next: writer
updated: 2026-12-09T21:26:35
gate_commands:
  lint:
    - crew layout check
  test:
    - "git diff --check HEAD~1"
shared:
  - src/app/__init__.py
  - src/app/lib/__init__.py
  - tests/__init__.py
  - tests/unit/__init__.py
  - tests/unit/lib/__init__.py
  - src/app/bootstrap.py
  - src/app/main.py
task: P1-L01
```

`shared`, plan görevinin ortak kayıt dosyalarıdır (birleştirmede yalnız satır eklenebilen dosyalar). Plan dışı bir işte `shared` ve `task` yoktur; `flows` alanı `--flow` verilince eklenir. `area` alanı, `--area` verilmeden açılan plan dışı işte boş kalır (sınıf yine dosyalardan hesaplanır).

### Kimlikler

- İş: `W-0001` biçimi (`W-` ve dört rakam). Sıradaki numarayı kayıtlar, olaylar ve arşiv birlikte belirler; numara yeniden kullanılmaz.
- Plan görevi: `P1-F01` biçimi (faz, katman kodu, sıra). Ayrıntı: [plan.md](plan.md).
- Kimlik biçimi yanlışsa komut `geçersiz iş kimliği` diyerek 2 ile çıkar.

### İş durumları

İş kaydındaki `status` alanı:

| Durum | Anlamı | Nasıl girilir | Nasıl çıkılır |
|---|---|---|---|
| `in_progress` | İş açık, ajan çalışıyor, kilit canlı | `crew open`, `crew claim`, `crew round` (engelli işi de açar), `crew reject` | `crew block`, kilit düşmesi, `crew close`, `crew cancel` |
| `blocked` | İş kenara alındı; kilit ve dosyalar tutuluyor, `block` alanında durum ve soru var | `crew block`, `crew flag` | `crew claim` |
| `stalled` | Yaşam sinyali `stale_after_seconds` (varsayılan 1800 sn) boyunca gelmedi; kilit düştü | `crew status` ya da `crew next` kilidi düşmüş `in_progress` işi bulunca (`crew digest` yalnız okur, düşürmez) | `crew claim` |
| `done` | Kapı geçildi, iş kapandı | `crew close` | kapalı iş yeniden açılmaz |
| `abandoned` | Değişiklik gerekmediği için bırakıldı | `crew close --abandon` | kapalı |
| `cancelled` | İnsan iptal etti | `crew cancel` | kapalı |

Kapalı üç durum (`done`, `abandoned`, `cancelled`) son durumdur: tur, engel, rapor, onay ve ret yalnız açık işe yazılır, kapalı iş için `... kapalı (done); yeni iş aç` denir. Eski sürümlerin kayıtlarında `awaiting_human`, `awaiting_report`, `awaiting_review`, `awaiting_tests` durumları görülebilir; bu sürüm onları yazmaz, açık iş sayar.

`crew status` çıktısındaki `ONAY BEKLİYOR` bir durum değil, hesaplanmış bir satırdır: onay isteyen, `in_progress` ve tester (gerekiyorsa reviewer) raporu bağlanmış iş. Rapor `pass` ya da `fail` olsun fark etmez; satır yalnız raporun var olduğunu söyler. Onay verilmiş olsa da iş kapanana kadar satır durur.

### Engel durumları

`crew block <iş> <durum> "<soru>"` işi `blocked` yapar. Durum şu beşinden biri olmalı, yoksa komut 2 ile çıkar:

| Durum | Ne zaman | Kim cevaplar |
|---|---|---|
| `eksik-baglam` | İş için gereken bilgi (istek, kural, veri) yok | Kullanıcı |
| `yetki-yok` | İş, ajanın yetkisi dışında bir şey istiyor (iş kaydı dışına yazma, dış sistem, sır) | Kullanıcı |
| `karar-celiskisi` | İki kaynak çelişiyor ya da onaylı bir kararla uyuşmuyor | Kullanıcı |
| `dogrulama-basarisiz` | Tur sınırı ya da süre bütçesi aşıldı, kapı geçmiyor | Kullanıcı |
| `bagimlilik-bekliyor` | Başka bir görevin bitmesi bekleniyor; `crew flag` bunu kurar, elle de verilebilir | Kimse: görev bitince `crew claim` |

`crew status` ve `crew status --json` engel sayılarını ayrıca verir (`karar-celiskisi=1, eksik-baglam=1`). Engeli kullanıcı cevaplayınca `crew claim <iş>` ile iş geri alınır; tur sayacı sıfırlanır.

### Risk sınıfları ve gerekenler

Sınıflar projenin `.claude/ownership.yaml` dosyasında `risk:` altında tanımlıdır; `crew layout ownership` taslağı üretir. Varsayılan taslak:

| Sınıf | İnceleme | İnsan onayı | Not |
|---|---|---|---|
| `C0` | hayır | hayır | belge, yorum |
| `C2` | evet | hayır | uygulama kodu |
| `C3` | evet | evet | veri modeli, kimlik, yetki, para, mimari |

İşin sınıfı **dosyalarından** hesaplanır: her dosyanın düştüğü alanların en sıkısı. `--area` ve `--risk` sınıfı ancak yükseltir; düşürmek `... sınıfından düşük: sınıf düşürülemez` ile 2 döner. Hiçbir alana girmeyen dosya varsa sınıf `?` kalır ve crew onu en sıkı sayar (inceleme ve onay ister). Aynı dosya `unowned:` listesindeyse iş hiç açılmaz.

Ayarlar `.claude/ownership.yaml` kökünde:

| Anahtar | Varsayılan | Anlamı |
|---|---|---|
| `max_rounds` | 2 | İşin düzeltme turu sınırı (`crew round`) |
| `budget_minutes` | 120 | İşin süre bütçesi, dakika (`crew beat` denetler). `crew layout ownership` taslağı `60` yazar |
| `stale_after_seconds` | 1800 | Bu kadar yaşam sinyali gelmezse kilit düşer |
| `gate_timeout_minutes` | 20 | `crew gate` komut başına süre sınırı |

### Çıkış kodları

| Kod | Anlamı | Örnek |
|---|---|---|
| 0 | Tamam | |
| 1 | Ret ya da hata | kapanış eksikleri, kayıt yok, `crew scope` kapsam dışı dosya buldu, `crew unowned` sahipsiz dosya buldu, beklenmeyen hata |
| 2 | Kullanım hatası | yanlış kimlik biçimi, bilinmeyen engel durumu, `--file` yok, `--risk` düşürme, argparse hatası |
| 3 | Tur sınırı aşıldı ya da kullanıcı kararı gerekir | `crew round` 3. tur; `crew plan advance` sıradaki faz onaysız |
| 4 | Süre bütçesi aşıldı | `crew beat` |
| 5 | Çakışma | yol kesişimi, bağımlılık dalı birleşmedi |
| 124 | `crew gate` süre sınırı | komut ve alt süreçleri öldürüldü |

`crew gate` ayrıca sarmaladığı komutun kendi çıkış kodunu döner. `crew layout`, `crew env` ve diğerlerinin kodları kendi belgelerinde.

### Kim hangi komutu çalıştırabilir

Roller: **ana oturum** (kullanıcıyla konuşan Claude Code oturumu; insan da aynı komutları terminalde yazabilir), **writer**, **tester**, **reviewer**, **deployer**. Kural `scripts/guard_bash.py` içindedir: alt ajanlar yalnız izin listesindeki komutları koşar, ana oturum ve insan için kısıt yoktur (tek istisna: crew deposuna `gh` ile issue yazmak, bkz. [issue.md](issue.md)). Alt ajanlara kapalı komutta guard çıkış kodu 2 ve gerekçe verir.

| Komut | Ana oturum / insan | writer | tester | reviewer | deployer |
|---|---|---|---|---|---|
| `open`, `claim`, `rescope`, `round`, `take`, `archive` | evet | hayır | hayır | hayır | hayır |
| `approve`, `reject`, `close` | evet | hayır | hayır | hayır | hayır |
| `cancel` | yalnız insan (ajan çağırmaz) | hayır | hayır | hayır | hayır |
| `beat`, `block`, `status`, `show`, `scope`, `area`, `next`, `gate` | evet | evet | evet | evet | evet |
| `report` | evet | yalnız `--role writer` | yalnız `--role tester` | yalnız `--role reviewer` | yalnız `--role writer`, `--verdict` ve `--gate` yok |
| `flag` | evet | evet | hayır | yalnız `--backlog` ile | evet |
| `digest`, `unowned` | evet | evet | hayır | hayır | hayır |
| `layout` | hepsi | `LAYOUT_WRITER` kümesi | `LAYOUT_READ` kümesi | `LAYOUT_READ` kümesi | `LAYOUT_READ` ve `deploy` |
| `plan` | hepsi | `(boş)`, `tasks`, `show`, `check` | aynı | aynı | aynı |
| `discover` | hepsi | `(boş)`, `questions`, `group`, `files` | aynı | aynı | aynı |
| `issue` | hepsi | `draft`, `list` | aynı | aynı | aynı |
| `env` | hepsi | `keys`, `check` | aynı | aynı | hayır |

Küme içerikleri guard'daki adlarla:

- `CREW_READ` = `report beat block status show scope area next gate`.
- `CREW_WRITER_DENIED` = `open claim round approve reject close cancel take archive rescope` (writer bunların dışında kalan her `crew` komutunu çalıştırabilir).
- `LAYOUT_READ` = `check audit anchor flow flow-diff verify plan impact draft api find errors packages`; ayrıca `crew layout baseline --list` (yazmaz). `audit --write-tests` ve tester/reviewer için `draft --sync` kapalıdır.
- `LAYOUT_WRITER` = `LAYOUT_READ` + `scaffold`; `draft --sync` yalnız writer'ındır.
- Deployer: `LAYOUT_READ` + `deploy`. `deploy-init` yalnız ana oturumun.

Ayrıntılı rol açıklaması: [../agents.md](../agents.md). Guard'ın genel işleyişi: [../safety.md](../safety.md).

### Kapanış kapıları

`crew close` bir işi ancak bütün kapılar geçilince `done` yapar. Eksiklerin hepsi tek seferde, madde madde listelenir ve komut 1 ile çıkar. Kapılar sırasıyla:

| Kapı | Neyi denetler | Mesaj örneği |
|---|---|---|
| Durum | İş zaten kapalı mı, engelli mi | `iş engelli: Hangi eşik?` (engel sorusu) |
| Çalışma ağacı | Worktree'de commit'lenmemiş dosya var mı | `çalışma ağacı temiz değil (1 dosya)` |
| Commit | Dalda taban commit'inden sonra commit var mı (yazar hiçbir şey yapmadıysa `done` ve "birleşti" yanıltır) | `dalda commit yok (yazar değişiklik yapmadı); ...: crew close W-0001 --abandon --why "<neden gerekmedi>"` |
| Kapsam | Değişen her dosya iş kaydının `files` listesinde mi (düz yol kendisini ve altını, `*` içeren desen yalnız eşleşeni açar) | `iş kaydı dışında değişiklik: README.md, docs_x.md` |
| Ortak kayıt dosyaları | `shared` dosyalarda (ör. `bootstrap.py`, `main.py`) yalnız satır ekleniyor mu; var olan satır değişirse ya da silinirse birleştirme bozulur | `kayıt dosyasında yalnız ekleme yapılır: src/app/main.py (1 satır değişti/silindi, ilki: '"""Süreç girişleri: hangi yüzeyler hangi süreçte. Küçükken t')` |
| Mimari bildirimi | `arch/architecture.yaml` işin içinde silinmiş mi; `crew layout check` yeni hata veriyor mu (ilk 10 hata `mimari [kural] yol: mesaj` olarak yazılır; ertelenen akışın F8'i sayılmaz) | `mimari [D1] features/identity/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)` |
| Akışlar | İşin `--flow` ile bağlı akışları (ve işin değiştirdiği paketleri kullanan başka akışlar) niyet = kod = test mi (`crew layout verify` ile aynı denetim); işin kırmadığı, taban commit'inde de eksik olan akışlar sayılmaz | `akış identity.identity.register [dal ok] testi yazılmamış` |
| Tester raporu | Rapor var mı, `commit` değeri HEAD ile aynı mı (bayat değil), kirli ağaçta mı alınmış, işin her kapısı (`gates`) `pass` mi | `tester raporu yok`, `tester raporu bayat (rapor 9d7a543599, HEAD a3ab598d8c)`, `tester raporu kirli ağaçta alınmış (15 dosya): kapılar commit'i değil o hâli sınadı; temiz ağaçta yeniden koş`, `kapı geçmedi: test (fail)`, `kapı geçmedi: flows (raporda yok)`, `kapı geçmedi: test (raporda yok)` |
| Reviewer raporu | `requires.review` doğruysa: rapor var mı, HEAD ile aynı commit mi, hüküm `uygun` mu | `reviewer raporu yok`, `reviewer raporu bayat (rapor 9d7a543599, HEAD a3ab598d8c)`, `reviewer hükmü: düzeltilmeli` |
| İnsan onayı | `requires.approval` doğruysa: son olay HEAD commit'ine yazılmış bir `approved` olmalı | `insan onayı yok`, `insan onayı yok (son olay ret)`, `insan onayı bayat (onaydan sonra commit değişti)` |

Onayı zorunlu kılan ek durumlar: `arch/architecture.yaml` ya da `arch/decisions.yaml` değişmişse, akış niyeti değişmişse (dal, hata kodu, giriş, yeni paket; gerekçe `akış niyeti değişti: <dosya> <akış>`), akışın test bağı değişmişse (`akış testi bağı değişti: ...`), API şeması kırıcı biçimde değişmişse (`*Out`'tan alan çıkması, `*In`'e zorunlu alan eklenmesi), taban listesi (`arch/baseline.json`) büyümüşse, bir akışın testi değişmiş ya da silinmişse iş, sınıfı ne olursa olsun `insan onayı yok — gerekçe: ...` der. Yüksek riskli sınıfta (onay isteyen) akış dosyasındaki her değişiklik gerekçe olarak görünür (`akış sözleşmesi değişti: <dosya>`; değişiklik yalnız test bağlarındaysa `akış testi bağlandı: …` ya da `akış testi bağı değişti: …`, ki onaylı test görevi kendi akışı için bunu plan onayıyla kapatır); örnek gerçek çıktı:

```text
$ crew close W-0001
crew: W-0001 kapatılamaz, eksikler:
  - mimari [D1] features/identity/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
  - mimari [D2] features/identity/__init__.py: dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)
  - akış identity.identity.register [dal ok] testi yazılmamış
  - tester raporu yok
  - reviewer raporu yok
  - insan onayı yok — gerekçe: akış sözleşmesi değişti: arch/flows/identity/identity.yaml
```

Bu çıktıda işin `__init__.py`'si bozulmuş ve akış dosyasında `ok` dalının testi `eksik` yapılmıştı; mimari denetim ve akış kapısı birlikte düşer.

**Plan onayı** bazı işlerde insan onayının yerine geçer: iş bir plan görevine bağlıysa, görev onaylı fazın `risky` listesindeyse ve işin değişiklik gerekçesi yoksa (ya da görev `arch` türündeyse) kapanış `(onay: plan P1)` diye geçer. Test görevi yalnız akış testini değiştirdiyse (silmeden) de plan onayıyla kapsanır. Plan onayı **incelemenin yerine geçmez**: reviewer raporu yine şarttır. Ayrıntı: [plan.md](plan.md).

Kapı komutları işin kaydında `gate_commands` altındadır; tester onları `crew gate` ile koşar.

---

## Bir işin yaşam döngüsü

Tipik sıra: `open` → (writer: `beat`, `report`) → (tester: `gate`, `report`) → (reviewer: `report`) → gerekirse `round` → (`approve`) → `close`. Aşağıdaki çıktılar `identity` örnek projesinin kopyalarında gerçekten koşuldu; mutlak yollar `<proje>` ve `<worktree>` ile değiştirildi, uzun çıktı `…` satırıyla kesildi. Kopyada sahiplik dosyası `crew layout ownership --write` ile üretildi ve commit'lendi; örnek makinede `pytest` kurulu olmadığı için `test` kapı komutu `git diff --check HEAD~1` olarak değiştirildi (gerçek projede `python -m pytest -q tests` gibi bir komut olur). Bazı çıktılar bilerek bozulmuş bir durumda alındı (eksik rapor, kirli ağaç, kilit düşmesi); metin bunu söyler. İş numaraları örnekten örneğe değişir, çünkü örnekler ayrı kopyalarda koşuldu.

### crew open

**Ne yapar.** Yeni bir iş açar: dosyalarının sınıfını ve kapılarını hesaplar, çakışma denetler, kilidi alır, `<proje>-wt/W-xxxx` worktree'sini ve `crew/W-xxxx` dalını açar, iş kaydını yazar. Dal, `--base` verilmezse o anki `HEAD`'den açılır. Kurulu `node_modules` ana kopyadan worktree'ye bağlanır (git'e girmez).

**Kim çalıştırır.** Ana oturum ya da insan. Ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
crew open --title "<başlık>" --file <dosya|klasör> [--file ...] \
          [--area <alan>] [--risk <sınıf>] [--gate <ad> ...] [--lock <kaynak> ...] \
          [--flow <akış> ...] [--review] [--approval] [--owner <ad>] [--base <ref>] [--id W-xxxx]
```

| Bayrak | Anlamı |
|---|---|
| `--title` | Zorunlu. İş başlığı; kayıt dosya adının da kaynağı |
| `--file` | İşin dosyaları ya da klasörleri (yinelenebilir, en az bir). Depo içinde göreli olmalı; var olan klasör `/` ile biter ve altındaki her dosyayı kapsar |
| `--area` | Sahiplik alanı adı; sınıfı ancak yükseltir |
| `--risk` | Sınıf; dosyalardan hesaplanandan düşük olamaz |
| `--gate` | Kapı adı (yinelenebilir). Verilirse varsayılan listenin yerini alır; varsayılan: alanların `lint` ve `test` komutu olan kapıları |
| `--lock` | Aynı anda tek işin tutabileceği kaynak adı (alanın `locks:` listesine eklenir) |
| `--flow` | İşin teslim ettiği ya da etkilediği akış (yinelenebilir): backend `<feature>.<kavram>.<ad>`, frontend `widgets.<ad>`. `flows` kapısı eklenir; kapanışta akışın tam olması zorunlu olur |
| `--review`, `--approval` | Sınıf istemese de inceleme ya da insan onayını zorunlu kıl |
| `--owner` | Kayıttaki sahip adı (varsayılan `CREW_WHO`, o da yoksa `main-session`; `--who` değil) |
| `--base` | Worktree'nin açılacağı ref (varsayılan `HEAD`) |
| `--id` | Kimliği kendin ver (varsayılan: sıradaki numara) |

**Örnek.**

```text
$ crew open --title "Notlar belgesine giriş ekle" --file docs/notes.md
W-0001 açıldı
  worktree: <proje>-wt/W-0001
  branch: crew/W-0001
  risk: C0 (inceleme: False, onay: False)
  kapılar: -

$ crew open --title "Girişte hatalı parola sayacı" --file src/app/features/identity/ --flow identity.identity.login
W-0002 açıldı
  worktree: <proje>-wt/W-0002
  branch: crew/W-0002
  risk: C3 (inceleme: True, onay: True)
  kapılar: lint (crew layout check), test (git diff --check HEAD~1), flows
  akışlar: identity.identity.login
```

Aynı dosyaya ikinci iş açılırsa (exit 5):

```text
$ crew open --title "Çakışma 2" --file docs/notes.md
crew: yol kesişimi, iş açılmadı:
  W-0001: docs/notes.md ↔ docs/notes.md
```

Hiçbir alana girmeyen dosyada uyarı stderr'e yazılır; iş yine açılır, sınıf `?` (en sıkı) olur ve kapı gelmez:

```text
$ crew open --title "Alansız" --file Makefile
uyarı: alansız dosya, kapı yok ve sınıf bilinmiyor (.claude/ownership.yaml'a alan ekle; crew layout ownership taslak verir): Makefile
W-0003 açıldı
  worktree: <proje>-wt/W-0003
  branch: crew/W-0003
  risk: ? (inceleme: True, onay: True)
  kapılar: -
```

Kapı komutunda `{ids}` ya da `{report}` gibi doldurulmamış yer tutucu varsa uyarı verilir (tester komutu olduğu gibi koşar):

```text
$ crew open --title "Giriş" --file src/app/features/identity/
uyarı: kapı komutunda doldurulmamış yer tutucu ({ids}): tester onu olduğu gibi koşar ve ağaçta o adla dosya kalır, kapanış reddedilir. .claude/ownership.yaml'daki komuttan çıkar, sonra crew rescope W-0001
W-0001 açıldı
  worktree: <proje>-wt/W-0001
  branch: crew/W-0001
  risk: C3 (inceleme: True, onay: True)
  kapılar: lint (crew layout check), test (python -m pytest -q {ids})
```

Reddedilen çağrılar:

```text
$ crew open --title x
crew: en az bir --file gerekli

$ crew open --title y --file /etc/passwd
crew: dosya yolu depo içinde göreli olmalı: /etc/passwd

$ crew open --title y --file docs/a.md --risk C0 --flow bad
crew: geçersiz akış kimliği: bad (backend <feature>.<kavram>.<ad>, ör. identity.identity.register, identity.password.request_reset; frontend widgets.<ad>)

$ crew open --title y --file src/app/features/identity/service.py --risk C0
crew: --risk C0 dosyaların sınıfından (C3) düşük: sınıf düşürülemez

$ crew open --title t --file Makefile
crew: Makefile unowned listesinde: crew bu dosyada iş açmaz (elle yönetilir)
```

(Hepsi 2 ile çıkar; sonuncusunda `Makefile` sahiplik dosyasının `unowned:` listesine eklenmişti.)

**Çıkış kodları.** 0 açıldı · 1 `--base` ref'i yok (`git rev-parse ... başarısız`) · 2 `--file` yok, yol depo dışında, `--risk` düşük, geçersiz `--flow` ya da `--id` kimliği, dosya `unowned:` listesinde · 5 yol ya da kaynak kilidi kesişimi.

**İlgili.** [crew claim](#crew-claim), [crew close](#crew-close), [crew area](#crew-area), [../workflows/new-feature.md](../workflows/new-feature.md).

### crew claim

**Ne yapar.** Kilidi düşmüş (`stalled`) ya da kenara alınmış (`blocked`) işi devralır ve `in_progress` yapar. Çakışma yeniden denetlenir. Kenardaki iş engelli bir kullanıcı sorusuydu ise tur sayacı sıfırlanır; süre bütçesi bugünkü bütçeyle yeniden başlar (kenarda geçen saatler sayılmaz). `bagimlilik-bekliyor` engelinde beklenen görevin dalı worktree'ye birleştirilir; beklenen görev düşürüldüyse bağ kalkar.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew claim <W-xxxx> [--why "<neden>"]
```

**Örnek.** Engelli işi devralmak:

```text
$ crew block W-0004 karar-celiskisi "Kilitleme eşiği kaç deneme olsun?"
W-0004 engellendi (karar-celiskisi): Kilitleme eşiği kaç deneme olsun?

$ crew claim W-0004 --why "eşik 5"
W-0004 devralındı

$ crew claim W-0004
crew: W-0004 devralınamaz, durum: in_progress
```

Kilidi düşmüş (yaşam sinyali `stale_after_seconds` boyunca gelmemiş) işi devralmak. Ölçmek için örnekte `stale_after_seconds: 1` ayarlanmış ve iki sn beklenmişti:

```text
$ crew status
açık iş: 2
  W-0004 [stalled] kilit=yok tur=0 Kilitleme eşiği
  W-0005 [stalled] kilit=yok tur=0 Başka
KESİK W-0004: kilit düşmüş; crew claim W-0004
KESİK W-0005: kilit düşmüş; crew claim W-0005
kilit düşürüldü: W-0004
kilit düşürüldü: W-0005
engel sayıları: karar-celiskisi=1

$ crew beat W-0005
crew: W-0005 kilidi yok (düşmüş olabilir); crew claim W-0005

$ crew claim W-0005
W-0005 devralındı
```

Plan görevinin altında `bagimlilik-bekliyor` ile bekleyen işi devralmak: beklenen görev bitmeden komut reddeder, bitince beklenen görevin dalını worktree'ye birleştirir:

```text
$ crew claim W-0002
crew: W-0002 hâlâ P1-I01 görevini bekliyor (durum: taken)

$ crew claim W-0002
P1-I01 dalı birleştirildi (1 uç)
W-0002 devralındı
```

**Çıkış kodları.** 0 devralındı · 1 durum `stalled`/`blocked` değil, beklenen görev bitmedi · 5 yol kesişimi ya da kilit zaten alınmış ya da bağımlılık dalı birleşmedi.

**İlgili.** [crew block](#crew-block), [crew status](#crew-status), [crew flag](#crew-flag).

### crew rescope

**Ne yapar.** Açık işin kaydını bugünkü duruma eşitler. İki biçimi var:

- **Plan görevine bağlı iş:** kapsamı görevin bugünkü dosyalarıyla genişletir (yalnız ekler, çıkarmaz), akış kapısını görevin akışlarına uydurur, kapı komutlarını sahiplik dosyasından yeniler, sınıfı gerekirse yükseltir. Çakışma denetlenir. Görev sonradan akış ya da paket aldıysa (`crew plan edit`) iş iptal edilmeden sürer.
- **Plan dışı iş:** dosyalar aynı kalır; yalnız kapı komutları ve sınıf `ownership.yaml`'ın bugünkü hâlinden yenilenir. Dosya eklemek için işi iptal edip yeniden açmak gerekir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew rescope <W-xxxx>
```

**Örnek.** Plan görevine bağlı iş (görev sonradan `infra/store` aldı):

```text
$ crew plan edit P1-F01 --touch infra/store
P1-F01   taken    build features/identity, infra/store Kimlik kaydı ve girişi [W-0002]
  not: görevde açık iş var: crew rescope W-0002 iş kaydını görevin yeni hâline getirir
  not: onaylı kapsam genişledi (+infra/store; risk C3 (sensitive)): P1-F01 onaydan çıktı; kullanıcı onaylarsa crew plan approve P1 --why "<sözü>" ya da kapanışta crew approve W-0002

$ crew rescope W-0002
W-0002 kapsamı genişledi: src/app/infra/store/, tests/unit/infra/store/, src/app/infra/__init__.py, tests/unit/infra/__init__.py

$ crew rescope W-0002
W-0002: kapsam güncel
```

Plan dışı iş: dosyalar aynı kalır, yalnız kapılar ve sınıf yenilenir:

```text
$ crew rescope W-0002
W-0002: kapılar ve sınıf güncel (plan dışı işte kapsam değişmez; dosya eklemek için işi iptal edip yeniden aç)
```

Kapı komutu değişirse (burada `.claude/ownership.yaml`'daki `test` komutu değişti) eski tester raporu eski komutladır; `crew rescope` bunu söyler ve kapıların yeniden koşulmasını ister:

```text
$ crew rescope W-0004
W-0004 kapı komutları: lint: crew layout check; test: sleep 30
  kapıları yeniden koştur (eski tester raporu eski komutladır)
```

Olmayan iş `crew: iş kaydı yok: W-0009` ile 1 döner.

**Çıkış kodları.** 0 · 1 iş kapalı ya da yok · 5 yeni dosyalar başka işle kesişiyor.

**İlgili.** [plan.md](plan.md) (`crew plan edit`), [crew close](#crew-close).

### crew beat

**Ne yapar.** İşin kilidine yaşam sinyali yazar ve süre bütçesini denetler. Ajan her geçişte (writer → tester → reviewer) bir kez çağırır; `stale_after_seconds` boyunca sinyal gelmezse kilit düşer ve iş `stalled` olur.

**Kim çalıştırır.** Ana oturum ve dört ajan.

**Söz dizimi.**

```bash
crew beat <W-xxxx>
```

**Örnek.**

```text
$ crew beat W-0001
ok

$ crew beat W-0005
crew: W-0005 kilidi yok (düşmüş olabilir); crew claim W-0005

$ crew beat W-0004
crew: süre bütçesi aşıldı (2026-12-09T21:25:55); dur ve crew block ile bildir
```

(Üçüncü çıktıda bütçeyi aşmak için `budget_minutes: 0` verilmişti; parantez içi, bütçenin dolduğu andır.)

**Çıkış kodları.** 0 · 1 kilit yok (`crew claim` gerekir) · 4 süre bütçesi (`budget_minutes`) aşıldı: işi `crew block <iş> dogrulama-basarisiz "..."` ile kenara al.

**İlgili.** [crew block](#crew-block), [crew claim](#crew-claim).

### crew round

**Ne yapar.** Reviewer "düzeltilmeli" dediğinde (ya da tester kapısı kırmızı kaldığında) bir düzeltme turu açar: tur sayacını artırır ve durumu `in_progress` yapar. Sayaç `max_rounds` değerini aşarsa tur açmaz, `round_limit` notu yazar ve kullanıcıya sormanı ister.

**Kim çalıştırır.** Ana oturum.

**Söz dizimi.**

```bash
crew round <W-xxxx>
```

**Örnek.**

```text
$ crew round W-0002
tur 1/2

$ crew round W-0002
tur 2/2

$ crew round W-0002
crew: tur sınırı aşıldı: 2 tur yapıldı; dur ve kullanıcıya sor
```

Kapalı işte `crew: W-0003 kapalı (abandoned); yeni iş aç` der ve 1 döner.

**Çıkış kodları.** 0 · 3 tur sınırı aşıldı (kullanıcıya sor; onaylı plan döngüsünde işi `crew block <iş> dogrulama-basarisiz "..."` ile kenara al).

**İlgili.** [crew report](#crew-report), [crew block](#crew-block).

### crew block

**Ne yapar.** İşi kenara alır: durum `blocked`, `block` alanına durum, soru ve zaman yazılır. Kilit ve dosyalar tutulur; bağımsız işler sürer. Plan görevine bağlı işte görev satırı da senkronlanır.

**Kim çalıştırır.** Ana oturum ve dört ajan (ajan bir soruyla ilerleyemiyorsa yazar ve durur).

**Söz dizimi.**

```bash
crew block <W-xxxx> <eksik-baglam|yetki-yok|karar-celiskisi|dogrulama-basarisiz|bagimlilik-bekliyor> "<soru>"
```

**Örnek.**

```text
$ crew block W-0004 karar-celiskisi "Kilitleme eşiği kaç deneme olsun?"
W-0004 engellendi (karar-celiskisi): Kilitleme eşiği kaç deneme olsun?

$ crew block W-0004 bilinmeyen "x"
crew: engel durumu şunlardan biri olmalı: eksik-baglam, yetki-yok, karar-celiskisi, dogrulama-basarisiz, bagimlilik-bekliyor

$ crew status
açık iş: 1
  W-0004 [blocked] kilit=var tur=0 Kilitleme eşiği
ENGEL W-0004 (karar-celiskisi): Kilitleme eşiği kaç deneme olsun?
engel sayıları: karar-celiskisi=1
```

Soruyu kullanıcıya aynen ilet; cevap gelince `crew claim <iş>` çalıştır.

**Çıkış kodları.** 0 · 2 bilinmeyen engel durumu · 1 iş kapalı.

**İlgili.** [Engel durumları](#engel-durumları), [crew claim](#crew-claim), [crew flag](#crew-flag).

### crew report

**Ne yapar.** Bir rolün raporunu işe bağlar. Rapor, işin worktree'sindeki bir commit'e bağlanır (`--commit` verilmezse `HEAD`); kapanış raporun commit'inin güncel olmasını ister. Çıktı raporun güncel mi (`güncel`) bayat mı (`BAYAT`) olduğunu ve worktree'deki commit'lenmemiş dosya sayısını söyler.

**Kim çalıştırır.** Her rol yalnız kendi raporunu yazar: writer `--role writer`, tester `--role tester`, reviewer `--role reviewer`. Guard tek `--role` ister ve kısaltmaları (`--r`, `--ver`) reddeder. Deployer yazar rolüyle `--role writer` bağlar; `--verdict` ve `--gate` kullanamaz.

**Söz dizimi.**

```bash
crew report <W-xxxx> --role <writer|tester|reviewer> \
            [--gate <ad>=<pass|fail|skip>[:<neden>] ...] [--verdict <uygun|düzeltilmeli>] \
            [--commit <ref>] [--note "<metin>"]
```

| Bayrak | Anlamı |
|---|---|
| `--role` | Zorunlu. `writer`, `tester` ya da `reviewer` |
| `--gate` | Kapı sonucu, yinelenebilir (tester). `fail:` ve `skip:` sonrasına neden yazılır |
| `--verdict` | `uygun` ya da `düzeltilmeli`. Reviewer raporunda zorunlu |
| `--commit` | Raporun bağlandığı commit (varsayılan `HEAD`) |
| `--note` | Serbest metin; yalnız `crew show` gösterir (`crew digest` göstermez) |

**Örnek.**

```text
$ crew report W-0002 --role writer --note "eşik notu eklendi"
rapor bağlandı: writer commit c8eca7f664 (güncel), kirli dosya 1

$ crew report W-0002 --role writer --note "eşik notu eklendi"
rapor bağlandı: writer commit e92d8622ef (güncel), kirli dosya 0

$ crew report W-0002 --role tester --gate lint=pass --gate test=pass --gate flows=pass --note "kapılar geçti"
rapor bağlandı: tester commit e92d8622ef (güncel), kirli dosya 0

$ crew report W-0002 --role reviewer --verdict uygun --note "kapsam içinde"
rapor bağlandı: reviewer commit e92d8622ef (güncel), kirli dosya 0
```

İlk çağrıda writer dosyayı değiştirmiş ama commit'lememişti (`kirli dosya 1`, rapor eski commit'e bağlandı); commit'ten sonra ikinci çağrı yeni commit'e bağlandı. Rapor `HEAD` dışında bir commit'e bağlanırsa `güncel` yerine `BAYAT` yazılır:

```text
$ crew report W-0001 --role writer --commit HEAD~1
rapor bağlandı: writer commit 79bb4b799e (BAYAT), kirli dosya 1
```

Reddedilen çağrılar:

```text
$ crew report W-0002 --role tester --gate lint=ok
crew: kapı biçimi ad=pass|fail|skip[:neden]: lint=ok

$ crew report W-0002 --role reviewer
crew: reviewer raporu --verdict ister

$ crew report W-0002 --role boss
crew: rol şunlardan biri olmalı: writer, tester, reviewer

$ crew report W-0004 --role writer --commit nope
crew: commit bulunamadı: nope

$ crew report W-0099 --role writer
crew: iş kaydı yok: W-0099
```

Kırmızı bir kapıyı rapora yazmak:

```text
$ crew report W-0002 --role tester --gate lint=pass --gate test=fail:kapı-kırmızı --note "bir kapı kırmızı"
rapor bağlandı: tester commit e92d8622ef (güncel), kirli dosya 0
```

(`fail:` ve `skip:` sonrasındaki neden rapora yazılır; kapanış `kapı geçmedi: test (fail)` der.)

**Çıkış kodları.** 0 · 1 commit bulunamadı, iş yok ya da kapalı · 2 rol, hüküm ya da kapı biçimi yanlış; reviewer `--verdict` vermedi.

**İlgili.** [crew gate](#crew-gate), [crew close](#crew-close), [../agents.md](../agents.md).

### crew approve

**Ne yapar.** İşin o anki `HEAD` commit'i için insan onayı yazar. Onay commit'e bağlıdır: sonradan yeni commit gelirse onay bayatlar ve kapanış `insan onayı bayat` der.

**Kim çalıştırır.** Yalnız kullanıcının bu oturumda yazdığı sözle, ana oturum ya da insan. `--why` o sözdür. Ajanlar ve plan döngüsü kendiliğinden onay vermez.

**Söz dizimi.**

```bash
crew approve <W-xxxx> [--why "<kullanıcının sözü>"]
```

**Örnek.**

```text
$ crew approve W-0002 --why "evet, eşik 5 olsun"
onay yazıldı: W-0002 @ e92d8622ef
```

Onay kapalı işe yazılmaz: `crew: W-0003 kapalı (abandoned); yeni iş aç` (exit 1).

**Çıkış kodları.** 0 · 1 iş kapalı ya da worktree yok.

**İlgili.** [crew reject](#crew-reject), [crew close](#crew-close), [/crew:work](slash.md#crewwork).

### crew reject

**Ne yapar.** İnsan reddi yazar: iş `in_progress` olur, son onay/ret olayı `rejected` kalır; kapanış `insan onayı yok (son olay ret)` der. Ardından bulgular writer'a döner. Reddin ardından yeni `crew approve` eski reddi geçersiz kılar.

**Kim çalıştırır.** Kullanıcının sözüyle ana oturum ya da insan.

**Söz dizimi.**

```bash
crew reject <W-xxxx> --why "<neden>"
```

**Örnek.**

```text
$ crew reject W-0002 --why "eşik sabit kodlanmış, ayara taşı"
ret yazıldı: W-0002

$ crew reject W-0002
usage: crew reject [-h] [--who WHO] --why WHY id
crew reject: error: the following arguments are required: --why
```

**Çıkış kodları.** 0 · 1 iş kapalı · 2 `--why` yok.

**İlgili.** [crew approve](#crew-approve), [crew round](#crew-round).

### crew close

**Ne yapar.** Bütün [kapanış kapılarını](#kapanış-kapıları) denetler; geçerse işi `done` yapar, kilidi bırakır, plan görev satırını günceller. Geçmezse hiçbir şeyi değiştirmeden eksikleri listeler.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew close <W-xxxx> [--merge] [--remove-worktree]
crew close <W-xxxx> --abandon --why "<neden gerekmedi>"
```

| Bayrak | Anlamı |
|---|---|
| `--abandon` | Kapıları atlar, işi `abandoned` yapar. Yazar değişiklik yapmadıysa kapanış önerir. Kapalı (`done`, `abandoned`, `cancelled`) işi reddeder: `crew: W-xxxx zaten kapalı (<durum>)`, çıkış 1 |
| `--why` | Kapanış gerekçesi (kayda yazılır) |
| `--merge` | `done` ise `crew/W-xxxx` dalını ana çalışma dizininin o anki dalına yerelde `--no-ff` birleştirir. Push yok |
| `--remove-worktree` | İşin worktree'sini siler |

`--merge` davranışı: dal ana dala zaten girmişse çıktıda yine `yerelde birleşti` görünür (kayda `zaten birleşmiş` notu düşer); ana dizinde yarım kalmış bir birleştirme varsa dokunulmaz; çakışırsa birleştirme geri alınır, iş yine `done` kalır ve `merge_failed` olayı yazılır (dal durur; sabah raporu sorar). Plan onayı bir dal adı kaydettiyse yalnız o dala birleştirilir. Birleşme başarılıysa türetilen harita dosyaları (`arch/entries.yaml`, `auth.yaml`, `tests.yaml`, `runtime.yaml`, `arch/packages/`) `crew layout facts` ile yenilenir ve ayrı bir commit olur. Yenileme olmazsa çıktıya iki satırdan biri eklenir: `türetilen dosyalar yenilenmedi: ana dizinde commit'lenmemiş değişiklik var (crew layout facts elle)` (kullanıcının türetilen dosyalarda commit'lenmemiş değişikliği var, crew dokunmaz) ya da `türetilen dosyalar yenilenemedi: <son hata satırı>` (`crew layout facts` hata verdi); ikisinde de `crew layout facts` elle çalıştırılır.

**Örnek.** Eksikli kapanış (kırmızı kapı, flows kapısı raporda yok, rapor ve onay yok), sonra reviewer düzeltilmeli diyince ve insan reddedince:

```text
$ crew close W-0002
crew: W-0002 kapatılamaz, eksikler:
  - kapı geçmedi: test (fail)
  - kapı geçmedi: flows (raporda yok)
  - reviewer raporu yok
  - insan onayı yok

$ crew close W-0002
crew: W-0002 kapatılamaz, eksikler:
  - reviewer hükmü: düzeltilmeli
  - insan onayı yok

$ crew close W-0002
crew: W-0002 kapatılamaz, eksikler:
  - insan onayı yok (son olay ret)
```

Kirli ağaçta, engelli işte ve bayat raporda eksikler:

```text
$ crew close W-0001
crew: W-0001 kapatılamaz, eksikler:
  - iş engelli: Hangi eşik?
  - çalışma ağacı temiz değil (1 dosya)
  - tester raporu kirli ağaçta alınmış (1 dosya): kapılar commit'i değil o hâli sınadı; temiz ağaçta yeniden koş
  - kapı geçmedi: test (raporda yok)
  - reviewer raporu yok
  - insan onayı yok
```

Kayıt dosyasında var olan satır değişmişse (plan görevi; `src/app/main.py` ortak kayıt dosyasıdır):

```text
$ crew close W-0002
crew: W-0002 kapatılamaz, eksikler:
  - kayıt dosyasında yalnız ekleme yapılır: src/app/main.py (1 satır değişti/silindi, ilki: '"""Süreç girişleri: hangi yüzeyler hangi süreçte. Küçükken t')
  - tester raporu yok
  - reviewer raporu yok
```

Kapılar geçince:

```text
$ crew close W-0002 --merge --remove-worktree
W-0002 done; kilit bırakıldı
  yerelde birleşti: crew/W-0002 → main (push yok)
  türetilen dosyalar yenilendi ve commit'lendi: arch/packages/features.identity.yaml
```

Türetilen dosyalar zaten güncelse son satır çıkmaz:

```text
$ crew close W-0001 --merge --remove-worktree
W-0001 done; kilit bırakıldı
  yerelde birleşti: crew/W-0001 → main (push yok)
```

Plan onayıyla kapanan iş:

```text
$ crew close W-0001 --merge --remove-worktree
W-0001 done; kilit bırakıldı (onay: plan P1)
  ertelendi: giriş:identity.identity.register → P1-F01
  ertelendi: giriş:identity.identity.login → P1-F01
  ertelendi: giriş:identity.identity.logout → P1-F02
  yerelde birleşti: crew/W-0001 → main (push yok)
```

`ertelendi:` satırı, işin eksiği olan bir giriş ya da dal testinin aynı fazdaki başka bir açık görev tarafından teslim edileceğini söyler. O görev düşürülürse faz bitmiş sayılmaz.

Yazar hiçbir şey yapmadıysa:

```text
$ crew close W-0001
crew: W-0001 kapatılamaz, eksikler:
  - dalda commit yok (yazar değişiklik yapmadı); değişiklik gerekmiyorsa: crew close W-0001 --abandon --why "<neden gerekmedi>"
  - tester raporu yok

$ crew close W-0003 --abandon --why "değişiklik gerekmedi"
W-0003 abandoned; kilit bırakıldı

$ crew close W-0003
crew: W-0003 kapatılamaz, eksikler:
  - W-0003 zaten kapalı
```

Birleşmedi mesajı (iş kapanmıştır, dal duruyor):

```text
$ crew close W-0004 --merge --remove-worktree
W-0004 done; kilit bırakıldı
  birleşmedi: çakışma: CONFLICT (content): Merge conflict in src/app/features/identity/service.py (iş kapandı; dal crew/W-0004 duruyor, sabah raporunda: crew digest)
```

(Çıkış kodu yine 0'dır. Bu çıktıda aynı satırı hem iş dalı hem ana dal değiştirmişti.)

**Çıkış kodları.** 0 kapandı (birleşme başarısız olsa da 0, çünkü iş kapandı) · 1 eksik var.

**İlgili.** [Kapanış kapıları](#kapanış-kapıları), [crew approve](#crew-approve), [crew digest](#crew-digest), [crew archive](#crew-archive).

### crew cancel

**Ne yapar.** İşi iptal eder: durum `cancelled`, kilit bırakılır, gerekçe kayda yazılır. Worktree `--remove-worktree` verilmezse durur (çıktı yolunu söyler).

**Kim çalıştırır.** **Yalnız insan.** Ajanlar ve `/crew:start` döngüsü bu komutu çalıştırmaz; işi bırakmak gerekirse kullanıcıya "iptal için `crew cancel <W-xxxx> <not>` yaz" denir. Guard alt ajanlar için komutu engeller.

**Söz dizimi.**

```bash
crew cancel <W-xxxx> "<not>" [--remove-worktree]
```

**Örnek.**

```text
$ crew cancel W-0005 "vazgeçildi"
W-0005 iptal edildi; kilit bırakıldı; worktree duruyor: <proje>-wt/W-0005

$ crew cancel W-0004 "vazgeçildi" --remove-worktree
crew: W-0004 zaten kapalı (abandoned)
```

**Çıkış kodları.** 0 · 1 iş zaten kapalı.

**İlgili.** [crew close](#crew-close) (`--abandon` farkı: iş değişiklik gerektirmediği için kapanır, iptal ise vazgeçilmiştir), [crew archive](#crew-archive).

---

## Okuma komutları

### crew status

**Ne yapar.** Açık işleri, engelleri, kesik işleri ve onay bekleyenleri listeler. Çalışırken kilidi düşmüş `in_progress` işleri `stalled` yapar (`kilit düşürüldü: W-xxxx`); yani salt okuma değildir.

**Kim çalıştırır.** Ana oturum ve dört ajan.

**Söz dizimi.**

```bash
crew status [--json]
```

`--json` aşağıdaki anahtarlarla tek nesne verir: `open`, `blocked`, `stalled`, `awaiting_approval`, `dropped`, `block_counts`.

**Örnek.**

```text
$ crew status
açık iş: 2
  W-0001 [in_progress] kilit=var tur=0 Notlar belgesine giriş ekle
  W-0002 [in_progress] kilit=var tur=1 Girişte hatalı parola sayacı
ONAY BEKLİYOR W-0002: crew approve W-0002 --why "..."

$ crew status --json
{
  "open": [
    {
      "id": "W-0001",
      "title": "Notlar belgesine giriş ekle",
      "status": "in_progress",
      "rounds": 0,
      "lock": true,
      "files": [
        "docs/notes.md"
      ]
    },
    {
      "id": "W-0002",
      "title": "Girişte hatalı parola sayacı",
      "status": "in_progress",
      "rounds": 1,
      "lock": true,
      "files": [
        "src/app/features/identity/"
      ]
    }
  ],
  "blocked": [],
  "stalled": [],
  "awaiting_approval": [
    {
      "id": "W-0002",
      "title": "Girişte hatalı parola sayacı",
      "status": "in_progress",
      "rounds": 1,
      "lock": true,
      "files": [
        "src/app/features/identity/"
      ]
    }
  ],
  "dropped": [],
  "block_counts": {}
}
```

Engelli işte (`crew block` sonrası) ve kapanmış işlerin ardından:

```text
$ crew status
açık iş: 1
  W-0002 [blocked] kilit=var tur=0 P2-L01 Sıfırlama kodu
ENGEL W-0002 (eksik-baglam): Sıfırlama bağlantısı kaç dakika geçerli olsun?
engel sayıları: eksik-baglam=2

$ crew status
açık iş: 0
engel sayıları: bagimlilik-bekliyor=1
```

`ONAY BEKLİYOR` satırı, onay zaten yazılmış olsa bile iş kapanana kadar durur (komut onayın HEAD'e yazılıp yazılmadığına bakmaz; yukarıdaki ilk çıktıda `crew approve` henüz çağrılmamıştı). Kilidi düşmüş işte `KESİK` ve `kilit düşürüldü` satırları çıkar (örnek [crew claim](#crew-claim)'de). Satırlar: `ENGEL` (durum ve soru), `KESİK` (kilidi düşmüş, `crew claim` önerilir), `ONAY BEKLİYOR`, `kilit düşürüldü`, `engel sayıları` (olay kaydındaki geçmiş toplamı; iş kapansa da düşmez).

**Çıkış kodları.** 0.

**İlgili.** [/crew:work](slash.md#crewwork), [crew show](#crew-show), [crew digest](#crew-digest).

### crew show

**Ne yapar.** Tek işin özetini verir: durum, risk, tur, taban commit'i, dal, worktree, dosyalar, akışlar, kapı komutları, açık engel ve her rolün son raporu. Hiçbir şeyi değiştirmez; arşivdeki iş için kayıt olmadığından `arşivde` der.

**Kim çalıştırır.** Ana oturum ve dört ajan. Writer, tester ve reviewer görev mesajına ek olarak işin gerçeğini buradan okur.

**Söz dizimi.**

```bash
crew show <W-xxxx>
```

**Örnek.**

```text
$ crew show W-0002
W-0002 [in_progress] Girişte hatalı parola sayacı
  risk C3 (inceleme: True, onay: True)  tur 0/2
  base 5dfcd32ea42f514938de529be0da65ebd9caa20f  dal crew/W-0002
  worktree <proje>-wt/W-0002
  dosyalar:
    src/app/features/identity/
  akışlar:
    identity.identity.login
  kapı lint: crew gate W-0002 lint  (crew layout check)
  kapı test: crew gate W-0002 test  (git diff --check HEAD~1)
  kapı flows: crew layout verify identity.identity.login --base 5dfcd32ea42f514938de529be0da65ebd9caa20f --run
```

Engelli ve rapor bağlanmış bir plan görevi işinde açık engel ve son raporlar da yazılır (dosya listesi `…` ile kesildi):

```text
$ crew show W-0002
W-0002 [blocked] P2-L01 Sıfırlama kodu
  risk C3 (inceleme: True, onay: True)  tur 0/2  görev P2-L01
  base e4b15b5646fda0abd6f1d5320ab02d72a805c97c  dal crew/W-0002
  worktree <proje>-wt/W-0002
  dosyalar:
    src/app/lib/passwords/
    tests/unit/lib/passwords/
…
  kapı lint: crew gate W-0002 lint  (crew layout check)
  kapı test: crew gate W-0002 test  (git diff --check HEAD~1)
  engel (eksik-baglam): Sıfırlama bağlantısı kaç dakika geçerli olsun?
  son writer raporu (2026-12-09T21:34:36): kod yazıldı
```

Kapalı iş de gösterilir (durum köşeli parantezde; tester/reviewer/writer son raporları dahil); arşivdeki ve olmayan iş:

```text
$ crew show W-0001
crew: W-0001 arşivde (.claude/work/archive/); kapanmış iş değiştirilemez

$ crew show W-0009
crew: iş kaydı yok: W-0009

$ crew show abc
crew: geçersiz iş kimliği: abc
```

**Çıkış kodları.** 0 · 1 kayıt yok ya da iş arşivde · 2 kimlik biçimi yanlış.

**İlgili.** [crew status](#crew-status), [crew gate](#crew-gate).

### crew gate

**Ne yapar.** İş kaydındaki kapı komutunu (`lint`, `test`) işin worktree'sinde süre sınırıyla koşar. Komut `gate_timeout_minutes` (varsayılan 20 dk) içinde bitmezse süreç grubuyla öldürülür ve kapı `süre aşıldı` ile düşer. Çıktı olduğu gibi akar. Sonuç kaydedilmez; kaydı tester `crew report --gate` ile yazar. `flows` kapısı bu komutla koşmaz (`crew layout verify <akışlar> --base <base> --run` kullan).

**Kim çalıştırır.** Tester (kapıları böyle koşar), writer ve reviewer (bir testi doğrulamak için), ana oturum. Yorumlayıcıyı ya da `pytest`'i doğrudan çağırmak yerine bunu kullan: iş kaydındaki ortamla koşar.

**Söz dizimi.**

```bash
crew gate <W-xxxx> <lint|test> [-- <komutun sonuna eklenecek argümanlar>]
```

**Örnek.**

```text
$ crew gate W-0002 lint
crew gate lint: crew layout check  (süre sınırı 20 dk)
layout: 0 hata, 0 uyarı
crew gate lint: çıkış 0, 0 sn

$ crew gate W-0002 test
crew gate test: git diff --check HEAD~1  (süre sınırı 20 dk)
crew gate test: çıkış 0, 0 sn

$ crew gate W-0002 test -- src/app/features/identity
crew gate test: git diff --check HEAD~1 src/app/features/identity  (süre sınırı 20 dk)
crew gate test: çıkış 0, 0 sn
```

`--` sonrası argümanlar kapı komutunun sonuna olduğu gibi eklenir; gerçek bir projede bu, `python -m pytest -q tests` komutuna `-- tests/unit/features/identity` gibi bir yol vermek demektir (komut satırında görünür).

Kapı kırmızıysa komutun çıktısı akar ve komutun çıkış kodu dönülür (burada `git diff --check` satır sonunda boşluk buldu):

```text
$ crew gate W-0002 test
crew gate test: git diff --check HEAD~1  (süre sınırı 20 dk)
src/app/features/identity/service.py:20: trailing whitespace.
+    # Hatalı parola sayacı eşiği: 5 deneme 
crew gate test: çıkış 2, 0 sn
```

Komutun yorumlayıcısı yoksa kabuk 127 döner:

```text
$ crew gate W-0002 test
crew gate test: python -m pytest -q tests  (süre sınırı 20 dk)
/bin/sh: python: command not found
crew gate test: çıkış 127, 0 sn
```

Süre sınırı aşılırsa süreç grubu öldürülür ve komut 124 döner (burada `gate_timeout_minutes: 0.02` ve `sleep 30` komutuyla denendi):

```text
$ crew gate W-0004 test
crew gate test: sleep 30  (süre sınırı 0.02 dk)
crew gate: test süre sınırını aştı (0.02 dk; komut ve alt süreçleri durduruldu). Rapor: --gate test=fail:süre aşıldı (0.02 dk). Sınır .claude/ownership.yaml gate_timeout_minutes
```

Reddedilen çağrılar (hepsi 1 ile çıkar):

```text
$ crew gate W-0001 test
crew: W-0001 kaydında 'test' kapı komutu yok (kapılar: -)

$ crew gate W-0002 nope
crew: W-0002 kaydında 'nope' kapı komutu yok (kapılar: lint, test)

$ crew gate W-0002 flows
crew: flows kapısı crew layout verify <akışlar> --base <base> --run ile koşulur (her dalın kendi süre sınırı var)
```

**Çıkış kodları.** Komutun çıkış kodu · 124 süre sınırı aşıldı (rapora `--gate test=fail:süre aşıldı (20 dk)` yaz) · 1 kayıtta o kapı yok, worktree yok ya da `flows` istendi.

**İlgili.** [crew report](#crew-report), [../agents.md](../agents.md).

### crew scope

**Ne yapar.** Değişen dosyaların işin `files` listesi içinde kalıp kalmadığına bakar. Kimlik verilmezse dal adından, çalışma klasörü adından ya da kaydın `branch` alanından bulunur (CI'da `GITHUB_HEAD_REF` de okunur). `.claude/work/` altı sayılmaz.

**Kim çalıştırır.** Ana oturum ve dört ajan; CI adımı olarak da kullanılır.

**Söz dizimi.**

```bash
crew scope [<W-xxxx>] [--base <ref>]
```

**Örnek.**

```text
$ crew scope W-0002
W-0002: değişen dosyaların hepsi iş kaydı kapsamında

$ crew scope W-0004
W-0004: iş kaydı dışında 2 dosya:
  README.md
  docs_x.md
```

Kapsam dışı dosyalar stderr'e yazılır. Kimlik verilmeden ana dalda çağrılırsa iş bulunamaz; geçersiz `--base` git hatasıyla 1 döner:

```text
$ crew scope
crew: 'main' dalının iş kaydı yok: crew open ile iş açın ya da kaydın `branch` alanına bu dalı yazın

$ crew scope W-0004 --base nope
crew: git diff --name-only --no-renames nope HEAD başarısız: fatal: ambiguous argument 'nope': unknown revision or path not in the working tree.
Use '--' to separate paths from revisions, like this:
'git <command> [<revision>...] -- [<file>...]'
```

İş worktree'sinden kimliksiz çağrılırsa kimlik dizin adından (`W-0004`) bulunur ve çıktı aynıdır.

**Çıkış kodları.** 0 kapsam içinde · 1 kapsam dışı dosya var, dalın iş kaydı yok ya da `--base` geçersiz · 2 kayıtta taban commit'i yok ve `--base` verilmedi.

**İlgili.** [crew close](#crew-close) (kapsam kapısı), [crew rescope](#crew-rescope).

### crew unowned

**Ne yapar.** Git'te izlenen ama hiçbir alana girmeyen ve `unowned:` listesinde de bildirilmemiş dosyaları listeler (en çok `--limit`, varsayılan 50). Dosyalar stderr'e yazılır.

**Kim çalıştırır.** Ana oturum, writer (guard'a göre); tester, reviewer ve deployer çalıştıramaz.

**Söz dizimi.**

```bash
crew unowned [--limit <n>]
```

**Örnek.**

```text
$ crew unowned
her izlenen dosya bir alanda ya da unowned listesinde

$ crew unowned
2 dosya ne alanda ne de unowned listesinde:
Makefile
notlar.txt

$ crew unowned --limit 1
2 dosya ne alanda ne de unowned listesinde:
Makefile
```

Sahipsiz dosya varsa komut 1 ile çıkar (liste stderr'e yazılır). `--limit` yalnız yazılan dosya sayısını sınırlar; başlıktaki sayı toplamdır. Çözüm: dosyayı `.claude/ownership.yaml`'da bir alana ya da `unowned:` listesine ekle ([../concepts.md](../concepts.md)).

**Çıkış kodları.** 0 · 1 sahipsiz dosya var.

**İlgili.** [crew area](#crew-area), [layout.md](layout.md) (`crew layout ownership`).

### crew area

**Ne yapar.** Verilen yolları sahiplik alanlarına, kural dosyasına ve risk sınıfına çözer; JSON basar. Var olan klasör `/` ile ele alınır, içindeki dar alanlar da hesaba girer (`crew open` ile aynı hesap). Hiçbir alana girmeyen ya da sınıfsız bir alandaki yol varsa `risk` `null` olur: etki hesaplanamaz, düşük sayma.

**Kim çalıştırır.** Ana oturum ve dört ajan. `/crew:start` işi açmadan önce çalıştırır.

**Söz dizimi.**

```bash
crew area <yol> [<yol> ...]
```

**Örnek.**

```text
$ crew area docs/notes.md src/app/features/identity/service.py
{
  "areas": {
    "docs": {
      "paths": [
        "docs/notes.md"
      ],
      "rules": ".claude/rules/project.md",
      "checks": [],
      "risk": "C0"
    },
    "sensitive": {
      "paths": [
        "src/app/features/identity/service.py"
      ],
      "rules": ".claude/rules/project.md",
      "checks": [],
      "risk": "C3"
    }
  },
  "unowned": [],
  "risk": "C3",
  "requires": {
    "review": true,
    "approval": true
  },
  "split": true
}
```

`split: true` birden çok alana düşüldüğünü söyler: yollar ayrık alt işlere bölünür, her alt iş tek alanın dosyalarını alır. Sahipsiz bir dosyada `risk` `null` olur:

```text
$ crew area Makefile
{
  "areas": {},
  "unowned": [
    "Makefile"
  ],
  "risk": null,
  "requires": {
    "review": true,
    "approval": true
  },
  "split": false
}
```

Depo dışı yol ve yolsuz çağrı 2 ile çıkar:

```text
$ crew area ../x
crew: dosya yolu depo içinde göreli olmalı: ../x

$ crew area
usage: crew area [-h] [--who WHO] paths [paths ...]
crew area: error: the following arguments are required: paths
```

**Çıkış kodları.** 0 · 2 yol depo dışında.

**İlgili.** [crew open](#crew-open), [/crew:start](slash.md#crewstart).

---

## Plan yürütme

Bu komutlar `.claude/plan/` altındaki fazlı planla çalışır; plan yoksa `plan yok: önce crew plan init` der. Planın kendisi ([crew plan](#crew-plan)) [plan.md](plan.md)'de anlatılır.

### crew next

**Ne yapar.** Etkin fazda şimdi aynı anda başlatılabilecek görevleri ve bekleyenleri listeler. Beş küme: `başlatılabilir (aynı anda)`, `devam ettirilebilir` (beklediği görev bitti: `crew claim`), `sürüyor`, `bekliyor` (nedenleriyle: katman sırası, `after`, paket meşgul, dosya çakışması, onaysız görev), `onay bekleyen öneri`. Kilidi düşmüş işleri önce `stalled` yapar. Hiçbir iş kalmadıysa ve faz bittiyse `faz geçişi: crew plan advance` önerir.

**Kim çalıştırır.** Ana oturum ve dört ajan.

**Söz dizimi.**

```bash
crew next [<faz>] [--json]
```

**Örnek.**

```text
$ crew next
başlatılabilir (aynı anda):
  P1-L01   todo     build lib/passwords              Parola özeti kütüphanesi
bekliyor:
  P1-F01   katman sırası: alt katman bitmedi (P1-L01)
  P1-F02   katman sırası: alt katman bitmedi (P1-L01); after: P1-F01
```

Görev alındıktan sonra (`crew take`) `sürüyor` kümesi görünür:

```text
$ crew next
sürüyor:
  P1-L01   taken W-0001
bekliyor:
  P1-F01   katman sırası: alt katman bitmedi (P1-L01)
  P1-F02   katman sırası: alt katman bitmedi (P1-L01); after: P1-F01
```

Alt katman bitince sıradaki görev başlatılabilir olur; aynı pakete ikinci görev, birincisi bitene kadar `aynı turda ... aynı paket` ya da `paket meşgul` nedeniyle bekler:

```text
$ crew next
başlatılabilir (aynı anda):
  P1-F01   todo     build features/identity          Kimlik kaydı ve girişi
bekliyor:
  P1-F02   after: P1-F01; aynı turda P1-F01 ile aynı paket: features/identity
```

Bir iş `crew flag` ile başka görevi bekliyorsa (`P1-I01` önerisi onaylanmamışken ve onaylandıktan sonra):

```text
$ crew next
sürüyor:
  P1-F01   waiting W-0002 → P1-I01
bekliyor:
  P1-F02   after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
onay bekleyen öneri:
  P1-I01   onay bekliyor (from P1-F01)

$ crew next
başlatılabilir (aynı anda):
  P1-I01   todo     build infra/store                kullanıcı tablosuna son_giris alanı gerekiyor
sürüyor:
  P1-F01   waiting W-0002 → P1-I01
bekliyor:
  P1-F02   katman sırası: alt katman bitmedi (P1-I01); after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
```

Beklenen görevin işi bitince:

```text
$ crew next
devam ettirilebilir (beklediği görev bitti):
  P1-F01   P1-I01 bitti: crew claim W-0002 (bağımlılık dalı birleşir), sonra writer
bekliyor:
  P1-F02   after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
```

Faz bitince, ya da faz henüz onaylanmamışken:

```text
$ crew next
dağıtılacak görev yok
faz geçişi: crew plan advance (biten: P1; sıradaki: P2 onaylı)

$ crew next
dağıtılacak görev yok
faz geçişi: crew plan advance (biten: P1; sıradaki: yok ya da onaysız, geçişten sonra dur)

$ crew next
dağıtılacak görev yok
sıradaki faz P1 onaylı değil: dur, crew digest ile rapor ver
```

(Üçüncü çıktı, ilk fazı henüz onaylanmamış bir planda alınmıştır.) Plan yoksa:

```text
$ crew next
crew: plan yok: önce crew plan init
```

`--json` her küme için `id`, `touches`, `title`, `why` alanlarını verir:

```text
$ crew next --json
{
  "ready": [
    {
      "id": "P1-L01",
      "touches": [
        "lib/passwords"
      ],
      "title": "Parola özeti kütüphanesi",
      "why": []
    }
  ],
  "resume": [],
  "waiting": [
    {
      "id": "P1-F01",
      "touches": [
        "features/identity"
      ],
      "title": "Kimlik kaydı ve girişi",
      "why": [
        "katman sırası: alt katman bitmedi (P1-L01)"
      ]
    },
    …
  ],
  "proposed": [],
  "running": []
}
```

**Çıkış kodları.** 0 · 1 plan yok.

**İlgili.** [crew take](#crew-take), [crew claim](#crew-claim), [plan.md](plan.md), [../workflows/overnight.md](../workflows/overnight.md).

### crew take

**Ne yapar.** Bir plan görevini işe çevirir: görevin dosyalarından ve sınıfından iş kaydını açar (`crew open` ile aynı hesap; `arch` türü görev onay ister), worktree'yi kurar, daha önce biten alt katman görevlerinin dallarını worktree'ye birleştirir, görevi `taken` yapar. Görev kartı: `crew plan show <görev>`.

Reddedilir: faz aktif değilse, görev `todo`/`failed` değilse, `crew next` o görevi başlatılabilir saymıyorsa (katman sırası, `after`, paket meşgul, onaydan sonra eklenmiş, birleşmemiş önceki iş). Bağımlılık dalı çakışırsa iş `abandoned` yapılır ve komut 5 döner.

**Kim çalıştırır.** Ana oturum.

**Söz dizimi.**

```bash
crew take <P1-F01>
```

**Örnek.**

```text
$ crew take P1-L01
W-0001 açıldı
  worktree: <proje>-wt/W-0001
  branch: crew/W-0001
  risk: C3 (inceleme: True, onay: True)
  kapılar: lint (crew layout check), test (git diff --check HEAD~1)
  kart: crew plan show P1-L01
```

Reddedilen çağrılar:

```text
$ crew take P1-L01
crew: P1-L01 alınamaz, durum: taken

$ crew take P1-F01
crew: P1-F01 şimdi başlatılamaz:
  katman sırası: alt katman bitmedi (P1-L01)

$ crew take P9-F01
crew: faz yok: P9

$ crew take P1-L01
crew: P1 aktif değil (durum planned): crew plan phase P1 --activate
```

(İlk üçü exit 1, 5, 1; sonuncusu faz henüz etkinleştirilmemişken, exit 1.) Başlatılan işin kaydı [Kayıtlar nerede](#kayıtlar-nerede) bölümündeki örnektir (`shared` ve `task` alanları).

**Çıkış kodları.** 0 · 1 faz aktif değil ya da görev alınamaz · 5 görev şimdi başlatılamaz ya da bağımlılık dalı birleşmedi (aynı görevi tekrar alma, `crew next`'e dön).

**İlgili.** [crew next](#crew-next), [crew open](#crew-open), [plan.md](plan.md).

### crew flag

**Ne yapar.** İş, kendi paketinin dışında bir değişikliğe ihtiyaç duyduğunda çağrılır. Hedefe göre bir öneri görevi açar ya da var olan göreve bağlanır ve işi `bagimlilik-bekliyor` ile bekletir (iş kilidini ve dosyalarını tutar, ama aynı dosyalar için kesişim sayılmaz). Öneri görevi `proposed` durumundadır: kullanıcı `crew plan approve <görev> --why ...` ile onaylayana kadar başlamaz; onaylı plan gece yürütülürken sorulmaz, iş bekler ve sabah raporuna (`crew digest`) girer. Düzeltme bitince `crew next` "devam ettirilebilir" der, `crew claim` dalı birleştirir.

Hedef biçimleri: `katman/paket` (ör. `infra/store`; üst katman hedefi reddedilir), akış kimliği (`<feature>.<kavram>.<ad>`) ya da bekleyeceğin görev (`P1-U04`; aynı pakette birden çok görev varsa). `--backlog` ile iş bekletilmez; öneri fazsız `.claude/plan/backlog.yaml`'a yazılır (reviewer'ın mimari borç bulguları böyle gelir).

**Kim çalıştırır.** Writer ve deployer (iş bekletir), reviewer (yalnız `--backlog`), ana oturum. Tester çalıştıramaz: kırmızı kapıyı raporlar. İş plan görevine bağlı değilse `crew block` kullanılır.

**Söz dizimi.**

```bash
crew flag <W-xxxx> <katman/paket|akış|görev> "<neden>" [--backlog]
```

**Örnek.**

```text
$ crew flag W-0002 infra/store "kullanıcı tablosuna son_giris alanı gerekiyor"
P1-I01 önerildi (proposed); W-0002 bekliyor.
  ana oturum: kullanıcı onaylarsa crew plan approve P1-I01 --why "<kullanıcının sözü>"; onaylı plan gece yürütülüyorsa sorma, iş bekler ve sabah raporuna (crew digest) girer

$ crew status
açık iş: 1
  W-0002 [blocked] kilit=var tur=0 P1-F01 Kimlik kaydı ve girişi
ENGEL W-0002 (bagimlilik-bekliyor): P1-I01: kullanıcı tablosuna son_giris alanı gerekiyor
engel sayıları: bagimlilik-bekliyor=1

$ crew flag W-0002 lib/passwords "ileride parola politikası eklenebilir" --backlog
birikime yazıldı: lib/passwords — ileride parola politikası eklenebilir

$ crew flag W-0002 nope "x"
crew: hedef katman/paket ya da akış olmalı: nope
```

Kullanıcı öneriyi onaylayınca görev başlatılabilir olur (`crew plan approve` [plan.md](plan.md)'de):

```text
$ crew plan approve P1-I01 --why "tabloya alan eklensin"
P1-I01 todo
  not: risk C3 (sensitive); bu onay görevi başlatır, kapanışta ayrıca insan onayı ister (crew approve <W-xxxx>)
```

**Çıkış kodları.** 0 · 1 iş plan görevine bağlı değil ya da kapalı, hedef beklenemez (karşılıklı kilit) · 2 hedef katman/paket ya da akış değil.

**İlgili.** [crew block](#crew-block), [crew claim](#crew-claim), [plan.md](plan.md).

### crew digest

**Ne yapar.** Sabah raporu: plan tablosu; belirli süredeki biten işler (birleşme durumu ve onay türüyle: `birleşti → main`, `birleşti (elle)`, `BİRLEŞMEDİ: ...`, `onay: plan P1`); kesik işler (yaşam sinyali kesilmiş); açık işler; kenara alınanlar ve soruları; devam ettirilebilir ve bekleyen görevler; onay bekleyen öneriler; sıradaki faz. Sonunda kullanıcıdan beklenen kararlar tek numaralı listede. Yalnız okur.

Süre penceresi: `--hours` verilirse o kadar saat; verilmezse son plan onayından ya da faz açılışından beri, en az 24 saat. Birleşemeyen iş (`BİRLEŞMEDİ`) çözülene kadar yeni görev alınmaz; rapor bunu `senden beklenen` listesine yazar.

**Kim çalıştırır.** Ana oturum, writer (guard'a göre); tester, reviewer ve deployer çalıştıramaz.

**Söz dizimi.**

```bash
crew digest [--hours <n>]
```

**Örnek.** Bir iş kenarda beklerken:

```text
$ crew digest
plan:
  P1   active   Kimlik — Kişi kayıt olur, girer ve çıkar
       lib, infra: 1/2 · features: 0/2 · çıkış akışı 0/2
       done 1, proposed 1, todo 1, waiting 1
  P2   planned  Parola sıfırlama — Kişi unuttuğu parolayı yeniler
       görev yok
biten işler (son plan onayından ya da 24 saatten beri):
  W-0001 P1-L01   birleşti → main; onay: plan P1  P1-L01 Parola özeti kütüphanesi
kenara alınan işler:
  W-0002 P1-F01   (bagimlilik-bekliyor): P1-I01: kullanıcı tablosuna son_giris alanı gerekiyor
bekleyen görevler:
  P1-F02   after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
onay bekleyen öneriler:
  P1-I01   kullanıcı tablosuna son_giris alanı gerekiyor (onay bekliyor (from P1-F01))
sıradaki faz: P2 Parola sıfırlama (onaylı değil)
senden beklenen:
  1. P1-I01 önerisi: kullanıcı tablosuna son_giris alanı gerekiyor — onaylarsan crew plan approve P1-I01
  2. P2 planı: gözden geçir ve onayla (crew plan check P2)
```

Faz bitmiş ama bir dal birleşememişken (iş kapanmıştır, dal durur; çözülene kadar yeni görev alınmaz):

```text
$ crew digest
plan:
  P1   done     Kimlik — Kişi kayıt olur, girer ve çıkar
       lib, infra: 3/3 · features: 1/1 · çıkış akışı 2/2
       done 4
  P2   planned  Parola sıfırlama — Kişi unuttuğu parolayı yeniler
       görev yok
biten işler (son plan onayından ya da 24 saatten beri):
  W-0001 P1-L01   birleşti → main; onay: plan P1  P1-L01 Parola özeti kütüphanesi
  W-0002 P1-F01   birleşti → main  P1-F01 Kimlik kaydı ve girişi
  W-0003 P1-I01   birleşti → main  P1-I01 kullanıcı tablosuna son_giris alanı gerekiyor
  W-0004 P1-F02   BİRLEŞMEDİ: yerel birleştirme olmadı: çakışma: CONFLICT (content): Merge conflict in src/app/features/identity/service.py  P1-F02 Çıkış akışı
sıradaki faz: P2 Parola sıfırlama (onaylı değil)
senden beklenen:
  1. W-0004 dalı crew/W-0004 birleşmedi (yerel birleştirme olmadı: çakışma: CONFLICT (content): Merge conflict in src/app/features/identity/service.py): sen birleştir ya da benden çözmemi iste; çözülene kadar yeni görev alınmaz
  2. P2 planı: gözden geçir ve onayla (crew plan check P2)
```

Plan yoksa ya da beklenen karar kalmadıysa:

```text
$ crew digest
senden beklenen: yok
```

(Plan arşive taşındıktan sonra biten faz tek satırdır: `P1   done     Kimlik  (4 görev, archive/P1.yaml)`; `--hours 1` ile pencere bir saate iner.)

**Çıkış kodları.** 0.

**İlgili.** [../workflows/overnight.md](../workflows/overnight.md), [/crew:start](slash.md#crewstart).

### crew archive

**Ne yapar.** Biten fazları `.claude/plan/archive/` altına, kapanmış iş kayıtlarını (`done`, `abandoned`, `cancelled`) `.claude/work/archive/<yıl>.jsonl` dosyasına taşır; olaylarıyla birlikte. Hiçbir şey silinmez, tam geçmiş git'tedir. Canlı bir planın görevine bağlı iş arşivlenmez. Arşivlenen işin dalı ana dala birleşmişse (ve worktree'si temizse) silinir; birleşmemiş ya da kirli worktree'li dal durur ve söylenir.

**Kim çalıştırır.** Ana oturum.

**Söz dizimi.**

```bash
crew archive [--days <n>]
```

`--days` yalnız bu kadar gün önce kapanmış işleri taşır (varsayılan 0: hepsi).

**Örnek.**

```text
$ crew archive --days 1
arşivlenen faz: -; arşivlenen iş: 0

$ crew archive
arşivlenen faz: -; arşivlenen iş: 4 (W-0001 … W-0005)
silinen dal (ana dala birleşmiş): 4
```

Plan fazı bitmişse faz da taşınır; birleşmemiş dal durur ve söylenir:

```text
$ crew archive
arşivlenen faz: P1; arşivlenen iş: 4 (W-0001 … W-0004)
silinen dal (ana dala birleşmiş): 3
duran dal (birleşmemiş ya da worktree'si kirli; elle bak): crew/W-0004
```

Arşivlenmiş iş için `crew show` `arşivde (.claude/work/archive/); kapanmış iş değiştirilemez` der.

**Çıkış kodları.** 0.

**İlgili.** [crew plan advance](plan.md#crew-plan-advance), [crew close](#crew-close).

---

## Başka belgede anlatılanlar

Bu beş komut `crew` içinden çağrılır ama kendi betiği ve belgesi vardır. Hepsi `--who` bayrağını alt komuttan sonra kabul eder (`crew plan --who x show P1`; `crew --who x plan` hata verir); argümanlar betiğe aynen geçer.

### crew layout

Mimari standardı (`arch/`) denetleyen, harita okuyan ve iskelet açan komut ailesi: `check`, `scaffold`, `anchor`, `verify`, `flow`, `audit`, `plan`, `impact`, `ownership`, `baseline`, `init`, `facts`, `packages`, `review`, `reviews`, `flow-diff`, `flows-migrate`, `deploy`, `deploy-init`, `draft`, `api`, `find`, `errors`. İş worktree'sinden çağrılırsa o ağaç denetlenir (yazarın değişiklikleri oradadır), değilse proje kökü. Hepsi [layout.md](layout.md)'de.

### crew plan

Fazlar ve görevler: `(boş)`, `tasks`, `show`, `check`, `init`, `phase`, `add`, `edit`, `approve`, `drop`, `advance`. Yürütme komutları (`crew next`, `take`, `flag`, `digest`, `archive`) bu belgede, planın yapısı [plan.md](plan.md)'de.

### crew discover

Kodu olan ama `arch/` klasörü olmayan projeyi crew'a bağlayan keşif: `run`, `root`, `questions`, `answer`, `group`, `files`, `report`, `finalize`, `clean`. Betik LLM çağırmaz; yalnız açık soruları kullanıcıya bırakır. [discover.md](discover.md).

### crew issue

crew'un kendi eksiğini, çelişkisini ya da hatasını crew deposuna taşıyan taslak, gösterim ve gönderim akışı: `draft`, `show`, `send`, `list`, `drop`. Göndermek her zaman kullanıcı onayıyla. [issue.md](issue.md).

### crew env

`.env` dosyasıyla değer görmeden çalışma: `keys`, `check`, `set`, `unset`. Değer hiçbir çıktıya girmez. [env.md](env.md).

---

Sorun giderme için [../troubleshooting.md](../troubleshooting.md), kavramlar için [../concepts.md](../concepts.md), slash komutları için [slash.md](slash.md).
