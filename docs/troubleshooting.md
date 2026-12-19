# Sorun giderme

Bu belge nightshift bir şey reddettiğinde ya da iş takıldığında ne yapacağını anlatır: çıkış kodları, sık ret mesajlarının gerçek örnekleri, takılan iş (kesik ya da engelli) nasıl çözülür ve kısa bir "Takıldığında" tablosu. Bir hata mesajı alan ve sabah kenara alınmış iş bulan herkes için.

## Çıkış kodları

`nightshift` komutlarının çıkış kodları:

| Kod | Anlamı | Tipik durum |
|---|---|---|
| 0 | tamam | |
| 1 | ret ya da hata | kapanış eksik, kapı geçmedi, `nightshift layout check` hata buldu, `nightshift env check` eksik anahtar buldu (fazla ve boş anahtar yalnız listelenir) |
| 2 | kullanım hatası | yanlış argüman, geçersiz iş kimliği, `.env` bulunamadı |
| 3 | tur sınırı ya da kullanıcı kararı gerekir | `nightshift round` sınırı aştı; `nightshift plan advance` kullanıcı kararı bekliyor |
| 4 | süre bütçesi aşıldı | `nightshift beat` bütçe doldu dedi |
| 5 | çakışma | `nightshift open` yol kesişimi buldu; `nightshift take` çakıştı; `nightshift plan advance` birleşemedi |
| 124 | kapı süre sınırını aştı | `nightshift gate` komutu `gate_timeout_minutes` içinde bitiremedi |

Örnekler:

```text
$ nightshift round W-0001      # üçüncü tur
nightshift: tur sınırı aşıldı: 2 tur yapıldı; dur ve kullanıcıya sor        (çıkış 3)

$ nightshift open --title x --file src/app/infra/mail/x.py
nightshift: yol kesişimi, iş açılmadı:
  W-0001: src/app/infra/mail/ ↔ src/app/infra/mail/x.py              (çıkış 5)
```

Guard'ların reddi (hook) çıkış koduyla ayrı çalışır: Claude Code aracı çalıştırmaz ve ajana gerekçeyi gösterir. Rol başına kuralların tamamı [agents.md](architecture/agents.md#rol-başına-izin-tablosu) ve [safety.md](architecture/safety.md) içindedir.

## Sık ret mesajları

### Guard reddi: komut

```text
guard_bash: nightshift:tester: izin listesinde olmayan komut: rm
```

Tester ve reviewer yalnız okuyan komutları ve projenin test ve lint komutlarını koşar. Komut gerçekten gerekiyorsa ajan `nightshift block W-xxxx yetki-yok "<ne gerekiyor>"` yazar. Beklenmedik bir ret görürsen ve kural yanlış görünüyorsa `/nightshift:issue` ile bildir.

```text
guard_bash: nightshift:tester: yönlendirme, heredoc ve süreç değiştirme engelli — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi nightshift gate W-xxxx test -- <yol> ile koş
guard_bash: nightshift:writer: yönlendirme, heredoc ve süreç değiştirme engelli — dosya değiştirmek için Edit/Write aracını kullan; çok satırlı commit mesajı için birden çok -m ver; testi nightshift gate W-xxxx test -- <yol> ile koş
guard_bash: nightshift:reviewer: komut değiştirme ya da değişken genişletme engelli — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi nightshift gate W-xxxx test -- <yol> ile koş
```

`>`, `<`, heredoc, `$(...)`, `${...}`, `#` yorumu ve `&` bütün alt ajan rollerinde yasaktır (writer dahil). Mesajın sonundaki ipucu rolüne göredir: yazan roller Edit/Write kullanır, okuyan roller Read/Grep ya da `sed -n`. Yalnız `2>&1` ve `> /dev/null` serbesttir.

