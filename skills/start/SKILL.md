---
name: start
description: Bir isteği crew akışıyla yürütür: iş aç, yaz, test et, gerekirse incele ve onaya götür, kapat. İstek metnini argüman olarak alır; sonuna --plan eklenirse hiçbir şey yazmadan planı gösterir.
argument-hint: <istek> [--plan]
disable-model-invocation: true
---
İstek: $ARGUMENTS

Bu akışı sen yürütürsün; ayrı orkestratör yok. Roller `crew:writer`, `crew:tester`, `crew:reviewer` alt ajanlarıdır; ajan çağırırken görev mesajına aşağıdaki alanları yaz, çünkü ajan başka bağlam görmez.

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
3. Her alt iş için sırayla:
   a. `crew open --title "<başlık>" --area <alan> --file <dosya> ... (sınıfı crew dosyalardan çıkarır; `--risk` ancak yükseltir) [--flow <feature.kavram.ad> ...]` çalıştır. İşin teslim ettiği ya da etkilediği her akış için `--flow` yaz; crew `flows` kapısını ekler ve kapanışta akışın tam olmasını ister. Çıktıdaki worktree yolunu ve iş kimliğini not al. Çıkış kodu 5 ise (yol kesişimi) dur ve kullanıcıya sor.
   b. `crew:writer` çağır. Görev mesajı: iş kimliği, worktree yolu, dosyalar, kural dosyası, istek metni.
   c. `crew beat <W-xxxx>` çalıştır; ajanlar arasında her geçişte yinele.
   d. `crew:tester` çağır. Görev mesajı: iş kimliği, worktree yolu, kapılar (ad ve komut; `ownership.yaml`'daki alanın `lint` ve `test` komutları; `flows` kapısı için `crew layout verify <akışlar> --base <base> --run`; çıktı yalnız eksikleri basar).
   e. İşin `requires.review` değeri true ise `crew:reviewer` çağır. Görev mesajı: iş kimliği, worktree yolu, kural dosyası, kontrol dosyaları, tester raporunun commit kimliği, `base` commit'i.
4. Reviewer "düzeltilmeli" derse `crew round <W-xxxx>` çalıştır; çıkış 0 ise bulguları görev mesajına koyup `crew:writer`'ı, sonra `crew:tester`'ı ve `crew:reviewer`'ı yeniden çağır. Çıkış 3 ise (sınır aşıldı) dur ve kullanıcıya sor.
5. `requires.approval` true ise dur. Kullanıcıya neyi onayladığını tek cümleyle söyle ("W-xxxx: <değişikliğin özeti>, risk <sınıf>, commit <kısa kimlik>") ve cevabını bekle. "Evet" derse `crew approve <W-xxxx> --why "<kullanıcı sözü>"`, "hayır" derse `crew reject <W-xxxx> --why "<neden>"` çalıştır.
6. `crew close <W-xxxx>` çalıştır. Reddederse çıktıdaki her eksiği gider (rapor bayatsa tester'ı yeniden çağır) ya da kullanıcıya sor.
7. Kapanan işlerin commit kimliklerini ve dal adlarını (`crew/W-xxxx`) kullanıcıya bildir. Birleştirme, push ve PR kullanıcının kararıdır.

Dur ve sor: production'a dokunan istek, onay gerektiren risk sınıfı (5. adım), onaylı bir kararla çelişki, iş kaydı dışına yazma ihtiyacı, herhangi bir `crew block` durumu. Bir ajan `crew block` yazdıysa `crew status` ile engelin durumunu ve sorusunu oku, soruyu kullanıcıya aynen ilet; cevap gelince `crew claim <W-xxxx>` ile işi geri al.

Yolları kesişmeyen alt işleri paralel yürüt: a–e adımlarını aynı mesajda ayrı ajan çağrılarıyla başlat.

## Plan varsa (`.claude/plan/index.yaml`)

Fazlı işte dosya okumazsın; araçların kısa çıktısıyla yürütürsün:
- Durum: `crew plan` (fazlar tek satır), `crew plan tasks [P1] [--layer F] [--kind test] [--status todo]`, `crew plan show <görev>` (görev kartı).
- **Faz planlama** ("P2'yi planla", "şu özelliği plana al"): `crew layout anchor` ve faz amacından görevleri çıkar. Var olan projede önce `crew layout audit <feature>` ile o özelliğin haritasına ne kadar güvenebileceğini gör: kodla ayrılan akış ve gerçekten testsiz dal varsa (`--details` listeler) onları faza test ya da düzeltme görevi olarak ekle. Katman sırası: önce lib ve infra, sonra features, sonra interface. Her görev tek pakete dokunsun. Yeni akış ya da yeni paket gerekiyorsa önce `--kind arch` görevi (insan onayı ister). Taslağı kullanıcıya görev başına tek satırla göster; onaylarsa `crew plan phase P<n> --title .. --goal .. --exit <akış> ...` ve `crew plan add P<n> --kind .. --title .. --touch <katman/paket> [--flow ..] [--after ..]`, sonra `crew plan check P<n>`; hata kalmayınca `crew plan phase P<n> --activate`.
- **Yürütme**: `crew next`. "Başlatılabilir" listesindekileri aynı anda başlat: her biri için `crew take <görev>` (iş açar, alt katman dallarını birleştirir), sonra 3b–6. adımlar. Writer'ın görev mesajına iş kimliği ve worktree'nin yanında görev kimliğini yaz; writer kartı kendisi okur. Bir iş kapanınca `crew next`'i yeniden çalıştır.
- İş birleşip ana dala girdikten sonra `crew layout facts` ile türetilen dosyaları ve paket kartlarını yenile (görev dalında değil).
- **Bayrak**: writer `crew flag` çalıştırdıysa `crew next` "onay bekleyen öneri" gösterir. Öneriyi kullanıcıya tek cümleyle sor; "evet" derse `crew plan approve <görev> --why "<kullanıcının sözü>"`. Öneri görevi bitince bekleyen işi `crew claim W-xxxx` ile devral (bağımlılık dalı birleşir) ve writer'ı yeniden çağır.
- Faz bitince (`crew plan` fazı `done` gösterir) kullanıcıya dalların birleştirilmesini ve `crew archive`'ı öner. Plan dosyalarını elle düzenleme; yapıyı `crew plan` komutları, durumu crew yazar.

`crew cancel` yalnız insan içindir. Hiçbir ajan ve bu skill onu çağırmaz; işi bırakmak gerekirse kullanıcıya "iptal için `crew cancel <W-xxxx> <not>` yaz" de ve dur.
