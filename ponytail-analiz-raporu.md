# Ponytail analizi: daha az token ile daha kaliteli çıktı nasıl sağlanıyor?

*Tarih: 2026-12-23. İncelenen sürüm: `ponytail/` dizinindeki kopya, v5.4.0 (`ponytail/package.json:3`), kaynak depo `github.com/DietrichGebert/ponytail`.*

Bu rapordaki tüm yollar `nightshift/` köküne göredir; `dosya:satır` biçimindeki referanslar incelenen kopyadaki satırları gösterir.

## 1. Kısa cevap

Ponytail token'ı metni sıkıştırarak kazanmıyor, **yazılmaması gereken kodu yazdırmayarak** kazanıyor. Yaklaşık 3,5 KB'lık tek bir prompt (`ponytail/skills/ponytail/SKILL.md`), ajana kod yazmadan önce bir karar merdiveni uygulatıyor: önce "bu gerekli mi", sonra "depoda zaten var mı", sonra "standart kütüphane ya da platform yapıyor mu". Kod küçülünce çıktı token'ı, süre ve maliyet yan etki olarak düşüyor.

Kalite ise kısaltmaya konan bir **tabanla** korunuyor: doğrulama, veri kaybını önleyen hata yönetimi, güvenlik ve erişilebilirlik hiçbir zaman kesilmiyor, riskli mantık bir test bırakmak zorunda ve her yanıt "neyi atladım, hangi risk var" satırıyla bitiyor.

Projenin kendi ifadesi: *"The rule was never 'fewest tokens.'"* Kural, görevin gerektirdiğini yazmak; düşük maliyet yan etki (`ponytail/README.md:96`).

Ölçülen sonuç (yazarın kendi kıyaslaması, Opus 5.5, 39 görev, 5'er koşu, skill'siz aynı ajana göre; `ponytail/benchmarks/results/2026-10-07-agentic.md:38-46`):

| Ölçü | Ponytail 5 | %95 aralık |
|---|--:|--:|
| Kod satırı | -%53 | -63..-41 |
| Çıktı token'ı | -%45 | -54..-35 |
| Maliyet | -%26 | -36..-16 |
| Süre | -%41 | -49..-32 |
| Tur sayısı | -%22 | |

Kalite tarafında doğruluk aynı kalıyor (gizli kontroller %95,6'ya karşı %96,7; `…2026-10-07-agentic.md:64-71`), test disiplini belirgin biçimde artıyor (test gereken yerde test: %68'e karşı %98; `…:100-104`).

Bu rakamları ben yeniden koşmadım; hepsi depodaki sonuç dosyalarından alınmıştır.

## 2. Token tasarrufunu sağlayan çekirdek özellikler

### 2.1 Karar merdiveni: ilk tutan basamakta dur

Prompt'un kalbi altı basamaklı bir sıra (`ponytail/skills/ponytail/SKILL.md:25-32`):

1. Var olması gerekiyor mu? İstenmemiş özellik, seçenek ve esneklik atlanır, tek satırda adı söylenir.
2. Bu depoda zaten var mı? Çevredeki kod nasıl kullanıyorsa öyle kullan.
3. Standart kütüphane ya da platform özelliği var mı?
4. Kurulu bir bağımlılık yapıyor mu? Birkaç satır için yeni bağımlılık eklenmez.
5. Okuyanın bir bakışta anlayacağı tek satır olur mu?
6. Aksi halde: çalışan en az kod.

Tasarrufun büyük kısmı ilk üç basamaktan geliyor. Örnek: "tarih seçici ekle" görevinde skill'siz ajan 335 satırlık takvim yazıyor; Ponytail deponun `Input` bileşenini `type="date"` ile kullanıp 10 satırda bitiriyor (`ponytail/README.md:104`, `…2026-10-07-agentic.md:164`; maliyet 0,427 $ yerine 0,099 $).

