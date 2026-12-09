# Sorun giderme

Bu belge crew bir şey reddettiğinde ya da iş takıldığında ne yapacağını anlatır: çıkış kodları, sık ret mesajlarının gerçek örnekleri, takılan iş (kesik ya da engelli) nasıl çözülür ve kısa bir "Takıldığında" tablosu. Bir hata mesajı alan ve sabah kenara alınmış iş bulan herkes için.

## Çıkış kodları

`crew` komutlarının çıkış kodları:

| Kod | Anlamı | Tipik durum |
|---|---|---|
| 0 | tamam | |
| 1 | ret ya da hata | kapanış eksik, kapı geçmedi, `crew layout check` hata buldu, `crew env check` eksik anahtar buldu (fazla ve boş anahtar yalnız listelenir) |
| 2 | kullanım hatası | yanlış argüman, geçersiz iş kimliği, `.env` bulunamadı |
| 3 | tur sınırı ya da kullanıcı kararı gerekir | `crew round` sınırı aştı; `crew plan advance` kullanıcı kararı bekliyor |
| 4 | süre bütçesi aşıldı | `crew beat` bütçe doldu dedi |
| 5 | çakışma | `crew open` yol kesişimi buldu; `crew take` çakıştı; `crew plan advance` birleşemedi |
| 124 | kapı süre sınırını aştı | `crew gate` komutu `gate_timeout_minutes` içinde bitiremedi |

Örnekler:

```text
$ crew round W-0001      # üçüncü tur
crew: tur sınırı aşıldı: 2 tur yapıldı; dur ve kullanıcıya sor        (çıkış 3)

$ crew open --title x --file src/app/infra/mail/x.py
crew: yol kesişimi, iş açılmadı:
  W-0001: src/app/infra/mail/ ↔ src/app/infra/mail/x.py              (çıkış 5)
```

Guard'ların reddi (hook) çıkış koduyla ayrı çalışır: Claude Code aracı çalıştırmaz ve ajana gerekçeyi gösterir. Rol başına kuralların tamamı [agents.md](agents.md#rol-başına-izin-tablosu) ve [safety.md](safety.md) içindedir.

## Sık ret mesajları

### Guard reddi: komut

```text
guard_bash: crew:tester: izin listesinde olmayan komut: rm
```

Tester ve reviewer yalnız okuyan komutları ve projenin test ve lint komutlarını koşar. Komut gerçekten gerekiyorsa ajan `crew block W-xxxx yetki-yok "<ne gerekiyor>"` yazar. Beklenmedik bir ret görürsen ve kural yanlış görünüyorsa `/crew:issue` ile bildir.

```text
guard_bash: crew:tester: yönlendirme, heredoc ve süreç değiştirme engelli — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi crew gate W-xxxx test -- <yol> ile koş
guard_bash: crew:writer: yönlendirme, heredoc ve süreç değiştirme engelli — dosya değiştirmek için Edit/Write aracını kullan; çok satırlı commit mesajı için birden çok -m ver; testi crew gate W-xxxx test -- <yol> ile koş
guard_bash: crew:reviewer: komut değiştirme ya da değişken genişletme engelli — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi crew gate W-xxxx test -- <yol> ile koş
```

`>`, `<`, heredoc, `$(...)`, `${...}`, `#` yorumu ve `&` bütün alt ajan rollerinde yasaktır (writer dahil). Mesajın sonundaki ipucu rolüne göredir: yazan roller Edit/Write kullanır, okuyan roller Read/Grep ya da `sed -n`. Yalnız `2>&1` ve `> /dev/null` serbesttir.

```text
guard_bash: crew:writer: git push yazara kapalı; dışa açık işlem ana oturumun ve kullanıcının
guard_bash: crew:writer: crew close yazara kapalı; işi ana oturum yürütür
guard_bash: crew:writer: gh yazara kapalı (PR, sürüm, API dışa açık işlemdir)
guard_bash: crew:writer: git switch yazara kapalı: dal, etiket ve uzak depo kararı kullanıcının; commit iş dalında kalır
```

Bunlar bilerek kapalıdır: push, PR, dal kararı ve iş yaşam döngüsü senin ya da ana oturumun işidir. Yapılacak bir şey yok; ajan commit'i iş dalında bırakır.

```text
guard_bash: crew:writer: iş kayıtları, plan, kararlar ve taban listesi yazara kapalı (crew komutları yazar)
guard_bash: crew:writer: crew plan add yalnız ana oturumun (koordinatör); okuma: crew plan [tasks|show|check]
guard_bash: crew:tester: tester bayrak açmaz; kırmızı kapıyı raporla
guard_bash: crew:tester: crew report tek bir --role tester ile (verilen: reviewer)
```

Plan ve iş kaydı dosyalarına elle ya da Bash ile yazılmaz. Rapor kendi rolünle bağlanır.

```text
guard_bash: crew:tester: .env değeri okunmaz ve elle yazılmaz: anahtar adları, dolu/boş ve eksikler için crew env keys | crew env check
guard_read: crew:writer: .env değeri okunmaz; anahtar adları, dolu/boş ve eksikler için crew env keys | crew env check
```