```text
guard_bash: nightshift:writer: git push yazara kapalı; dışa açık işlem ana oturumun ve kullanıcının
guard_bash: nightshift:writer: nightshift close yazara kapalı; işi ana oturum yürütür
guard_bash: nightshift:writer: gh yazara kapalı (PR, sürüm, API dışa açık işlemdir)
guard_bash: nightshift:writer: git switch yazara kapalı: dal, etiket ve uzak depo kararı kullanıcının; commit iş dalında kalır
```

Bunlar bilerek kapalıdır: push, PR, dal kararı ve iş yaşam döngüsü senin ya da ana oturumun işidir. Yapılacak bir şey yok; ajan commit'i iş dalında bırakır.

```text
guard_bash: nightshift:writer: iş kayıtları, plan, kararlar ve taban listesi yazara kapalı (nightshift komutları yazar)
guard_bash: nightshift:writer: nightshift plan add yalnız ana oturumun (koordinatör); okuma: nightshift plan [tasks|show|check]
guard_bash: nightshift:tester: tester bayrak açmaz; kırmızı kapıyı raporla
guard_bash: nightshift:tester: nightshift report tek bir --role tester ile (verilen: reviewer)
```

Plan ve iş kaydı dosyalarına elle ya da Bash ile yazılmaz. Rapor kendi rolünle bağlanır.

```text
guard_bash: nightshift:tester: .env değeri okunmaz ve elle yazılmaz: anahtar adları, dolu/boş ve eksikler için nightshift env keys | nightshift env check
guard_read: nightshift:writer: .env değeri okunmaz; anahtar adları, dolu/boş ve eksikler için nightshift env keys | nightshift env check
```

`.env` değeri writer, tester ve reviewer'a kapalıdır (deployer için `nightshift env` komutunun kendisi de kapalıdır: "nightshift env deployer'a kapalı"). Eksik değişkeni `nightshift env check` ile gör; değeri sen girersin ([before-you-start.md](before-you-start.md#env)).

```text
guard_bash: nightshift:deployer: docker compose yalnız 'config --quiet' (doğrulama); container başlatmak, kurmak ve çekmek kullanıcının ya da tester'ın
guard_bash: nightshift:deployer: izin listesinde olmayan komut: ssh (deployer okur ve doğrular; koşturmaz)
guard_bash: nightshift:deployer: /x/proj/.env: iş worktree'sinin (/x/proj-wt/W-0001) dışında
```

Deployer yalnız dosya yazar ve statik doğrular; container, sunucu ve ağ senin işindir ([deploy/workflow.md](deploy/workflow.md)).

```text
guard_bash: nightshift deposuna issue yalnız nightshift issue send ile açılır (metin temizlenir ve önce kullanıcıya gösterilir): nightshift issue draft → nightshift issue show → kullanıcı onayı → nightshift issue send
```

nightshift deposuna `gh issue create` çalışmaz. `nightshift issue draft`, gösterme, onay, `nightshift issue send` sırasını izle.

### Guard reddi: dosya yazma

```text
guard_scope: src/app/features/identity/service.py W-0002 iş kaydında yok (izinli: src/app/lib/credentials/, tests/unit/lib/credentials/); nightshift block yetki-yok ile dur
```

Dosya işin kapsamında değil. Gerçekten gerekliyse: plan görevine bağlı işte görev değiştiyse (`nightshift plan edit`) `nightshift rescope W-xxxx` kapsamı görevin dosyalarıyla eşitler (ana oturum). Plan dışı işte ana oturum dosyayı `nightshift rescope W-xxxx --file <yol> --why "<neden>"` ile ekler (çakışma ve sınıf denetlenir). Ajan işi iptal etmez, kapsam dışına yazmaz; plan görevindeyse `nightshift flag`, değilse `nightshift block W-xxxx yetki-yok` açar.

```text
guard_scope: src/app/lib/credentials/utils.py kapalı yerleşime uymuyor: [A2] yasak dosya adı 'utils': torba ad; yeri nightshift layout scaffold ile aç, olmuyorsa nightshift block yetki-yok ile dur
guard_scope: nightshift:tester dosya değiştiremez
```

Yeni paketi elle klasör açarak değil `nightshift layout scaffold` ile aç; torba adlar (`utils`, `helpers`, `common` …) yasaktır.

