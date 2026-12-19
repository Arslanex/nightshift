# Bir özelliğin baştan sona yazılışı

Bu belge, var olan bir nightshift projesine yeni bir özelliğin (`POST /v1/auth/password`, parola değiştirme) akış dosyasından teste kadar nasıl eklendiğini komut komut gösterir: akış dosyası, `nightshift layout plan`, infra, servis, giriş, test, `nightshift layout verify`, `nightshift layout check`. Bütün komut çıktıları gerçek koşudan alınmıştır (`examples/projects/identity` kopyası üstünde, yollar kısaltılmıştır). Backend'e ilk kez özellik ekleyecek geliştirici okumalı, ajanların aynı işi hangi sırayla yaptığını görmek isteyen herkes için de örnektir. Akışın ne olduğu için [contracts.md](contracts.md), katmanlar için [overview.md](overview.md), `arch/` dosyaları için [../arch-files.md](../arch-files.md), komut ayrıntıları için [../commands/layout.md](../commands/layout.md) belgelerine bakın.

## Başlangıç

Örnek proje NoSQL profilinde, tek feature'lı (`identity`: kayıt, giriş, çıkış) küçük bir uygulamadır. Kendi projenizde aynı adımlar geçerlidir; yalnız dosya adları değişir.

```
$ nightshift layout check
layout: 0 hata, 0 uyarı
```

Temiz başlamak önemlidir: sonradan çıkan her hata sizin değişikliğinizindir. Gerçek bir projede bu işi bir iş kaydı (`nightshift open`) yürütür; yazar ajan işin worktree'sinde çalışır ([../execution/feature-implementation.md](../execution/feature-implementation.md)). Bu belge yalnız yazma sırasını gösterir, o yüzden doğrudan bir kopyada çalışıyoruz.

## 1. Niyeti yaz: akış dosyası

Kod yazmadan önce özelliğin ne yapacağını `arch/flows/identity/identity.yaml` dosyasına akış olarak ekleriz. Kural: önce niyet, sonra kod. Özellik şunu yapar: e-postayı bul, eski parolayı doğrula, yeni parola 8 karakterden kısaysa reddet, yeni özeti yaz.

```yaml
change_password:
  entry: POST /v1/auth/password
  service: IdentityService.change_password
  steps:
    - {call: "UsersRepo.find_by_email", uses: "infra/store:users", out: "row", do: "kullanıcıyı bul"}
    - {check: "row is None or not verify_password(data.old_password, row.password_hash)", raises: "bad_credentials"}
    - {check: "len(data.new_password) < 8", raises: "weak_password"}
    - {call: "UsersRepo.set_password_hash", uses: "infra/store:users", do: "yeni özeti yaz"}
    - {call: "hash_password", uses: "lib/credentials", do: "yeni parolayı özetle"}
  outcomes:
    ok:   {writes: [users], test: test_change_password_ok}
    bad:  {error: bad_credentials, test: test_change_password_bad_old}
    weak: {error: weak_password, test: test_change_password_weak}
```

Her satırın anlamı: `entry` HTTP girişi, `service` kodda yazılacak metot, `steps` kodun sırasıyla yapacağı işler (her biri bir pakete gider), `outcomes` dallar ve her dalın testi. Hata kodu `weak_password` yeni, `bad_credentials` zaten var.

Akışı dosyadan okumak için:

```
$ nightshift layout flow identity.identity.change_password
akış identity.identity.change_password  (arch/flows/identity/identity.yaml:37; değiştirmek için bu dosya)
  giriş   POST /v1/auth/password rotası yok  (kodda yok)
  servis  IdentityService.change_password  (kodda yok)
  adımlar (5)
     1. kullanıcıyı bul
        call: UsersRepo.find_by_email  uses: infra/store:users  out: row
     2. check: row is None or not verify_password(data.old_password, row.password_hash)  raises: bad_credentials
     3. check: len(data.new_password) < 8  raises: weak_password
     4. yeni özeti yaz
        call: UsersRepo.set_password_hash  uses: infra/store:users
     5. yeni parolayı özetle
        call: hash_password  uses: lib/credentials
  dallar
    ok                                   test test_change_password_ok  (testlerde yok)  writes: users
    bad   hata bad_credentials           test test_change_password_bad_old  (testlerde yok)
    weak  hata weak_password             test test_change_password_weak  (testlerde yok)
```

## 2. Eksikleri sor: nightshift layout verify ve plan

Kod yok; `verify` kırmızıdır ve `plan` ne yazılacağını inşa sırasıyla söyler:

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