`.env` değeri writer, tester ve reviewer'a kapalıdır (deployer için `crew env` komutunun kendisi de kapalıdır: "crew env deployer'a kapalı"). Eksik değişkeni `crew env check` ile gör; değeri sen girersin ([getting-started.md](getting-started.md#env)).

```text
guard_bash: crew:deployer: docker compose yalnız 'config --quiet' (doğrulama); container başlatmak, kurmak ve çekmek kullanıcının ya da tester'ın
guard_bash: crew:deployer: izin listesinde olmayan komut: ssh (deployer okur ve doğrular; koşturmaz)
guard_bash: crew:deployer: /x/proj/.env: iş worktree'sinin (/x/proj-wt/W-0001) dışında
```

Deployer yalnız dosya yazar ve statik doğrular; container, sunucu ve ağ senin işindir ([workflows/deploy.md](workflows/deploy.md)).

```text
guard_bash: crew deposuna issue yalnız crew issue send ile açılır (metin temizlenir ve önce kullanıcıya gösterilir): crew issue draft → crew issue show → kullanıcı onayı → crew issue send
```

crew deposuna `gh issue create` çalışmaz. `crew issue draft`, gösterme, onay, `crew issue send` sırasını izle.

### Guard reddi: dosya yazma

```text
guard_scope: src/app/features/identity/service.py W-0002 iş kaydında yok (izinli: src/app/lib/passwords/, tests/unit/lib/passwords/); crew block yetki-yok ile dur
```

Dosya işin kapsamında değil. Gerçekten gerekliyse: plan görevine bağlı işte görev değiştiyse (`crew plan edit`) `crew rescope W-xxxx` kapsamı görevin dosyalarıyla eşitler (ana oturum). Plan dışı işte `crew rescope` dosya eklemez, yalnız kapı komutunu ve sınıfı `ownership.yaml`'ın bugünkü hâline getirir; dosya eklemek için işi iptal edip yeniden aç. Ajan işi iptal etmez, kapsam dışına yazmaz; plan görevindeyse `crew flag`, değilse `crew block W-xxxx yetki-yok` açar.

```text
guard_scope: src/app/lib/passwords/utils.py kapalı yerleşime uymuyor: [A2] yasak dosya adı 'utils': torba ad; yeri crew layout scaffold ile aç, olmuyorsa crew block yetki-yok ile dur
guard_scope: crew:tester dosya değiştiremez
```

Yeni paketi elle klasör açarak değil `crew layout scaffold` ile aç; torba adlar (`utils`, `helpers`, `common` …) yasaktır.

### Kapanış reddi (`crew close`)

```text
crew: W-0001 kapatılamaz, eksikler:
  - dalda commit yok (yazar değişiklik yapmadı); değişiklik gerekmiyorsa: crew close W-0001 --abandon --why "<neden gerekmedi>"
  - tester raporu yok
  - reviewer raporu yok
```

Her satır bir eksiktir; sırayla gider:

| Mesaj | Ne yapılır |
|---|---|
| `tester raporu yok` / `tester raporu bayat` | Tester'ı (yeniden) çağır; yazar commit attıysa rapor bayatlar |
| `tester raporu kirli ağaçta alınmış` | Ağacı temizle (commit), tester'ı yeniden çağır |
| `kapı geçmedi: test (fail)` | Hatayı düzelt (yeni tur); kapı ortam yüzündense servisleri başlat |
| `reviewer raporu yok` / `bayat` / `reviewer hükmü: düzeltilmeli` | Reviewer'ı çağır ya da bulguları düzelt (tur aç) |
| `insan onayı yok` | Risk sınıfı onay istiyor: `crew approve W-xxxx --why "..."` (yalnız sen) |
| `insan onayı bayat (onaydan sonra commit değişti)` | Yeniden onay ver |
| `iş kaydı dışında değişiklik: ...` | O dosyaları geri al; plan görevindeki işte kapsam görevden daraldıysa `crew rescope`; plan dışı işte iptal edip yeniden aç |
| `mimari [X] ...` | `crew layout check` hatası; kural kodunun anlamı [backend/rules.md](backend/rules.md) |
| `iş engelli: ...` | Önce engeli çöz (aşağıda) |
| `dalda commit yok` | Değişiklik gerekmiyorsa `crew close --abandon --why "..."` |

İnsan onayı satırının sonunda "— gerekçe: ..." varsa onayı hangi değişikliğin istediğini gösterir (örneğin `arch/architecture.yaml değişti`, kırıcı API değişikliği, akış niyeti).

### Diğer sık mesajlar

