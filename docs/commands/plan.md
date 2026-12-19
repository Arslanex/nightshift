# `nightshift plan` komut başvurusu

Bu belge fazlı planı yöneten `nightshift plan` alt komutlarını anlatır: plan kurma, faz ve görev ekleme, onay, faz geçişi. Plan, birden çok işi sırayla ve paralel yürütmek isteyen, gece ya da gözetimsiz çalıştırmayı düşünen kişiler içindir. Görevleri işe çeviren `nightshift next`, `nightshift take`, `nightshift flag` ve `nightshift digest` [nightshift.md](nightshift.md)'de anlatılır. Akışın bütününü [../execution/overnight.md](../execution/overnight.md) gösterir.

## Genel bilgiler

**Plan** bir ya da birkaç **faz**dan oluşur. Her faz bir hedefi ve görevleri olan bir paket işidir. **Görev**, tek bir işe (`W-xxxx`) dönüşecek en küçük birimdir. Plan dosyaları `.claude/plan/` altındadır; `nightshift plan` komutlarının yanında `nightshift take`, `nightshift flag` ve `nightshift archive` de oraya yazar. Elle düzenleme. Plan yokken `nightshift plan`, `nightshift next` ve `nightshift plan tasks` `nightshift: plan yok: önce nightshift plan init` der ve 1 ile çıkar.

| Yol | İçerik |
|---|---|
| `.claude/plan/index.yaml` | Faz listesi ve durumları |
| `.claude/plan/P1.yaml` | Bir fazın hedefi, çıkış akışları, onayı ve görevleri |
| `.claude/plan/backlog.yaml` | Birikim: fazsız bulgular, paket + konu başına tek madde (`nightshift flag --backlog`) |
| `.claude/plan/M.yaml` | Bakım şeridi: faz dışı küçük düzeltmeler (ilk görevle açılır) |
| `.claude/plan/archive/` | Biten fazlar ve özetleri (`P1.summary.md`: iş başına tek satır ve kapanış bölümü) |

Görev kimliği `P1-F01` biçimindedir: faz, katman kodu, sıra. Kod harfleri standardın `core.yaml` dosyasındaki `plan.codes` tablosundan gelir: `L` lib, `I` infra, `F` features, `E` interface, `W` worker, `B` bootstrap, `C` core ve config; `U` yan uygulama (`side/<alan>`); `X` karışık katmanlar. Bu tablo backend içindir; önyüz projesinde `core.yaml` `shared: S, widgets: U, templates: T, pages: G, app: A` verir.

Görev türleri: `build` (yeni kod), `test` (yalnız test), `fix` (hata düzeltme), `arch` (mimari: akış, paket ya da karar yazar; `proposed` başlar ve insan onayı ister; kapsam onaylı fazın hazırlığında eklenen kapsam içi mimari görev ise onay beklemeden alınır, aşağıda "Kapsam onayı").

Görev durumları: `todo`, `taken` (işe çevrildi), `waiting` (`nightshift flag` ile başka görevi bekliyor), `blocked`, `done`, `failed`, `dropped`, `proposed` (onay bekliyor).

Faz durumları: `planned`, `active`, `done`. Aynı anda tek faz aktif olur. Faz, bütün görevleri bitince ve her `exit` akışı biten bir görevin akışlarında geçince `done` olur.

**Bakım şeridi (`M`).** Faza girmeyen küçük düzeltmeler için kalıcı şerittir; faz değildir, durumu hep `lane`. İlk `nightshift plan add M ...` ile açılır; görev kimliği `M-I01` biçimindedir. Şerit görevi `proposed` başlar ve tek tek onaylanır (`nightshift plan approve M-I01`); şeridin toplu plan onayı yoktur. Şerit fazın bitişini, `plan advance`'i ve `archive`'i tutmaz, kendisi arşivlenmez; biten görevlerinin işleri `nightshift archive` ile arşive gider. `nightshift next` şerit görevlerini faz görevlerinden sonra sıralar ve açık şerit görevi faz geçişi önerisini gizlemez. Paket ve dosya çakışması kuralları aynıdır; şerit görevleri birbirini katman sırasıyla beklemez. `arch` görevi ve envanterde olmayan paket şeride girmez (çıkış 2): o mimari karardır, bir faza `arch` görevi olarak eklenir. Şerit görevinin kapsamı `plan edit --touch` ile genişlerse görev yeniden onay bekler. Süzgeçsiz `plan tasks` şeridin yalnız açık görevlerini gösterir.

Katman sırası: bir fazda alt katman bitmeden üst katman görevi başlamaz (`core`/`config` < `lib`/`infra` < `features` < `interface`/`worker`/`bootstrap`). Yan uygulama görevleri (`side/...`) bu sıraya girmez; sırası yalnız `--after` ile verilir.

