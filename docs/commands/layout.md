# `crew layout` komut başvurusu

Bu belge mimari standardı denetleyen, haritayı okuyan ve iskelet açan `crew layout` komutlarını anlatır. Kod yazan, kod inceleyen ve projeyi crew'a bağlayan herkes okuyabilir. Standardın kendisi (katmanlar, kurallar) için [../backend/overview.md](../backend/overview.md), akış ve harita kavramları için [../concepts.md](../concepts.md). Diğer `crew` komutları [crew.md](crew.md)'de.

## Genel bilgiler

`crew layout` bir projenin `arch/architecture.yaml` bildirimini ve kodunu karşılaştırır. Çıktı kısadır; ajanlar dosya taramak yerine bu komutlarla haritayı okur. Sözlük:

- **Akış (flow):** bir giriş noktasından (ör. HTTP ucu) sonuçlara giden iş. Kimlik `<feature>.<kavram>.<ad>` (ör. `identity.identity.register`). Niyeti `arch/flows/` altında, adımları kodda, testi test dosyasındadır.
- **Tam akış:** niyet = kod = test. `verify` bunu denetler.
- **Taban (baseline):** var olan projede kabul edilmiş eski ihlal listesi (`arch/baseline.json`). Yalnız küçülür.
- **Türetilmiş dosyalar:** `arch/entries.yaml`, `auth.yaml`, `tests.yaml`, `runtime.yaml`, `arch/packages/*.yaml`; koddan `crew layout facts` ile üretilir, elle yazılmaz.

Davranışlar:

- İş worktree'sinde çağrılırsa o ağaç denetlenir, değilse proje kökü.
- Önyüz (frontend) projelerinde okuma `anchor` ve `verify` ile yapılır; `check`, `facts`, `flow-diff`, `packages`, `baseline --list` ve `scaffold` da çalışır. `flow`, `plan`, `impact`, `api`, `find`, `errors` ve `audit` çalışmaz: `<komut> frontend için yok; anchor ve verify var` (`audit` için `crew layout verify kullan`) deyip 2 ile çıkar; yazan `baseline` `taban listesi yalnız backend için`, `draft`, `draft --sync` ve `reviews` da 2 ile çıkar (`draft`: `feature envanterde yok`). Widget kimlikleri `widgets.<ad>` biçimindedir.
- Standart hatası (`LayoutError`) `crew layout: <mesaj>` yazar ve **2** ile çıkar. `check` ve `verify` ise bulgu varsa **1** ile çıkar.
- Rol izinleri: okuma kümesi `check audit anchor flow flow-diff verify plan impact draft api find errors packages` (ve `baseline --list`) tüm ajanlara açıktır. `scaffold` ve `draft --sync` yalnız writer'a; `deploy` yalnız deployer'a; `audit --write-tests` ve geri kalanı (`init`, `deploy-init`, `ownership`, `baseline`, `facts`, `review`, `reviews`, `flows-migrate`) yalnız ana oturum ve insana. Ayrıntı: [crew.md](crew.md#kim-hangi-komutu-çalıştırabilir).

Aşağıdaki çıktılar `examples/projects` altındaki `identity` (backend), `downloader` (çok feature'lı backend) ve `player` (frontend) örnek projelerinin kopyalarında gerçekten koşuldu. Mutlak yollar `<proje>` ile değiştirildi, uzun çıktı `…` satırıyla kesildi; başka satıra dokunulmadı. Bazı örnekler bilerek bozulmuş bir kopyada koşuldu (ör. bir akışın testi silinmiş); metin bunu söyler.

## Denetim

### crew layout check

**Ne yapar.** Kapalı kurallar listesini bütün projeye uygular (katman içe aktarmaları, adlar, `__init__` amacı, türetilmiş dosyaların güncelliği, akış tutarlılığı, taban...). Her bulgunun kural kodu köşeli parantezdedir. Tabandaki eski hatalar sayılmaz, yalnız sayısı yazılır.

**Kim çalıştırır.** Herkes. Writer'ın `lint` kapısı budur (`crew gate W-xxxx lint`).

**Söz dizimi.**

```bash
crew layout check [--json] [--since <ref>]
```

`--json` makine okunur çıktı; `--since` yalnız o ref'ten beri değişen dosyaların bulgularını verir.

**Örnek.**

```text
$ crew layout check
layout: 0 hata, 0 uyarı

$ crew layout check
HATA   [D1] src/app/features/billing/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
uyarı  [AR] arch/packages/features.billing.yaml: türetilmiş dosya yok: crew layout facts ile üret (uyarı)
layout: 1 hata, 1 uyarı
```

Tabanlı projede son satıra tabandaki eski hata sayısı eklenir:

```text
$ crew layout check
uyarı  [AR] arch/packages/lib.mailer.yaml: türetilmiş dosya yok: crew layout facts ile üret (uyarı)
layout: 0 hata, 1 uyarı · tabanda 1 eski hata (crew layout baseline --list)
```

`--since <ref>` bulguları o ref'ten beri değişen dosyalara ayırır:

```text
$ crew layout check --since HEAD
HATA   [D1] src/app/lib/codec/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
uyarı  [AR] arch/packages/lib.mailer.yaml: türetilmiş dosya yok: crew layout facts ile üret (uyarı)
uyarı  [AR] arch/packages/lib.codec.yaml: türetilmiş dosya yok: crew layout facts ile üret (uyarı)
layout: 1 hata, 2 uyarı · tabanda 1 eski hata (crew layout baseline --list)
işin payı (--since HEAD): değişen 12 dosyada 1 hata; kalan 0 hata bu dosyaların dışında (önceden kalma)
  [D1] src/app/lib/codec/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
```

`--json` her bulguyu `[kural, yol, mesaj]` üçlüsü olarak verir (yollar kök klasöre, `src/app`'e göredir; metin çıktısındaki yollar projeye göredir):

```text
$ crew layout check --json
{
  "root": "src/app",
  "errors": [
    [
      "D1",
      "features/billing/__init__.py",
      "paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)"
    ]
  ],
  "warnings": [
    [
      "AR",
      "arch/packages/features.billing.yaml",
      "türetilmiş dosya yok: crew layout facts ile üret (uyarı)"
    ]
  ],
  "baseline": 0
}
```

**Çıkış kodları.** 0 hata yok · 1 hata var. **İlgili.** [crew layout baseline](#crew-layout-baseline), [crew layout facts](#crew-layout-facts).

### crew layout verify

**Ne yapar.** Akışların tam olup olmadığını denetler: niyet, kod adımları ve testler birbirini tutuyor mu. Kimlik ve `--base` verilmezse bütün akışlar denetlenir; çıktı yalnız eksikleri basar, `--all` her satırı da yazar. `--base <ref>` o ref'ten beri değişen paketleri kullanan akışları da ekler. `--run` testleri de koşar (projenin `tests.run` komutuyla). ("Tabanda da eksik olan akış işin hatası sayılmaz" kuralı `crew layout verify`'ın değil, `crew close`'un akış kapısının kuralıdır: [crew.md](crew.md#kapanış-kapıları).)

**Kim çalıştırır.** Herkes. Tester `flows` kapısını böyle koşar.

**Söz dizimi.**

```bash
crew layout verify [<akış> ...] [--all] [--run] [--base <ref>] [--json]
```

**Örnek.**

```text
$ crew layout verify
verify: 3/3 akış tam  (her satır: --all)

$ crew layout verify --all
✓ identity.identity.register
   ✓ şema         geçerli
   ✓ giriş        POST /v1/auth/register  interface/api/routes/identity.py:11
   ✓ servis       IdentityService.register  features/identity/service.py:14
   ✓ adımlar      2/2 kodda
   ✓ sıra         4 adım kodla aynı sırada
   ✓ dallar       her hata dalı kodda
   ✓ dal ok       test_register_ok  tests/unit/features/identity/test_service.py:19
   ✓ dal taken    test_register_email_taken  tests/unit/features/identity/test_service.py:24
…
verify: 3/3 akış tam
```

Bir dalın test bağı silinirse (burada `taken` dalındaki `test:` değeri `eksik` yapıldı) komut 1 ile çıkar ve yalnız bozuk akışı yazar:

```text
$ crew layout verify
✗ identity.identity.register
   ✗ dal taken    testi yazılmamış
verify: 2/3 akış tam  (her satır: --all)
```

Akış dosyasında yazılı ama kodda olmayan bir akışta her eksik ayrı satırdır (burada `reset` akışı yalnız akış dosyasına eklendi):

```text
$ crew layout verify identity.identity.reset
✗ identity.identity.reset
   ✗ giriş        POST /v1/auth/reset rotası yok
   ✗ servis       IdentityService.reset yok
   ✗ hata kodları ErrorCode listesinde yok: no_user
   ✗ dal ok       test_reset_ok yok
   ✗ dal none     test_reset_none yok
verify: 0/1 akış tam  (her satır: --all)
```

`--run` testleri de koşar. Makinede `tests.run` komutundaki yorumlayıcı yoksa komut 2 ile çıkar; yorumlayıcı var ama `pytest` kurulu değilse dallar `koşulamadı` sayılır (ne geçti ne kaldı):

```text
$ crew layout verify identity.identity.register --run
crew layout: test komutu çalışmıyor: 'python' bu makinede yok. arch/architecture.yaml içindeki tests.run satırını düzelt (öneri: "python3 -m pytest -q {ids}")

$ crew layout verify identity.identity.register --run
? identity.identity.register
   ? dal ok       test_register_ok  tests/unit/features/identity/test_service.py:19  koşulamadı: No module named pytest
   ? dal taken    test_register_email_taken  tests/unit/features/identity/test_service.py:24  koşulamadı: No module named pytest
verify: 0/1 akış tam; 1 akışın testi koşulamadı  (her satır: --all)
test komutu test koşamadı: No module named pytest. Kod değil komut ya da ortam (yorumlayıcı, bağımlılık): arch/architecture.yaml tests.run satırını kapının test komutuyla aynı yorumlayıcıya getir; bu dallar ne geçti ne kaldı.
```

(Çıkış kodu 1.)

Testler veritabanı ya da kuyruk gibi bir servise bağlanamadığı için koşamazsa da dallar ne geçti ne kaldı sayılır ve `ortam hazır değil: testler bağlanamadı ...` ipucu yazılır (kod: `scripts/layout.py`; bu çalışmada koşulmadı). Olmayan akış kimliği 2 ile çıkar:

```text
$ crew layout verify nope.x.y
crew layout: akış yok: nope.x.y; arch/flows/<feature>/<kavram>.yaml yaz
```

Önyüzde (`player` örnek projesi) her widget için çağrı, uç, hata metni, hâl ve olay satırları gelir:

```text
$ crew layout verify
verify: 3/3 widget tam

$ crew layout verify --all
✓ add-download
   ✓ çağrı request            POST /v1/downloads api.ts’te
   ✓ çağrı status             GET /v1/downloads/{} api.ts’te
   ✓ çağrı cancel             POST /v1/downloads/{}/cancel api.ts’te
   ✓ uç request               POST /v1/downloads → downloads.downloads.request
   ✓ request:invalid_url      metin labels.ts → invalid_url
   ✓ request:invalid_url      widgets/add-download/View.test.tsx › YouTube olmayan adreste uyarır
   ✓ request:invalid_url      test kodu üretiyor ve metni denetliyor
…
verify: 3/3 widget tam
```

**Çıkış kodları.** 0 hepsi tam · 1 eksik ya da engelli akış var · 2 test komutu çalışmıyor ya da verilen akış kimliği yok (`akış yok: …`). **İlgili.** [crew layout flow](#crew-layout-flow), [crew layout audit](#crew-layout-audit).

### crew layout audit

**Ne yapar.** Projenin sağlık tablosunu verir: yapı, kapsam, niyet=kod, test bağı, tam akış, açıklama, paket kartları, gözden geçirme. `--details` bağlanabilir testleri ve sıradaki işi de yazar. `--write-tests` var olan bir dal testi (adı akışın dalına uyan) bulunca akış dosyasına test bağını yazar.

**Kim çalıştırır.** Herkes okuma için. `--write-tests` yalnız ana oturum ya da insan (dosya yazar).

**Söz dizimi.**

```bash
crew layout audit [<paket|feature>] [--details] [--write-tests]
```

**Örnek.**

```text
$ crew layout audit
harita denetimi (script; kod ve testlerden ölçülür)
  yapı        0 hata, 0 uyarı
  kapsam      3/3 giriş bir akışta
  niyet=kod   3/3 akış kodla aynı (%100)
  test bağı   6/6 dal bir teste bağlı (%100)
  tam         3/3 akış eksiksiz: kodla aynı, her dalın testi var (%100; verify ile aynı sayı); testlerin geçtiğini verify --run söyler
  açıklama    0/3 akışın insan dilinde özeti ve her adımının cümlesi var (%0; yazmak: /crew:describe <özellik>)
  kartlar     3 paket: 0 onaylı, 3 bekliyor, 0 bayat
  gözden geçirme 0/3 akış kullanıcıyla bakıldı: henüz yok
```

Çok feature'lı projede (`downloader`) tablonun sonuna feature başına bir satır eklenir:

```text
$ crew layout audit
…
  gözden geçirme 0/7 akış kullanıcıyla bakıldı: henüz yok
  özellik     akış  kodla aynı  tam  dal  bağlı  bağlanabilir  testsiz
    downloads           4           4    4   12     12             0        0
    library             3           3    3    4      4             0        0
```

Bir paket ya da feature adı verilirse yalnız onun payı sayılır (`yapı` ve `kartlar` satırları daralır). Olmayan ad 2 ile çıkar:

```text
$ crew layout audit identity
…
  kartlar     1 paket: 0 onaylı, 1 bekliyor, 0 bayat
  gözden geçirme 0/3 akış kullanıcıyla bakıldı: henüz yok

$ crew layout audit nope
crew layout: audit: feature envanterde yok: nope
```

Bir dalın testi var ama akış dosyasına bağlanmamışsa (burada `taken` dalının `test:` değeri `eksik`) `--details` bağlanabilir testi ve sıradaki işi yazar; `--write-tests` bağı akış dosyasına yazar:

```text
$ crew layout audit --details
harita denetimi (script; kod ve testlerden ölçülür)
  yapı        0 hata, 1 uyarı  (AR 1)
  kapsam      3/3 giriş bir akışta
  niyet=kod   3/3 akış kodla aynı (%100)
  test bağı   5/6 dal bir teste bağlı (%83)
  tam         2/3 akış eksiksiz: kodla aynı, her dalın testi var (%67; verify ile aynı sayı); testlerin geçtiğini verify --run söyler
  açıklama    0/3 akışın insan dilinde özeti ve her adımının cümlesi var (%0; yazmak: /crew:describe <özellik>)
              bağsız 1 dal: 1 dalı sınayan test var (bağlanmamış), 0 dalda birden çok aday, 0 dal gerçekten testsiz
  kartlar     3 paket: 0 onaylı, 3 bekliyor, 0 bayat
  gözden geçirme 0/3 akış kullanıcıyla bakıldı: henüz yok
  bağlanabilir  identity.identity.register taken: test_register_email_taken  tests/unit/features/identity/test_service.py:24
  sıradaki    crew layout audit --write-tests (1 bağı akış dosyalarına yazar; git diff ile gözden geçir)

$ crew layout audit --write-tests
yazıldı  arch/flows/identity/identity.yaml#register taken: test_register_email_taken  (tests/unit/features/identity/test_service.py:24)
audit: 1 dal testine bağlandı (kapsam: bütün proje); git diff ile gözden geçir, sonra crew layout facts
```

`--write-tests` yalnız değeri `eksik`, `TODO` ya da boş olan `test:` alanını doldurur. Dal satırında `test:` anahtarı hiç yoksa ya da dal satırı bulunamazsa `yazılamadı  ...  (dal satırı bulunamadı ya da test değeri eksik değil: elle yaz)` der ve dosyaya dokunmaz. Önyüzde `audit` yoktur: `crew layout audit` 2 ile `frontend için yok; crew layout verify kullan` der.

**Çıkış kodları.** 0 · 2 feature envanterde yok, önyüzde çağrıldı. **İlgili.** [/crew:health](slash.md#crewhealth), [crew layout reviews](#crew-layout-reviews).

### crew layout baseline

**Ne yapar.** Tabanı yeniler: var olan taban yalnız küçülür. Giderilmiş ihlali listeden çıkarır; yeni ihlal çıkarsa reddeder. Taban dosyası henüz yoksa ilk çağrı bayraksız da dosyayı mevcut ihlallerle kurar. `--accept-growth` var olan tabanı büyütür: **bu bir insan kararıdır**, ajan çalıştırmaz. `--list` tabandaki ihlalleri gösterir (`--details` ile kayıt kayıt).

**Kim çalıştırır.** Yazan biçimler ana oturum ve insan; `--list` herkes.

**Söz dizimi.**

```bash
crew layout baseline [--accept-growth]
crew layout baseline --list [--details]
```

**Örnek.**

```text
$ crew layout baseline
arch/baseline.json: 0 ihlal (önce 0)
```

Bir ihlalli (`features/billing` paketinin amacı yok) kopyada: taban ilk kez kurulur, sonra yeni bir ihlal gelince bayraksız çağrı reddedilir, `--accept-growth` kabul eder:

```text
$ crew layout baseline
arch/baseline.json: 1 ihlal (önce 0)

$ crew layout baseline
crew layout: taban listesi yalnız küçülür; 1 yeni ihlal var (önce düzelt). Büyütmek insan kararıdır: --accept-growth

$ crew layout baseline --accept-growth
arch/baseline.json: 2 ihlal (önce 1)

$ crew layout baseline --list
arch/baseline.json: 2 eski hata (check bunları saymaz; düzeldikçe liste küçülür)
  kural: D1 2
  paket:
    features/billing                 1
    lib/codec                        1
```

`--list --details` her kaydı kural, yol ve mesajla yazar:

```text
$ crew layout baseline --list --details
arch/baseline.json: 2 eski hata (check bunları saymaz; düzeldikçe liste küçülür)
  kural: D1 2
  paket:
    features/billing                 1
    lib/codec                        1
  kayıtlar:
    [D1] src/app/features/billing/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
    [D1] src/app/lib/codec/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
```

Tabansız projede `--list` `taban listesi boş` der. `--details` tek başına verilirse:

```text
$ crew layout baseline --details
crew layout: --details yalnız --list ile
```

**Çıkış kodları.** 0 · 2 `--details` yalnız `--list` ile; taban büyüyecekken `--accept-growth` yok; önyüzde yazan biçim çağrıldı (`--list` önyüzde de çalışır). **İlgili.** [crew layout check](#crew-layout-check).

## Okuma

### crew layout anchor

**Ne yapar.** Projeyi tanımak için ilk komut: paket haritası ve giriş noktaları (`girişler`). Paket verilirse o paketin kavramları, `--files` ile dosyaları da.

**Kim çalıştırır.** Herkes. `/crew:start` her işte önce bunu çalıştırır.

**Söz dizimi.**

```bash
crew layout anchor [<paket> [<kavram>]] [--files]
```

**Örnek.**

```text
$ crew layout anchor
infra/store                  Belge deposu: bağlantı, indeksler, kiracı tabanı, modeller ve depolar.  ·  ← identity
lib/passwords                Parola özeti: üret ve doğrula (I/O yok).  ·  pure · saf  ·  ← identity
features/identity            Kimlik: kayıt, giriş, çıkış.  ·  veri: users, sessions  ·  3 akış
interface/http               HTTP taşıma çekirdeği: yüzeyleri tek uygulamaya bağlar, her isteğe ortak zinciri ve hata tablosunu uygular.
interface/api                Kullanıcı API yüzeyi: tarayıcı ve frontend buradan girer (/v1).
girişler (dışarı açılan her şey):
  interface/http       çekirdek zincir: request_id · hata tablosu: 3 kod
  interface/api        /v1 zincir: (çekirdek)
      POST /v1/auth/login → identity.identity.login
      POST /v1/auth/logout → identity.identity.logout
      POST /v1/auth/register → identity.identity.register

$ crew layout anchor features/identity
features/identity  Kimlik: kayıt, giriş, çıkış.
  yüzey (2): CredentialsIn, IdentityService
  kullanan: interface/api
  kullandığı: infra/store, lib/passwords
  testler: tests/unit/features/identity
  dosyalar:
    features/identity/errors.py                          
    features/identity/schema.py                          
    features/identity/service.py                         
  akış identity.identity.register
    giriş   POST /v1/auth/register  interface/api/routes/identity.py:11
    servis  IdentityService.register  features/identity/service.py:14
    adımlar infra/store:users → lib/passwords
    ok           UserOut                      test_register_ok  tests/unit/features/identity/test_service.py:19
    taken        email_taken                  test_register_email_taken  tests/unit/features/identity/test_service.py:24
  akış identity.identity.login
    giriş   POST /v1/auth/login  interface/api/routes/identity.py:16
    servis  IdentityService.login  features/identity/service.py:20
    adımlar infra/store:users → lib/passwords → infra/store:sessions
    ok           SessionOut                   test_login_ok  tests/unit/features/identity/test_service.py:32
    bad          bad_credentials              test_login_bad_password  tests/unit/features/identity/test_service.py:38
  akış identity.identity.logout
    giriş   POST /v1/auth/logout  interface/api/routes/identity.py:21
    servis  IdentityService.logout  features/identity/service.py:27
    adımlar infra/store:sessions
    ok                                        test_logout_ok  tests/unit/features/identity/test_service.py:45
    unknown      no_session                   test_logout_unknown_token  tests/unit/features/identity/test_service.py:52
```

İkinci argüman kavramdır (feature içindeki alt konu); yalnız o kavramın akışlarını yazar (`downloader`: `crew layout anchor features/downloads downloads`):

```text
$ crew layout anchor features/identity identity
features/identity  identity: 3 akış
  akış identity.identity.register
    giriş   POST /v1/auth/register  interface/api/routes/identity.py:11
    servis  IdentityService.register  features/identity/service.py:14
    adımlar infra/store:users → lib/passwords
    ok           UserOut                      test_register_ok  tests/unit/features/identity/test_service.py:19
    taken        email_taken                  test_register_email_taken  tests/unit/features/identity/test_service.py:24
…
```

`--files` kavram haritası olan büyük pakette dosya listesini açar (tek kavramlı pakette dosyalar zaten gelir, çıktı değişmez). Önyüzde (`player`) sayfaları, widget'ları ve backend uçlarını yazar:

```text
$ crew layout anchor
frontend player (kök src)
backend: <proje>/../downloader (5 HTTP akışı)
sayfalar:
  /  (library) şablon app-shell
    main: library-grid
    side: add-download
  /watch/:mediaId  (watch) şablon app-shell
    main: player
    side: library-grid
widget'lar:
  add-download: hâller ok, loading, tracking, cancelled, error
    olaylar: yayınlar library.changed · dinler -
    request: POST /v1/downloads → downloads.downloads.request [invalid_url, video_too_long]
    status: GET /v1/downloads/{download_id} → downloads.downloads.status [download_not_found]
    cancel: POST /v1/downloads/{download_id}/cancel → downloads.downloads.cancel [download_not_found, already_finished]
  library-grid: hâller loading, empty, ok, error
    olaylar: yayınlar - · dinler library.changed
    browse: GET /v1/library → library.library.browse [hata kodu yok]
  player: hâller loading, ok, error, unplayable
    link: GET /v1/library/{media_id}/link → library.library.link [media_not_found]
şablonlar: app-shell
backend uçları (states.yaml calls.*.endpoint ve errors buradan):
    GET /v1/downloads/{download_id}  downloads.downloads.status  hata kodları: download_not_found
    GET /v1/library  library.library.browse  hata kodları: -
    GET /v1/library/{media_id}/link  library.library.link  hata kodları: media_not_found
    POST /v1/downloads  downloads.downloads.request  hata kodları: invalid_url, video_too_long
    POST /v1/downloads/{download_id}/cancel  downloads.downloads.cancel  hata kodları: already_finished, download_not_found
  (· = hiçbir widget kullanmıyor)
```

Envanterde olmayan bir paket yazılırsa boş bir kart çıkar; hedef `katman/paket` biçiminde değilse komut hata verir:

```text
$ crew layout anchor features/nope
features/nope  
  dosyalar:

$ crew layout anchor nope
crew layout: hedef 'katman/paket' olmalı (ör. features/billing)
```

**Çıkış kodları.** 0 (var olmayan `katman/paket` de 0 ile boş kart verir) · 2 hedef `katman/paket` biçiminde değil. **İlgili.** [crew layout find](#crew-layout-find).

### crew layout flow

**Ne yapar.** Tek akışın niyetini, giriş noktasını, adımlarını ve sonuçlarını yazar. `--part` yalnız bir bölümü verir.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew layout flow <akış> [--part intent|entry|steps|outcomes]
```

**Örnek.**

```text
$ crew layout flow identity.identity.register
akış identity.identity.register  (arch/flows/identity/identity.yaml:3; değiştirmek için bu dosya)
  giriş   POST /v1/auth/register  interface/api/routes/identity.py:11
  servis  IdentityService.register  features/identity/service.py:14
  adımlar (4)
     1. e-posta kayıtlı mı bak
        call: UsersRepo.find_by_email  uses: infra/store:users
     2. check: await self.users.find_by_email(data.email)  raises: email_taken
     3. kullanıcıyı yaz
        call: UsersRepo.insert  uses: infra/store:users  out: row
     4. parolayı özetle
        call: hash_password  uses: lib/passwords
  dallar
    ok     döner UserOut                  test test_register_ok  tests/unit/features/identity/test_service.py:19  writes: users
    taken  hata email_taken               test test_register_email_taken  tests/unit/features/identity/test_service.py:24

$ crew layout flow identity.identity.register --part outcomes
akış identity.identity.register  (arch/flows/identity/identity.yaml:3; değiştirmek için bu dosya)
  dallar
    ok     döner UserOut                  test test_register_ok  tests/unit/features/identity/test_service.py:19  writes: users
    taken  hata email_taken               test test_register_email_taken  tests/unit/features/identity/test_service.py:24

$ crew layout flow identity.identity.register --part entry
akış identity.identity.register  (arch/flows/identity/identity.yaml:3; değiştirmek için bu dosya)
  giriş   POST /v1/auth/register  interface/api/routes/identity.py:11
  servis  IdentityService.register  features/identity/service.py:14

$ crew layout flow identity.identity.register --part intent
akış identity.identity.register  (arch/flows/identity/identity.yaml:3; değiştirmek için bu dosya)
  niyet   (yazılmamış)

$ crew layout flow identity.identity.nope
crew layout: akış yok: identity.identity.nope; ad biliyorsan: crew layout find <ad>, liste: crew layout anchor features/<feature>
```

`--part intent` akışın `summary` alanını yazar; örnek projede yazılmamıştır (`/crew:describe` yazar).

**Çıkış kodları.** 0 · 2 akış yok (önyüzde komut yok). **İlgili.** [crew layout flow-diff](#crew-layout-flow-diff).

### crew layout plan

**Ne yapar.** Verilen akış ya da paket için kodda eksik olanları listeler (yazılacak giriş, dal, test). Eksik yoksa `plan: eksik yok` der. Fazlı plandan ([plan.md](plan.md)) farklı bir komuttur.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew layout plan [<akış|paket>]
```

**Örnek.**

```text
$ crew layout plan
plan: eksik yok (akışlar kodda ve testte karşılıklı)
```

Akış dosyasına kodu henüz yazılmamış bir akış (`reset`) eklenirse eksikler inşa sırasıyla gelir (servis, giriş, test):

```text
$ crew layout plan
 1. [servis] IdentityService.reset yok (features/identity/service.py; yer akış dosyasının yolundan)  ← identity.identity.reset
 2. [servis] features/identity/errors.py: no_user hata kodu yok  ← identity.identity.reset
 3. [giriş] POST /v1/auth/reset rotası yok  ← identity.identity.reset
 4. [giriş] interface/http/errors.py STATUS: no_user -> HTTP durumu  ← identity.identity.reset
 5. [test] test_reset_none (none)  ← identity.identity.reset
 6. [test] test_reset_ok (ok)  ← identity.identity.reset
```

Akış dosyası envanterde olmayan bir pakete (ör. `lib/mailer`) dayanıyorsa önce şema hatası çıkar: `[servis] ...#reset: şema hatası, önce düzelt`. Olmayan akış ya da feature adı 2 ile çıkar:

```text
$ crew layout plan features/billing
crew layout: akış ya da feature yok: features/billing (akışlar: crew layout anchor; ad: crew layout find <ad>)
```

**Çıkış kodları.** 0 · 2 akış ya da feature yok.

### crew layout impact

**Ne yapar.** Değişen ya da verilen dosyaların hangi paketleri ve akışları etkilediğini, hangi testlerin koşulması gerektiğini bulur. Dosya verilmezse `--base` ile (varsayılan `HEAD`) git farkına bakar. `--base` verilirse yalnız etkilenen test işlevleri çıkar; verilmezse dışa açık yüzey değişmiş sayılır ve test klasörü bütün olarak yazılır.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew layout impact [<dosya> ...] [--base <ref>] [--json]
```

**Örnek.**

```text
$ crew layout impact src/app/features/identity/service.py
değişen: features/identity
yüzeyi değişen: features/identity
etkilenen: features/identity, interface/api
akışlar: identity.identity.login, identity.identity.logout, identity.identity.register
koşulacak testler: tests/unit/features/identity
not: taban verilmedi: dışa açık yüzey değişmiş sayıldı (fazla test koşar, eksik koşmaz)

$ crew layout impact --base HEAD src/app/lib/passwords/hashing.py
değişen: lib/passwords
yüzeyi değişen: -
etkilenen: lib/passwords
akışlar: identity.identity.login, identity.identity.register
koşulacak testler: tests/unit/features/identity/test_service.py::test_login_bad_password, tests/unit/features/identity/test_service.py::test_login_ok, tests/unit/features/identity/test_service.py::test_register_email_taken, tests/unit/features/identity/test_service.py::test_register_ok

$ crew layout impact
değişen: -
yüzeyi değişen: -
etkilenen: -
akışlar: -
koşulacak testler: -
not: taban verilmedi: dışa açık yüzey değişmiş sayıldı (fazla test koşar, eksik koşmaz)
```

`--json` aynı bilgiyi `changed`, `surface_changed`, `affected`, `flows`, `tests` ve `notes` anahtarlarıyla verir:

```text
$ crew layout impact --json src/app/lib/passwords/hashing.py
{
  "changed": [
    "lib/passwords"
  ],
  "surface_changed": [
    "lib/passwords"
  ],
  "affected": [
    "features/identity",
    "lib/passwords"
  ],
  "flows": [
    "identity.identity.login",
    "identity.identity.register"
  ],
  "tests": [
    "tests/unit/features/identity"
  ],
  "notes": [
    "taban verilmedi: dışa açık yüzey değişmiş sayıldı (fazla test koşar, eksik koşmaz)"
  ]
}
```

**Çıkış kodları.** 0.

### crew layout api

**Ne yapar.** Bir paketin dış yüzeyini (imzalar) yazar; bir ad verilirse yalnız onu. Başka pakete bağımlı kod yazarken imzayı dosya açmadan buradan al.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew layout api <paket> [<ad>]
```

**Örnek.**

```text
$ crew layout api features/identity
features/identity  Kimlik: kayıt, giriş, çıkış.
CredentialsIn  features/identity/schema.py:5
  alanlar: email: str, password: str
IdentityService(users: UsersRepo, sessions: SessionsRepo)  features/identity/service.py:9
  async .register(data: CredentialsIn) -> UserOut  :14
  async .login(data: CredentialsIn) -> SessionOut  :20
  async .logout(token: str) -> None  :27

$ crew layout api features/identity IdentityService
IdentityService(users: UsersRepo, sessions: SessionsRepo)  features/identity/service.py:9
  async .register(data: CredentialsIn) -> UserOut  :14
  async .login(data: CredentialsIn) -> SessionOut  :20
  async .logout(token: str) -> None  :27

$ crew layout api features/nope
features/nope: paket yok; liste: crew layout anchor
```

**Çıkış kodları.** 0 (paket yoksa da: `paket yok; liste: crew layout anchor` yazar) · 2 önyüzde çağrıldı.

### crew layout find

**Ne yapar.** Bir adın (sınıf, işlev, akış) nerede tanımlı olduğunu bulur.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew layout find <ad>
```

**Örnek.**

```text
$ crew layout find register
fonksiyon interface/api/routes/identity.py:11
akış      arch/flows/identity/identity.yaml  identity.identity.register

$ crew layout find IdentityService
sınıf     features/identity/service.py:9

$ crew layout find nonexistent
nonexistent: bulunamadı
```

**Çıkış kodları.** 0 (ad bulunamasa da) · 2 önyüzde çağrıldı.

### crew layout errors

**Ne yapar.** Bir feature'ın tanımlı hata kodlarını ve bu kodları dönen akışları listeler.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew layout errors <feature>
```

**Örnek.**

```text
$ crew layout errors identity
features/identity hata kodları (ad = değer → HTTP; atan; akış dalı → test)
email_taken = email_taken → 409; atan features/identity/service.py:16
    identity.identity.register#taken → test_register_email_taken  tests/unit/features/identity/test_service.py:24
bad_credentials = bad_credentials → 401; atan features/identity/service.py:23
    identity.identity.login#bad → test_login_bad_password  tests/unit/features/identity/test_service.py:38
no_session = no_session → 404; atan features/identity/service.py:29
    identity.identity.logout#unknown → test_logout_unknown_token  tests/unit/features/identity/test_service.py:52

$ crew layout errors nope
crew layout: feature envanterde yok: nope (envanter: identity)
```

**Çıkış kodları.** 0 · 2 feature envanterde yok.

### crew layout packages

**Ne yapar.** Paket kartlarını (`arch/packages/*.yaml`) ve onay durumlarını listeler.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew layout packages
```

**Örnek.**

```text
$ crew layout packages
paketler: 3 · onaylandı 0 · kalan 3 (okuma sırası: infra, lib, feature'lar)
  → infra/store                      bekliyor  arch/packages/infra.store.yaml
    lib/passwords                    bekliyor  arch/packages/lib.passwords.yaml
    features/identity                bekliyor  arch/packages/features.identity.yaml
```

`→` işareti okunacak sıradaki paketi gösterir. Kart `crew layout review <paket>` ile onaylanınca durum `onaylandı <tarih>` olur (örnek [crew layout review](#crew-layout-review)'da). Önyüzde `paketler: 0 · onaylandı 0 · kalan 0 (...)` çıkar.

**Çıkış kodları.** 0. **İlgili.** [crew layout review](#crew-layout-review).

### crew layout facts

**Ne yapar.** Türetilmiş dosyaları (`arch/entries.yaml`, `auth.yaml`, `tests.yaml`, `runtime.yaml`, `arch/packages/*.yaml`) koddan yeniler; yenilediği her dosyayı yazar. Her şey güncelse `facts: hepsi güncel` der. `--run [<tür> ...]` ayrıca verilen test türlerini (ör. `unit`; boşsa hepsini) koşar ve sonucu `arch/tests.yaml` içindeki `verified` kaydına yazar. `crew close --merge` birleşmeden sonra bunu kendisi çalıştırır.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew layout facts [--run <tür> ...]
```

**Örnek.**

```text
$ crew layout facts
facts: hepsi güncel

$ crew layout facts
facts: arch/packages/features.billing.yaml yenilendi

$ crew layout facts --run unit
unit: {result: kaldı, summary: "/bin/sh: python: command not found", commit: "ea599b9", date: "2026-12-09"}
facts: hepsi güncel
```

(İkinci çıktı, `scaffold` ile yeni bir paket açıldıktan sonra alınmıştır. Üçüncüde `python` bu makinede yoktu; testler geçseydi `result: geçti` yazılırdı. Sonuç commit'e bağlıdır, tarih günün tarihidir.)

**Çıkış kodları.** 0. **İlgili.** [crew layout check](#crew-layout-check) (`AR` kuralı).

### crew layout ownership

**Ne yapar.** Projenin klasörlerinden `.claude/ownership.yaml` taslağı üretir ve ekrana yazar; `--write` dosyayı yazar (dosya varsa yazmaz). Alanlar, risk sınıfları ve kapı komutları buradan gelir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew layout ownership [--write]
```

**Örnek.**

```text
$ crew layout ownership
# crew layout ownership ile haritadan üretilen taslak. Hassas alan ad ve katmandan tahmin edildi: gözden geçir.
version: 1
max_rounds: 2
budget_minutes: 60
gate_timeout_minutes: 20
areas:
  sensitive:            # infra/store: veri modeli; lib/passwords: kimlik, yetki ya da para; features/identity: kimlik, yetki ya da para
    paths: ["src/app/infra/store/**", "src/app/lib/passwords/**", "src/app/features/identity/**"]
    risk: C3
    rules: .claude/rules/project.md
    lint: ["crew layout check"]
    test: ["python -m pytest -q tests"]
  arch:                 # mimari haritası, kurallar ve bu dosya: yapısal değişiklik
    paths: ["arch/**", ".claude/ownership.yaml", ".claude/rules/**"]
…

$ crew layout ownership --write
.claude/ownership.yaml
.claude/rules/project.md
hassas (inceleme + onay): infra/store: veri modeli, lib/passwords: kimlik, yetki ya da para, features/identity: kimlik, yetki ya da para

$ crew layout ownership --write
crew layout: .claude/ownership.yaml zaten var; taslağı görmek için: crew layout ownership
```

Taslakta `budget_minutes: 60` yazılır; ayar hiç yazılmazsa `crew`'un varsayılanı 120'dir ([crew.md](crew.md#risk-sınıfları-ve-gerekenler)). Test komutu projenin `tests.run` ayarından türetilir.

**Çıkış kodları.** 0 · 2 `--write` ile dosya zaten var.

### crew layout review

**Ne yapar.** İnsan gözden geçirmesini kaydeder. İki biçim:

- **Paket:** paket kartını onaylar (`arch/packages/<paket>.yaml`).
- **Akış:** `--state doğru|yanlış|bilmiyorum` ve `--note` ile kullanıcının cevabını `arch/reviews.yaml`'a yazar.

**Kim çalıştırır.** Ana oturum ya da insan; kullanıcının cevabı olmadan yazılmaz.

**Söz dizimi.**

```bash
crew layout review <paket>
crew layout review <akış> --state <doğru|yanlış|bilmiyorum> --note "<not>"
```

**Örnek.**

```text
$ crew layout review identity.identity.register --state doğru --note "kayıt akışı beklendiği gibi"
identity.identity.register: doğru (arch/reviews.yaml)

$ crew layout review features/identity
onaylandı: arch/packages/features.identity.yaml
```

```text
$ crew layout review identity.identity.login
crew layout: akış için --state doğru|yanlış|bilmiyorum gerekir (kullanıcının cevabı)

$ crew layout review identity.identity.register --state belki --note x
usage: crew layout review [-h] [--state {doğru,yanlış,bilmiyorum}]
                          [--note NOTE]
                          package
crew layout review: error: argument --state: invalid choice: 'belki' (choose from 'doğru', 'yanlış', 'bilmiyorum')

$ crew layout review nope/x
crew layout: paket envanterde yok: nope/x
```

Üç hata da 2 ile çıkar. Önyüzde `review` akış değil widget kimliği alamaz (`akış yok`). **İlgili.** [crew layout reviews](#crew-layout-reviews).

### crew layout reviews

**Ne yapar.** Gözden geçirme durumlarını listeler: `bakılmadı`, `doğru`, `yanlış`, `bilmiyorum`, `bayat` (akış değişti, eski onay geçersiz). `--rehash` kodu değişmemiş onayların özetini yeniler.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew layout reviews [<hedef>] [--rehash]
```

**Örnek.**

```text
$ crew layout reviews
akışlar: 3 · doğru 1 · bakılmadı 2
  doğru      identity.identity.register  2026-12-09  kayıt akışı beklendiği gibi
  bakılmadı  identity.identity.login
  bakılmadı  identity.identity.logout

$ crew layout reviews identity.identity.register
akışlar: 1 · doğru 1 · 
  doğru      identity.identity.register  2026-12-09  kayıt akışı beklendiği gibi
```

Onaydan sonra akışın bir adımı değişirse (burada `hash_password` çağrısının adı değişti) durum `bayat` olur:

```text
$ crew layout reviews
akışlar: 3 · doğru 0 · bayat 1 · bakılmadı 2
  bayat      identity.identity.register  2026-12-09  kayıt akışı beklendiği gibi
  bakılmadı  identity.identity.login
  bakılmadı  identity.identity.logout

$ crew layout reviews --rehash
reviews: çevrilecek eski kayıt yok
```

Satırın sonundaki tarih onay günüdür; ardından kullanıcının notu gelir.

**Çıkış kodları.** 0 · 2 önyüzde ya da olmayan hedefte (`akış yok`). **İlgili.** [/crew:health](slash.md#crewhealth).

### crew layout flow-diff

**Ne yapar.** Kodla niyet arasındaki değişikliği karşılaştırır (`--base` verilmezse çalışma ağacına göre). Her akış için dört sonuçtan birini yazar: `yalnız açıklama` (niyet aynı, yalnız metin; boş, `eksik` ya da `TODO` bir test bağını doldurmak da bu sınıftadır), `adımlar koda eşitlendi`, `niyet değişti` (dal, hata kodu, giriş ya da paket değişti; insan onayı gerekir) ve `test bağı değişti` (dolu bir `test:` bağı başka teste çevrildi ya da boşaltıldı; `eksik` yapmak da boşaltmaktır; insan onayı gerekir).

**Kim çalıştırır.** Herkes. `/crew:describe` açıklama yazdıktan sonra bununla niyetin değişmediğini doğrular.

**Söz dizimi.**

```bash
crew layout flow-diff [--base <ref>]
```

**Örnek.**

```text
$ crew layout flow-diff
flow-diff: akış dosyası değişmedi

$ crew layout flow-diff
✓ arch/flows/identity/identity.yaml register: yalnız açıklama
flow-diff: yalnız açıklama değişti

$ crew layout flow-diff
✓ arch/flows/identity/identity.yaml register: adımlar koda eşitlendi (dallar, testler, paketler aynı; onay gerekmez)
flow-diff: adımlar koda eşitlendi, niyet aynı

$ crew layout flow-diff
✗ arch/flows/identity/identity.yaml register: niyet değişti
flow-diff: niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)

$ crew layout flow-diff
✗ arch/flows/identity/identity.yaml register: test bağı değişti (taken: test_register_email_taken → test_register_ok)
flow-diff: niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)

$ crew layout flow-diff
✗ arch/flows/identity/identity.yaml register: test bağı değişti (taken: test_register_email_taken → boş)
flow-diff: niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)

$ crew layout flow-diff --base nope
crew layout: git diff okunamadı (nope): fatal: bad revision 'nope'
```

Çıktıların koşulduğu değişiklikler sırasıyla: bir adımın `do` metni; bir adımın `call` adı (aynı paket, aynı hata kodu); `taken` dalının `error` değeri; `taken` dalının `test:` değeri başka testle; aynı değer silinerek (ya da `eksik` yapılarak); geçersiz `--base`. Önceki commit'te `test: eksik` olan bağı gerçek testle doldurmak `yalnız açıklama` der (`✓ … yalnız açıklama`).

`summary`, `do` ve `note` alanları ile boş bir test bağının doldurulması açıklama sayılır; dolu bir test bağının değişmesi ya da silinmesi ayrıca `test bağı değişti` olur ve kapanışta insan onayı ister ([crew.md](crew.md#kapanış-kapıları)).

**Çıkış kodları.** 0 niyet değişmedi · 1 niyet ya da test bağı değişti · 2 `--base` bir git ref'i değil ya da git farkı okunamadı (`git diff okunamadı`). **İlgili.** [/crew:describe](slash.md#crewdescribe).

## Yazma

### crew layout scaffold

**Ne yapar.** Yeni paketin iskeletini açar, envantere (`arch/architecture.yaml`) kaydeder ve feature ise boş akış dosyasını yazar. `--purpose` paketin tek cümlelik amacını `__init__` docstring'ine koyar; verilmezse yer tutucu kalır ve `check` `D1` der. Yasak adlar (`utils`, `helpers`...) reddedilir. Envanter değişikliği yapısaldır: kapanışta insan onayı ister.

Tür `--kind`: feature için `flat` ya da `engine`; lib için `engine` ya da `pure`; infra için `client`, `database` ya da `store`; interface için yüzey adı (`api`, `admin`, `webhooks`, `realtime`, `mcp`, `events`, `cli`) verilir, tür yok.

**Kim çalıştırır.** Writer (kendi worktree'sinde) ve ana oturum.

**Söz dizimi.**

```bash
crew layout scaffold <katman> <ad> [--kind <tür>] [--position first|last] [--purpose "<tek cümle>"]
```

**Örnek.**

```text
$ crew layout scaffold features billing
src/app/features/billing/__init__.py
src/app/features/billing/errors.py
src/app/features/billing/schema.py
src/app/features/billing/service.py
not: features/billing/__init__ amaç satırı yer tutucu; doldurulana kadar check D1 der (--purpose "<tek cümle>")
arch/flows/billing/billing.yaml
arch/architecture.yaml (envanter güncellendi: yapısal değişiklik, insan onayı ister)

$ crew layout scaffold lib utils
crew layout: 'utils' yasak ad: yasak dosya adı 'utils': torba ad
```

`--purpose` verilince `not:` satırı çıkmaz ve `check` `D1` demez. Katmana göre dosya kümesi değişir (burada `lib` için `--kind pure`):

```text
$ crew layout scaffold features billing --purpose "Fatura kesme ve ödeme takibi"
src/app/features/billing/__init__.py
src/app/features/billing/errors.py
src/app/features/billing/schema.py
src/app/features/billing/service.py
arch/flows/billing/billing.yaml
arch/architecture.yaml (envanter güncellendi: yapısal değişiklik, insan onayı ister)

$ crew layout scaffold lib mailer --kind pure --purpose "Posta gönderme"
src/app/lib/mailer/__init__.py
src/app/lib/mailer/types.py
arch/architecture.yaml (envanter güncellendi: yapısal değişiklik, insan onayı ister)
```

Hata örnekleri (hepsi 2 ile çıkar):

```text
$ crew layout scaffold features billing
crew layout: zaten var: src/app/features/billing

$ crew layout scaffold lib mailer2 --kind nope
crew layout: lib için tür geçersiz: nope (olanlar: engine, pure)

$ crew layout scaffold nope x
crew layout: katman yok: nope (katmanlar: core, config, infra, lib, features, interface, worker, bootstrap)
```

Yeni paketin paket kartı (`arch/packages/<paket>.yaml`) yoktur; `crew layout facts` üretene kadar `check` `[AR]` uyarısı verir.

**Çıkış kodları.** 0 · 2 katman ya da tür yok, ad geçersiz, paket zaten var. **İlgili.** [crew layout draft](#crew-layout-draft).

### crew layout draft

**Ne yapar.** Bir feature için akış taslağı yazdırır (`# ═══ arch/flows/...` bölümleriyle); **dosya yazmaz**. `--sync <akış>` akışın adımlarını koddan yeniden yazar (yalnız writer, akış dosyasını değiştirir); zaten aynıysa `adımlar zaten kodla aynı` der.

**Kim çalıştırır.** Taslak herkes; `--sync` yalnız writer ve ana oturum.

**Söz dizimi.**

```bash
crew layout draft <feature>
crew layout draft --sync <akış>
```

**Örnek.** Akış dosyasında olmayan bir giriş (burada `logout` akışı dosyadan silindi) için taslak:

```text
$ crew layout draft identity
# ═══ arch/flows/identity/identity.yaml
# identity/identity: 1 akış (her biri bir girişten), testi bulunamayan dal: 0
# writes: depo metodunun adından tahmin (add/create/update/delete...); returns: servis imzasından.
# girişsiz servis metodu (akış değil, başka akışların adımı): 0

logout:
  entry: POST /v1/auth/logout
  service: IdentityService.logout
  steps:
    - {call: "SessionsRepo.delete", uses: "infra/store:sessions", writes: [sessions]}
    - {check: "not await self.sessions.delete(token)", raises: "no_session"}
  outcomes:
    ok: {writes: [sessions], test: test_logout_ok}
    no_session: {error: no_session, test: test_logout_unknown_token}
```

Taslağa bakılacak yeni giriş yoksa tek satır yazar (`# billing: taslak çıkacak yeni giriş yok`). Taslak dosyaya yazılmaz; niyeti doğru bulan insan ya da ana oturum dosyayı kendisi yazar. `--sync`, adımlar koda uyarlanınca:

```text
$ crew layout draft --sync identity.identity.register
identity.identity.register: 4 adım → 4 adım (açıklaması korunan 2); yazıldı: arch/flows/identity/identity.yaml
dallar, giriş ve testler değişmedi; yeni adımlara 'do' yazmak isteğe bağlı (crew layout flow-diff ile denetle)

$ crew layout draft --sync identity.identity.register
identity.identity.register: adımlar zaten kodla aynı
```

**Çıkış kodları.** 0 · 2 feature envanterde yok, akış yok ya da önyüzde çağrıldı. **İlgili.** [crew layout flow-diff](#crew-layout-flow-diff).

### crew layout flows-migrate

**Ne yapar.** Eski düzendeki akış dosyalarını yeni `arch/flows/<feature>/` düzenine taşır. Eski düzende dosya yoksa `eski düzende akış dosyası yok` der.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew layout flows-migrate
```

**Örnek.** Akış dosyası eski yerde (`arch/flows/identity.yaml`) duran bir kopyada, sonra yeni düzende:

```text
$ crew layout flows-migrate
arch/flows/identity.yaml -> arch/flows/identity/identity.yaml
kimliği değişen 3 akış (düz feature: kavram = feature adı):
  identity.register -> identity.identity.register
  identity.login -> identity.identity.login
  identity.logout -> identity.identity.logout
sonra: crew layout facts (türetilen dosyalar yeni kimlikleri alır), crew layout check

$ crew layout flows-migrate
flows-migrate: eski düzende akış dosyası yok
```

Eski kimliği başka dosyalarda (ör. `.claude/` altında) kullanan yer varsa her biri için `uyarı: <dosya> eski kimlik geçiriyor; elle güncelle` yazılır.

**Çıkış kodları.** 0 · 2 taşıma yapılamadı (`flows-migrate: ...` hatası).

## Kurulum ve dağıtım

### crew layout init

**Ne yapar.** Boş projeye mimari bildirimini ve iskeleti kurar. Backend için `--profile sql|nosql` zorunludur; frontend için gerekmez. Proje zaten bağlıysa (`arch/architecture.yaml` var) ya da kaynak kökünde kod varsa reddeder: var olan projeyi bağlamak için [crew discover](discover.md) kullanılır. `--root` kaynak kökünü seçer; `--discover` iskelet açmaz, var olan koddan `arch/architecture.yaml` çıkarır (aşağıda).

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew layout init backend --profile <sql|nosql> [--root <klasör>]
crew layout init frontend
```

**Örnek.**

```text
$ crew layout init backend --profile sql
arch/architecture.yaml
src/app/__init__.py
src/app/bootstrap.py
src/app/config/__init__.py
src/app/config/settings.py
src/app/core/__init__.py
src/app/core/actor.py
src/app/core/errors.py
src/app/core/events.py
src/app/main.py
src/app/worker/__init__.py
src/app/worker/app.py
src/app/worker/kinds.py
src/app/worker/schedules.py
src/app/infra/database/__init__.py
src/app/infra/database/rls.py
src/app/infra/database/engine.py
src/app/infra/database/uow.py
src/app/infra/database/base.py
src/app/infra/database/models/__init__.py
src/app/infra/database/repos/__init__.py
src/app/infra/database/migrations/__init__.py
src/app/interface/http/__init__.py
src/app/interface/http/deps.py
src/app/interface/http/errors.py
src/app/interface/http/middleware/__init__.py
src/app/interface/http/middleware/request_id.py
src/app/interface/http/server.py
src/app/interface/api/__init__.py
src/app/interface/api/app.py
src/app/interface/api/routes/__init__.py
tests/conftest.py (testler kaynak ağacının aynası: tests/<grup>/<katman>/<paket>/)
arch/decisions.yaml
arch/entries.yaml
arch/auth.yaml
arch/tests.yaml
arch/runtime.yaml
arch/packages/infra.database.yaml
not: bağımlılık dosyası yok (pyproject.toml): onaylanan yığını ve test aracını (pytest) yaz, kurulumu kullanıcı onayıyla yap, tests.run'ı o araçla düzelt; yoksa hiçbir görevin testi koşmaz
not: .gitignore yok (sanal ortam, önbellek ve .env dışarıda kalmalı)
sonra: crew layout check; özellikleri tasarlamak için /crew:shape

$ crew layout init frontend
arch/architecture.yaml
src/app/PageRenderer.tsx
src/app/registry.ts
src/app/routes.tsx
src/shared/api/index.ts
src/shared/events/index.ts
src/shared/hooks/useLoad.ts
src/shared/page/index.ts
not: package.json, tsconfig.json yok: onaylanan yığını (React, test aracı vitest, tip denetimi tsc), lint ve test betiklerini yaz; kurulum kullanıcı onayıyla; sahiplik dosyasının lint/test komutları bunlara bağlanır
not: .gitignore yok (node_modules, dist ve .env dışarıda kalmalı)
sonra: crew layout check; özellikleri tasarlamak için /crew:shape
```

Reddedilen çağrılar (hepsi 2 ile çıkar):

```text
$ crew layout init backend
crew layout: profil seçilmeli: --profile nosql | sql (veri katmanı; sonradan değiştirmek pahalıdır)

$ crew layout init backend --profile sql
crew layout: arch/architecture.yaml zaten var: proje zaten bağlı, init hiçbir şey yazmadı. Haritayı denetlemek için: crew layout check; özellik tasarlamak için: /crew:shape

$ crew layout init backend --profile sql
crew layout: src/app altında kod var (a.py): init yalnız boş proje içindir (çalışsaydı kodun yanına ikinci bir şablon açardı); hiçbir şey yazılmadı. Kodu olan proje keşifle bağlanır: /crew:discover
```

Kurulum sonrası ilk `crew layout check` (backend, `sql` profili) `[B5] src/app/infra/database: kullanıcısı yok (silinebilir mi?)` uyarısını verir; henüz hiçbir feature veritabanını kullanmadığı için beklenen bir uyarıdır.

`--discover` iskelet açmaz; var olan koddan envanter, sıra, profil ve sahiplik çıkarıp `arch/architecture.yaml` yazar (arch/ klasörü olmayan, kodu olan bir kopyada):

```text
$ crew layout init backend --discover
arch/architecture.yaml yazıldı (profil nosql, kök src/app): gözden geçir, insan onayıyla commit'le
sonra: crew layout check, ardından crew layout baseline (eski ihlaller donar, yenileri engellenir)
```

Kaynak kökü `features/`, `infra/` ya da `interface/` taşıyan bir paket olarak bulunamazsa `--root <klasör>` istenir. Keşfin tam akışı (sorular, gruplama, rapor) için [crew discover](discover.md).

**Çıkış kodları.** 0 · 2 profil yok, proje zaten bağlı, kaynak kökünde kod var, kaynak kökü bulunamadı. **İlgili.** [../workflows/new-project.md](../workflows/new-project.md), [../workflows/existing-project.md](../workflows/existing-project.md).

### crew layout deploy

**Ne yapar.** Projenin `deploy:` bloğunu ve dosyalarını denetler: bloğun var olması, dosyaların yazılmış olması. Blok yoksa `deploy: bloğu yok` der ve `deploy-init` önerir.

**Kim çalıştırır.** Deployer, ana oturum ve insan.

**Söz dizimi.**

```bash
crew layout deploy
```

**Örnek.** `deploy-init single --edge nginx --app src/app` çalıştırıldıktan sonra, iskelet dosyaları doldurulmamışken:

```text
$ crew layout deploy
deploy: single · ortamlar: development, production · kenar: nginx · izleme: yok · uygulamalar: src/app
dosyalar (✓ var, ✗ yok, … iskelet doldurulmamış):
  … .github/workflows/test.yml  Her push'ta lint ve testler
  … deploy/README.md  Bu projenin ortamları, nasıl başlatıldığı ve nasıl kurulduğu
  … deploy/docker/compose.yaml  Bütün servisler tek dosyada; yerelde ve sunucuda aynı, fark yalnız .env değerlerinde
  … deploy/edge/nginx/conf.d/production.conf  production sitesinin nginx yapılandırması
  … deploy/edge/nginx/nginx.conf  nginx ana yapılandırması; site dosyaları conf.d/ altında
  … deploy/scripts/dev/start-dev.sh  Uygulamayı yerelde çalıştırır
  … deploy/scripts/dev/start-services.sh  Yerel geliştirme ve testlerin bağımlı servislerini docker'la başlatır
  … deploy/scripts/server/deploy-release.sh  Sunucuda yeni sürümü kurar ve servisleri yeniden başlatır
  … src/app/Dockerfile  src/app imajının tarifi (ortam farkı build target ile)
komutlar:
  test servisleri: bash deploy/scripts/dev/start-services.sh
  yerelde uygulama: bash deploy/scripts/dev/start-dev.sh
  doğrula: docker compose --env-file .env.example -f deploy/docker/compose.yaml config --quiet
```

Dosya silinirse satırı `✗` olur (`✗ deploy/README.md  Bu projenin ...`). Blok yoksa:

```text
$ crew layout deploy
deploy: bloğu yok. Senaryo kullanıcıyla seçilir (single | local-prod | staged); kurmak: crew layout deploy-init <senaryo>
```

Eksik dosyalar ve doldurulmamış iskeletler `crew layout check`'te `[P1]` (hata) ve `[P8]` (uyarı) olarak görünür; `deploy` komutunun kendisi yalnız raporlar ve eksik olsa da hep 0 ile çıkar.

**Çıkış kodları.** 0 (eksik dosya olsa da) · 2 `deploy:` bloğu geçersiz. **İlgili.** [../workflows/deploy.md](../workflows/deploy.md).

### crew layout deploy-init

**Ne yapar.** Dağıtım iskeletini ve `deploy:` bloğunu yazar. Senaryolar: `single` (tek sunucu, tek uygulama), `local-prod` (kendi makinen), `staged` (hazırlık ve üretim ortamı).

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew layout deploy-init <single|local-prod|staged> [--env <ad> ...] [--edge nginx|cloudflare|none] \
                        [--monitoring | --no-monitoring] [--app <klasör> ...] [--dry-run]
```

`--dry-run` yazacağı dosyaları listeler, yazmaz.

**Örnek.**

```text
$ crew layout deploy-init local-prod --dry-run
arch/architecture.yaml: deploy bloğu yazılacak
yeni blok:
  deploy:                       # dağıtım senaryosu (insan kararı; standart: crew standards/deploy)
    scenario: local-prod
    environments: [development, production]
iskelet (yazılacak): .github/workflows/production.yml
iskelet (yazılacak): .github/workflows/test.yml
iskelet (yazılacak): deploy/README.md
iskelet (yazılacak): deploy/docker/compose.development.yaml
iskelet (yazılacak): deploy/docker/compose.production.yaml
iskelet (yazılacak): deploy/scripts/dev/start-dev.sh
iskelet (yazılacak): deploy/scripts/dev/start-services.sh
iskelet (yazılacak): deploy/scripts/server/deploy-release.sh
uygulamalar (Dockerfile zorunlu): yok; yanlışsa --app ile ver (liste eskisinin yerini alır)
var olan dosyalara dokunulmadı
sonra: crew layout check (P1 eksik, P8 doldurulmamış iskelet); içerik crew:deployer işidir

$ crew layout deploy-init single --edge nginx --app src/app
arch/architecture.yaml: deploy bloğu yazıldı
blok:
  deploy:                       # dağıtım senaryosu (insan kararı; standart: crew standards/deploy)
    scenario: single
    environments: [development, production]
    edge: [nginx]
    apps: [src/app]
iskelet: .github/workflows/test.yml
iskelet: deploy/README.md
iskelet: deploy/docker/compose.yaml
iskelet: deploy/edge/nginx/conf.d/production.conf
iskelet: deploy/edge/nginx/nginx.conf
iskelet: deploy/scripts/dev/start-dev.sh
iskelet: deploy/scripts/dev/start-services.sh
iskelet: deploy/scripts/server/deploy-release.sh
iskelet: src/app/Dockerfile
uygulamalar (Dockerfile zorunlu): src/app; yanlışsa --app ile ver (liste eskisinin yerini alır)
var olan dosyalara dokunulmadı
sonra: crew layout check (P1 eksik, P8 doldurulmamış iskelet); içerik crew:deployer işidir

$ crew layout deploy-init single
arch/architecture.yaml: deploy bloğu değişmiyor
uygulamalar (Dockerfile zorunlu): src/app; yanlışsa --app ile ver (liste eskisinin yerini alır)
var olan dosyalara dokunulmadı
sonra: crew layout check (P1 eksik, P8 doldurulmamış iskelet); içerik crew:deployer işidir
```

Geçersiz senaryo argparse hatasıyla 2 döner:

```text
$ crew layout deploy-init nope
usage: crew layout deploy-init [-h] [--env ENV]
                               [--edge {nginx,cloudflare,none}]
                               [--monitoring | --no-monitoring] [--app APP]
                               [--dry-run]
                               {single,local-prod,staged}
crew layout deploy-init: error: argument scenario: invalid choice: 'nope' (choose from 'single', 'local-prod', 'staged')
```

Üçüncü çağrıda blok aynı olduğu için `değişmiyor` yazılır; `deploy-init` var olan dosyaya dokunmaz.

**Çıkış kodları.** 0 · 2 senaryo ya da seçenek geçersiz. **İlgili.** [crew layout deploy](#crew-layout-deploy).