| Mesaj | Anlamı ve çözümü |
|---|---|
| `crew: plan yok: önce crew plan init` | Projede plan yok; `/crew:shape` ya da `crew plan init` |
| `crew: W-0001 kapalı (cancelled); yeni iş aç` | Kapalı iş değiştirilemez; devamı yeni iş |
| `crew: P0 sürüyor; faz bitmeden geçilmez (crew next)` | Faz bitmeden `crew plan advance` çalışmaz; `crew next` ne beklendiğini söyler |
| `crew: W-0002 bir plan görevine bağlı değil; crew block kullan` | `crew flag` yalnız plan görevindeki işte çalışır |
| `ortam hazır değil: testler bağlanamadı` | Test kırmızı değil, koşulamadı; veritabanını/servisleri başlat ([getting-started.md](getting-started.md#veritabanı)) |
| `crew env: projede .env dosyası yok` (çıkış 2) | `.env.example`'dan `.env` oluştur |
| `[P4] .env: sır dosyası depoda` | `.env`'i `.gitignore`'a ekle; sır git geçmişindeyse değiştir (rotate) |
| `envanterde yok` | Paketi `crew layout scaffold` ile aç; elle klasör açma |

## Takılan iş

İş şu durumlarda takılır:

### Kesik (`stalled`)

Ajan yaşam sinyali (`crew beat`) 30 dakika (`stale_after_seconds`) yazmazsa kilit eskir. Kilit kendiliğinden düşmez: `crew status` ya da `crew next` çalışınca kilidi düşürür ve işi `stalled` yapar (`crew digest` yalnız gösterir, durumu değiştirmez). Ajan ölmüş, oturum kapanmış ya da makine uyumuştur. Örnek:

```text
açık iş: 1
  W-0001 [stalled] kilit=yok tur=2 P0-I01 Mail paketi aç
KESİK W-0001: kilit düşmüş; crew claim W-0001
```

Çözüm: `crew claim W-0001` işi devralır (kilidi yeniden alır, süre bütçesi bugünden başlar). Vazgeçersen `crew cancel W-0001 "<not>"`. Claim başka işle yol kesişiyorsa çıkış 5 verir.

### Engelli (`blocked`)

Ajan bir şeye ihtiyaç duyar ve `crew block` yazar. Beş durum vardır:

| Durum | Anlamı | Sen ne yaparsın |
|---|---|---|
| `eksik-baglam` | Görev mesajında iş kimliği, worktree ya da dosya listesi eksik | Eksik bilgiyi ver |
| `yetki-yok` | İş kaydı dışında dosya ya da dışa açık işlem gerekiyor | Plan görevindeyse `crew plan edit` + `crew rescope`; değilse işi iptal edip dosyayla yeniden aç; ya da işlemi kendin yap |
| `karar-celiskisi` | Kural ile görev çelişiyor ya da ürün kararı gerekiyor | Kararı ver |
| `dogrulama-basarisiz` | Kapı geçmiyor, tur ya da süre sınırı aşıldı, ortam çalışmıyor | Nedene göre düzelt |
| `bagimlilik-bekliyor` | İş başka görevin bitmesini bekliyor (`crew flag`) | Öneri görevini onayla (`crew plan approve`) |

Engelin sorusunu `crew status` ya da `/crew:work` gösterir:

```text
ENGEL W-0001 (karar-celiskisi): Posta sağlayıcısı belirsiz: hangisi?
```

Cevapladıktan sonra `crew claim W-0001` işi geri alır; tur sayacı sıfırlanır. Süre bütçesi aşıldıysa (çıkış 4) claim yeni bütçeyle başlatır.

### Tur sınırı

İki düzeltme turundan sonra da kırmızıysa iş sana döner (çıkış 3). Hatanın nedenini oku: kural mı yanlış, görev mi belirsiz, test mi hatalı? Gerekirse görevi `crew plan edit` ile düzelt, ya da işi iptal edip yeniden aç. Onaylı planda iş kenara alınır ve sabah raporuna düşer ([workflows/overnight.md](workflows/overnight.md)).

### Birleşmeyen iş

`crew close --merge` çakışırsa iş kapanmış kalır, olay `merge_failed` yazılır ve `crew next` çözülene kadar yeni görev vermez. Dal duruyor; çakışmayı sen çözersin, ana oturum çözmez.

## Takıldığında

| Durum | Ne yapılır |
|---|---|
| İş bekliyor, neden belli değil | `/crew:work` |
| İşi bırakmak istiyorsun | `crew cancel <iş> <not>` (yalnız sen çağırabilirsin) |
| Sonraki faz açılmıyor | Etkin fazı bitir; onaylı planda `crew plan advance`, değilse `crew archive` sonra `crew plan phase P<n> --activate`. Vazgeçtiysen görevlerini `crew plan drop` ile düşür |
| "Envanterde yok" hatası | Paketi `crew layout scaffold` ile aç; elle klasör açma |
| Eski kod ihlal veriyor | Taban listesi yokken `crew layout baseline` bugünkü ihlalleri dondurur; liste varken yeni ihlali `--accept-growth` olmadan reddeder (önce düzelt; büyütmek insan kararıdır ve kapanışta onay ister) |
| Harita güncel değil | `crew layout facts` türetilen dosyaları yeniden üretir |
| crew'un kendi kuralı engelliyor | `/crew:issue`: ajan taslak yazar, sen onaylarsan gönderilir |

## İlgili

[agents.md](agents.md), [safety.md](safety.md), [concepts.md](concepts.md), [commands/crew.md](commands/crew.md).