### Kapanış reddi (`nightshift close`)

```text
nightshift: W-0001 kapatılamaz, eksikler:
  - dalda commit yok (yazar değişiklik yapmadı); değişiklik gerekmiyorsa: nightshift close W-0001 --abandon --why "<neden gerekmedi>"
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
| `insan onayı yok` | Risk sınıfı onay istiyor: `nightshift approve W-xxxx --why "..."` (yalnız sen) |
| `insan onayı bayat (onaydan sonra commit değişti)` | Yeniden onay ver |
| `türetilen dosya iş dalında: ...` | Türetilen `arch/` dosyası iş dalına girmiş; mesajdaki `git checkout`/`git rm` komutuyla geri al ve commit'le. Kapanış onları ana dalda yeniler |
| `iş kaydı dışında değişiklik: ...` | O dosyaları geri al; plan görevindeki işte kapsam görevden daraldıysa `nightshift rescope`; plan dışı işte dosya gerçekten gerekliyse `nightshift rescope W-xxxx --file <yol> --why "<neden>"` |
| `mimari [X] ...` | `nightshift layout check` hatası; kural kodunun anlamı [backend/rules.md](backend/rules.md) |
| `iş engelli: ...` | Önce engeli çöz (aşağıda) |
| `dalda commit yok` | Değişiklik gerekmiyorsa `nightshift close --abandon --why "..."` |

İnsan onayı satırının sonunda "— gerekçe: ..." varsa onayı hangi değişikliğin istediğini gösterir (örneğin `arch/architecture.yaml değişti`, kırıcı API değişikliği, akış niyeti).

### Diğer sık mesajlar

| Mesaj | Anlamı ve çözümü |
|---|---|
| `nightshift: plan yok: önce nightshift plan init` | Projede plan yok; `/nightshift:shape` ya da `nightshift plan init` |
| `nightshift: W-0001 kapalı (cancelled); yeni iş aç` | Kapalı iş değiştirilemez; devamı yeni iş |
| `nightshift: P0 sürüyor; faz bitmeden geçilmez (nightshift next)` | Faz bitmeden `nightshift plan advance` çalışmaz; `nightshift next` ne beklendiğini söyler |
| `nightshift: W-0002 bir plan görevine bağlı değil; nightshift block kullan` | `nightshift flag` yalnız plan görevindeki işte çalışır |
| `ortam hazır değil: testler bağlanamadı` | Test kırmızı değil, koşulamadı; veritabanını/servisleri başlat ([before-you-start.md](before-you-start.md#veritabanı)) |
| `nightshift env: projede .env dosyası yok` (çıkış 2) | `.env.example`'dan `.env` oluştur |
| `[P4] .env: sır dosyası depoda` | `.env`'i `.gitignore`'a ekle; sır git geçmişindeyse değiştir (rotate) |
| `envanterde yok` | Paketi `nightshift layout scaffold` ile aç; elle klasör açma |

## Takılan iş

İş şu durumlarda takılır:

### Kesik (`stalled`)

Ajan yaşam sinyali (`nightshift beat`) 30 dakika (`stale_after_seconds`) yazmazsa kilit eskir. Kilit kendiliğinden düşmez: `nightshift status` ya da `nightshift next` çalışınca kilidi düşürür ve işi `stalled` yapar (`nightshift digest` yalnız gösterir, durumu değiştirmez). Ajan ölmüş, oturum kapanmış ya da makine uyumuştur. Örnek:

```text
açık iş: 1
  W-0001 [stalled] kilit=yok tur=2 P0-I01 Mail paketi aç
