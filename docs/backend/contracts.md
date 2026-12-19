# Sözleşmeler: akış = kod = test ve API sözleşmesi

Bu belge nightshift'in iki sözleşmesini anlatır. Birincisi iç sözleşmedir: bir girişin (rota, iş, webhook…) niyeti `arch/flows/` altında bir akış dosyasına yazılır, kod o dosyaya, testler de koda uyar (akış = kod = test); `nightshift layout flow`, `verify`, `plan`, `draft --sync` ve `flow-diff` bunu okur ve denetler. İkincisi dış sözleşmedir: feature'ın `*In`/`*Out` sınıfları istemcilerle yapılan anlaşmadır; kırıcı bir değişikliği `nightshift close` yakalar ve insan onayına bağlar. Backend yazan ya da bir akışın niyetini değiştiren geliştirici ve ajan okumalıdır. `arch/` klasörünün tamamı için [../arch-files.md](../arch-files.md), komutların hepsi için [../commands/layout.md](../commands/layout.md), kural kodları için [rules.md](rules.md) belgelerine bakın.

## Akış = kod = test

Bir akış, dışarıdan gelen tek bir girişin ne yaptığını üç yerde anlatır ve nightshift üçünün aynı şeyi söylediğini denetler:

| Nerede | Ne | Kim yazar |
|---|---|---|
| `arch/flows/<feature>/<kavram>.yaml` | Niyet: giriş, servis metodu, adımlar, dallar, her dalın testi | İnsan onayıyla (yazar ajan yazar, niyet değişikliği onay ister) |
| `src/…` | Kod: rota, servis, depo çağrıları, atılan hata kodları | Yazar |
| `tests/…` | Her dalı sınayan test | Yazar |

Neden: akışı yalnız koddan okumak yavaştır ve kodun "ne yapmak istediğini" söylemez; yalnız belgeden okumak ise belge eskir. Üçü birbirine bağlanınca belge eskiyemez (`verify` kırmızı olur), kod niyetsiz değişemez (niyet değişikliği onay ister) ve her davranış bir testle durur.

### Akış dosyası biçimi

Akışlar feature başına bir klasörde, kavram başına bir dosyadadır: `arch/flows/<feature>/<kavram yolu>.yaml`. Dosya adı feature'ın koddaki alt paket yolunu noktayla izler: düz feature'da `identity/identity.yaml`, `features/billing/catalog/admin/` alt paketi için `billing/catalog.admin.yaml`. Alt klasör açılmaz. Her akışın kimliği `<feature>.<kavram yolu>.<ad>`'dır (örnek: `identity.identity.register`). Bir dosyada en çok 12 akış olmalıdır (aşılırsa FS uyarısı).

Gerçek bir örnek (`examples/projects/identity`, `change_password` bu belge için eklendi; ayrıntı [walkthrough.md](walkthrough.md) içinde):

```yaml
register:
  entry: POST /v1/auth/register
  service: IdentityService.register
  steps:
    - {call: "UsersRepo.find_by_email", uses: "infra/store:users", do: "e-posta kayıtlı mı bak"}
    - {check: "await self.users.find_by_email(data.email)", raises: "email_taken"}
    - {call: "UsersRepo.insert", uses: "infra/store:users", out: "row", do: "kullanıcıyı yaz"}
    - {call: "hash_password", uses: "lib/passwords", do: "parolayı özetle"}
  outcomes:
    ok:    {returns: UserOut, writes: [users], test: test_register_ok}
    taken: {error: email_taken, test: test_register_email_taken}
```

Akış düzeyi alanlar:

| Alan | Anlamı |
|---|---|
| `entry` | Giriş. `GET\|POST\|PUT\|PATCH\|DELETE /yol` (tam yol: yüzey `PREFIX` + router `prefix` + uç), `webhook <sağlayıcı> <olay>`, `job <tür>`, `schedule <ad>`, `ws <kanal>`, `tool <ad>`, `event <konu>`, `cli <komut>` ya da `call` (başka feature'ın çağırdığı servis). Her biri kendi kayıt tablosunda doğrulanır (rota kaydı, `EVENTS`, `KINDS`, `SCHEDULES`, `CHANNELS`, `TOOLS`, `TOPICS`, `COMMANDS`). |
| `service` | `Sınıf.metot` biçiminde servis metodu. |
| `steps` | Kodun sırasıyla adımlar (aşağıda). Boş liste geçerlidir: servis başka pakete gitmiyor. |
| `outcomes` | Dallar. `ok` dalı zorunludur. |
| `summary` | İsteğe bağlı: akışı insan dilinde anlatan tek cümle (`/nightshift:describe` yazar). |
| `intent` | İsteğe bağlı niyet başlığı: `problem`, `who`, `success`, `out_of_scope` (şekillendirmede yazılır; koda karşı denetlenmez). |
| `satisfies` | İsteğe bağlı: akışın karşıladığı gereksinimler (`[FR-0001]`, `arch/requirements.yaml`'dan). Koda karşı denetlenmez; faz çıkışı buradan türer ([arch-files.md](../arch-files.md#archrequirementsyaml)). |

Adım alanları (her adım tek satırdır; `uses`, `call` ya da `check` zorunlu):

| Alan | Anlamı | Doğrulanır mı |
|---|---|---|
| `call` | Çağrılan metot (`Sınıf.metot`; kısa ad `Sınıf.metot`'un sonuyla eşleşir) | Evet |
| `check` + `raises` | Koşul ve sağlanmazsa atılan hata kodu (bir dal) | Evet (hata kodu) |
| `uses` | Adımın gittiği `katman/paket[:veri]` (veri yalnız infra için; `owns` ile uyumlu olmalı) | Evet |
| `in` | Adım bir yardımcının içindeyse o yardımcı | Adlandırma |
| `out` | Sonucun atandığı ad | Adlandırma |
| `writes`, `do`, `note` | İnsan açıklaması | Hayır |

Dal alanları: `returns` (dönen `*Out`), `error` (atılan hata kodu), `writes` (yazılan veri; `owns` ile uyumlu), `test` (dalı sınayan test fonksiyonunun adı, zorunlu), `summary`, `from` (yalnız `entry`, aşağıda). `ok` dalında `error` olmaz; `ok` dışındaki bir dal `error` ya da `returns` taşır (hata kodu taşımayan sessiz dal `returns` ile yazılır, örneğin aynı yanıtı dönen "zaten var" dalı).

Hatayı servis değil girişin bağımlılığı atıyorsa (ör. kimlik doğrulamanın `unauthorized`/`forbidden` kodu, FastAPI `Depends`) dal `from: entry` taşır: `unauthorized: {error: unauthorized, from: entry, test: test_list_requires_login}`. Bu dal için "niyette var, kodda atılmıyor" denetimi (verify ve `layout plan`) servise bakmaz. Kod akışın feature'ında, core'da ya da başka bir feature'ın `errors.py`'sinde (ör. kimlik feature'ı) olabilir; başka feature'larda aynı ad farklı değerle birden çok kez geçerse belirsizdir ve bulunmaz. Kodun bu tablolardan birinde olması, HTTP durumu (F8) ve testi yine istenir. Böylece frontend widget sözleşmesi aynı kodu backend'in bildirdiği kod olarak görür. `from` yalnız `entry` değerini alır, yalnız HTTP girişli akışta yazılır, `error` ister, `writes` almaz. Girişin bağımlılığının kodu gerçekten attığı denetlenmez; bunu dalın testi gösterir. Bu testin eksiği, dal adı görevde yazılmamış olsa bile girişi yazan üst göreve ertelenir. `layout audit` bu dalı şüpheli bağ saymaz.

Akışın dosyaya yazıldığı yer ve katmanların bağı için [overview.md](overview.md); servislerin yazılışı için [features.md](features.md).

### Adım sırası

`verify`, yazılı adımların kodda aynı sırayla bulunmasını ister. Kodun fazladan yaptığı işler (commit, alan doğrulaması, yardımcı çağrısı) sırayı bozmaz; yeni bağımlılığı `adımlar` satırı, yeni hata dalını `dallar` satırı yakalar. Sıra bozulunca:

```
✗ identity.identity.register
   ✗ sıra         adım 4 kodda bu sırada yok: {call: UsersRepo.insert, uses: infra/store:users, out: row} (dosya 4, kod 4 adım; koddan eşitle: nightshift layout draft --sync identity.identity.register)
```

### Dallar ve testler

Her dal bir hata koduna (ya da sessiz bir `returns`'e) ve bir teste bağlıdır. İki yönde denetlenir: kod niyette olmayan bir hata kodu atıyorsa ya da niyetteki hata kodu kodda atılmıyorsa `dallar` satırı kırmızıdır.

```
✗ identity.identity.logout
   ✗ dallar       kodda atılıyor, niyette yok: bad_credentials
```

Çağrılan başka bir feature'ın servis metodunun attığı hata kodları da bu akışın dalı sayılır (ör. ekip dışına 404). Test adla bağlanır: aynı ad birden çok dosyada varsa akışa en yakın olan seçilir; eşit yakınlıkta birden çok varsa `verify --run` hepsini koşar ve dal ancak hepsi geçerse yeşildir.

## Komutlar

Hepsi `nightshift layout` altındadır. Tester ve inceleyici bu alt komutların hepsini çalıştırabilir; `draft --sync` hariç (aşağıda).

### nightshift layout flow

**Ne yapar** · Tek akışı dosya açmadan okur: niyet, giriş ve servisin kodda nerede olduğu (dosya:satır), adımlar, dallar ve testleri. Dosyayı yalnız akışı değiştirecekseniz açın.
**Kim çalıştırır** · Herkes (insan, ana oturum, writer, tester, reviewer).
**Söz dizimi**

```bash
nightshift layout flow <akış kimliği> [--part intent|entry|steps|outcomes]
```

Kimliğin sonu ya da başı tek akışa denk geliyorsa kısa ad yeter.

**Örnek**

```
$ nightshift layout flow identity.identity.login --part outcomes
akış identity.identity.login  (arch/flows/identity/identity.yaml:15; değiştirmek için bu dosya)
  dallar
    ok   döner SessionOut               test test_login_ok  tests/unit/features/identity/test_service.py:32  writes: sessions
    bad  hata bad_credentials           test test_login_bad_password  tests/unit/features/identity/test_service.py:38
```

**İlgili** · [../commands/layout.md](../commands/layout.md)

### nightshift layout plan

**Ne yapar** · Akışların kodda eksik kalanlarını inşa sırasıyla listeler: önce servis ve hata kodu, sonra giriş (rota ve HTTP durumu), en son testler. Akış dosyasını yazdıktan sonra "ne yazacağım" sorusunun cevabıdır.
**Kim çalıştırır** · Herkes; yazar işine başlarken kullanır.
**Söz dizimi**

```bash
nightshift layout plan [<akış kimliği | feature>]
```

**Örnek** (yalnız `change_password` akışı dosyada, kod yok):

```
$ nightshift layout plan identity.identity.change_password
 1. [servis] IdentityService.change_password yok (features/identity/service.py; yer akış dosyasının yolundan)  ← identity.identity.change_password
 2. [servis] features/identity/errors.py: weak_password hata kodu yok  ← identity.identity.change_password
 3. [giriş] POST /v1/auth/password rotası yok  ← identity.identity.change_password
 4. [giriş] interface/http/errors.py STATUS: weak_password -> HTTP durumu  ← identity.identity.change_password
 5. [test] test_change_password_bad_old (bad)  ← identity.identity.change_password
 6. [test] test_change_password_ok (ok)  ← identity.identity.change_password
 7. [test] test_change_password_weak (weak)  ← identity.identity.change_password
```

Eksik kalmayınca `plan: eksik yok (akışlar kodda ve testte karşılıklı)` yazar. Çıkış kodu eksik olsa da `0`'dır (liste bilgidir).
**İlgili** · [../commands/plan.md](../commands/plan.md) (bu `nightshift plan`'dan farklıdır: faz ve görev planı)

### nightshift layout verify

**Ne yapar** · Akışın niyet = kod = test olduğunu denetler. Her akış için şu satırlar: `şema` (akış dosyası geçerli mi), `giriş` (kayıt tablosunda ve servisi çağırıyor mu), `servis` (kodda var mı), `adımlar` (yazılı paketler kodda kullanılıyor mu; kodda olup yazılmayan paket "gizli bağımlılık"), `sıra`, `hata kodları` (feature'ın hata kodu listesinde var mı), `dallar`, `dal <ad>` (testi var mı, `--run` ile geçiyor mu). Varsayılan çıktı yalnız eksik satırları basar.
**Kim çalıştırır** · Herkes. Writer teslimden önce; tester `--run` ile; `nightshift close` işin akışları için kendisi.
**Söz dizimi**

```bash
nightshift layout verify [<akış | feature>…] [--run] [--base REF] [--all] [--json]
```

| Seçenek | Anlamı |
|---|---|
| (hedefsiz) | Bütün akışlar. |
| `--run` | Her dalın testini `architecture.yaml` `tests.run` komutuyla koşar. Komut hiç test koşamıyorsa (`ModuleNotFoundError`, `No module named …`, `ImportError`, komut yok) dal "kaldı" değil "koşulamadı" sayılır: `? dal ok  test_login_ok  …  koşulamadı: No module named pytest` ve `verify: 0/1 akış tam; 1 akışın testi koşulamadı`. `tests.run` komutunun ilk programı makinede yoksa komut hiç koşmaz ve `nightshift layout` hata verip çıkış 2 ile durur (`'python' bu makinede yok … öneri: "python3 -m pytest -q {ids}"`). |
| `--base REF` | O git ref'ten bu yana değişen paketleri adım olarak kullanan akışları da ekler. Eklenen (adı verilmemiş) bir akışın eksiği REF'te de aynıysa (ad listeli satırda liste yalnız kısaldıysa da) bu değişikliğin değildir: satır `? … önceden de böyleydi (<REF>): …` olur, kapıyı kırmaz ve özet `N etkilenen akışın eksiği <REF>'de de vardı` der. Karşılaştırma REF'in geçici worktree'sinde yapılır; `--run` varsa yalnız eksiği olan akışların testleri orada da koşulur. Adı verilen akışlar her zaman tam olmalıdır. |
| `--all` | Tam akışları ve ✓ satırlarını da basar. |
| `--json` | Makine okunur çıktı (`flow`, `ok`, `rows[check, ok, detail]`). |

**Örnek** (önce eksik; sonra tam, testler koşturularak):

```
$ nightshift layout verify identity.identity.change_password
✗ identity.identity.change_password
   ✗ giriş        POST /v1/auth/password rotası yok
   ✗ servis       IdentityService.change_password yok
   ✗ hata kodları ErrorCode listesinde yok: weak_password
   ✗ dal ok       test_change_password_ok yok
   ✗ dal bad      test_change_password_bad_old yok
   ✗ dal weak     test_change_password_weak yok
verify: 0/1 akış tam  (her satır: --all)
```

```
$ nightshift layout verify --run --all identity.identity.change_password
✓ identity.identity.change_password
   ✓ şema         geçerli
   ✓ giriş        POST /v1/auth/password  interface/api/routes/identity.py:26
   ✓ servis       IdentityService.change_password  features/identity/service.py:31
   ✓ adımlar      2/2 kodda
   ✓ sıra         5 adım kodla aynı sırada (kodda ayrıca 1 adım; dosyaya eklemek için: nightshift layout draft --sync identity.identity.change_password)
   ✓ dallar       her hata dalı kodda
   ✓ dal ok       test_change_password_ok  tests/unit/features/identity/test_service.py:57  geçti
   ✓ dal bad      test_change_password_bad_old  tests/unit/features/identity/test_service.py:64  geçti
   ✓ dal weak     test_change_password_weak  tests/unit/features/identity/test_service.py:72  geçti
verify: 1/1 akış tam
```

**Çıkış kodları** · `0` her akış tam; `1` eksik ya da koşulamayan dal var; `2` kullanım hatası (ör. olmayan akış: `nightshift layout: akış yok: …`).
**İlgili** · [../commands/layout.md](../commands/layout.md), [walkthrough.md](walkthrough.md)

### nightshift layout draft

**Ne yapar** · Var olan koddan akış taslağı üretir ve ekrana basar (dosyaya yazmaz). Girişleri, adımları ve hata dallarını koddan, hata dalı testlerini test gövdesindeki hata kodundan bulur. Test bulunamayan dal `test: eksik` olur (uydurulmaz); doldurulmamış `TODO` şemadan geçmez. Girişi olmayan servis metodu akış değildir, başka akışların adımıdır; başlıkta sayılır.
**Kim çalıştırır** · Herkes.
**Söz dizimi**

```bash
nightshift layout draft <feature>
```

**Örnek** (`arch/flows/library/` silinmiş bir kopyada):

```
$ nightshift layout draft library
# ═══ arch/flows/library/library.yaml
# library/library: 2 akış (her biri bir girişten), testi bulunamayan dal: 0
# writes: depo metodunun adından tahmin (add/create/update/delete...); returns: servis imzasından.
# girişsiz servis metodu (akış değil, başka akışların adımı): 1 — LibraryService.add

browse:
  entry: GET /v1/library
  service: LibraryService.browse
  steps:
    - {call: "MediaRepo.newest", uses: "infra/store:media", out: "rows"}
  outcomes:
    ok: {returns: "MediaPageOut", test: test_browse_lists_newest_first}
…
```

Taslak tahmindir: "ok" dalında birden çok aday kalırsa biri büyük olasılıkla sessiz daldır; `do` cümlelerini ve `writes`'ı siz ekleyin. Taslağı dosyaya kendiniz kaydedip insan onayından geçirirsiniz.
**İlgili** · [../planning/existing-project.md](../planning/existing-project.md)

### nightshift layout draft --sync

**Ne yapar** · Tek akışın adımlarını kodun bugünkü sırasıyla yeniden yazar. Eşleşen adımın `do`, `note`, `writes` alanları ve yorumlar korunur; giriş, servis, dallar ve testler değişmez. Yeni dal, yeni hata kodu ya da yeni paket gerekiyorsa sync çözmez: bu niyet değişikliğidir.
**Kim çalıştırır** · Writer (ve ana oturum). Tester, reviewer ve deployer çalıştıramaz; `agents/writer.md` yönergesi akış dosyasının writer'ın iş kaydındaki dosyalardan biri olmasını ister; bunu `draft --sync` denetlemez, koruma yalnız rolü denetler.
**Söz dizimi**

```bash
nightshift layout draft --sync <akış kimliği>
```

**Örnek**

```
$ nightshift layout draft --sync identity.identity.change_password
identity.identity.change_password: 5 adım → 6 adım (açıklaması korunan 3); yazıldı: arch/flows/identity/identity.yaml
dallar, giriş ve testler değişmedi; yeni adımlara 'do' yazmak isteğe bağlı (nightshift layout flow-diff ile denetle)
```

Eklenen satır `{call: "verify_password", uses: "lib/passwords"}` oldu: kod `check` içinde `verify_password` çağırıyordu ve niyet dosyasında yoktu. Sonuç `flow-diff`'te "koda eşitleme" sayılır ve onay istemez.
**İlgili** · aşağıdaki `flow-diff`

### nightshift layout flow-diff

**Ne yapar** · Akış dosyalarındaki değişikliğin türünü söyler ve niyet değiştiyse `1` ile çıkar. Her değişen akış için üç türden biri:

| Tür | Ne değişti | `nightshift close` onayı |
|---|---|---|
| Yalnız açıklama | `summary`, adımlarda `do`/`note`; boş `test:` bağını doldurmak (`audit --write-tests` dahil) | İstemez |
| Adımlar koda eşitlendi | Yalnız `steps`; giriş, servis, dallar, hata kodları ve adımların gittiği paketler aynı | İstemez |
| Niyet | Dal eklendi ya da silindi, hata kodu, giriş, servis, dalın `returns`/`writes`'ı değişti, dolu `test:` bağı başka teste çevrildi ya da boşaltıldı, adımlar yeni bir pakete gidiyor ya da yeni hata kodu atıyor, akış eklendi ya da silindi | İster |

**Kim çalıştırır** · Herkes; reviewer diff'i bununla sınıflar, writer teslimden önce.
**Söz dizimi**

```bash
nightshift layout flow-diff [--base REF]       # varsayılan: HEAD (commit'lenmemiş değişiklik)
```

**Örnek**

```
$ nightshift layout flow-diff --base HEAD~1        # yeni akış eklendi
✗ arch/flows/identity/identity.yaml change_password: akış eklendi
flow-diff: niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)

$ nightshift layout flow-diff                      # draft --sync sonrası
✓ arch/flows/identity/identity.yaml change_password: adımlar koda eşitlendi (dallar, testler, paketler aynı; onay gerekmez)
flow-diff: adımlar koda eşitlendi, niyet aynı

$ nightshift layout flow-diff                      # yalnız bir do cümlesi değişti
✓ arch/flows/identity/identity.yaml login: yalnız açıklama
flow-diff: yalnız açıklama değişti

$ nightshift layout flow-diff                      # login'in ok dalının test: bağı başka teste çevrildi
✗ arch/flows/identity/identity.yaml login: test bağı değişti (ok: test_login_ok → test_login_bad_password)
flow-diff: niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)
```

**Çıkış kodları** · `0` niyet değişmedi (akış dosyası değişmediyse `akış dosyası değişmedi` yazar); `1` niyet değişti; `2` ref geçersiz.
**Not** · Dolu bir `test:` bağını başka bir teste çevirmek ya da boşaltmak (`test: eksik` dahil) niyet değişikliğidir: dalın kanıtı değişir, `flow-diff` `✗ <dosya> <akış>: test bağı değişti (<dal>: eski → yeni)` yazıp `1` ile çıkar, `nightshift close` ise `akış testi bağı değişti: <dosya>::<akış> (<akış kimliği>)` gerekçesiyle onay ister. Boş bağı doldurmak (`test:` boş, `eksik` ya da `TODO` iken dalı bir teste bağlamak; `audit --write-tests` ve `/nightshift:describe` bunu yapar) hâlâ yalnız açıklamadır ve onay çıkarmaz. Yüksek riskli (onay isteyen) sınıfta akış dosyasındaki her değişiklik onay ister; değişiklik yalnız test bağlarındaysa gerekçe `akış testi bağlandı: …` ya da `akış testi bağı değişti: …` olur ve onaylı plandaki test görevi kendi akışı için bunu plan onayıyla kapatır. Testin gövdesini değiştirmek ya da silmek ise ayrıca "akış testi değişti/silindi: <dosya>::<test> (<akış>, …)" gerekçesiyle onay ister (aşağıda).
**İlgili** · [../concepts.md](../concepts.md)

### Onay: ne zaman insan gerekir

`nightshift close`, işin dalını tabana (`base`) göre karşılaştırır ve şu değişiklikler için insan onayı (`nightshift approve W-xxxx --why "..."`) ister:

- Akış niyeti değişti (yukarıdaki üçüncü tür).
- Taban listesi (`arch/baseline.json`) büyüdü.
- Tabandaki bir akışın dal testi değişti ya da silindi (gerekçe `akış testi değişti: <dosya>::<test> (<akış>, …)` ya da `akış testi silindi: …`; sonda o testi bağlayan akış kimlikleri durur).
- Tabandaki testler toplamda azaldı ya da iddiaları düştü, akışa bağlı olmayanlar dahil (`testler zayıfladı (test 6→5, iddia 6→5): …`; ad değişikliği ve taşıma sayılmaz). Bu gerekçeyi plan onayı hiçbir görevde kapsamaz.
- Bir dalın dolu `test:` bağı başka teste çevrildi ya da boşaltıldı (`akış testi bağı değişti: <dosya>::<akış> (<akış kimliği>)`).
- API sözleşmesi kırıldı (aşağıda).
- `arch/architecture.yaml` ya da `arch/decisions.yaml` değişti.

**İddia** (test kökündeki `test_*.py` ve `*_test.py`): sabit olmayan `assert`, `assert*` çağrısı, `raises`/`warns`/`expect`/`fail` ya da iddialı yardımcı (aynı dosyada ya da test kökünün conftest ve yardımcı modüllerinde; düz adla ya da `self.` ile çağrılan). Koşulsuz atlanan test (`skip`, `skipTest`, koşulsuz ya da sabit koşullu `skipif`/`skipIf`/`skipUnless`/`xfail`; test, sınıf ya da modül düzeyinde) iddiasızdır; platforma bağlı koşullu atlama sayılmaz. Yeni ya da değişen test iddiasızsa bu onay değil kapanış sorunudur (`iddiasız test: …`): yazar düzeltir.

Yüksek riskli iş sınıfında (onay isteyen alan) her akış dosyası değişikliği "akış sözleşmesi değişti" diye gerekçede görünür. Onaylı bir planın görevi olan işte insan onayının yerini plan onayı alabilir (`scripts/nslife.py` `plan_approval`; [../execution/overnight.md](../execution/overnight.md)): `arch` türündeki görev kendi akış ve mimari değişikliğiyle kapsanır; `test` türündeki görev yalnız kendi akışlarının testini değiştirdiyse ya da bağını çevirdiyse (silmediyse) kapsanır; onayda riskli gösterilen, kapsam içi ya da faz içi tamamlama görevi yalnız kendi akışlarının adımlarını koda eşitlediyse ya da açıklamasını yazdıysa (gerekçe `akış adımları koda eşitlendi: <dosya> (<akışlar>)`) kapsanır. Başka akışın testi, bir testin silinmesi ve niyet değişikliği yine insana gider. Yalnız açıklama ve adımları koda eşitleme değişiklikleri onay istemez; onay anında inceleyici bunu `verify`'ın `sıra` satırından ayrıca doğrular.

## API sözleşmesi

Dış sözleşme feature'ın `schema.py` dosyasındaki `*In` ve `*Out` sınıflarıdır. `nightshift layout openapi` bu sınıflardan OpenAPI 3 bileşenlerini üretir (`components.schemas`). Alan satırındaki `# contract: <ad>.<kural>` kimliği özelliğin `x-contract` alanına yazılır; bu, `CT` ile aynı kimliktir. `paths` boştur: uçları çatı üretir. Belge elle yazılmaz ve onayın kaynağı değildir. İstemciler (tarayıcı, mobil, başka servis) bu sınıflara göre yazılmıştır; kırıcı değişiklik hâlâ `schema_breaks` ile `*In`/`*Out` alanlarını karşılaştırır ve `nightshift close` insan onayı ister.

### Kırıcı değişiklik tespiti

`nightshift close`, `features/**/schema.py` dosyasının tabandaki hâliyle bugünkü hâlini sözdizim ağacı üzerinden karşılaştırır (`scripts/apischema.py` `schema_breaks`). `Out` ile biten sınıf yanıtı, `In` ile biten sınıf isteği anlatır. Karşılaştırma yalnız `*In`/`*Out` sınıflarına bakar. Tabanda kendi tanımı dışında kaynağın hiçbir yerinde geçmeyen sınıf (scaffold'un yer tutucusu, henüz hiçbir servisin döndürmediği çıktı) hiçbir yanıtta yoktur: silinmesi ya da değişmesi onay istemez. Aynı dosyada başka bir sınıfın alanı ya da tabanı olarak geçen sınıf (iç içe çıktı) yayınlanmıştır.

| Değişiklik | Sınıf | Kırıcı mı | Neden |
|---|---|---|---|
| Alan ya da sınıf silmek | `*Out` | Evet | İstemci o alanı okuyor. |
| Alanın tipini değiştirmek | `*Out` | Evet | İstemci eski tipi bekliyor. |
| Alan eklemek | `*Out` | Hayır | Eski istemci fazla alanı yok sayar. |
| Varsayılansız (zorunlu) alan eklemek | `*In` | Evet | Eski istemci alanı göndermez; istek reddedilir. |
| Alan silmek (ya da adını değiştirmek) | `*In` | Evet | pydantic bilinmeyen alanı sessizce yok sayar: eski adla gelen değer kaybolur, hata bile vermez. |
| Varsayılanı kaldırmak | `*In` | Evet | Alan zorunlu olur. |
| Tipi daraltmak (`int \| None` → `int`) | `*In` | Evet | Eskiden geçerli olan değer reddedilir. |
| Varsayılanlı alan eklemek | `*In` | Hayır | Eski istemci göndermese de çalışır. |
| Tipi genişletmek (`str` → `str \| int`) | `*In` | Hayır | Eski değerler hâlâ geçerli. |
| Yeni uç, yeni hata kodu | — | Hayır | Mevcut sözleşmeyi değiştirmez. |

Karşılaştırmanın ayrıntıları:

- **Teldeki ad (alias):** Alan adı değil istemcinin gördüğü ad karşılaştırılır. `Out` için `serialization_alias` (ya da `alias`), `In` için `validation_alias` (ya da `alias`) varsa o ad sayılır. Alan Python'da yeniden adlandırılıp teldeki ad `alias` ile korunursa değişiklik kırıcı değildir.
- **Kalıtım:** Aynı dosyadaki taban sınıfların alanları kalıtılır. Tabandan alan silmek, onu kalıtan her `Out` için ayrı kırıcı satır üretir.
- **Tip yazımı normalize edilir:** `Optional[X]`, `X | None` ve `Union[X, None]` aynıdır; `List[int]` ile `list[int]` aynıdır; `Annotated[T, …]` yalnız `T`'dir; tırnaklı tip çözülür.
- **Varsayılan:** `x: int = 0`, `Field(default=0)`, `Field(0)`, `default_factory=` varsayılandır. `Field(...)`, `Field()` ve `Field(min_length=1)` gibi varsayılansız `Field` zorunludur.
- **Alan sayılmayanlar:** `model_config`, `ClassVar` ve `field(init=False)`.
- **Dosya yeni:** Tabanda olmayan bir `schema.py` kırıcı sayılmaz.
- **Sınırlar:** Yalnız `schema.py`'deki sınıflar bakılır; bir `*In` sınıfının tümüyle silinmesi bu denetimde ayrıca bir satır üretmez (alan alan karşılaştırma yeni dosyada var olan sınıflar üzerinden yürür).

Aşağıdaki tablo, tespitin gerçek çıktılarını gösterir (örnek şema `PlanIn(name: str, seats: int | None = None, coupon: str = "")` ve `PlanOut(id: str, price: int, note: Optional[str] = None)`):

| Değişiklik | `schema_breaks` çıktısı |
|---|---|
| `PlanOut.price` silindi | `PlanOut.price kaldırıldı` |
| `price: int` → `price: str` | `PlanOut.price tipi değişti (int → str)` |
| `PlanOut` → `PlanView` yeniden adlandırıldı | `PlanOut kaldırıldı` |
| `PlanOut`'a `currency: str` eklendi | (boş: serbest) |
| `PlanIn`'e `owner: str` eklendi | `PlanIn.owner zorunlu alan eklendi` |
| `PlanIn`'e `owner: str = ''` eklendi | (boş: serbest) |
| `PlanIn.coupon` silindi | `PlanIn.coupon kaldırıldı (eski istemcinin gönderdiği değer sessizce yok sayılır)` |
| `coupon: str = ""` → `coupon: str` | `PlanIn.coupon zorunlu oldu (varsayılanı kaldırıldı)` |
| `seats: int \| None = None` → `seats: int = 0` | `PlanIn.seats tipi daraldı (None \| int → int)` |
| `name: str` → `name: str \| int` | (boş: serbest) |
| `note: Optional[str]` → `note: str \| None` | (boş: aynı tip) |
| `price` alanına `serialization_alias="amount"` eklendi | `PlanOut.price kaldırıldı` (teldeki ad `price`'tan `amount`'a döndü) |

### ✗ / ✓ örnekleri

✗ Kötü: yanıttan alan çıkarmak, eski istemcileri kırar.

```python
# features/library/schema.py (önce)
@dataclass
class MediaOut:
    id: str
    title: str
    seconds: int
```

```python
# (sonra)
@dataclass
class MediaOut:
    id: str
    title: str
```

✓ İyi: alanı eklemek serbesttir; alan çıkarmak gerekiyorsa önce yeni alanı ekleyin, istemciler geçince eskisini ayrı bir sürümde kaldırın (iki adım).

`nightshift close` kırıcı değişikliği şöyle durdurur (gerçek çıktı; tester ve inceleyici raporları bağlıdır, yalnız insan onayı eksiktir):

```
$ nightshift close W-0001 --why "tamam"
nightshift: W-0001 kapatılamaz, eksikler:
  - insan onayı yok — gerekçe: API sözleşmesi kırıldı: src/app/features/library/schema.py MediaOut.seconds kaldırıldı
```

İnsan istemcilerin alanı kullanmadığını doğrulayınca onaylar ve iş kapanır:

```
$ nightshift approve W-0001 --why "istemciler seconds kullanmiyor"
onay yazıldı: W-0001 @ 45bc010015
$ nightshift close W-0001 --why tamam
W-0001 done; kilit bırakıldı
```

Onay, onay anındaki commit'e bağlıdır: onaydan sonra commit gelirse "insan onayı bayat" olur ve yeniden onay gerekir.

### Kırıcı değişiklik gerekiyorsa: yeni sürüm

Kalıcı çözüm eski ucu bırakıp yeni bir yüzey sürümü açmaktır: yeni yüzey öneki (`PREFIX = "/v2"`, ayrı `routes/`). Eski sürümün kaldırılma tarihi `arch/decisions.yaml`'a yazılır. Alanı yeniden adlandırmak iki sürümlük işlemdir: önce yeni alanı ekleyin (eski de kalsın), istemciler geçince eskisini kaldırın.

`*In` için ek not: uç fazla alanı reddetmeliyse (sessizce yok saymak yerine) modelde `model_config = ConfigDict(extra="forbid")` kullanın; böylece eski adla gelen değer hata verir. İstek doğrulama hataları her yüzeyde aynı gövdeyi döner: `{"error": "validation", "fields": [...]}` (gelen değer gövdeye konmaz).

## İlgili

- [../arch-files.md](../arch-files.md): akış dosyaları ve `arch/` klasörünün geri kalanı.
- [walkthrough.md](walkthrough.md): bir özelliğin akıştan teste yazılışı.
- [interface.md](interface.md): giriş yüzeyleri ve kayıt tabloları; [features.md](features.md): `*In`/`*Out`.
- [rules.md](rules.md): F0, F2, F4, F7, F8 gibi akış kuralları.