**Çok uygulamalı depoda plan** (issue #5). Plan, `.claude/` ve iş kayıtları depo kökünde tek kalır. Kökte `arch/architecture.yaml` yoksa plan, kaynak haritası olan (frontend olmayan) **tek** uygulamanın `arch/`'ını kullanır (ör. `backend/`): katmanlar, FR'ler, akışlar ve veri modeli oradan okunur. Görev `touches` adları uygulamanın kaynak köküne göredir (`infra/store`), görevin dosyaları ise depo köküne göre yazılır (`backend/src/app/infra/store/`, `backend/arch/flows/<feature>/`). Frontend `side/frontend` görevi olarak kalır. Başka bir kaynak haritalı uygulamanın paketi `uygulama:katman/paket` ile anılır (`backend:infra/store`). Bu adres ile bare ad aynı klasöre inerse `plan check` `paket çakışması` der ve iki adresi de yolu da yazar. Kaynak haritalı birden çok uygulama varsa planın hangisini kullanacağı `arch/system.yaml`'da `apps.<ad>.plan: true` ile seçilir (yalnız biri; öbürleri `side/<alan>` görevi olur ve `--after` ile sıralanır). Seçim yoksa plan `plan uygulamayı seçemiyor: kaynak haritalı birden çok uygulama var (backend, api) …` diyerek durur. Backend ve frontend aynı planda tek sırada yürür: frontend görevi `--after` ile backend akış görevini bekler. Uygulama bildirimindeki komutlar (`tests.run`, `tests.env`) uygulama klasöründen koşar: kapı `(cd backend && …)` olarak çalışır. Sahiplikte `test: app` planlama uygulamasının, `test: app:frontend` adı verilen uygulamanın `tests.run` komutudur.

Plan, guard'a göre writer, tester, reviewer ve deployer için yalnız okunur: `(boş)`, `tasks`, `show`, `preview`, `check`. Yazan alt komutları ana oturum ya da insan çalıştırır.

### Hata biçimi

Hatalar `nightshift: <mesaj>` biçiminde stderr'e yazılır. Çıkış kodları: 0 tamam, 1 ret (faz yok, görev kapalı, plan hatalı), 2 kullanım hatası, 3 `advance` onay bekliyor, 5 `advance` birleştirme çakışması.

## Dilim

### nightshift plan slice

**Ne yapar.** `nightshift plan slice <faz> <feature>` o fazdaki feature'ın FR'lerini okur. Bir akış bu FR'lerden birini `satisfies` ediyorsa dilime girer. Karşılanmayan FR `karşılanmıyor:` satırı olur, görev açmaz.

Görevler akışa bakılarak açılır. `uses` içindeki her `infra/` ve `lib/` paketi birer görevdir. Aynı paket ikinci kez açılmaz. Dilimin akışları tek `features/<feature>` görevinde toplanır ve kayıt ile karar görevlerini `--after` ile bekler. Lib paketi yoksa ve `check` bir taneyse feature görevine `serviste: tek kontrol` yazılır; `check` birden fazlaysa `serviste: birden çok kontrol` yazılır. Aynı feature'ın iki akışında `check` varken lib yoksa onay `karar lib'de olmalı` der. `uses: lib/...` andıysa ve `arch/libs.yaml` o paketin ağacını taşımıyorsa dilim `ağaç yok` notu düşer. Giriş `GET`/`POST`/`PUT`/`PATCH`/`DELETE` ise yol `/admin` ile başlıyorsa `interface/admin`, değilse `interface/api` görevi feature'ı bekler. `webhook`, `ws`, `tool`, `event` ve `cli` kendi yüzeyini açar (`interface/webhooks`, `realtime`, `mcp`, `events`, `cli`). Giriş `job` ya da `schedule` ise `worker` görevi feature'ı bekler. Giriş `call` ise yüzey görevi açılmaz; akış feature görevinde kalır. Yüzey envanterde yoksa `yüzey envanterde yok` der. Tanınmayan giriş `giriş tanınmadı` der.

Tahta (`nightshift plan`) aktif fazda feature, FR ve akışı gösterir. Ayrıntı `nightshift plan tasks` ve `nightshift plan trace` komutlarındadır. Güvenlik ya da veri birikimi tek satırdır: `birikim: security 1`.

## Komutlar

### nightshift plan

**Ne yapar.** Argümansız çağrılınca plan tahtasını gösterir: her faz için durum, başlık, hedef, katman başına biten/toplam görev, çıkış akışı sayısı, FR'li fazda karşılanan FR sayısı (`FR 3/5`: akışı bu fazda ya da önce bitmiş görevde doğrulanan), etkin fazda veri kıyasındaki hata sayısı (`veri farkı 0`, `layout data-diff --phase`; kod kıyası olmayan projede, ör. nosql, `veri: kod kıyası yok`) ve durum sayıları. FR'ye bağlı karar varsa sonda `karar 3/5 uygulandı` satırı çıkar: bağlı bütün FR'leri karşılanmış geçerli kararlar. Kapsam onaylı faz satırı `(kapsam onaylı)` der. `arch/requirements.yaml` ya da `arch/data.yaml` commit'lenmemişse sonda `onaysız taslak` satırı çıkar: plan onayı commit'lenmiş hâle dayanır (önce commit'le, sonra onayla; faz onayı da kapsam onayı da commit'lenmemiş taslakla reddedilir). `arch/requirements.yaml` okunamıyorsa FR sayıları yerine bunu söyleyen tek satır çıkar. Arşivlenmiş faz tek satırdır. Aktif fazın altında feature, FR ve akış satırları durur; karşılanmayan FR `karşılanmıyor` der. Açık güvenlik ya da veri birikimi sonda tek satırdır (`birikim: security 1`). Faz yoksa nasıl açılacağını söyler.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift plan
```

**Örnek.**

```text
$ nightshift plan
P1   active   Kimlik — Kişi kayıt olur, girer ve çıkar
     lib, infra: 1/2 · features: 0/2 · çıkış akışı 0/2
     done 1, proposed 1, todo 1, waiting 1
P2   planned  Parola sıfırlama — Kişi unuttuğu parolayı yeniler
     görev yok
M    şerit    Bakım şeridi: 1 açık, 2 bitmiş (M-I03)
```

**Çıkış kodları.** 0. **İlgili.** [nightshift plan tasks](#nightshift-plan-tasks), [../execution/overnight.md](../execution/overnight.md).

### nightshift plan tasks

**Ne yapar.** Görevleri tek satırda listeler (kimlik, durum, tür, dokunduğu paketler, başlık, bağlı iş ve beklediği görev). Süzgeçsiz çağrılırsa aktif fazı ve bakım şeridinin açık görevlerini listeler. `--reqs` görev yerine FR listesi verir (faz verilirse yalnız o fazın): FR, faz, aktör, cümle ve onu karşılayan her akış için akışın görevi ve durumu (düşürülen görev gösterilmez); akışı olmayan FR "akış yok" der.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift plan tasks [<faz>] [--layer <katman|kod>] [--kind <tür>] [--status <durum[,durum]>] [--flow <akış>]
nightshift plan tasks [<faz>] --reqs
```

**Örnek.**

```text
$ nightshift plan tasks P1 --status done,dropped
P1-L01   done     build lib/credentials              Parola özeti kütüphanesi [W-0001]
P1-F01   dropped  build features/identity          Kimlik akışları [W-0002]
P1-I01   done     build infra/store                kullanıcı tablosuna son_giris alanı gerekiyor [W-0003]
```

**Çıkış kodları.** 0 · 1 faz yok. **İlgili.** [nightshift plan show](#nightshift-plan-show), [nightshift plan trace](#nightshift-plan-trace).

### nightshift plan trace

**Ne yapar.** Ürünün durum ağacını hesaplar (yazmaz, yeni alan istemez): özellik → FR → akış → görev, FR'ye bağlı kararlar ve faz kırılımlı özet. ✓ tahtadaki `FR x/y` ile aynı ölçüttür: FR'yi `satisfies` eden akış herhangi bir fazın bitmiş görevinde (şerit görevi FR'yi karşılamaz; faz kapısı yalnız o fazı ve öncekileri sayar). Süzgeçsiz özellik başına tek satır verir; `--phase` o fazın FR'lerini, `--open` yalnız karşılanmayan FR'leri ve uygulanmamış (eksik FR'li ya da açık) kararları ayrıntılı verir. `--phase`'de kararlar o fazın FR'lerine bağlı olanlardır (sayısı tahtadakinin alt kümesi). Bağsız kararlar burada yoktur; işlere `show --for` ile gider.

**Kim çalıştırır.** Herkes (okuma). Ana oturum "ne bitti, ne kaldı" sorusunu `--open` ile cevaplar.

**Söz dizimi.**

```bash
nightshift plan trace [--phase P<n>] [--open]
```

**Örnek.**

```text
$ nightshift plan trace --open
downloads  0/3 ✓
  FR-0003 P1  user: video indirme ister — downloads.downloads.request: P1-F02 taken
  FR-0004 P1  user: indirmenin durumunu görür — downloads.downloads.status: P1-F03 todo
  FR-0005 P2  user: indirmeyi iptal eder — akış yok
kararlar (FR'ye bağlı):
  D-0003 kuyruk: tek işçi, sırayla  0/2 FR ✓ (eksik: FR-0003, FR-0004)
özet: FR 2/5 ✓ (P1 2/4 · P2 0/1) · karar 2/3 uygulandı · akışı olmayan FR 1
```

**Çıkış kodları.** 0 (`arch/requirements.yaml` yoksa "gereksinim listesi kapalı") · 1 plan yok, faz yok ya da `arch/requirements.yaml` okunamadı. **İlgili.** [nightshift plan tasks](#nightshift-plan-tasks) (`--reqs`: düz FR listesi).

### nightshift plan preview

**Ne yapar.** Onaydan önce fazın planını tek ekranda basar, kayıt yazmaz: iş ve FR'ler, kararlar (onaylı, varsayım, açık), akışlar (giriş, dallar, görev), veri (fazın andığı varlık), modüller (paket, katman sırası, görev; lib görevinde tür ve dosya ağacı) ve duraklar (eksik akış, görev yok, `karar yok`, `karar lib'de olmalı`, lib ağacı yok ya da kusurlu, açılmayan yüzey, geri alınmaz karar, commit'lenmemiş taslak). Sonda `onay: hazır` ya da `onay: durur` der. Faz verilmezse etkin faz. Plan eksik olsa da çıkar. FR'li fazda `karar yok`, açılmayan yüzey (`interface/api`, `admin`, `worker`, `cli`, `events`, `webhooks`, `realtime`, `mcp`), `yüzey envanterde yok` ve `giriş tanınmadı` `plan approve` kapısında da durur. FR'siz fazda önizleme yüzey durağında durmaz. Gösterilen bölüm `nightshift plan review` derinliğine uyar; `--depth` yalnız bu görünümü değiştirir. Varsayılan derinlik `önemli`.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift plan preview [<faz>] [--depth hepsi|akış|önemli|doğrudan]
```

**Örnek.**

```text
$ nightshift plan preview P1 --depth hepsi
P1  Kütüphane
inceleme: hepsi
iş
  library
    FR-0001 user: kitaplığı görür
kararlar
  yok
akışlar
  library.library.browse  GET /v1/library  dallar: ok  P1-F01 todo
veri
  media: alan planlanmadı (yalnız sahiplik)
modüller
  P1-I01  infra/store
  P1-F01  features/library  after P1-I01  library.library.browse
durak
  yok
onay: hazır
```

**Çıkış kodları.** 0 · 1 plan yok, faz yok ya da etkin faz yok. **İlgili.** [nightshift plan review](#nightshift-plan-review), [nightshift plan approve](#nightshift-plan-approve), [nightshift plan check](#nightshift-plan-check).

### nightshift plan show

**Ne yapar.** Görev kartını yazar: yazarın işe başlamak için okuyacağı tek çıktı. Feature görevinde üç `bağ` satırı vardır: `akış` görevin kendi paketi, `karar` `--after` ile bağlı lib paketi (yoksa `decision` gerekçesi, o da yoksa `karar yok`), `kayıt` bağlı infra paketi (yoksa `yok`). Akışta `check` adımı varken karar `karar yok` ise `plan check` uyarır. Gerekçe `nightshift plan add --decision "serviste: <neden>"` ile yazılır. Kart; durum, paketin amacı ve yüzeyi, paketin kullandıkları, açması gereken adlar (`açmalı`: aynı fazda açık başka bir görevin akışı bu paketten bir sınıf ya da işlev çağırıyor, ya da çağrılanın parametre tipi bu paketin şeması, ve ad paket kökünün `__all__`'ında yok; kullanan paket adı yalnız kökten import eder, kapanış ad açılmadan işi kapatmaz; `yazmalı`: aynı faz akışının bu paketten çağıracağı ama paketin tanımlamadığı `Sınıf.metot`, bu görev paketin son üreticisiyse; kapanış onu ister; çağrılanın varsayılanlı ve `_` ile başlayan parametre tipleri istenmez; pakete birden çok görev dokunuyorsa henüz yazılmamış ad kullananın beklediği son göreve düşer, aralarında sıra olmayan birden çok son görev varsa adı yazan görev kendi ağacında onu tanımlı bulduğu için kapanışta açar), `--after` bağı, akışın girişi ve eksik adımları, işe bağlı kararlar (`arch/decisions.yaml` satırındaki `packages` ya da `flows` bağıyla, olduğu gibi; bağsız kararların sayısı ve `show --for writer` yolu), dosyalar, yalnız-satır-ekle kayıt dosyaları, kural ve "bitti" ölçütü satırlarını içerir. Uzun kart kısaltılır.

**Kim çalıştırır.** Herkes. Writer görevi aldıktan sonra kartı okur (`nightshift take` çıktısı `kart:` satırıyla yönlendirir).

**Söz dizimi.**

```bash
nightshift plan show <P1-F01>
```

**Örnek.**

```text
$ nightshift plan show P2-F01
P2-F01 arch  Parola sıfırlama paketi   (faz P2: Kişi unuttuğu parolayı yeniler)
durum   proposed
paket   features/passwordreset — yeni paket
akış    passwordreset.passwordreset.request: arch/flows'ta yok (önce arch görevi ya da niyeti yaz)
araç    hata kodları nightshift layout errors passwordreset; yer nightshift layout find <ad>
karar   Sıfırlama kodu: 15 dakika geçerli, tek kullanımlık  (arch/decisions.yaml, olduğu gibi)
karar   genel 3 karar: nightshift show <W-xxxx> --for writer
dosya   src/app/features/passwordreset/
dosya   arch/flows/passwordreset/
kayıt   src/app/bootstrap.py  (yalnız satır ekle)
işaret  üst klasörlerin __init__.py dosyaları (5): yoksa boş aç, varsa dokunma
kural   başka pakete dokunma; gerekirse: nightshift flag <W-xxxx> <paket|akış> "<neden>"; mimari değişiklik: kapanışta insan onayı
bitti   nightshift layout verify passwordreset.passwordreset.request tam, nightshift layout check temiz
```

(Çıktı kısaltıldı.) **Çıkış kodları.** 0 · 1 görev yok. **İlgili.** [nightshift take](nightshift.md#nightshift-take).

### nightshift plan check

**Ne yapar.** Planı denetler. `HATA` satırları faz onayını ve ilerlemeyi engeller; `uyarı` satırları bilgi verir; `onay` satırları kapanışta insan onayı isteyecek görevleri gösterir. Denetler: `arch/requirements.yaml` okunabilmesi, gereksinim hataları (`layout check`'in RQ satırları; FR anan hata o FR'nin fazında `HATA`dır, faz verilince yalnız o fazınki; FR anmayan `uyarı`) ve FR kapsamı ([arch-files.md](../arch-files.md#archrequirementsyaml)); mimari bildiriminin (`arch/architecture.yaml`) okunabilmesi (okunamazsa `plan add` de görev eklemez: katman ve dosyalar ondan gelir), çıkış akışının hiçbir görevde olmaması, taşıyıcı görevi olmayan yetim akışlar, olmayan katman ya da envanterde olmayan paket, `after` döngüsü ve olmayan/düşürülmüş `after`, çok katmana dokunan görev, tersine katman sırası, olmayan akış, aynı fazdaki başka görevin paketini kullanan akışta `after` eksikliği, girişi belirsiz akış (akışı taşıyan görev girişi de yazar; girişi henüz kodda olmayan akışta aynı fazda girişin paketine, ör. `interface/api`, dokunan ama akışı taşımayan görev varsa uyarı; `plan approve` da gösterir; girişi o yazacaksa akışı ona da bağlayan `plan edit` komutuyla: iki görev aynı akışı taşıyınca alttaki girişi üsttekine erteler), fazda 40'tan çok görev (`P1: 41 görev (> 40): fazı böl` uyarısı), lib görevi varken `arch/libs.yaml` ağacının yokluğu ya da kusuru, aynı feature'ın iki akışında `check` varken lib yoksa `karar lib'de olmalı`. Test komutu `uv run` ise kilit dosyasının (`uv.lock`, `--project` klasöründe) commit'te olmasını ister (`HATA`: yoksa kapı onu her worktree'de yazar ve tester ağacı kirli bulur; `.gitignore`'daki kilit hariç). Gece koşusunu durduracak ortam eksiği `HATA`'dır (mimari görev hariç): görevin yolu hiçbir alanda değil; alanında lint ve test yok (inceleme istemeyen sınıf, ör. belge, hariç); `test: app` yazılı ama `tests.run` yok; JavaScript kapısının bağımlılıkları kurulu değil (kökte ya da üst klasörde kurulu sayılır). Kurulumu Aşama 7 kullanıcı onayıyla yapar; kapısız alan için sonra `nightshift layout ownership --gates`. Kararlara da bakar: onay bekleyen geri dönüşü zor karar (faz onayını tutar) ve yerine geçen (`status: superseded`) kararın `packages` alanındaki paket kodda duruyor, ona dokunan açık görev yoksa temizlik görevi önerisi (uyarı).

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift plan check [<faz>]
```

**Örnek.**

```text
$ nightshift plan check P2
HATA   P2: çıkış akışı passwordreset.passwordreset.confirm hiçbir görevde yok
uyarı  P2-L01: after P2-F01 üst katmanda (katman sırası ters)
onay   P2-F01: mimari görev (akış/paket/karar yazar) — onay bekliyor: nightshift plan approve P2 (onaysız kapanışta kullanıcıya sorulur)
plan check: 1 hata, 1 uyarı
```

**Çıkış kodları.** 0 hata yok · 1 en az bir `HATA`. **İlgili.** [nightshift plan approve](#nightshift-plan-approve).

### nightshift plan init

**Ne yapar.** Planı kurar: `.claude/plan/index.yaml`, `backlog.yaml` ve `.gitattributes` içine ortak kayıt dosyaları için `merge=union` kuralları (git, iki işin eklediği satırları birleştirsin). Sonra oluşanları commit etmeni söyler. Plan zaten varsa dokunmaz.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan init
```

**Örnek.**

```text
$ nightshift plan init
.claude/plan/index.yaml
.claude/plan/backlog.yaml
.gitattributes (7 union kuralı)
commit et: ...
```

**Çıkış kodları.** 0. **İlgili.** [nightshift plan phase](#nightshift-plan-phase).

### nightshift plan phase

**Ne yapar.** Faz açar ya da var olanı günceller: başlık, hedef, çıkış akışları. `--activate` fazı aktif yapar; bunun için önceki fazın arşivlenmiş olması gerekir. Faz yalnız aktifken görev dağıtır.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan phase <P1> [--title "<başlık>"] [--goal "<hedef>"] [--exit <akış> ...] [--clear-exit] [--activate]
```

| Bayrak | Anlamı |
|---|---|
| `--title`, `--goal` | Başlık ve düz cümleyle hedef |
| `--exit` | Çıkış akışı kimliği (`<feature>.<kavram>.<ad>`). Düz cümle kabul etmez; cümle `--goal`'a yazılır. Fazın `arch/requirements.yaml`'da FR'si varsa reddedilir: çıkış FR'lerden türer ([arch-files.md](../arch-files.md#archrequirementsyaml)) |
| `--clear-exit` | Çıkış akışlarını temizler |
| `--activate` | Fazı etkin yapar |

**Örnek.**

```text
$ nightshift plan phase P1 --title "Kimlik" --goal "Kişi kayıt olur, girer ve çıkar" --exit identity.identity.register --exit identity.identity.login
P1 planned: Kimlik

$ nightshift plan phase P2 --exit "parola yenilenir"
nightshift: --exit akış kimliği alır (<feature>.<kavram>.<akış>, ör. teams.teams.create): 'parola yenilenir'. Düz cümleyle çıkış ölçütü --goal'a yazılır; akış dosyası yazılınca kimliği --exit ile ekle

$ nightshift plan phase P7
nightshift: yeni faz --title ister

$ nightshift plan phase X
nightshift: geçersiz faz kimliği: X (P1, P2 ...)
```

**Çıkış kodları.** 0 · 1 etkinleştirme engelli · 2 `--exit` akış kimliği değil, yeni fazda `--title` yok, faz kimliği geçersiz. **İlgili.** [nightshift plan advance](#nightshift-plan-advance).

### nightshift plan add

**Ne yapar.** Faza görev ekler. Kimlik katman koduna göre otomatik verilir. `--touch` görevin dokunacağı paketleri (`katman/paket` ya da `side/<alan>`) söyler. Onaylı fazda eklenen görev onaya dahil olmaz; kullanıcı onaylayana kadar başlamaz. `arch` türü `proposed` başlar. Mimari bildirimi okunamıyorsa görev eklenmez (çıkış 1): katman kodu ve dosyalar bildirimden gelir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan add <P1|M> --title "<başlık>" --touch <katman/paket> [--touch ...] [--kind build|test|fix|arch] [--flow <akış[#dal]> ...] [--after <görev> ...]
```

**Örnek.**

```text
$ nightshift plan add P1 --kind build --title "Parola özeti kütüphanesi" --touch lib/credentials
P1-L01   todo     build lib/credentials              Parola özeti kütüphanesi

$ nightshift plan add M --kind fix --title "Kayıt satırı kesilmiyor" --touch infra/store
M-I01    proposed fix   infra/store                Kayıt satırı kesilmiyor

$ nightshift plan add P2 --title x
nightshift: en az bir --touch (katman/paket) gerekli

$ nightshift plan add P2 --title x --touch nope/x
nightshift: katman yok: nope (katmanlar: core, config, infra, lib, features, interface, worker, bootstrap)

$ nightshift plan add P2 --title x --touch lib/credentials --after T99
nightshift: after: görev yok: T99

$ nightshift plan add P9 --title x --touch lib/credentials
nightshift: faz yok: P9
```

**Çıkış kodları.** 0 · 1 yalnız faz yok (`nightshift: faz yok: P9`) · 2 `--touch` yok, olmayan katman, olmayan `--after` (`after: görev yok: T99`), geçersiz `--kind`. **İlgili.** [nightshift plan edit](#nightshift-plan-edit), [nightshift plan check](#nightshift-plan-check).

### nightshift plan edit

**Ne yapar.** Görevin başlığını, akışlarını, dokunduğu paketleri ya da `after` bağını değiştirir (`--drop-flow` akış çıkarır, `--drop-after` bekleme bağını kaldırır: beklenen görev gereksizleşince onu düşürebilmek için). Görevin açık işi varsa söyler: `nightshift rescope <iş>` ile iş kaydı yeni hâline getirilir. Onaydan çıkma yalnız riskli görevde olur (görevin riski değişmişse ya da kapsamı genişlemiş ve hâlâ riskliyse); riskli olmayan görevin kapsamı genişleyince onay etkilenmez.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan edit <P1-F01> [--title "<başlık>"] [--flow <akış> ...] [--drop-flow <akış> ...] [--touch <paket> ...] [--after <görev> ...] [--drop-after <görev> ...]
```

**Örnek.**

```text
$ nightshift plan edit P1-F01 --touch infra/store
P1-F01   taken    build features/identity, infra/store Kimlik kaydı ve girişi [W-0002]
  not: görevde açık iş var: nightshift rescope W-0002 iş kaydını görevin yeni hâline getirir
  not: onaylı kapsam genişledi (+infra/store; risk C3 (sensitive)): P1-F01 onaydan çıktı; kullanıcı onaylarsa nightshift plan approve P1 --why "<sözü>" ya da kapanışta nightshift approve W-0002

$ nightshift plan edit P2-L01 --after P2-L01
nightshift: görev kendini bekleyemez
```

**Çıkış kodları.** 0 · 1 görev yok ya da kapalı · 2 geçersiz değer (olmayan katman, olmayan `--after`, görevin kendini beklemesi). **İlgili.** [nightshift rescope](nightshift.md#nightshift-rescope).

### nightshift plan approve

**Ne yapar.** İki biçimi var:

- **Faz onayı** (`P1`): planı denetler (hata varsa reddeder). FR'li fazda akış, veri ve görevler yazılmadan reddeder: her FR'yi karşılayan akış, o akışı taşıyan görev, FR'nin okuduğu ya da yazdığı varlığın `arch/data.yaml`'da durması, yüzey girişi için o yüzeyin görevi (`interface/api`, `admin`, `worker`, `cli`, `events`, `webhooks`, `realtime`, `mcp`), yüzey envanterde yoksa `yüzey envanterde yok`, tanınmayan girişte `giriş tanınmadı`, `check` adımı varken karar, aynı feature'ın iki akışında `check` varken lib yoksa `karar lib'de olmalı`, lib görevi varken `arch/libs.yaml` ağacının yokluğu ya da kusuru. FR'siz fazda da `check` adımı varken `karar yok` ise ve lib görevi varken ağaç yoksa ya da kusurluysa reddeder. Geri dönüşü zor ama kullanıcının onaylamadığı karar varsa reddeder (çıkış 3; `arch/decisions.yaml`'da `reversible: false` ile `assumption: true` ya da `status: open`; `no`/`yes`, büyük harf de tanınır; kayıt okunamıyorsa da reddeder: plan bu kararların üstüne kurulur), `proposed` görevleri `todo` yapar, onay kaydı yazar: kullanıcının sözü, onaylanan görevler, riskli görevler ve ana dal. Riskli görev, kapanışta insan onayı isteyecek olandır (`arch` türü ya da onay isteyen risk sınıfı); komut bunları tek tek yazar. Onaylı görev, kapanışta ayrıca `nightshift approve` istemez ("plan onayı"); **inceleme yine şart**. Onaydan sonra eklenen görev onay kapsamında değildir.
- **Kapsam onayı** (`P1 --scope`): fazı FR kapsamıyla bir kerede onaylar. Akışlar, veri ve görevler onaydan önce yazılmış olmalı; görevi olmayan faz onaylanmaz. Önce `--scope --preview` kullanıcıya gösterilecekleri basar, kayıt yazmaz: fazın FR'leri cümleleriyle, onay isteyen her alan kapsadığı yollarla ayrı satırda ve gece hazırlığının takası. Faz denetimi ve karar denetimi faz onayındaki gibidir; ayrıca ana kopyada çağrılır, fazın FR'si olmalı, `arch/requirements.yaml` okunabilmeli ve o dosyayla `arch/data.yaml` commit'lenmiş olmalı. Kayıt bugünkü onay alanlarına ek olarak `scope: {commit, classes}` taşır: onaylanan commit (fazın FR listesi ve planlı paketler oradan okunur, kopyalanmaz) ve kullanıcının `--class <alan>` ile açıkça onayladığı onay isteyen alanlar (sahiplik tablosundaki adıyla; türetilmez). Onaydan sonra eklenen görev şu koşulların hepsinde yeniden onay istemez: fazın kapsam dilimi onaylı commit'ten beri değişmedi: fazın FR satırları, andıkları kurallar ve okuyup yazdıkları varlıkların ve onların ref hedeflerinin `data.yaml` planı (commit'lenmemiş değişiklik de sayılır; başka fazın satırı sayılmaz); görevin akışları (hazırlıkta yazılan güncel akışlar) `satisfies` ile fazın onaylı FR'lerinden birini karşılıyor (akışsız görevi kapsam içi açık bir görev `after` ile bekliyor; akışsız `side/<alan>` görevi, ör. aynı depodaki ön yüz ekranı, kapsam içi akışlı bir görevden sonra geliyor: `--after <API görevi>`); açtığı paket onaylı commit'te ya var ya mimari bildirimde (`inventory` ya da `planned:`) (`side/<alan>` paket değil sahiplik alanıdır, bu koşula girmez); mimari görev yalnız bildirimdeki paketi açar; dokunduğu her yolun onay isteyen her alanı `--class` ile onaylandı (alansız yol kapsam dışıdır). Kapsam onayı var olan görevleri onay listesine almaz: her görev bu koşullarla değerlendirilir, kapsam dışı olan çıktıda `uyarı … kapsam dışı, onaylanmadı` diye yazılır ve yine onay ister. Görevleriyle onaylanmış fazı sonradan `--scope` ile yeniden onaylamak eski görev onaylarını kaldırır: kapsam dışı kalan eski görev (ör. akışsız düzeltme) yine onay ister. Kapsamsız `plan approve P<n>` kapsam kaydını kaldırır ve bunu söyler; ipuçları kapsamı koruyan komutu (`--scope --class …`) verir. Bu görev `take` ile başlar (mimari görev `proposed` dursa da), `advance` sıradaki fazı onun için tutmaz, kapanışta plan onayıyla kapanır (inceleme yine şart); `plan check` onu `kapsam onayı` diye, kapsam dışını nedeniyle gösterir.
- **Görev onayı** (`P1-I01`): `proposed` görevi `todo` yapar; bu onay yalnız görevi başlatır. Görev riskliyse (`arch` türü ya da onay isteyen risk sınıfı) kapanışta insan onayı yine istenir; riskli değilse sınıfı onay istemez (akış niyeti, API sözleşmesi gibi değişiklikler yine insana gider).

Onay kullanıcının sözüdür: `--why` o sözdür. Ana oturum kullanıcıdan bu söz gelmeden onaylamaz.

İki biçim de durak fazını (amacının sonunda `(durak: <tür> — <neden>)` olan faz) önceki fazlar arşivlenmeden reddeder: durak, kullanıcının sırası gelince bakacağı yerdir. Kullanıcı o fazı adıyla önceden onayladıysa etiket `nightshift plan phase P<n> --goal` ile silinir, sonra onaylanır.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan approve <P1|P1-I01> --why "<kullanıcının sözü>"
nightshift plan approve <P1> --scope [--class <alan> ...] --preview
nightshift plan approve <P1> --scope [--class <alan> ...] --why "<kullanıcının sözü>"
```

**Örnek.**

```text
$ nightshift plan approve P1 --why "planı onaylıyorum, ana dalda kal"
P1 planı onaylandı: 3 görev
  onaylı riskli görev P1-L01: risk C3 (sensitive)

$ nightshift plan approve P1-I01 --why "tabloya alan eklensin"
P1-I01 todo
  not: mimari görev (akış/paket/karar yazar); bu onay görevi başlatır, kapanışta ayrıca insan onayı ister (nightshift approve <W-xxxx>)
```

**Çıkış kodları.** 0 · 1 plan hataları, görev yok, faz bitti, önceden onaylanan durak fazı · 3 geri dönüşü zor karar onay bekliyor. **İlgili.** [nightshift close](nightshift.md#nightshift-close) (plan onayının yerine geçtiği durumlar).

### nightshift plan advance

**Ne yapar.** Biten fazı kapatır: fazın işlerinin birleşmemiş dallarını ana dala yerelde birleştirir, bütün test takımını ana dalda bir kez koşar (`tests.run`, test kökü), fazı arşivler, sıradaki fazı (onaylıysa) aktif yapar. Faz bitmemişse, birikimde karar bekleyen `security` ya da `data` maddesi varsa, testler kalıyorsa, kabul edilmemiş atlanan test varsa, sıradaki faz onaylı değilse ya da onayda hata varsa durur.

**Atlanan test.** Atlanan test hiç koşmamış testtir: veritabanı adresi yokken atlanan entegrasyon testi faz boyunca yeşil görünür ama hiçbir şeyi sınamamıştır. Bu yüzden faz çıkışında atlanan her test ya ortam kurulup koşturulur ya da kullanıcının sözüyle tek tek kabul edilir (`nightshift plan accept-skip`). Adlar pytest (`-rs` kendiliğinden eklenir), `unittest -v` ve `skip <dosya>::<test>` satırı yazan koşuculardan okunur; adı okunamayan atlamalar `?` anahtarıyla listelenir. Kabul yalnız o fazın çıkışı içindir; sonraki faz yeniden sorar. pytest anahtarı `dosya: neden` olduğundan aynı dosyada aynı nedenle atlanan bütün testleri kapsar; `?` anahtarı o fazda adı okunamayan bütün atlamaları kapsar. `tests.run` yoksa testler koşulmaz ve bu söylenir.

**Ortam kapısı.** `arch/architecture.yaml` `tests.env` tanımlıysa testler çalışan sisteme karşı koşar:

- `up` (zorunlu): servisleri kaldırır.
- `migrate`: göçler ileri, bir adım geri, yeniden ileri.
- `run`: test takımını kapının servis adresleriyle koşan komut (`{ids}` ister; yoksa `tests.run`). Adresi test komutuna bu verir; `up` ayrı kabukta koşar, ortam değişkeni geçmez. SQL projesinde `DATABASE_URL` uygulama rolünün adresidir (göçler `migrate`'te `MIGRATION_DATABASE_URL` ile): iskeletin RLS testi superuser ya da tablo sahibiyle kalkan ortamı kapıda durdurur.
- `down`: her durumda en sonda koşar (hata, süre aşımı, Ctrl+C ya da SIGTERM ile durdurulma dahil).

Komutlar projenindir; nightshift kendi başına konteyner kaldırmaz. Kapı kendi ortamını kullanmalıdır (ör. ayrı compose proje adı `-p <ad>-gate` ve ayrı port): `down` geliştirme servislerine dokunmamalı. `up` ya da `migrate` hata verirse faz arşivlenmez (çıkış 3); çıktıları git dışındaki `.claude/work/locks/env-gate-<adım>.log` dosyasına gider (arka plana bırakılan süreç kapıyı tutmaz). Her adım ayrı `gate_timeout_minutes` alır. Tanımlı değilse ve projede `deploy/scripts/dev/start-services.sh` ya da `infra/database` varsa `plan check` hata verir: plan onaylanmaz, faz geçişi durur (bu kuraldan önce kurulmuş projede ilk geçişte bir kez). Hata kalkar: `tests.env` yazılınca, onu yazacak açık görev (başlığında `tests.env`, denetlenen fazda ya da öncesinde; onaysız şerit görevi sayılmaz) planda olunca (uyarıya döner) ya da kullanıcının kararı kaydedilince (`arch/decisions.yaml` `subject: test-env:none`; varsayım ya da açık kayıt sayılmaz). `nightshift plan check --env` ortam kapısını faz çıkışı olmadan bir kez dener (up, migrate, bütün testler, down).

**Belgeler.** Faz, bir sözleşmeyi değiştirdiyse ve `source:` ile ona bağlanan bir `docs/` belgesi aynı aralıkta değişmediyse, kapanış kaydı o belgeyi listeler. İş kapanışındaki not durur. Liste fazı tutmaz.

**Kanıt örneklemi.** Kapanışta en çok üç FR seçilir (onay isteyen risk sınıfındaki görevlerin akışları önce) ve FR → akış → `ok` dalının testi (dosya:satır) olarak özete ve kapanışın sabah raporuna girer; kullanıcı testin FR'yi gerçekten sınayıp sınamadığına bakar. Kapanış kaydı kapının geçtiği commit'i de tutar.

**Etkinlik.** Kapanış, fazın değiştirdiği ve risk sınıfı onay isteyen alanlardaki fonksiyonlara mutasyon uygular (`nightshift layout mutate --since <fazın ilk işinin tabanı>`; en çok `mutation_limit` mutasyon, süre `gate_timeout_minutes` ile en çok 10 dakika). Sonuç özete ve sabah raporuna girer; yaşayan mutasyon kullanıcıya sorulur. `tests.env` varken mutasyon `down` adımından önce koşar. O sırada düşerse faz `done` olmaz ve ortam kapatılır. Ortam kapısı yokken düşen mutasyon "mutasyon koşmadı" diye yazılır ve fazı tutmaz. `mutation_limit: 0` kapatır.

**Kart onayı.** Fazda ilk kez görünen lib ve infra paketlerinden kartı onaysız olanlar kapanış kaydına yazılır; özetin kapanış bölümü ve `nightshift digest` "senden beklenen" listesi onları sınırıyla (amaç, işlemler, bağımlılık, kullanan) gösterir. Faz kapanışını tutmaz; onay `nightshift layout review <paket>` ile, kullanıcının sözüyle.

**Kararlar.** Sıradaki fazı etkinleştirmeden önce geri dönüşü zor onaysız karara bakar ([plan approve](#nightshift-plan-approve)); onaydan sonra yazılmış olsa da faz etkinleşmez (çıkış 3). Durma biçimi `taslak` iken bu ret kalkar: not rapora kalır, faz yine arşivlenir.

**Taslak.** Durma biçimi `taslak` iken faz arşivlenince sıradaki faz etkinleşmez (çıkış 3). Kullanıcı `nightshift digest` raporunu görür; sürdürmek onun sözüdür.

**Faz kapısı.** Testler geçince, birleştirmeden sonra ana dalda, her biten faz için: gereksinimlerde hata yok ([RQ](../backend/rules.md#rq-gereksinimler)), veri kıyasında açık fark yok (`nightshift layout data-diff --phase P<n>`: fazın ya da önceki fazların FR'lerinin yazdığı varlık ve alanın kodda olmaması da hatadır) ve fazın FR'lerini `satisfies` eden akışlar `nightshift layout verify`'da tam. Biri düşerse faz arşivlenmez, `active`'e döner, açık farklar faz dosyasının `gate` alanına yazılır (çıkış 3); `nightshift next` bunu "faz kapısında açık fark" diye söyler. Düzeltme: farkın satırındaki çare (ör. `nightshift layout migrate`), fazın düzeltme görevi (`nightshift plan add P<n> --kind fix …`) ya da plan değişikliği (FR'nin `phase`'i sonraki faza, `data.yaml` kararla koda eşit). Kapı ana daldaki kod (`.claude/` dışı), `arch/` ya da fazın kaydı (görevleri, durumları, çıkışı) değişmeden yeniden koşmaz: `advance` o zaman testleri koşmadan açık farkları söyler (çıkış 3), `nightshift next` "dur, kullanıcıya sor" der, `nightshift archive` farkları söyler (çıkış 3). Kapıdan sonra başka faza taşınan FR kapanış bölümünde görünür. `nightshift archive` aynı kapıyı koşar. Kapı geçince özetin kapanış bölümü yazılır ([archive](nightshift.md#nightshift-archive)).

**Birikim.** Testlerden önce birikime bakar: karar bekleyen `security` ya da `data` maddesi fazı tutar (çıkış 3), ötekiler listelenir. Ayrıntı: [nightshift plan triage](#nightshift-plan-triage).

**Kim çalıştırır.** Ana oturum ya da insan. `nightshift next` faz bitince `faz geçişi: nightshift plan advance` önerir.

**Söz dizimi.**

```bash
nightshift plan advance
```

**Örnek.**

```text
$ nightshift plan advance
faz çıkış testleri: python -m pytest -q tests -rs
nightshift: faz çıkışında 2 atlanan test var, 1 anahtar kabul edilmedi; faz arşivlenmedi. Atlanan test hiç koşmamış testtir: ortamı kur ve yeniden koş, ya da kullanıcıya göster; kabul ederse nightshift plan accept-skip P1 "<anahtar>" --why "<kullanıcının sözü>"
  tests/integration/test_db.py: DATABASE_URL yok

$ nightshift plan accept-skip P1 "tests/integration/test_db.py: DATABASE_URL yok" --why "veritabanı P2'de kurulacak"
P1: atlanan test kabul edildi: tests/integration/test_db.py: DATABASE_URL yok

$ nightshift plan advance
faz çıkış testleri: python -m pytest -q tests -rs
faz çıkış testleri geçti (2 atlanan, hepsi kabul edildi)
arşivlenen faz: P1
P2 active: Parola yenileme

$ nightshift plan advance
nightshift: P1 sürüyor; faz bitmeden geçilmez (nightshift next)
```

**Çıkış kodları.** 0 · 1 faz bitmedi · 3 birikimde karar bekleyen güvenlik ya da veri maddesi var, ortam kapısı kalkmadı ya da göçler başarısız, testler kalıyor, kabul edilmemiş atlanan test var, sıradaki faz onaylı değil ya da planda hata var (kullanıcıya sor), durma biçimi `faz` (sıradaki faz etkinleşti, döngü durur), durma biçimi `taslak` (faz arşivlendi, sıradaki faz açılmadı, döngü durur) · 5 birleştirme çakışması. **İlgili.** [nightshift next](nightshift.md#nightshift-next), [nightshift archive](nightshift.md#nightshift-archive).

### nightshift plan backlog

**Ne yapar.** Birikimde karar bekleyen maddeleri önem ve tekrar sayısına göre sıralar; `--all` plana alınan ve bırakılanları da gösterir. Satır: kimlik, önem, paket, konu anahtarı, kaç ayrı işte görüldüğü (birden çoksa işleriyle), durum, başlık. Kimliksiz eski maddeler sırayla `B<n>` alır; önemleri `?` olur, faz kapanışını tutmaz. Plan gerekmez.

**Kim çalıştırır.** Herkes (okuma). Reviewer birikime yazmadan önce aynı konunun var olup olmadığına buradan bakar.

**Söz dizimi.**

```bash
nightshift plan backlog [--all]
```

**Örnek.**

```text
$ nightshift plan backlog
B1   security infra/db  sql-params-in-logs  2 iş (W-0003, W-0007)  open — SQL parametreleri kayda yazılıyor
B2   quality  lib/text  abbrev  1 iş  open — kısaltma ortak olabilir
```

**İlgili.** [nightshift flag](nightshift.md#nightshift-flag), [nightshift plan triage](#nightshift-plan-triage).

### nightshift plan triage

**Ne yapar.** Birikim maddesine kullanıcının kararını yazar; gerekçe maddeye ve olay günlüğüne girer.

- `plan`: maddeyi onu karşılayacak, henüz yapılmamış göreve bağlar (`--task`; görevi önce `nightshift plan add` ile aç; onaylı faza eklenen görev `nightshift plan approve` ister). `--task` verilmezse bakım şeridinde maddenin paketine `fix` görevi açılır, `todo` başlar (karar kullanıcının onayıdır); aynı karar yinelenirse aynı görev kullanılır. Hedef paket envanterde yoksa ya da paket değilse görev açılmaz (çıkış 2): yeni paket bir faza `arch` görevi olarak eklenir. Şeride bağlanan `security`/`data` maddesi faz kapanışını artık tutmaz; görev şeritte bekler. Görev düşürülürse madde yeniden karar bekler.
- `defer`: şimdiki fazın sonrasına erteler; o fazın kapanışı geçer, sonraki faz kapanışı yeniden sorar.
- `drop`: bırakır.

Faz kapanışı (`nightshift plan advance` ve `nightshift archive`) karar bekleyen `security` ya da `data` maddesi varken fazı arşivlemez (çıkış 3); `ops` ve `quality` maddeleri yalnız listelenir.

Kararlı madde yeniden bulunursa tekrar sayısı artar. Yeni not daha ağır önem taşıyorsa önem yükselir. Şu durumlarda madde yeniden açılır: plana bağlandığı görev bitmiş ya da düşmüşse, ya da bırakılmış maddenin önemi yükselmişse (bulgu hâlâ var).

**Kim çalıştırır.** Ana oturum ya da insan, yalnız kullanıcı karar verdikten sonra. Alt ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift plan triage <B..> plan [--task <görev>] --why "<kullanıcının sözü>"
nightshift plan triage <B..> defer --why "<kullanıcının sözü>"
nightshift plan triage <B..> drop --why "<kullanıcının sözü>"
```

**Örnek.**

```text
$ nightshift plan add P2 --kind build --title "Göç rolü ve kayıt süzgeci" --touch infra/db
P2-I03
$ nightshift plan triage B1 plan --task P2-I03 --why "P2'de düzeltilsin"
B1   security infra/db  sql-params-in-logs  2 iş (W-0003, W-0007)  planned → P2-I03 — SQL parametreleri kayda yazılıyor

$ nightshift plan triage B4 plan --why "bakımda düzelt"
M-I02    todo     fix   infra/store                Nesne adı doğrulanmıyor
B4   quality  infra/store  object-name  1 iş  planned → M-I02 — Nesne adı doğrulanmıyor
```

**Çıkış kodları.** 0 · 1 madde ya da görev yok, görev bitmiş ya da arşivde · 2 `--task`'sız `plan` kararında hedef paket değil ya da envanterde yok. **İlgili.** [nightshift plan advance](#nightshift-plan-advance).

### nightshift plan accept-skip

**Ne yapar.** Faz çıkışında atlanan bir testi kullanıcının sözüyle kabul eder; faz dosyasına `accepted_skips` satırı ve olay günlüğüne kayıt yazar. Anahtar, `nightshift plan advance`'in listelediği satırdır (pytest'te `dosya: neden`, `unittest -v`'de `paket.modül.Sınıf.test`, `skip` satırı yazan koşucularda `dosya::test`, adı okunamayanlar için `?`).

**Kim çalıştırır.** Ana oturum ya da insan, yalnız kullanıcı kabul ettikten sonra. Alt ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift plan accept-skip <P1> "<anahtar>" --why "<kullanıcının sözü>"
```

**Çıkış kodları.** 0 · 1 faz yok ya da arşivlenmiş. **İlgili.** [nightshift plan advance](#nightshift-plan-advance).

### nightshift plan assume

**Ne yapar.** Gece, kullanıcıya sorulmadan verilen kararı (varsayım) fazın dosyasına yazar: ne seçildi, neden, hangi akış ya da görevleri etkiliyor. Konuşmada değil dosyada durduğu için bağlam sıkışsa da kaybolmaz; döngü karar vermeden önce kayıtlı varsayımlara bakar. `nightshift digest` açık varsayımları (arşivlenen fazınkiler dahil) "gece verilen kararlar" başlığıyla ve "senden beklenen" listesinde basar. Aynı metin yeniden yazılırsa yalnız yeni `--on` değerleri eklenir. `--settle` varsayımı kullanıcının kararıyla kapatır.

**Kim çalıştırır.** Ana oturum; `--settle` yalnız kullanıcının sözüyle. Alt ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift plan assume <P1> "<ne seçildi, neden>" --on <akış ya da görev> [--on ...]
nightshift plan assume <P1>                     # listeler
nightshift plan assume <P1> --settle <sıra> --why "<kullanıcının sözü>"
```

**Çıkış kodları.** 0 · 1 faz yok · 2 `--settle` sırası yok ya da `--why` eksik.

### nightshift plan review

**Ne yapar.** Onaydan önceki inceleme derinliğini plan kaydına (`index.yaml` `review`) yazar ya da gösterir. Derinlikler: `hepsi` (planın tamamı, davranış ve önemli sorular), `akış` (yalnız akışlar), `önemli` (varsayılan: geri alınmaz karar, durak ve onay), `doğrudan` (plan bitmişse soru sorulmadan onay istenir). `plan preview` bu derinliğe uyar. Onay kapısı değişmez: plan bitmeden ve geri alınmaz karar açıkken onay verilmez.

**Kim çalıştırır.** Ana oturum, kullanıcının sözüyle. Alt ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift plan review [hepsi|akış|önemli|doğrudan]
```

**Çıkış kodları.** 0 · 2 bilinmeyen derinlik.

### nightshift plan mode

**Ne yapar.** Döngünün durma biçimini plan kaydına (`index.yaml` `stop`) yazar ya da gösterir; `nightshift next` kuralı her çağrıda basar. Biçimler: `faz` (her faz geçişinden sonra durur: `plan advance` sıradaki fazı etkinleştirip çıkış 3 verir), `değişiklik` (varsayılan: büyük değişiklikte ya da geri alınmaz soruda durur), `kesintisiz` (sorun çıkan işi kenara alır, bağımsız işlerle sürer), `taslak` (onaydan sonra faz bitene kadar soru sorulmaz; çıkan soruda önerilen seçenek uygulanır ve `plan assume` ile not düşülür; faz bitince `plan advance` fazı arşivler, sıradaki fazı açmaz, çıkış 3 verir; `digest` yazılan akışları, notları ve "bunlardan değiştirmek istediğin var mı?" sorusunu basar). Onay kapısı değişmez: plan bitmeden ve geri alınmaz karar açıkken onay verilmez. Kuralın tam metni komutun çıktısındadır.

**Kim çalıştırır.** Ana oturum, kullanıcının sözüyle ("her fazda dur", "hiç durma", "soru sorma, önerinle yürü"). Alt ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift plan mode [faz|değişiklik|kesintisiz|taslak]
```

**Çıkış kodları.** 0 · 2 bilinmeyen biçim.

### nightshift plan drop

**Ne yapar.** Görevi `dropped` yapar (silmez; kayıt kalır). Bir iş görevi tutuyorsa ya da başka görev `after` ile onu bekliyorsa reddeder. Düşürülen görevin çıkış akışı artık hiçbir görevde yoksa `nightshift plan check` hata verir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan drop <P1-F02> --why "<neden>"
```

**Örnek.**

```text
$ nightshift plan drop P2-L01 --why "gerek kalmadı"
P2-L01 dropped
```

**Çıkış kodları.** 0 · 1 görevi iş tutuyor ya da başkası bekliyor. **İlgili.** [nightshift plan edit](#nightshift-plan-edit).