$ nightshift layout plan identity.identity.change_password
 1. [servis] IdentityService.change_password yok (features/identity/service.py; yer akış dosyasının yolundan)  ← identity.identity.change_password
 2. [servis] features/identity/errors.py: weak_password hata kodu yok  ← identity.identity.change_password
 3. [giriş] POST /v1/auth/password rotası yok  ← identity.identity.change_password
 4. [giriş] interface/http/errors.py STATUS: weak_password -> HTTP durumu  ← identity.identity.change_password
 5. [test] test_change_password_bad_old (bad)  ← identity.identity.change_password
 6. [test] test_change_password_ok (ok)  ← identity.identity.change_password
 7. [test] test_change_password_weak (weak)  ← identity.identity.change_password
```

Liste sıradır: önce servis ve hata kodu, sonra giriş, en son testler. Standardın "alttan üste" kuralı budur: önce kullanılan parça (infra, lib), sonra kullanan (servis), sonra giriş, sonra testler. Her adımdan sonra `plan` kısalır.

## 3. Infra: depo metodu

Akış `UsersRepo.set_password_hash` adında bir depo metodu ister. Depo model alır, model döner; kısmi güncelleme adıyla yazılır (`set_status`, `set_password_hash`), tek `dict` ya da `**kwargs` yoktur (C4). `src/app/infra/store/repos/users.py` dosyasına eklenir:

```python
    async def set_password_hash(self, user_id: str, password_hash: str) -> None:
        for row in self.rows:
            if row.id == user_id:
                row.password_hash = password_hash
```

Bu örnek bellekte çalışan bir depodur; gerçek projede sorgu burada yazılır. Depo iş kuralı bilmez: yalnız kaydeder.

## 4. Servis: hata kodu, şema, metot

Hata kodu feature'ın `errors.py` dosyasındadır (HTTP durumu yok; durum tek tabloda):

```python
class IdentityErrorCode(str, Enum):
    email_taken = "email_taken"
    bad_credentials = "bad_credentials"
    no_session = "no_session"
    weak_password = "weak_password"
```

`schema.py` yalnız `*In` ve `*Out` taşır (C3). Yeni giriş `ChangePasswordIn`:

```python
@dataclass
class ChangePasswordIn:
    email: str
    old_password: str
    new_password: str
```

`features/identity/__init__.py` yüzeyi (`__all__`) yeni tipi açar: `from .schema import ChangePasswordIn, CredentialsIn` ve `__all__ = ["ChangePasswordIn", "CredentialsIn", "IdentityService"]`. Servis metodu `*In` alır ve `*Out` ya da `None` döner (C2); akış tek metotta okunur: yükle → karar → depoya ver.

```python
    async def change_password(self, data: ChangePasswordIn) -> None:
        row = await self.users.find_by_email(data.email)
        if row is None or not verify_password(data.old_password, row.password_hash):
            raise IdentityError(Code.bad_credentials)
        if len(data.new_password) < 8:
            raise IdentityError(Code.weak_password)
        await self.users.set_password_hash(row.id, hash_password(data.new_password))
```

Servis yazıldı; `plan` kısaldı ve `verify` servis ile hata kodlarını artık görüyor:

```
$ nightshift layout plan
 1. [giriş] POST /v1/auth/password rotası yok  ← identity.identity.change_password
 2. [giriş] interface/http/errors.py STATUS: weak_password -> HTTP durumu  ← identity.identity.change_password
 3. [test] test_change_password_bad_old (bad)  ← identity.identity.change_password
 4. [test] test_change_password_ok (ok)  ← identity.identity.change_password
 5. [test] test_change_password_weak (weak)  ← identity.identity.change_password

$ nightshift layout verify --all identity.identity.change_password
✗ identity.identity.change_password
   ✓ şema         geçerli
   ✗ giriş        POST /v1/auth/password rotası yok
   ✓ servis       IdentityService.change_password  features/identity/service.py:31
   ✓ adımlar      2/2 kodda
   ✓ sıra         5 adım kodla aynı sırada (kodda ayrıca 1 adım; dosyaya eklemek için: nightshift layout draft --sync identity.identity.change_password)
   ✓ dallar       her hata dalı kodda
   ✗ dal ok       test_change_password_ok yok
   ✗ dal bad      test_change_password_bad_old yok
   ✗ dal weak     test_change_password_weak yok