Kazancın nerede olduğu da ölçülmüş: büyük farklar yerel platform özelliğinin elle yazılmış bileşenin yerini aldığı görevlerde; indirgenemeyen backend CRUD kodunda kollar birbirine yaklaşıyor (`ponytail/benchmarks/results/2026-06-18-agentic.md:105-111`).

### 2.2 Kısa konuşmak değil, az kod yazmak

Depodaki en öğretici karşılaştırma `caveman` koluyla yapılan (düzyazıyı kısaltan, kodu normal bırakan bir skill). 12 özellik görevinde (`…2026-06-18-agentic.md:160-164`):

| Kol | Kod satırı | Token | Maliyet |
|---|--:|--:|--:|
| caveman (kısa konuş) | -%20 | **+%7** | +%3 |
| ponytail (az kod yaz) | -%54 | -%22 | -%20 |

Kısa konuşan ajan aynı miktarda düşünüp aynı kodu kuruyor, bu yüzden ucuzlamıyor (`…2026-06-18-agentic.md:176-179`). Tasarruf üslup kuralından değil, çözüm kararından geliyor.

### 2.3 Soyutlama ve "ileride lazım olur" kodu yasağı

İstenmemiş soyutlama, sarmalayıcı, tip dönüşümü, seçenek, config ve şablon kod yazılmaz; silmek eklemekten iyidir; deponun mevcut katmanları ve kuralları korunur (`ponytail/skills/ponytail/SKILL.md:35`). Yorum yalnız kodun gösteremediği "neden" için, tek satır (`…SKILL.md:37`). Belirsiz istek ("bana X yap") çekirdek işi yapan en küçük sürümü alır (`…SKILL.md:27`); kıyaslamada en büyük farklar bu tür görevlerde (`vibe-password` 224 → 38 satır, `…2026-10-07-agentic.md:171`).

### 2.4 Kod tabanı haritası: "yeniden kullan" aramasız olsun

Oturum başında bir hook, projenin üst düzey fonksiyon, sınıf ve export adlarını klasör başına tek satır olarak, 2.000 karakterlik bütçe içinde bağlama ekliyor (`ponytail/hooks/ponytail-map.js:2-7`, `:16`, `:105`; çağrıldığı yer `ponytail/hooks/ponytail-activate.js:63-71`). Model yok, bağımlılık yok: `git ls-files` ve dil başına bir regex. Paylaşılan kod (utils, lib, services, components) bütçe darsa öne alınır (`…ponytail-map.js:23`, `:79`); testler, üretilmiş ve vendor dosyalar atlanır (`:19-20`).

Amaç, merdivenin 2. basamağını ucuzlatmak: ajan neyin var olduğunu bilmek için dosya gezmek zorunda kalmıyor, ayrıntı gerekince dosyayı okuyor.

### 2.5 Küçük prompt, tek kaynak, seviyeye göre süzme

- Tüm davranış tek dosyada: 52 satır, yaklaşık 3,5 KB (kabaca 800-900 token, benim tahminim). Depodaki geri kalan her şey bu prompt'u farklı ajanlara yükleyen adaptör (`ponytail/README.md:164`).
- Yüklenirken frontmatter atılıyor ve seviye tablosundan yalnız etkin seviyenin satırı bırakılıyor (`ponytail/hooks/ponytail-instructions.js:11-41`).
- Kurallar `SessionStart` ile `startup|resume|clear|compact` olaylarında enjekte ediliyor; yani bağlam sıkıştırıldıktan sonra da geri geliyor (`ponytail/hooks/claude-codex-hooks.json:5`).
- Alt ajanlar üst oturumun bağlamını görmediği için aynı kural seti `SubagentStart` ile onlara da veriliyor (`ponytail/hooks/ponytail-subagent.js:4-6`).
- Diğer ajanlar için kopyalar `AGENTS.md` ile birebir aynı olmak zorunda; CI bunu denetliyor (`ponytail/scripts/check-rule-copies.js:15-25`, `ponytail/.github/workflows/test.yml:30`).

