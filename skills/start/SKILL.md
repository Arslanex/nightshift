---
name: start
description: Bir isteği nightshift akışıyla yürütür: iş aç, yaz, test et, gerekirse incele ve onaya götür, kapat. Onaylı fazlı plan varsa sormadan döngüyle sonuna kadar yürütür ve sabah raporu verir. İstek metnini argüman olarak alır; sonuna --plan eklenirse hiçbir şey yazmadan planı gösterir.
argument-hint: <istek> [--plan]
disable-model-invocation: true
---
İstek: $ARGUMENTS

Bu akışı sen yürütürsün; ayrı orkestratör yok. Roller `nightshift:writer` (dağıtım dosyalarında `nightshift:deployer`), `nightshift:tester`, `nightshift:reviewer` alt ajanlarıdır; ajan çağırırken görev mesajına aşağıdaki alanları yaz, çünkü ajan başka bağlam görmez.

0. İstek yeni bir ürün, yeni bir özellik ya da müşteri verisi, ödeme, yetki, veri şeması gibi geri alınması pahalı bir değişiklikse ve henüz şekillendirilmediyse (onaylı `arch/product.md` ya da akışın `intent`'i yok) yazmaya başlama: kullanıcıya `/nightshift:shape <istek>` öner. Küçük ve düşük riskli işte bu adımı atla.
1. İsteği oku. Etkilenen dosyaları bul: harita araçları ve `rg -l` yeter; kaynağı satır satır okuma, kodu yazar okur. İmzası ya da davranışı değişecek fonksiyonu veya sınıfı kullanan dosyaları ve testlerini `rg -l <ad>` ile listeye kat: plansız işin kapsamı sonradan genişlemez. Yine de bir şeye baktıysan 4b'de "Bulgular" olarak geçir. Projede `arch/architecture.yaml` varsa dosya dosya gezme:
   - `nightshift layout anchor` tek ekranlık haritayı verir (paketler, amaçları, bağımlılıklar, akış sayıları). İlgili paket için `nightshift layout anchor <katman/paket>`.
   - İstek bir feature akışını ekliyor, değiştiriyor ya da akışı olmayan bir feature'a dokunuyorsa önce bu becerinin klasöründeki `flows.md`'yi oku: niyet önce yazılır, niyet değişikliği insan onayı ister.
   - Okuma araçları (anchor, flow, api, find, errors, plan, verify) `agents/writer.md`'de anlatılır; sen de aynılarını kullan, dosya açma. Büyük feature'da `anchor <paket> <kavram>` ve `api <paket> <Ad>` ile daralt.
   - Sıra hep alttan üste: önce kullanılan (infra, lib), sonra kullanan (feature, giriş). `nightshift layout packages` kartların durumunu verir; dokunacağın paketin kartı `bayat` ya da `bekliyor` ise kartına güvenme, `api` ile koddan oku ve kullanıcıya kartın gözden geçirilmesini öner (`nightshift layout review` insan kararıdır).
   - `nightshift layout plan <akış>` eksikleri inşa sırasıyla verir; dosya listesini oradan çıkar.
   - Var olan kodu değiştiren istekte `nightshift layout impact <dosyalar>` etkilenen paketleri, akışları ve testleri verir. Etkilenen her akış işin akışıdır.
   `arch/architecture.yaml` yoksa kod tabanı haritasını oku ya da `grep`/`rg` ile ara; kullanıcıya `/nightshift:discover` ile keşfi öner. Dosya listesini yazılı çıkar.
2. `nightshift area <dosyalar...>` çalıştır. Çıktıdan alanı, kural dosyasını, kontrol dosyalarını, riski ve onay gereksinimini al.
   - `split: true` ise yolları ayrık alt işlere böl; her alt iş tek alanın dosyalarını alır. Akış dosyası (`arch/flows/...`) bölünmez: onu teslim eden kodla aynı işte kalır (ayrı akış işi kodun testleri olmadan `flows` kapısını geçemez). nightshift bunu `split` hesabında sayar; birden çok alan varken `split: false` ise `--area` için çıktıdaki `area`'yı kullan (en sıkı alan; sınıf ve onay ondan gelir). Yazara ve inceleyiciye eşleşen bütün alanların kural ve kontrol dosyalarını ver, yalnız `area`'nınkini değil.
   - `unowned` boş değilse ya da `risk` boşsa etkiyi hesaplayamadın: düşük risk sayma, dur ve kullanıcıya sor.
   - `--plan` verildiyse burada dur: alan, dosyalar, risk, hangi adımların inceleme ve onay gerektirdiğini yaz. Hiçbir komut çalıştırma, dosya yazma.
3. **Dal kararı (kullanıcıyla).** İlk işi açmadan önce `git branch --show-current` ile ana dizinin dalına bak. Kullanıcı bu oturumda dal kararını vermediyse tek soru sor: "Biten işler hangi dala birleşsin: şu anki dal (<ad>) mı, yeni bir dal mı (öneri: `<tür>/<konu>`, ör. `feat/odeme-iadesi`)?" Yeni dal derse yalnız onun cevabıyla `git switch -c <ad>`. Karar oturum boyunca geçerlidir; onaylı plan döngüsünde `nightshift close --merge` bu dala birleştirir, plansız işte birleştirme yine kullanıcının sözüyle olur. Plan onayı onaylandığı dala bağlıdır: dal kararını `nightshift plan approve`'dan önce al; onaydan sonra dal değişirse planı yeniden onaylat. İş dalları (`nightshift/W-xxxx`) nightshift'indir, onlara dokunma. PR açma; push, PR ve sürüm etiketi (`git tag`) kullanıcının kararıdır, push isterse yalnız söylediği dala. Onaylı plan döngüsünde kullanıcı yoksa ve dal kararı verilmemişse şu anki dalda kal ve sabah raporuna yaz.
   Commit'ler etiketlidir (`feat`, `fix`, `refactor`, `test`, `docs`, `perf`, `chore`): başlık `<tür>(<katman/paket>): <kısa özet> [W-xxxx]`, gövde değişiklik günlüğü gibi dosya başına `- <dosya>: <ne değişti> — <neden>`. Writer ve deployer bu biçimle yazar; sen de kendi commit'lerinde kullan.
4. Her alt iş için sırayla:
   a. `nightshift open --title "<başlık>" --area <alan> --file <dosya> ... (sınıfı nightshift dosyalardan çıkarır; `--risk` ancak yükseltir) [--flow <feature.kavram.ad> ...]` çalıştır. İşin teslim ettiği ya da etkilediği her akış için `--flow` yaz; nightshift `flows` kapısını ekler ve kapanışta akışın tam olmasını ister. Çıktıdaki worktree yolunu, iş kimliğini ve `inceleyici:` satırını not al. Çıkış kodu 5 ise (yol kesişimi) dur ve kullanıcıya sor.
   b. İşin dosyaları dağıtım dosyasıysa (`deploy/`, `.github/workflows/`, `Dockerfile`, `.dockerignore`, `.env.example`) önce bu becerinin klasöründeki `deploy.md`'yi oku; değilse `nightshift:writer` çağır. Görev mesajı: iş kimliği, worktree yolu, dosyalar, kural dosyası, istek metni ve 1. adımda bulduğun bir şey varsa "Bulgular" (dosya:satır ve ne olduğu; yazar bunları yeniden aramaz).
   c. `nightshift beat <W-xxxx>` çalıştır; ajanlar arasında her geçişte yinele.
   d. `nightshift:tester` çağır. Görev mesajı: iş kimliği, worktree yolu, kapılar (ad ve komut; `nightshift open`/`nightshift take` çıktısındaki `kapılar:` satırı, iş kaydında `gate_commands`: dosyaların düştüğü bütün alanların `lint` ve `test` komutları; `flows` kapısı `nightshift gate W-xxxx flows`). Görev mesajına kapı dışında komut koyma (ham pytest, ortam değişkeni, kapsam ölçümü): koruma reddeder. Ek bir test dosyası gerekiyorsa `nightshift gate W-xxxx test -- <yol>` iste. Tester lint ve test kapılarını `nightshift gate W-xxxx <ad>` ile koşar: asılı komut `gate_timeout_minutes` dolunca durdurulur, kapı "süre aşıldı" ile düşer.
   e. Tester raporu bağlandıktan sonra (paralel değil: inceleyici raporun commit'ini ister), işin `requires.review` ya da `requires.approval` değeri true ise `nightshift:reviewer` çağır (plan onayıyla kapanan riskli iş de inceleme ister). Görev mesajı: iş kimliği, worktree yolu, kural dosyası, kontrol dosyaları, tester raporunun commit kimliği, `base` commit'i. Modeli `nightshift open` çıktısındaki `inceleyici:` satırı verir (`rescope` sonrası onun çıktısındaki): `sonnet` ise `model: sonnet` ile, `opus` ise ajanın kendi modeliyle çağır.
5. Reviewer "düzeltilmeli" derse `nightshift round <W-xxxx>` çalıştır; çıkış 0 ise bulguları görev mesajına koyup `nightshift:writer`'ı (dağıtım işinde `nightshift:deployer`'ı), sonra `nightshift:tester`'ı ve `nightshift:reviewer`'ı yeniden çağır. Yeniden incelemenin görev mesajına önceki incelemenin commit'ini ("önceki inceleme: <commit>") ve kapatılacak must fix'leri yaz; inceleyici yalnız o commit'ten bu yana değişeni ve bu listeyi doğrular. Turlar arasında kodu kendin okuma; yazarın ve inceleyicinin raporu yeter. Çıkış 3 ise (sınır aşıldı) dur ve kullanıcıya sor. Hüküm "uygun" ise tur açma, bulguları 8. adımda özetle (`round` reddeder; kullanıcı yine de isterse onun sözüyle `--why`).
6. `requires.approval` true ise dur. Kullanıcıya neyi onayladığını tek cümleyle söyle ("W-xxxx: <değişikliğin özeti>, risk <sınıf>, commit <kısa kimlik>") ve cevabını bekle. "Evet" derse `nightshift approve <W-xxxx> --why "<kullanıcı sözü>"`, "hayır" derse `nightshift reject <W-xxxx> --why "<neden>"` çalıştır.
7. `nightshift close <W-xxxx>` çalıştır. Reddederse çıktıdaki her eksiği gider (rapor bayatsa tester'ı yeniden çağır) ya da kullanıcıya sor.
8. Kapanan işlerin commit kimliklerini ve dal adlarını (`nightshift/W-xxxx`) kullanıcıya bildir. Plansız işte birleştirme, push ve PR kullanıcının kararıdır; onaylı plan yürütülürken iş yerelde birleşir (`plan.md`), push ve PR yine kullanıcının.

Kullanıcı `.claude/ownership.yaml`'da kapı komutunu ya da sınıfı değiştirdiyse açık iş `nightshift rescope W-xxxx` ile yeni hâli alır; sonra tester'ı yeniden çağır. Yazar kapsam dışı bir dosyaya takıldıysa (ör. değişen fonksiyonun eski testi) işi iptal etme: plansız işte `nightshift rescope W-xxxx --file <yol> --why "<neden>"`, plan görevinde `plan.md`.

Dur ve sor (plansız işte; onaylı plan yürütülürken bunlar kenara alınır, `plan.md`): production'a dokunan istek, onay gerektiren risk sınıfı (6. adım), onaylı bir kararla çelişki, iş kaydı dışına yazma ihtiyacı, herhangi bir `nightshift block` durumu. Bir ajan `nightshift block` yazdıysa `nightshift status` ile engelin durumunu ve sorusunu oku, soruyu kullanıcıya aynen ilet; cevap gelince `nightshift claim <W-xxxx>` ile işi geri al.

Yolları kesişmeyen alt işleri paralel yürüt: a–e adımlarını aynı mesajda ayrı ajan çağrılarıyla başlat.

Onayı yalnız kullanıcı verir: `nightshift approve`, `nightshift reject` ve `nightshift plan approve` yalnız kullanıcının bu oturumda yazdığı sözle çalıştırılır, `--why` onun sözüdür, onaylı plan döngüsü de bunları kendiliğinden hiç çağırmaz; `.claude/plan/` ve `.claude/work/` dosyalarını elle düzenlemez.

`nightshift cancel` yalnız insan içindir. Hiçbir ajan ve bu skill onu çağırmaz; işi bırakmak gerekirse kullanıcıya "iptal için `nightshift cancel <W-xxxx> <not>` yaz" de ve dur.

## Plan varsa (`.claude/plan/index.yaml`)

Faz planlama, plan onayı ya da onaylı planı yürütme ("planı yürüt", "bitir", "ben yokken devam et") istenirse önce bu becerinin klasöründeki `plan.md`'yi oku ve ona göre yürüt.

## nightshift'in kendi engeli

nightshift'in kuralı, yapısı ya da aracı kullanıcının istediği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa (projenin kendi hatası değil): işi kurallara uygun yoldan sürdür, sonra `/nightshift:issue` becerisini izle; kullanıcıya "bunu nightshift deposunda issue olarak açayım mı?" diye sor, yalnız evet derse gönder. Kapanışta `nightshift issue list --pending` boş değilse (alt ajanların taslakları) her biri için sor.
