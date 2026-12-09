---
name: start
description: Bir isteği crew akışıyla yürütür: iş aç, yaz, test et, gerekirse incele ve onaya götür, kapat. Onaylı fazlı plan varsa sormadan döngüyle sonuna kadar yürütür ve sabah raporu verir. İstek metnini argüman olarak alır; sonuna --plan eklenirse hiçbir şey yazmadan planı gösterir.
argument-hint: <istek> [--plan]
disable-model-invocation: true
---
İstek: $ARGUMENTS

Bu akışı sen yürütürsün; ayrı orkestratör yok. Roller `crew:writer` (dağıtım dosyalarında `crew:deployer`), `crew:tester`, `crew:reviewer` alt ajanlarıdır; ajan çağırırken görev mesajına aşağıdaki alanları yaz, çünkü ajan başka bağlam görmez.

0. İstek yeni bir ürün, yeni bir özellik ya da müşteri verisi, ödeme, yetki, veri şeması gibi geri alınması pahalı bir değişiklikse ve henüz şekillendirilmediyse (onaylı `arch/product.md` ya da akışın `intent`'i yok) yazmaya başlama: kullanıcıya `/crew:shape <istek>` öner. Küçük ve düşük riskli işte bu adımı atla.
1. İsteği oku. Etkilenen dosyaları bul. Projede `arch/architecture.yaml` varsa dosya dosya gezme:
   - `crew layout anchor` tek ekranlık haritayı verir (paketler, amaçları, bağımlılıklar, akış sayıları). İlgili paket için `crew layout anchor <katman/paket>`.
   - İstek bir feature akışını ekliyor ya da değiştiriyorsa önce niyeti yaz: `arch/flows/<feature>/<kavram>.yaml` içinde akış (entry, service, kod sırasıyla steps, outcomes; her dalın testi). Kavram, servisin koddaki alt paketidir (düz feature'da feature adı; iç içe alt pakette `<kavram>.<alt>.yaml`, alt klasör açılmaz); yeni alt paket açılacaksa dosya adı onun adıdır. Var olan akışı okumak için `crew layout flow <kimlik> [--part ...]` kullan; dosyayı yalnız değiştirirken aç. Bu klasörün değişmesi insan onayı ister; `arch/flows/<feature>/` klasörünü iş kaydının dosyalarına ekle. Mimari karar gerekiyorsa kullanıcıya sor; `arch/decisions.yaml`'a yalnız onun onayladığını yaz.
   - Okuma araçları (anchor, flow, api, find, errors, plan, verify) `agents/writer.md`'de anlatılır; sen de aynılarını kullan, dosya açma. Büyük feature'da `anchor <paket> <kavram>` ve `api <paket> <Ad>` ile daralt.
   - Sıra hep alttan üste: önce kullanılan (infra, lib), sonra kullanan (feature, giriş). `crew layout packages` kartların durumunu verir; dokunacağın paketin kartı `bayat` ya da `bekliyor` ise kartına güvenme, `api` ile koddan oku ve kullanıcıya kartın gözden geçirilmesini öner (`crew layout review` insan kararıdır).
   - `crew layout plan <akış>` eksikleri inşa sırasıyla verir; dosya listesini oradan çıkar.
   - Var olan kodu değiştiren istekte `crew layout impact <dosyalar>` etkilenen paketleri, akışları ve testleri verir. Etkilenen her akış işin akışıdır.
   - İstek akışı olmayan bir feature'a dokunuyorsa (var olan proje) önce `crew layout draft <feature>` ile taslağı al; `test: eksik` dallarını ve sessiz dalları kodu okuyarak doldur, çıktıdaki her `# ═══ <yol>` bölümü ayrı dosyadır; `arch/flows/<feature>/` klasörünü iş kaydına ekle (onay ister).
   `arch/architecture.yaml` yoksa kod tabanı haritasını oku ya da `grep`/`rg` ile ara; kullanıcıya `/crew:discover` ile keşfi öner. Dosya listesini yazılı çıkar.
2. `crew area <dosyalar...>` çalıştır. Çıktıdan alanı, kural dosyasını, kontrol dosyalarını, riski ve onay gereksinimini al.
   - `split: true` ise yolları ayrık alt işlere böl; her alt iş tek alanın dosyalarını alır.
   - `unowned` boş değilse ya da `risk` boşsa etkiyi hesaplayamadın: düşük risk sayma, dur ve kullanıcıya sor.
   - `--plan` verildiyse burada dur: alan, dosyalar, risk, hangi adımların inceleme ve onay gerektirdiğini yaz. Hiçbir komut çalıştırma, dosya yazma.
3. **Dal kararı (kullanıcıyla).** İlk işi açmadan önce `git branch --show-current` ile ana dizinin dalına bak. Kullanıcı bu oturumda dal kararını vermediyse tek soru sor: "Biten işler hangi dala birleşsin: şu anki dal (<ad>) mı, yeni bir dal mı (öneri: `<tür>/<konu>`, ör. `feat/odeme-iadesi`)?" Yeni dal derse yalnız onun cevabıyla `git switch -c <ad>`. Karar oturum boyunca geçerlidir; onaylı plan döngüsünde `crew close --merge` bu dala birleştirir, plansız işte birleştirme yine kullanıcının sözüyle olur. Plan onayı onaylandığı dala bağlıdır: dal kararını `crew plan approve`'dan önce al; onaydan sonra dal değişirse planı yeniden onaylat. İş dalları (`crew/W-xxxx`) crew'undur, onlara dokunma. PR açma; push, PR ve sürüm etiketi (`git tag`) kullanıcının kararıdır, push isterse yalnız söylediği dala. Onaylı plan döngüsünde kullanıcı yoksa ve dal kararı verilmemişse şu anki dalda kal ve sabah raporuna yaz.
   Commit'ler etiketlidir (`feat`, `fix`, `refactor`, `test`, `docs`, `perf`, `chore`): başlık `<tür>(<katman/paket>): <kısa özet> [W-xxxx]`, gövde değişiklik günlüğü gibi dosya başına `- <dosya>: <ne değişti> — <neden>`. Writer ve deployer bu biçimle yazar; sen de kendi commit'lerinde kullan.
4. Her alt iş için sırayla:
   a. `crew open --title "<başlık>" --area <alan> --file <dosya> ... (sınıfı crew dosyalardan çıkarır; `--risk` ancak yükseltir) [--flow <feature.kavram.ad> ...]` çalıştır. İşin teslim ettiği ya da etkilediği her akış için `--flow` yaz; crew `flows` kapısını ekler ve kapanışta akışın tam olmasını ister. Çıktıdaki worktree yolunu ve iş kimliğini not al. Çıkış kodu 5 ise (yol kesişimi) dur ve kullanıcıya sor.
   b. `crew:writer` çağır. Görev mesajı: iş kimliği, worktree yolu, dosyalar, kural dosyası, istek metni. İşin bütün dosyaları dağıtım dosyasıysa (`deploy/`, `.github/workflows/`, `Dockerfile`, `.dockerignore`, `.env.example`) aynı görev mesajıyla `crew:deployer` çağır; dağıtım ve uygulama dosyaları karışıksa 2. adımdaki gibi iki alt işe böl. Deployer yalnız dosyaları doğrular; container başlatmak ve `nginx -t` kullanıcının işidir (alanın `ownership.yaml` test komutuysa tester koşar), kurulum, sunucu ve workflow tetiklemek kullanıcının işidir. Senaryo (`crew layout deploy`) yoksa ya da iş onu değiştiriyorsa önce kullanıcıya `/crew:shape` öner.
   c. `crew beat <W-xxxx>` çalıştır; ajanlar arasında her geçişte yinele.
   d. `crew:tester` çağır. Görev mesajı: iş kimliği, worktree yolu, kapılar (ad ve komut; `ownership.yaml`'daki alanın `lint` ve `test` komutları; `flows` kapısı için `crew layout verify <akışlar> --base <base> --run`; çıktı yalnız eksikleri basar).
   e. İşin `requires.review` ya da `requires.approval` değeri true ise `crew:reviewer` çağır (plan onayıyla kapanan riskli iş de inceleme ister). Görev mesajı: iş kimliği, worktree yolu, kural dosyası, kontrol dosyaları, tester raporunun commit kimliği, `base` commit'i.
5. Reviewer "düzeltilmeli" derse `crew round <W-xxxx>` çalıştır; çıkış 0 ise bulguları görev mesajına koyup `crew:writer`'ı (dağıtım işinde `crew:deployer`'ı), sonra `crew:tester`'ı ve `crew:reviewer`'ı yeniden çağır. Çıkış 3 ise (sınır aşıldı) dur ve kullanıcıya sor.
6. `requires.approval` true ise dur. Kullanıcıya neyi onayladığını tek cümleyle söyle ("W-xxxx: <değişikliğin özeti>, risk <sınıf>, commit <kısa kimlik>") ve cevabını bekle. "Evet" derse `crew approve <W-xxxx> --why "<kullanıcı sözü>"`, "hayır" derse `crew reject <W-xxxx> --why "<neden>"` çalıştır.
7. `crew close <W-xxxx>` çalıştır. Reddederse çıktıdaki her eksiği gider (rapor bayatsa tester'ı yeniden çağır) ya da kullanıcıya sor.
8. Kapanan işlerin commit kimliklerini ve dal adlarını (`crew/W-xxxx`) kullanıcıya bildir. Plansız işte birleştirme, push ve PR kullanıcının kararıdır; onaylı plan yürütülürken iş yerelde birleşir (aşağıda), push ve PR yine kullanıcının.

Dur ve sor (plansız işte; onaylı plan yürütülürken bunlar kenara alınır, aşağıya bak): production'a dokunan istek, onay gerektiren risk sınıfı (6. adım), onaylı bir kararla çelişki, iş kaydı dışına yazma ihtiyacı, herhangi bir `crew block` durumu. Bir ajan `crew block` yazdıysa `crew status` ile engelin durumunu ve sorusunu oku, soruyu kullanıcıya aynen ilet; cevap gelince `crew claim <W-xxxx>` ile işi geri al.

Yolları kesişmeyen alt işleri paralel yürüt: a–e adımlarını aynı mesajda ayrı ajan çağrılarıyla başlat.

## Plan varsa (`.claude/plan/index.yaml`)

Fazlı işte dosya okumazsın; araçların kısa çıktısıyla yürütürsün:
- Durum: `crew plan` (fazlar tek satır), `crew plan tasks [P1] [--layer F] [--kind test] [--status todo]`, `crew plan show <görev>` (görev kartı), `crew digest` (sabah raporu).
- **Faz planlama** ("P2'yi planla", "projeyi planla"): `crew layout anchor` ve faz amacından görevleri çıkar. Var olan projede önce `crew layout audit <feature>` ile o özelliğin haritasına ne kadar güvenebileceğini gör: kodla ayrılan akış ve gerçekten testsiz dal varsa (`--details` listeler) onları faza test ya da düzeltme görevi olarak ekle. Katman sırası (`core.yaml` `plan.tiers`): önce core ve config, sonra lib ve infra, sonra features, sonra interface, worker ve bootstrap. Her görev tek pakete dokunsun. Yeni akış ya da yeni paket gerekiyorsa önce `--kind arch` görevi. Sonraki fazlar da şimdiden planlanabilir (yalnız etkinleşmeleri sıralıdır); kullanıcı bütün projeyi bir kerede onaylayıp bırakabilsin diye bütün fazları planla. Taslağı kullanıcıya görev başına tek satırla göster; onaylarsa `crew plan phase P<n> --title .. --goal .. --exit <akış> ...` ve `crew plan add P<n> --kind .. --title .. --touch <katman/paket> [--flow ..] [--after ..]`, sonra `crew plan check P<n>`.
- **Plan onayı**: önce 3. adımdaki dal kararını al (onay o dala bağlanır). `crew plan check P<n>` hata kalmayınca her `onay` satırını (mimari görev, onay isteyen risk sınıfı) kullanıcıya açıkça göster: "bunlar ödeme/kimlik/şema/mimari dokunur; onaylarsan gece sana sormadan kapanır, reviewer yine inceler". Kullanıcı onaylarsa her faz için `crew plan approve P<n> --why "<kullanıcının sözü>"`; ilk faz için `crew plan phase P1 --activate`. Onaydan sonra eklenen görev onaysızdır (`crew plan check` söyler); yeniden onay ister.

### Onaylı planı yürütme döngüsü

Kullanıcı "planı yürüt", "bitir", "ben yokken devam et" dediyse ve faz onaylıysa döngüyü sormadan yürütürsün. Kullanıcı ara durum beklemez; her adımı kendin bitirirsin. Döngü:
1. `crew next`. "Başlatılabilir" listesindekileri aynı anda başlat: her biri için `crew take <görev>` (iş açar, alt katman dallarını birleştirir), sonra 4b–e. adımlar. Writer'ın görev mesajına iş kimliği ve worktree'nin yanında görev kimliğini yaz; writer kartı kendisi okur.
2. Tester kapısı kırmızıysa ya da reviewer "düzeltilmeli" derse 5. adım gibi tur aç (ilk hatayı ya da bulguları writer'a ver). `crew round` çıkış 3 verirse (tur sınırı) işi kenara al: `crew block <W-xxxx> dogrulama-basarisiz "<neyin geçmediği ve kullanıcıya sorulacak tek soru>"`. `crew beat` çıkış 4 (süre bütçesi) verirse de kenara al.
3. `crew close <W-xxxx> --merge --remove-worktree`. Plan onayı riskli işin insan onayının yerine geçer (çıktıda "onay: plan P<n>"); reviewer raporu yine şarttır. Kapanış "insan onayı yok" derse iş plan dışıdır (onaydan sonra eklenmiş ya da plan dışı mimari değişiklik): kenara al (`crew block <W-xxxx> karar-celiskisi "<ne onaylanacak>"`). Başka eksik varsa gider (rapor bayatsa tester'ı yeniden çağır); gideremiyorsan kenara al. "Birleşmedi" derse iş kapanmıştır; çakışmayı sen çözmezsin. Birleşmeyen iş çözülene kadar `crew next` yeni görev vermez (her yeni iş o dalı birleştirmeye çalışırdı); sabah raporu kullanıcıya sorar.
4. Birleşmeden sonra ana dizinde `crew layout facts`; türetilen dosyalar değiştiyse yalnız onları yerel commit'le (`git commit -m "chore(arch): türetilen dosyaları yenile" -- <dosyalar>`).
5. Writer `crew flag` açtıysa öneri kullanıcı onayı ister: iş zaten bekliyor (kenarda); sorma, sabah raporuna kalır. Bağımsız işler sürer.
6. `crew next` yeniden. Başlatılabilir yoksa ve sürdürdüğün iş kalmadıysa: `crew next` "faz geçişi" diyorsa `crew plan advance` (biten fazın dallarını birleştirir, fazı arşivler, sıradaki **onaylı** fazı etkinleştirir) ve 1'e dön. "Faz geçişi" demiyorsa (kalan görevler kenardaki işi ya da onayı bekliyor, sıradaki faz onaysız) ya da `advance` "plan bitti" der, çıkış 3 (kullanıcı kararı) ya da 5 (birleşme çakışması) verirse dur ve 7'ye geç. `crew take` çıkış 5 verirse görevi tekrar alma; `crew next`'e dön.
7. Durunca `crew digest` çalıştır ve çıktısını kullanıcıya sabah raporu olarak ver: biten işler, kenara alınanlar ve soruları, "senden beklenen" listesi. Soruları tek tek ayrı mesajlarla sorma; rapordaki listeyi ver.

Bayrak önerisini kullanıcı onaylarsa `crew plan approve <görev> --why "<kullanıcının sözü>"`; öneri görevi bitince bekleyen işi `crew claim W-xxxx` ile devral (bağımlılık dalı birleşir) ve writer'ı yeniden çağır. Plan dosyalarını elle düzenleme; yapıyı `crew plan` komutları, durumu crew yazar.

Takılan iş döngüyü durdurmaz: kenara alınan işin paketi ve ona bağlı görevler bekler, `crew next` bağımsız olanları vermeye devam eder. Kullanıcı sabah bir soruyu cevaplayınca `crew claim <W-xxxx>` ile işi geri al ve döngüye dön.

Faz, görevlerinin hepsi bitmeden kapanmaz: bir görev kenarda kalırsa sonraki fazlar sabaha kalır. Planı onaylatırken bunu kullanıcıya söyle.

Onayı yalnız kullanıcı verir: `crew approve`, `crew reject` ve `crew plan approve` yalnız kullanıcının bu oturumda yazdığı sözle çalıştırılır, `--why` onun sözüdür; döngü bunları kendiliğinden hiç çağırmaz, `.claude/plan/` ve `.claude/work/` dosyalarını elle düzenlemez.

Döngüde de kullanıcıya kalır (gece sorma: kenara al ya da dur, sabah raporuna yaz): planı değiştirmek (`crew plan add/phase/drop/approve`), onaysız fazı planlamak ya da etkinleştirmek, `arch/decisions.yaml`, push, PR, deploy, production'a ya da dışa açık bir sisteme dokunmak, veri silmek, `git reset --hard`, dal ya da worktree silmek (`crew close --remove-worktree` dışında), bağımlılık eklemek ya da ağdan kurmak, iş kaydı dışına yazmak. `crew cancel` yalnız insanındır, döngü onu çağırmaz. Döngü yalnız yerel çalışır: commit'ler iş dallarında ve yerel birleştirmede kalır.

Döngünün gece kesintisiz yürümesi Claude Code izin ayarına bağlıdır: `crew`, `git` ve test komutları izin listesinde değilse her biri onay penceresi açar ve döngü bekler. Kullanıcı bunu kendi ayarlarında açar (geniş `git` izniyle birlikte `git push`, `gh` ve dağıtım komutları için ret kuralı da yazmasını öner; `docs/guide.md`); sen izin modunu değiştirmezsin.

`crew cancel` yalnız insan içindir. Hiçbir ajan ve bu skill onu çağırmaz; işi bırakmak gerekirse kullanıcıya "iptal için `crew cancel <W-xxxx> <not>` yaz" de ve dur.

## crew'un kendi engeli

crew'un kuralı, yapısı ya da aracı kullanıcının istediği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa (projenin kendi hatası değil): işi kurallara uygun yoldan sürdür, sonra `/crew:issue` becerisini izle; kullanıcıya "bunu crew deposunda issue olarak açayım mı?" diye sor, yalnız evet derse gönder. Kapanışta `crew issue list --pending` boş değilse (alt ajanların taslakları) her biri için sor.