KESİK W-0001: kilit düşmüş; nightshift claim W-0001
```

Çözüm: `nightshift claim W-0001` işi devralır (kilidi yeniden alır, süre bütçesi bugünden başlar). Vazgeçersen `nightshift cancel W-0001 "<not>"`. Claim başka işle yol kesişiyorsa çıkış 5 verir.

### Engelli (`blocked`)

Ajan bir şeye ihtiyaç duyar ve `nightshift block` yazar. Beş durum vardır:

| Durum | Anlamı | Sen ne yaparsın |
|---|---|---|
| `eksik-baglam` | Görev mesajında iş kimliği ya da istek yok, `show --for` işi bulamadı ya da inceleyici için tester raporu yok | Eksik bilgiyi ver |
| `yetki-yok` | İş kaydı dışında dosya ya da dışa açık işlem gerekiyor | Plan görevindeyse `nightshift plan edit` + `nightshift rescope`; değilse işi iptal edip dosyayla yeniden aç; ya da işlemi kendin yap |
| `karar-celiskisi` | Kural ile görev çelişiyor ya da ürün kararı gerekiyor | Kararı ver |
| `dogrulama-basarisiz` | Kapı geçmiyor, tur ya da süre sınırı aşıldı, ortam çalışmıyor | Nedene göre düzelt |
| `bagimlilik-bekliyor` | İş başka görevin bitmesini bekliyor (`nightshift flag`) | Öneri görevini onayla (`nightshift plan approve`) |

Engelin sorusunu `nightshift status` ya da `/nightshift:work` gösterir:

```text
ENGEL W-0001 (karar-celiskisi): Posta sağlayıcısı belirsiz: hangisi?
```

Cevapladıktan sonra `nightshift claim W-0001` işi geri alır; tur sayacı sıfırlanır. Süre bütçesi aşıldıysa (çıkış 4) claim yeni bütçeyle başlatır.

### Tur sınırı

İki düzeltme turundan sonra da kırmızıysa iş sana döner (çıkış 3). Hatanın nedenini oku: kural mı yanlış, görev mi belirsiz, test mi hatalı? Gerekirse görevi `nightshift plan edit` ile düzelt, ya da işi iptal edip yeniden aç. Onaylı planda iş kenara alınır ve sabah raporuna düşer ([execution/overnight.md](execution/overnight.md)).

### Birleşmeyen iş

`nightshift close --merge` çakışırsa iş kapanmış kalır, olay `merge_failed` yazılır ve `nightshift next` çözülene kadar yeni görev vermez. Dal duruyor; çakışmayı sen çözersin, ana oturum çözmez.

## Takıldığında

| Durum | Ne yapılır |
|---|---|
| İş bekliyor, neden belli değil | `/nightshift:work` |
| İşi bırakmak istiyorsun | `nightshift cancel <iş> <not>` (yalnız sen çağırabilirsin) |
| Sonraki faz açılmıyor | Etkin fazı bitir; onaylı planda `nightshift plan advance`, değilse `nightshift archive` sonra `nightshift plan phase P<n> --activate`. Vazgeçtiysen görevlerini `nightshift plan drop` ile düşür |
| "Envanterde yok" hatası | Paketi `nightshift layout scaffold` ile aç; elle klasör açma |
| Eski kod ihlal veriyor | Taban listesi yokken `nightshift layout baseline` bugünkü ihlalleri dondurur; liste varken yeni ihlali `--accept-growth` olmadan reddeder (önce düzelt; büyütmek insan kararıdır ve kapanışta onay ister) |
| Harita güncel değil | `nightshift layout facts` türetilen dosyaları yeniden üretir |
| `verify-sources` resmî sitede `CERTIFICATE_VERIFY_FAILED` diyor | Python'un sertifika deposu o sitenin ara sertifikasını tanımıyor (tarayıcı ve curl açabilir). Satır `doğrulanamadı` kalır, sayılmaz; aynı metnin başka resmî adresini (mevzuat sitesi) kullan. macOS'ta python.org kurulumunda `Install Certificates.command` depoyu günceller |
| nightshift'in kendi kuralı engelliyor | `/nightshift:issue`: ajan taslak yazar, sen onaylarsan gönderilir |

## İlgili

[agents.md](architecture/agents.md), [safety.md](architecture/safety.md), [concepts.md](concepts.md), [commands/nightshift.md](commands/nightshift.md).