## 3. Kaliteyi koruyan çekirdek özellikler

### 3.1 Önce oku, sonra tembel ol

Yazmadan önce görev ve dokunduğu kod okunur; değişikliğin ulaşması gereken her yer listelenir: çağıranlar, testler, fixture'lar, config, export'lar (`ponytail/skills/ponytail/SKILL.md:21`). Formül: "çözümde tembel, değişikliğin kendisinde asla" (`…SKILL.md:34`). En kısa diff ancak nelere dokunması gerektiği bilindikten sonra kazanır; çözülmesi gereken tek satır kısa sayılmaz (`…SKILL.md:36`).

### 3.2 Asla kesilmeyenler tabanı

Güven sınırlarında doğrulama, veri kaybını önleyen hata yönetimi, güvenlik, erişilebilirlik ve kullanıcının istediği her şey kesilemez (`ponytail/skills/ponytail/SKILL.md:44`). Taşınan ya da birleştirilen kod hata yönetimini ve doğrulamasını korur (`…SKILL.md:39`).

Bu tabanın neden gerekli olduğu ölçülmüş: yedi kelimelik "YAGNI izle, tek satır tercih et" prompt'u en kısa kodu yazıyor ama güvenlik görevlerinde %95'te kalıyor; `safe-path` görevinde attığı yaklaşık 3 satır tam olarak path traversal kontrolü (`ponytail/benchmarks/results/2026-06-18-agentic.md:130-147`). Ponytail ve skill'siz ajan %100. Ponytail 5'te altı güvenlik görevinde 30/30 (`…2026-10-07-agentic.md:68-69`).

### 3.3 Riskli mantık test bırakır

Dal, döngü, parser, para ya da güvenlik içeren yeni mantık bir küçük test ya da `assert` tabanlı öz-kontrol bırakır; önemsiz değişiklik bırakmaz (`ponytail/skills/ponytail/SKILL.md:41`). Sonuç (`…2026-10-07-agentic.md:100-106`):

| | Skill yok | Ponytail 5 |
|---|--:|--:|
| Test gereken yerde test var | %68 | %98 |
| Enjekte edilen hataları yakalama (tüm hücreler) | %46 | %66 |
| Test varsa yakalama oranı | %77 | %69 |

Son satır dürüst bir ayrıntı: skill'siz ajanın yazdığı tek tek testler daha kapsamlı, ama çoğu zaman hiç test yazmıyor (`…:108`).

### 3.4 Operasyonel talimat, düzyazı öğüt değil