verify: 0/1 akış tam
```

`adımlar 2/2`: akışın bildirdiği iki paket (`infra/store:users`, `lib/credentials`) kodda gerçekten kullanılıyor. `sıra` satırındaki "kodda ayrıca 1 adım" kodun `check` içinde bir `verify_password` çağrısı yaptığını, ama bunun akış dosyasında ayrı bir adım olmadığını söyler. Bu bilgidir, hata değildir; bunu bir sonraki adımlarda `draft --sync` ile düzelteceğiz.

## 5. Giriş: rota ve HTTP durumu

Giriş ince yazılır: girdiyi al, servisi çağır, dön. `try` yazılmaz; hata `AppError` olarak yukarı çıkar (C1). `interface/api/routes/identity.py` dosyasına:

```python
@router.post("/password", operation_id="change_password")
async def change_password(data: ChangePasswordIn, c: Container = Depends(container)):
    await c.identity.change_password(data)
```

(Dosyanın başındaki import `ChangePasswordIn`'i de alır.) Yeni hata kodu için `interface/http/errors.py` içindeki `STATUS` tablosuna bir satır eklenir; HTTP'den giren her akışın hata kodu orada olmalıdır (F8). Rotanın tam yolu yüzey öneki `/v1` + router öneki `/auth` + uç `/password`'dür; akış dosyasındaki `entry` bu tam yolu yazar.

```python
STATUS: dict[str, int] = {
    "email_taken": 409,
    "bad_credentials": 401,
    "no_session": 404,
    "weak_password": 422,
}
```

`routes/identity.py` zaten `HANDLERS` listesinde kayıtlı olduğu için (S3) yeni bir kayıt gerekmez. Başka dosyadaki yeni bir rota dosyası olsaydı `app.py` `HANDLERS` listesine bir satır eklenirdi.

## 6. Testler: her dal bir test

Akış her dalın testini adıyla bağlamıştı; üç testi `tests/unit/features/identity/test_service.py` dosyasına yazarız (test klasörü kaynak ağacının aynasıdır: `tests/<grup>/<katman>/<paket>/`):

```python
def test_change_password_ok():
    svc = make()
    run(svc.register(CredentialsIn("a@example.com", "pw")))
    run(svc.change_password(ChangePasswordIn("a@example.com", "pw", "long-enough-1")))
    assert run(svc.login(CredentialsIn("a@example.com", "long-enough-1"))).token


def test_change_password_bad_old():
    svc = make()
    run(svc.register(CredentialsIn("a@example.com", "pw")))
    with pytest.raises(IdentityError) as exc:
        run(svc.change_password(ChangePasswordIn("a@example.com", "nope", "long-enough-1")))
    assert exc.value.code == "bad_credentials"


def test_change_password_weak():
    svc = make()
    run(svc.register(CredentialsIn("a@example.com", "pw")))
    with pytest.raises(IdentityError) as exc:
        run(svc.change_password(ChangePasswordIn("a@example.com", "pw", "short")))
    assert exc.value.code == "weak_password"
```

Hata dalı testi, dalın hata kodunu söyler (`exc.value.code == "..."`): `nightshift layout audit` testin dalı gerçekten sınayıp sınamadığını bu izden anlar. `ok` dalının testi yalnız "hata yok" demez, etkiyi doğrular (yeni parolayla giriş çalışır).

Artık `plan` boştur ve `verify --run` testleri de koşar:

```
$ nightshift layout plan
plan: eksik yok (akışlar kodda ve testte karşılıklı)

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

`--run` her dalın testini `arch/architecture.yaml` içindeki `tests.run` komutuyla (`python -m pytest -q {ids}`) koşar; ortamda `pytest` kurulu olmalıdır. Makinede `python` yoksa (yalnız `python3` varsa) komut koşmaz ve `verify --run` çıkış 2 ile `öneri: "python3 -m pytest -q {ids}"` der; `tests.run` satırını düzeltin.

## 7. Akış dosyasını koda eşitle

Önce 1-6. adımların değişikliğini commit'leyin (`git add -A && git commit -m "feat: parola değiştirme"`): `flow-diff` çalışma ağacını `HEAD`'le karşılaştırır, commit'lenmemiş akış dosyası "akış eklendi" görünür ve eşitleme sonucu ayırt edilemez.

Kod `check` içinde `verify_password` çağırıyor, akış dosyası bunu ayrı bir adım olarak yazmamıştı. Bunu elle düzeltmeyin; `draft --sync` adımları koddan yeniden yazar, `do` cümlelerini korur:

```
$ nightshift layout draft --sync identity.identity.change_password
identity.identity.change_password: 5 adım → 6 adım (açıklaması korunan 3); yazıldı: arch/flows/identity/identity.yaml
dallar, giriş ve testler değişmedi; yeni adımlara 'do' yazmak isteğe bağlı (nightshift layout flow-diff ile denetle)
```

Dosyaya şu satır eklendi:

```yaml
    - {call: "verify_password", uses: "lib/credentials"}
```

Bu değişiklik onay gerektirir mi? `flow-diff` söyler:

```
$ nightshift layout flow-diff
✓ arch/flows/identity/identity.yaml change_password: adımlar koda eşitlendi (dallar, testler, paketler aynı; onay gerekmez)
flow-diff: adımlar koda eşitlendi, niyet aynı
```

Eşitlemeyi de commit'ledikten sonra (iki commit: özellik ve eşitleme), aynı akış dosyası işin tabanına, yani ilk commit'e (`flow-diff --base HEAD~2`) göre karşılaştırılsaydı, yeni bir akış eklendiği için niyet değişikliği olurdu ve `nightshift close` insan onayı isterdi:

```
$ nightshift layout flow-diff --base HEAD~2
✗ arch/flows/identity/identity.yaml change_password: akış eklendi
flow-diff: niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)
```

Bu doğrudur: yeni bir giriş ve yeni bir hata kodu, sistemin dışa verdiği sözleşmeyi genişletir. Onay istemesi tasarım gereğidir ([contracts.md](contracts.md)).

## 8. Son denetim: nightshift layout check

```
$ nightshift layout check
uyarı  [AR] arch/entries.yaml: kodla uyuşmuyor (3 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
uyarı  [AR] arch/auth.yaml: kodla uyuşmuyor (3 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
uyarı  [AR] arch/tests.yaml: kodla uyuşmuyor (5 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
uyarı  [AR] arch/packages/infra.store.yaml: kodla uyuşmuyor (3 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
uyarı  [AR] arch/packages/lib.credentials.yaml: kodla uyuşmuyor (4 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
uyarı  [AR] arch/packages/features.identity.yaml: kodla uyuşmuyor (3 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
layout: 0 hata, 6 uyarı
```

Hata yok: katman, ad, içerik ve şekil kuralları geçti. Altı `AR` uyarısı, türetilen haritanın (giriş listesi, test özeti, paket kartları) yeni koda göre bayatladığını söyler. Türetilen dosyalar elle düzenlenmez ve görev dalında yazılmaz (paralel dallar aynı dosyayı yazar, birleşmede çakışırdı); ana dalda `nightshift layout facts` yeniler. Gerçek akışta `nightshift close --merge` birleşmeden sonra bunu kendisi yapar. Elle yenilemek:

```
$ nightshift layout facts
facts: arch/entries.yaml, arch/auth.yaml, arch/tests.yaml, arch/packages/infra.store.yaml, arch/packages/lib.credentials.yaml, arch/packages/features.identity.yaml yenilendi

$ nightshift layout check
layout: 0 hata, 0 uyarı
```

`arch/entries.yaml`'a yeni giriş kendiliğinden eklendi (kimse yazmadı, koddan türedi):

```diff
-# özet: http 3 · akışı olan 3, akışsız 0 · testi bulunmayan 3
+# özet: http 4 · akışı olan 4, akışsız 0 · testi bulunmayan 4
 ...
+    - {at: "POST /v1/auth/password", code: "src/app/interface/api/routes/identity.py:26", auth: "public", flow: "identity.identity.change_password", tests: {}}
```

(`auth: "public"` bu örnek uygulamada hiçbir ucun koruyucusu olmadığı içindir; gerçek projede `Depends(caller)` koruyucusu görünür.)

## Özet: sıra

| Adım | Ne | Komut |
|---|---|---|
| 1 | Niyeti akış dosyasına yaz | (dosya) |
| 2 | Eksikleri gör | `nightshift layout verify`, `nightshift layout plan` |
| 3 | Infra parçası | (kod) |
| 4 | Hata kodu, şema, servis | (kod), `nightshift layout plan` |
| 5 | Giriş ve HTTP durumu | (kod) |
| 6 | Her dalın testi | (kod), `nightshift layout verify --run` |
| 7 | Akışı koda eşitle | `nightshift layout draft --sync`, `nightshift layout flow-diff` |
| 8 | Son denetim | `nightshift layout check`, (ana dalda) `nightshift layout facts` |

Hatırlanacak üç kural: önce niyet, sonra kod (alttan üste); türetilen dosyaya elle dokunulmaz; yeni dal, hata kodu, giriş ya da paket niyet değişikliğidir ve insan onayı ister.

## İlgili

- [contracts.md](contracts.md): akış dosyası biçimi, komutlar, API sözleşmesi
- [features.md](features.md), [interface.md](interface.md), [infra.md](infra.md): her katmanın yazım kuralları
- [../execution/feature-implementation.md](../execution/feature-implementation.md): aynı iş nightshift'in iş akışında (görev, worktree, tester, reviewer)
- [../arch-files.md](../arch-files.md): `arch/` klasörü