"En kısa diff kazanır" refleksi ajanı en yakın belirtiyi yamamaya itiyordu (issue #245). Çözüm bir eylem cümlesi oldu: hata düzeltmeden önce dokunduğun fonksiyonun her çağıranını grep'le, kök nedeni ortak kodda bir kez düzelt (`ponytail/skills/ponytail/SKILL.md:38`).

Kök neden düzeltme oranı Sonnet ve Opus'ta 1/6'dan 6/6'ya çıktı (`ponytail/benchmarks/results/2026-06-22-issue-245-217-comprehension.md:38-48`). Kontrol deneyi asıl dersi veriyor: "akışı uçtan uca izle" gibi düzyazı sürüm 0/3'te kaldı; yalnız grep talimatı sonucu değiştirdi (`…:50-52`). Ayrıca kök neden düzeltmesi "daha küçük diff" olarak çerçevelendi, böylece ajanın tembellik içgüdüsü doğru yöne çekiyor (`…:26-27`).

### 3.5 Yanıtın sonunda atlananlar ve riskler

Her yanıt bir iki satırla biter: ne atlandı, ne kontrol edilmedi, kullanıcının bilmesi gereken risk (`ponytail/skills/ponytail/SKILL.md:15`). Kör hakem karşılaştırmasında Ponytail 5 yanıtları önceki sürümü 110'a 67 yendi; hakemin notlarındaki ana gerekçe bu kapanış satırı (`…2026-10-07-agentic.md:120-126`).

### 3.6 Kısayol borcu görünür kalır

Bilinen sınırı olan kısayol `shortcut: <sınır>, <ne zaman yükseltilir>` biçiminde yorum alır (`ponytail/skills/ponytail/SKILL.md:42`). `/ponytail-debt` bunları tek deftere toplar ve yükseltme tetikleyicisi olmayanları `no-trigger` diye işaretler (`ponytail/skills/ponytail-debt/SKILL.md:9-11`, `:36-37`). İnceleme sırasında sınırı yazılmış kısayol bulgu değil karar sayılır (`ponytail/skills/ponytail-review/SKILL.md:65-66`).

### 3.7 Kanıt isteyen inceleme ve taze gözlü döngü

- `/ponytail-review` yalnız diff'i değil dokunduğu kodu okur; öncelik sırası doğru, güvenli, yük altında dayanıklı, testli, hızlı, yalın (`ponytail/skills/ponytail-review/SKILL.md:11-13`, `:21-25`).
- Her bulgu somut vaka ister: "somut vaka yoksa bulgu yok"; üslup zevki, "düşünülebilir" ve belirsiz endişe yasak (`…:61-62`, `:69`). Bu, inceleme çıktısındaki gürültü token'ını da kesiyor.
- `/ponytail-task-to-pr` her turda konuşmayı görmemiş yeni bir inceleyici başlatır (`ponytail/skills/ponytail-task-to-pr/SKILL.md:70-71`); reddedilen bulgular gerekçesiyle sonraki inceleyiciye aktarılır ki geri gelmesin (`…:89-90`, `:165`); 10 turda durur ve asla merge etmez (`…:172-173`).

### 3.8 Kuralın kendisi de ölçülerek değişiyor

- Ponytail 5 gönderilmeden önce her kural değişikliği mevcut sürümü eşli koşuda, tek tek yenmek zorundaydı (`…2026-10-07-agentic.md:5-6`).
- Rakamı oynatmayan 8 ayrı prompt düzenlemesi gönderilmedi; karşı-talimatların küçük modelleri daha çok yanılttığı görüldü (`ponytail/benchmarks/results/2026-06-16-robustness-audit.md:17-20`).
- Kıyaslama araçları öz-testli: her kontrolün bilinen iyi ve bilinen kötü referansı var (`…2026-06-22-issue-245-217-comprehension.md:14-16`).
- Claude Code'da "band" görev başına maliyeti, token'ı, yeniden kullanım oranını ve son değişiklikten sonra testlerin geçip geçmediğini gösterir (`ponytail/README.md:138`; oran hesabı `ponytail/hooks/band/metrics.ts:304-305`).

## 4. Sınırlar ve dikkat edilecekler

Depo kendi zayıf noktalarını belgeliyor; bunlar sonuçları yorumlarken önemli:

- **Doğruluk artmıyor, korunuyor.** "Az kod doğruluğa mal olmadı, doğruluk da eklemedi: üç kol aynı düzeyde" (`…2026-10-07-agentic.md:71`). Kalite kazancı test disiplini, yeniden kullanım ve yanıt biçiminde.
- **Skill'siz ajana karşı yanıt kalitesi üstün değil.** Kör hakem Ponytail 5 ile skill'siz ajan arasında anlamlı fark bulmadı, hafifçe uzun yanıtlara eğildi (82'ye 106, p=0,09; `…:121-124`).
- **Maliyet token kadar düşmüyor.** Çıktı token'ı -%45 iken maliyet -%26; kurallar ve harita her oturumda girdi olarak ödeniyor.
- **İş yüküne bağlı.** Bağımsız bir ölçüm, büyük ve tamamlanması zorunlu ajan görevlerinde süreç maliyetinin (araç çağrısı, token) arttığını buldu; tasarruf fazla inşa edilmeye açık görevlerde (`ponytail/benchmarks/README.md:86-90`, `:110`).
- **Eski %80-94 rakamı abartılı.** Tek atışlık kıyaslama düzyazıyı da sayıyordu; proje bunu kabul edip ajan kıyaslamasına geçti (`ponytail/benchmarks/README.md:67-74`). Bir ara sonuçta hook'un temel kola da sızdığı bulunup düzeltildi (`…2026-06-18-agentic.md:42-47`).
- **Zayıf modellerde etki sınırlı.** Haiku çok adımlı "çağıranları grep'le" talimatını güvenilir uygulamıyor (`…2026-06-22-issue-245-217-comprehension.md:54-61`). OpenAI modellerinde "önce standart kütüphane" baskısı e-posta doğrulamada yanlış araca (`parseaddr`) yöneltebiliyor (`…2026-06-16-robustness-audit.md:13-16`).
- **Kıyaslama koşulu.** Ana kıyaslamada Bash kapalı; ajanın yazdığı ölçülüyor, hata ayıklama yeteneği değil (`…2026-10-07-agentic.md:28-30`). Tek model (Opus 5.5) ve yalnız Claude Code.
- **Zor görev zor kalıyor.** Gizlilik görevi üç kolda da 5 koşuda 2 geçiyor (`…:72`).

## 5. Özet: aktarılabilir ilkeler

1. Token'ı çıktıyı sıkıştırarak değil, işin kapsamını daraltarak kazan: gereksiz, zaten var, platform yapıyor sırası.
2. Kısaltmaya açık bir taban koy; taban yoksa ilk kesilen şey güvenlik kontrolü oluyor.
3. Öğüt yerine eylem yaz ("çağıranları grep'le"); doğru davranışı ajanın zaten istediği şey olarak çerçevele.
4. Var olanı ucuz göster: küçük bütçeli bir ad haritası, yeniden kullanımı aramadan mümkün kılıyor.
5. Riskli mantığa test, kısayola sınır yorumu, yanıta "atlananlar" satırı: az kodun bıraktığı boşlukları görünür yap.
6. Prompt'u küçük ve tek kaynak tut; her kural değişikliğini eşli koşuyla ölç, rakamı oynatmayanı ekleme.

## Kaynaklar

| Konu | Dosya |
|---|---|
| Çekirdek prompt | `ponytail/skills/ponytail/SKILL.md` |
| Kompakt kural dosyası | `ponytail/AGENTS.md` |
| Genel tanıtım ve komutlar | `ponytail/README.md` |
| Kural enjeksiyonu ve seviye süzme | `ponytail/hooks/ponytail-instructions.js`, `ponytail/hooks/ponytail-activate.js`, `ponytail/hooks/ponytail-subagent.js`, `ponytail/hooks/claude-codex-hooks.json` |
| Kod tabanı haritası | `ponytail/hooks/ponytail-map.js` |
| İnceleme, PR döngüsü, borç defteri | `ponytail/skills/ponytail-review/SKILL.md`, `ponytail/skills/ponytail-task-to-pr/SKILL.md`, `ponytail/skills/ponytail-debt/SKILL.md` |
| Ana kıyaslama (Ponytail 5) | `ponytail/benchmarks/results/2026-10-07-agentic.md` |
| Ajan kıyaslaması ve caveman/YAGNI kolları | `ponytail/benchmarks/results/2026-06-18-agentic.md` |
| Kök neden ve yeniden kullanım | `ponytail/benchmarks/results/2026-06-22-issue-245-217-comprehension.md` |
| Zayıf model dayanıklılığı | `ponytail/benchmarks/results/2026-06-16-robustness-audit.md` |
| Kıyaslama özeti ve bağımsız ölçümler | `ponytail/benchmarks/README.md` |
| Kural kopyası denetimi | `ponytail/scripts/check-rule-copies.js` |
