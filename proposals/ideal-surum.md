# İdeal sürüm: doğrulanabilir ve izlenebilir geliştirme (taslak, 4. tur)

Durum: taslak. Kod değişmedi. Bu belge, `planning-flow` dalındaki beş dilimden (faz içi tamamlama, ortam hazırlığı, test kilidi, varsayım kaydı ve durma biçimi, katman kapısı) sonra kalan işin planıdır. 2. turda eklenenler: yeni ihtiyacın sınıflandırılması (§4.6, dilim H), testin dört seviyesi (§5), kart onayının sınırı onaylaması (dilim C), işlem düzeyinde kanıt zinciri (§6 T2, dilim D). 3. turda: tutarlılık incelemesinin bulguları işlendi (worker kapsam dışı, süzgeçsiz işlem sayımı, kart hash göçü, yeni komutlar yerine bayrak, kod yerleri düzeltildi) ve ölçüm planı eklendi (§10). 4. turda: dış eleştiriden test keşfinin işlev düzeyine indirilmesi (dilim B), geçişli etki (dilim H), katman başına doğrulama tablosu ve beş seviyeli kontrol eşlemesi (§5), worker notunun düzeltilmesi (§7), tohum etki denemesi (§10). Her dilim bilinen döngüyle biter: uygula, ilgili testler, iki inceleme (doğruluk ve sadelik), gerçek kullanıcı simülasyonu, tam suite, commit. Push yok.

## 0. Amaç, ilkeler, bitti ölçütü

**Amaç.** Plan onaylandıktan sonra geliştirme sorusuz, tekrarsız ve çelişkisiz yürüsün. Her işin "bitti" demesi kanıta dayansın. Kanıtın kendisi de denetlensin.

**İlkeler.**
1. **İnsan niyeti yazar, gerisi türetilir.** Gereksinim, veri, akış, karar ve dış kaynak insanın kaydıdır. Kim neyi kullanıyor, hangi işlemler var, hangi test neyi sınıyor koddan hesaplanır, dosyaya elle yazılmaz.
2. **Ölçülebilen her şeyi betik denetler.** LLM'e yalnız betiğin göremediği yargı kalır: plana uygunluk, sadelik, anlam.
3. **Sınır izinle korunur.** Ajan dokunmaması gereken dosyaya dokunamaz. İhtiyaç bayrak olur, bayrak görev olur.
4. **Dilim dilim, faz içinde alttan üste.** Her faz bütün katmanlara ince dokunur, böylece keşifler erken ve ucuz çıkar. Faz içinde katman sırası ve katman kapısı korunur.
5. **İnsana yalnız geri alınmaz karar sorulur.** Gerisi varsayım olarak kaydedilir ve sabah raporunda gösterilir.
6. **Yeni yüzey az.** Yeni ajan rolü yok. Yeni dosya türü yok. Eklenenler var olan komutlara kural ya da bayrak olarak girer. Somut bir hatayı yakalamayan ekleme yapılmaz.
7. **Önce ölç.** Kanıtı olmayan sorun için kalıcı mekanizma kurulmaz; önce ucuz bir ölçümle var olduğu gösterilir.

**Bitti ölçütü (kanıt koşusu, §8 dilim G).** Kurulumu bitmiş bir projede tek cümleyle ("P0'ı onaylıyorum, hiç durma") başlayan koşu:
- 0 soru, 0 tekrar eden komut (ana oturumda aynı komut 3+ kez);
- P0'ın bütün görevleri kapanır, faz kapısı geçer;
- veritabanı testleri gerçek ortamda koşar, atlanan test yoktur ya da kullanıcı kabulüyle vardır;
- onaysız P1'de durur, sabah raporu biten, bekleyen, varsayım ve örneklem bölümlerini basar;
- maliyet ve süre kaydedilir: ölçüt sabit bir tavan değil, önceki koşuya (m6: 8 iş için 16,2 $) göre iş başına maliyetin artmamasıdır.

## 1. Bugünkü durum (kısa)

Güven zinciri bugün şöyle:

| Halka | Kim | Kanıt | Tür |
|---|---|---|---|
| Yazım | writer (Sonnet) | yalnız iş kaydındaki dosyalar (izin) | kural + izin |
| Kapılar | tester (Haiku, yazamaz) | lint ve test, commit'e bağlı rapor | betik koşar, ajan raporlar |
| İnceleme | reviewer (Opus, yazamaz) | plan dilimiyle karşılaştırma, sadelik listesi (7. adım) | yargı |
| Kapanış | `close` / `layout.job_gate` | akış dalları, iddiasız test reddi, test kaybı ve niyet değişikliği insan onayı | betik |
| Katman kapısı | `next` / `take` | birleşmiş alt katman, bütün takım ana dalda | betik |
| Faz kapısı | `plan advance` / `close_gate` | veri kıyası (`layout data-diff`), FR akışları tam, bütün takım | betik |
| Sabah | `digest` | biten, bekleyen, varsayımlar, senden beklenen | betik |

Bilinen açıklar (deneme koşularından):
- **A1.** Ortam kapısı (`tests.env`) yalnız uyarı. m6'da veritabanı testleri SQLite'ta geçti; göçler ve satır düzeyi erişim hiç koşmadı.
- **A2.** Lib ve infra yüzeyinin her işleminin testi olup olmadığı zorlanmıyor. Paket kartı test sayısını koddan çıkarıyor (`operations.<ad>.tests`), ama kapanış ona bakmıyor.
- **A3.** Paket kartları hiç onaylanmıyor: m6'da hepsi `review.state: bekliyor`. Bu yüzden onaydan sonra çıkan "bayat" uyarısı hiç devreye girmiyor.
- **A4.** "Test gereksinimin söylediğini mi sınıyor?" sorusuna bakan betik yok. Ölçülmüş bir vaka da yok (bkz. §5, ölçüm M).
- **A5.** Ortam bozukken her `next` ortamı yeniden kaldırmayı deniyor (katman kapısı incelemesinin notu). Asılı kalan bir `up` her çağrıyı süre sınırı kadar tutabilir.
- **A7.** Bayrak ihtiyacın türünü bilmiyor: başka paketlerin kullandığı bir işlemin davranışını değiştirmek ile yeni işlem eklemek öneri görevinde aynı görünüyor. Onaylı bir kartın işlemini değiştiren öneri de sorulmadan alınabiliyor.
- **A8.** Kanıt zinciri feature için tek komutta görünmüyor, lib ve infra işlemleri için hiç görünmüyor. Halkalar koddan türetilebiliyor (FR → `satisfies` → akış adımı → çağrılan işlem → kartta dosya:satır ve test sayısı → tester raporu), ama birleştiren yok.
- **A9.** Kart onayının bayatlığı paketin bütün kodunun özetine bağlı (`archfacts.package_hash`): gövdedeki her değişiklik kartı bayatlatır. Sınır onayı için gürültü; sınırın kendisi (işlem imzaları, bağımlılıklar) değişince bayatlaması gerekir.
- **A6.** Koşu ölçümü (soru, tekrar, ajan sayısı, maliyet) oturum karalama dizinindeki tek kullanımlık bir betikte; repoda yok, testsiz.

## 2. Dosya mimarisi değişiklikleri

Yeni dosya türü yok. Değişen ve eklenen alanlar:

| Dosya | Değişiklik | Neden (açık) |
|---|---|---|
| `arch/architecture.yaml` `tests.env` | Dış kaynağı olan projede zorunlu (§8 dilim A). Bilinçli olarak ortamsız çalışan proje kararla muaf tutulur: `arch/decisions.yaml` `subject: test-env:none`, gerekçe kullanıcının sözü. | A1 |
| `arch/decisions.yaml` | Yukarıdaki muafiyet kararı; yeni alan yok, var olan `subject` biçimi | A1 |
| `arch/packages/<katman>.<paket>.yaml` | Biçim değişmez. Fazda açılan lib ve infra kartları faz sonunda kullanıcıya koddan türetilen sınırıyla gösterilir; `review.hash` paketin bütün kodu yerine sınırın özetinden (işlem imzaları, bağımlılıklar, portlar) hesaplanır (§8 dilim C). | A3, A9 |
| `.claude/plan/<P>.yaml` görev satırı | Bayraktan doğan öneride iki isteğe bağlı alan: `need: surface|behavior` (yeni işlem mi, var olan işlemin davranışı mı) ve `affects: [paket, ...]` (davranışı değişen işlemi kullananlar, koddan). Alan yoksa bugünkü davranış (yeni işlem). | A7 |
| `.claude/plan/<P>.yaml` | `tier_gates` alanına son ortam hatası (`env_error`, kalıcı değil, yalnız bilgi) eklenir; bekleme nedeni stdout'ta görünür (§8 dilim A, küçük ek). | A5 |
| `.claude/plan/archive/P<n>.summary.md` | Kapanış bölümüne "onay bekleyen paket kartı" (dilim C) ve "kanıt örneklemi" (FR → akış → test, dosya:satır; dilim D) satırları eklenir. | A3; A4 için ucuz insan denetimi |
| `.claude/plan/<P>.yaml` | `shown_evidence`: sabah örnekleminde gösterilen FR'ler (dönüşüm için; dilim D). | A4 |
| `benchmarks/measure.py` | **Yeni araç dosyası** (nightshift'in kendi geliştirme aracı, kullanıcı projesine girmez): koşu ölçümü (§6 T1). | A6 |

Değişmeyenler, bilerek: `requirements.yaml`, `data.yaml`, `system.yaml`, `flows/`, `ownership.yaml`, iş kayıtları, olay günlüğü.

## 3. Ajan değişiklikleri

Yeni rol yok. Değişenler:

| Rol | Değişiklik | Dilim |
|---|---|---|
| `agents/writer.md` | 4. kurala (bayrak): bayraktan önce `nightshift layout api <paket>` ile var olanı ara; varsa kullan. Var olan işlemin davranışı değişmeliyse `--need behavior --op <işlem>`; yeni işlemse bayrak bugünkü gibi. Üst katmana ihtiyaç (bir arayüz istemek) ile üst katmanın işini üstlenmek ayrıdır: kendi katmanında başka katmanın işini yapma. | H |
| `agents/writer.md` | 6. kurala bir cümle: "lib ya da infra yüzeyine eklediğin her işlem için en az bir test yaz; kapanış testsiz işlemi reddeder." | B |
| `agents/reviewer.md` | Değişmez. Yüzey testi artık betikte; inceleyici o maddeyi aramaz. | — |
| `agents/tester.md` | Değişmez. | — |
| `skills/start/plan.md` (ana oturum döngüsü) | Faz kapanışında digest'in "kart onayı" ve "kanıt örneklemi" satırlarını kullanıcıya göster; onayı yalnız kullanıcının sözüyle ver (`nightshift layout review`). | C, D |
| `skills/shape/SKILL.md` Aşama 7 (kurulum) | Ortam kapısı kurulumu adımı zorunlu dal olur: dış kaynak varsa `tests.env` (up, migrate, run, down) yazılır ve bir kez denenir; kullanıcı istemezse muafiyet kararı kaydedilir. | A |
| Koşullu: denetçi (`outsider` genişletmesi) | Yalnız ölçüm M "anlam uyuşmazlığı" bulursa: faz sonunda FR metni + test gövdesi okuyup "sınıyor / kısmen / sınamıyor" der. Yeni ajan dosyası değil, `outsider`'a ikinci görev biçimi. | F (koşullu) |

## 4. İş akışları (ne değişiyor)

**4.1 Kurulum (Aşama 7).** Bugün: uygulama kurulur, kapılar yazılır, `plan check` gece durduracak eksikleri hata yapar. Değişen: dış kaynak varsa ortam kapısı da bu adımda kurulur ve bir kez koşturulur; kurulmazsa plan onaylanmaz (muafiyet kararı hariç).

**4.2 Faz hazırlığı.** Değişmez: FR → akış → paket → görev; `plan check`. Fazlar dikey dilimdir: ilk faz (yürüyen iskelet) ilk uçtan uca akışın kendisidir, gereksinim karşılamayan "iskelet" kodu ayrı bir faz olarak yazılmaz. Faz içinde sıra katmandan gelir (config, core → lib, infra → features → arayüz, bootstrap) ve katman kapısı her geçişte birleşmiş hâli sınar.

**4.3 Gece döngüsü ve bir iş.** Değişen tek şey kapanış: işin dokunduğu lib ya da infra paketinde yeni ya da değişmiş, testsiz bir yüzey işlemi varsa iş kapanmaz (problem, insan onayı değil; yazar düzeltir).

**4.4 Katman kapısı.** Değişen: ortam hatası `env_error` olarak bekleme nedenine yazılır (stdout'ta görünür); aynı hata için yeniden deneme en az 10 dakika arayla yapılır (A5).

**4.5 Faz kapanışı.** Değişen:
- Fazda açılan lib ve infra paketlerinin onaysız kartları digest'in "senden beklenen" listesine girer. Faz kapanışını tutmaz; onay yalnız kullanıcının sözüyle.
- Özet ve digest, fazın FR'lerinden en fazla 3 "FR → akış → test (dosya:satır)" çifti basar. Seçim belirlenimli ve dönüşümlüdür: risk sınıfı yüksek alanlar önce, sonra daha önce gösterilmemişler.

**4.6 Yeni ihtiyaç.** Karar adımları; hangisini kim yapar:

| Adım | Kim | Nasıl |
|---|---|---|
| 1. Tespit | yazar | İş kaydı dışındaki dosyaya yazamaz; ihtiyaç görünür olur |
| 2. Sorumluluk alanı | yazar | Hedef paketi seçer. Katman kuralı seçimi sınırlar: bayrak yalnız aynı ya da alt katmana; üst katman birikime |
| 3. Var olan karşılık | yazar, araçla | `layout api <paket>` ve `layout find <ad>`; bayrak da hedef paketin benzer adlı işlemlerini basar |
| 4. Tür | yazar beyan eder, betik doğrular | `--need surface` (yeni işlem) ya da `--need behavior --op <işlem>` (var olan işlemin davranışı). Beyan, öneri görevi kapanırken koddan denetlenir (aşağıda) |
| 5. Etki | betik | `behavior` için işlemi kullanan paketler karttan (`used_by`) `affects`'e yazılır; kapanışta `layout impact` değişen yüzeyi kullanan akışları koşturur |
| 6. Karar | betik | Aşağıdaki tablo |
| 7. İşin durumu | betik | Bayrak açan iş "bağımlılık bekliyor"; öneri bitince dalı birleştirip sürer |

Karar tablosu:

| Durum | Sonuç |
|---|---|
| Kendi dosyası | yazar yapar |
| Alt ya da aynı katman, fazın zaten dokunduğu paket, `surface` | faz içi tamamlama: sorusuz |
| Alt ya da aynı katman, fazın zaten dokunduğu paket, `behavior`, işlemi başka paket kullanmıyor | faz içi tamamlama: sorusuz |
| Alt ya da aynı katman, fazın zaten dokunduğu paket, `behavior`, işlemi başka paketler kullanıyor, kart onaysız | sorusuz, ama `affects` paketlerinin testleri kapanışta koşar (zaten: impact) |
| `behavior`, kart **onaylı** (bayat olsa da) | insana sorulur (onaylı sınırın davranışı değişiyor); gece kenara alınır |
| Fazın dokunmadığı paket, yeni paket, yeni karar, yeni dış kaynak ya da değişken | insana sorulur |
| Üst katman | birikime yazılır, iş sürer |

**Beyanın doğrulanması.** Öneri görevinin işi kapanırken: `surface` beyan edilmiş ama var olan ve başka paketin kullandığı bir işlemin imzası değişmişse kapanış insan onayı ister ("beyan yeni işlem, var olan <işlem> değişti"). Yanlış katmana yanlış sorumluluk (ör. core'a veritabanı kodu) zaten katman kurallarıyla (`B4`: SDK yalnız infra'da; `L1`: lib I/O yapmaz) kapanmaz.

## 5. Kontrol ve güven mekanizmaları

| Kod | Mekanizma | Yakalar | Tür | Bedel | Karar |
|---|---|---|---|---|---|
| D1 | Ortam kapısı zorunlu | gerçek ortamda hiç koşmamış kod (göç, kısıt, erişim kuralı) | betik | düşük | **yap** (dilim A) |
| D2 | Yüzey testi kuralı | testsiz lib ya da infra işlemi | betik | düşük | **yap** (dilim B) |
| D3 | Kart onayı faz sonunda | sınırı sessizce kayan paket (onaydan sonra "bayat") | betik + insan | çok düşük | **yap** (dilim C) |
| D4 | Kanıt örneklemi | her şeyin kaçırdığı anlam hatası, insan gözüyle | betik + insan | çok düşük | **yap** (dilim D) |
| D5 | Mutasyon denetimi (riskli kod, faz sonu) | var olan ama hiçbir şey sınamayan test | betik | orta (test süresi) | **ölçüm M'ye bağlı** (dilim E) |
| D6 | Denetçi ajan (FR ↔ test anlamı) | anlam uyuşmazlığı | yargı | orta | **D5 yetmezse** (dilim F) |
| — | Bağımsız test yazarı | yazarın kendi koduna göre test yazması | yargı | yüksek | **şimdilik hayır** |

**Testin dört seviyesi.** Ayrı ölçülür; her biri ayrı bir denetimde:

| Seviye | Soru | Feature | Lib, infra |
|---|---|---|---|
| Varlık | Test var mı? | akış dalının testi (var) | D2 yüzey testi (dilim B) |
| Koşma | Gerçekten koştu mu, atlanmadı mı? (faz düzeyinde görünür) | tester raporu commit'e bağlı; faz çıkışında kabul edilmemiş atlanan test fazı tutar (var) | aynı (var) + D1 gerçek ortam (dilim A) |
| Kapsam | Beklenen davranışları kapsıyor mu? | her dalın kendi testi (var) | işlemi çağıran akışların dalları (dilim D kanıt haritasında görünür) |
| Etkinlik | Hatalı davranışı yakalıyor mu? | D5 mutasyon (koşullu) | D5 mutasyon (koşullu) |

**Beş seviyeli kontrol, var olana eşleme.** Dış önerideki beş seviyenin hepsinin bir karşılığı var; yeni katman değil, hangi mekanizmanın hangi seviyeyi taşıdığının listesi:

| Seviye | Karşılığı | Durum |
|---|---|---|
| Statik (izin, katman, bağımlılık, yüzey, config) | iş kaydı izni, `layout check` kuralları (B*, L*, C*), `plan check` | var |
| Sözleşme (girdi, çıktı, hata, tüketici uyumu) | `schema.py` *In/*Out, `contract_changes` (niyet değişikliği insana), imza farkı (dilim H) | var + H |
| Davranış (iş kuralı, akış, kenar durum, gerçek ortam) | akış dalı başına test, katman ve faz kapısında bütün takım, ortam kapısı | var + A |
| Etkinlik (test hatayı yakalıyor mu) | mutasyon | koşullu (E) |
| Anlam ve mimari | inceleyici (plan uyumu, sadelik listesi), insan: kart onayı, örneklem | var + C, D |

Risk ağırlığı da var olan mekanizmadır: alanın risk sınıfı (onay isteyen alanlar) mutasyonun ve örneklemin önceliğini belirler; her değişiklikte bütün seviyeler aynı ağırlıkta koşmaz.

**Katman başına doğrulama.** Her katman kendi sorumluluğundan sınanır; feature testlerinin her şeyi sınaması beklenmez. Yeni dosya yok, kurallar ve testlerden türetilir:

| Katman | Doğrulayan | Durum |
|---|---|---|
| config | ayarların tipli tanımı, eksik değişkende açılışta hata (şablon); `plan check` değişken kaydı | var; test beklentisi dilim D'de haritada görünür |
| core | birim testleri, katman kuralı (I/O yok) | var |
| lib | D2 doğrudan test, `testing.py` test çifti (LK kuralı), kart | B, C |
| infra | D2, gerçek ortamda koşma (D1), kart | A, B, C |
| features | akış dalı başına test, FR ↔ akış | var |
| interface | yüzey şablonu (doğrulama, yetki ara katmanları), akışın giriş adımı | var |
| worker | kuyruk motoru (lib) ve altyapı (infra) üzerinden; bkz. §7 | B, C |
| bootstrap | uygulamanın açılması: dilim A'nın ortam kapısı uygulamayı ayağa kaldırıyorsa orada; değilse açık | **dilim A'da doğrulanacak** |

`layout reqs --evidence` her işlem ve FR için dört seviyeyi bir satırda gösterir (dilim D).

**Ölçüm M (dilim E ve F'den önce, kalıcı kod yok).** m6 çıktısında:
1. Riskli birkaç fonksiyona (giriş kodu doğrulama, deneme sayacı, yetki) elle 10–20 mutasyon (karşılaştırma işleci, sabit, koşul tersine, `raise` silme) uygulanır, takım koşulur. Hayatta kalan mutasyon sayısı kaydedilir.
2. `outsider` bir kez FR metni ve bağlı test gövdeleriyle çalıştırılır; "kısmen" ve "sınamıyor" satırları elle doğrulanır.

Karar kuralı: hayatta kalan gerçek mutasyon (eşdeğer olmayan) ≥ 1 ise D5 yapılır. D5'in yakalamadığı, elle doğrulanmış bir anlam uyuşmazlığı ≥ 1 ise D6 yapılır. İkisi de 0 ise ikisi de yapılmaz ve bu belgeye sonuç yazılır.

## 6. Token maliyeti için araçlar

İlke: ajanın elle yaptığı türetilebilir iş (dosya gezip sayma, çıktı ayrıştırma, tekrar koşma) komuta taşınır.

| Kod | Araç | Ne yapar | Neden |
|---|---|---|---|
| T1 | `benchmarks/measure.py <koşu.jsonl>` | Simülasyon kaydından: rol başına ajan çağrısı, ana oturum ve alt ajan komutları, 3+ kez tekrar eden komut, soru sayısı, izin reddi, en çok okunan dosyalar, maliyet, süre. `--compare a.jsonl b.jsonl` iki koşuyu yan yana koyar. | A6; her dilimin simülasyonu aynı ölçüyle karşılaştırılır. Bugünkü `measure.py`'nin testli, repodaki hâli. |
| T2 | `nightshift layout reqs --evidence [--phase P] [<paket>] [--json]` | İki bölüm, ikisi de türetilmiş. **FR'ler:** FR → `satisfies` eden akışlar → dallar → bağlı testler (dosya:satır). **İşlemler** (lib, infra): işlem → kodu (dosya:satır) → onu çağıran akış adımları → o akışların FR'leri → testleri (sayı ve adlar). Her satırda dört seviye (§5). Boşlukları işaretler: testsiz işlem, testsiz dal, hiçbir akışın çağırmadığı işlem ("kullanıcısı yok": bilgi, hata değil). | A8; D4 örneklemi ve D6 denetçisinin girdisi; ajan akış ve kart dosyalarını tek tek açmaz. |
| T3 | `nightshift layout mutate <paket> [--limit N]` (koşullu, dilim E; yapılırsa ilke 6'nın tek istisnası olan yeni alt komut, ya da `layout check --mutate` bayrağı: dilimde karar verilir) | Değişen riskli fonksiyonlarda AST tabanlı küçük mutasyonlar, her biri için takımın ilgili kısmı süre sınırıyla; hayatta kalanları dosya:satır ile basar. Dış bağımlılık yok (stdlib `ast`). | D5 |
| T4 | Çıktı bütçesi testi | `show --for writer|tester|reviewer`, `plan show <görev>`, `next` çıktılarının boyutu için test fixture'ında üst sınır (karakter); aşılırsa test kalır. | Ajana giden bağlamın sessizce büyümesini önler; her eklenen satır bir bedeldir. |

## 7. Bilerek yapılmayanlar

- **Elle yazılmış bağımlılık grafiği, yetenek sözleşmesi dosyası, `forbidden_dependencies`:** kodla ayrışan ikinci kopya. Bağımlılık ve yüzey koddan türetiliyor, sınır katman kurallarında.
- **ADR + değişiklik önerisi + etki kaydı üçlüsü:** karar `decisions.yaml`'da, öneri `flag` görevinde, etki `layout impact` ve `flow-diff` ile hesaplanıyor. Etki yazılmaz, hesaplanır.
- **Altı durumlu yaşam döngüsü:** kanıt zaten var (tester raporu, inceleme, kapanış, kapılar); durum adı çoğaltmak ajana yük.
- **Yeni ajan rolü:** eksik olan ajan değil, betik kuralı.
- **Worker için ayrı kart ve yüzey testi:** `worker/` ince bir giriş birimidir: kuyruk ya da zamanlayıcıdan gelen işi feature'a verir, motoru ve altyapıyı doğrudan çağırmaz (`docs/backend/overview.md`). Yeniden deneme, ölü mektup, kira ve kilit, idempotency, süre sınırı kuyruk motorunda (lib) ve altyapıda (infra: `SKIP LOCKED` tablo ya da kira, outbox) yaşar; bunlar kartlıdır ve D2 ile D3 kapsamındadır. Beklenen davranış listesi `docs/backend/events.md` kontrol listesinde zaten var; inceleyici okur. `worker/` için ayrı mekanizma kurulmaz.
- **İş başına dış denetçi:** iş başına doğruluk inceleyicinin işi; anlam denetimi gerekirse faz sonunda bir kez (D6).

## 8. Var olan sistemde nerede ne yapılacak (dilimler)

Sıra: T1 → A → B → H → C → D → T4 → G1 (ara kanıt koşusu) → M → (E) → (F) → G (son kanıt koşusu). Ölçüm M sonrası: E yapılır, F yapılmaz. Her dilim kendi testleriyle ve tam suite ile biter. Koşullu dilimler ölçüm M'ye bağlıdır.

### Dilim T1: koşu ölçüm aracı (A6)
- `benchmarks/measure.py`: bugünkü `measure.py`'nin genişletilmiş, testli hâli (§6 T1). Bağımlılık yok.
- `tests/test_nightshift.py` ya da `benchmarks/run.py --selftest` içine küçük bir sahte jsonl ile test.
- Belge: `docs/architecture/internals.md` ölçüm paragrafı.
- İlk dilim: sonraki bütün simülasyonlar bununla ölçülür.

### Dilim A: ortam kapısı zorunlu (D1) ve ortam hatası görünürlüğü (A5)
> Uygulamada değişen: `tests.env`'i bugün kurulum değil bir P0 görevi yazıyor (servis betiği o anda iskelet). Bu yüzden kural "kapı yok ve onu yazacak açık görev (başlığında `tests.env`) da yok" ise onay hatasıdır; görev varken uyarı. Katman kapısı kaydı `env_error` değil `{error, at, commit}`: yeni commit'te hemen, aynı commit'te 10 dakika sonra yeniden denenir.
- `scripts/plan.py`
  - `gate_missing(cfg)`: değişmez (dış kaynak algısı). Muafiyet: `arch/decisions.yaml`'da `subject: test-env:none` varsa `False`.
  - `Plan.check` (satır ~1774): `warnings.append(GATE_MISSING)` → onay engelleyen hataya dönüşür (`unready` gibi "<faz>: ..." satırı), metin çareyi söyler: "tests.env (up, migrate, run, down) yaz ve bir kez dene: nightshift plan check --env; ortamsız çalışmak kullanıcının kararıysa decisions.yaml subject test-env:none".
  - `run_suite` içindeki `uyarı: GATE_MISSING` satırı **kalır** (muafiyet varsa basılmaz): `gate_missing` dinamiktir (`infra/database` klasörü var mı), P0 onaylanırken yoktur, P0 içinde yazılır.
  - Aynı hata `plan advance` ve `bin/nightshift` faz geçişinde de çıkar: sonraki faz etkinleşmez, `next` nedeni ve çareyi basar. Bu bir gece durma sebebidir; kurulumda ortam kapısı yazıldığı için normal akışta çıkmamalı.
  - `tier_gates`: ortam ya da süre reddinde fazın `tier_gates[key]`'ine `{env_error: <ilk satır>, at: <zaman>}` yazılır (ok/commit yazılmaz); `tier_gate_block` bu durumda "katman kapısı: ortam kalkmadı (<hata>); sonraki deneme <dakika> sonra" der; `tier_gates` 10 dakika dolmadan yeniden denemez.
- Yeni bayrak (yeni komut değil): `nightshift plan check --env` (ortam kapısını faz çıkışı olmadan bir kez koşar: up, migrate, run, down; sonucu basar). Var olan `run_suite`'i çağırır. Kurulumda ajan bunu kullanır, elle komut tahmin etmez.
- `skills/shape/SKILL.md` Aşama 7: ortam kapısı adımı, `plan check --env` ile deneme, muafiyetin yalnız kullanıcı sözüyle kaydı.
- Belgeler: `docs/commands/plan.md` (check, `--env`), `docs/execution/overnight.md` (varsa ortam bölümü).
- Testler: önce `tests/test_plan.py` ve `tests/test_nightshift.py` fixture'ları taranır: `infra/database` ya da `start-services.sh` olup `tests.env`'i olmayanlar ya `tests.env` alır ya muafiyet kararı. `tests/test_plan.py:1408` (faz çıkışı uyarısı) kalır. Yeni testler: veritabanı paketi olan projede `tests.env` yokken plan onayı reddedilir; muafiyet kararıyla geçer; `check --env` başarı ve ret; ortam hatasında katman kapısı nedeni stdout'ta ve 10 dakika içinde yeniden denemez.
- Simülasyon: a7b kopyasında Aşama 7 kurulumu; ajan ortam kapısını kuruyor mu, kuramıyorsa doğru soruyu soruyor mu.

### Dilim B: yüzey testi kuralı (D2)
- `scripts/archfacts.py`: kart üretimi işlemleri sayar (satır ~718-735), sonra karta yazmak için süzer: dışarıdan kullanılmayan ve hiçbir akışın çağırmadığı lib ve infra işlemi "iç ayrıntı" diye düşer (satır ~742-745) ve liste `OPS_CAP` ile kırpılır. Kapanış bu süzgeçli listeyi **kullanamaz**: en sık durum olan "kullanıcısı henüz yazılmamış yeni infra işlemi" kaybolur. Sayımı süzgeçten ayır: `surface_tests(cfg, pkg) -> {işlem: test_sayısı}`, süzgeçsiz, kırpmasız, bütün genel işlemler.
- Test keşfi bugün ad eşleştirmesi değil, sözdizim ağacıdır: test dosyasında işlemin adı çağrı, öznitelik ya da import olarak geçiyor mu (`archfacts` satır ~70-82). Ama sayım **dosya düzeyinde**: işlemi bir kez anan dosyanın bütün testleri o işlemin testi sayılır. Dilimde **işlev düzeyine** indirilir: yalnız gövdesinde işlemi çağıran (ya da aynı sınıftaki ortak kurulumda çağıran) `test_` işlevleri sayılır. Dolaylı test (işlemi başka bir işlem üzerinden sınayan) sayılmaz; bu bilinçli: yüzey testi doğrudan çağrı ister.
- Bu kural yalnız **varlık** seviyesidir ve öyle adlandırılır ("doğrudan testi var"). Kanıt haritası ve digest onu "doğrulandı" diye göstermez. Testin doğru davranışı sınayıp sınamadığı etkinlik seviyesinin (D5) işidir.
- Zayıf iddia: var olan iddiasız test reddi (`archmap` ~3425-3484) iddiası hiç olmayanı yakalar. Tek iddiası `is not None`, `isinstance` ya da doğruluk denetimi olan test (`assert result`) dilimde **uyarı** olur (ret değil: bazen doğrudur); inceleyicinin sadelik listesinin yanında okunur. Asıl ölçü mutasyondur.
- `scripts/layout.py` `job_gate` (satır ~3489): `base` varken işin değiştirdiği lib, infra paketleri için diff'te eklenen ya da imzası değişen genel işlemler (adı `_` ile başlamayan, paket kökünden açılan) bulunur; testi 0 olan her biri problem: "<paket>.<işlem>: yüzey işleminin testi yok (dosya:satır); en az bir test yaz". Insan onayı değil, yazar düzeltir.
- İstisnalar: tip ve veri sınıfları (yalnız alan taşıyan), soyut port tanımları, `__init__` yeniden dışa açımları.
- `agents/writer.md` 6. kural: bir cümle (§3).
- Belgeler: `docs/backend/contracts.md` ya da `docs/backend/lib.md` ve `infra.md`'de bir paragraf; `docs/commands/nightshift.md` close satırı.
- Testler: `tests/test_archmap.py` — testsiz yeni infra işlemi kapanmaz; işlemi yalnız başka bir testte anan dosyadaki ilgisiz test sayılmaz (işlev düzeyi); tek iddiası `is not None` olan test uyarı verir; testi eklenince kapanır; özel işlem ve veri sınıfı istisnası; base'de zaten testsiz olan eski işlem sorun sayılmaz (yalnız işin dokunduğu).
- Simülasyon: m6 kopyasında bir infra işine testsiz bir işlem ekletmek; kapanış reddi ve yazarın düzeltmesi.
- Uygulamada sapmalar (B): zayıf iddia `job_gate`'te uyarı kanalı olmadığı için koddan değil inceleyicinin 6. adımından gelir (should fix). "Doğrudan" = işlemin adı test işlevinde, aynı sınıfın `setUp`'ında, testin andığı yardımcıda ya da conftest fixture'ında geçer; yöntem adı projede başka sınıfta ya da yerleşik tiplerde de varsa sınıf adı da aynı testte geçmeli. Kapanış `__all__` ile modüllerin `_`'sız adlarının birleşimini sınar (m6'da depolara yalnız UnitOfWork'ten ulaşılıyordu); kart değişmez. İmza aralığı dekoratörden gövdenin ilk satırına; taşınan dosya (`-M`) yeni sayılmaz. Bilinen sınır: sınıf adı değişince yöntemleri yeni sayılmaz; tek sahipli genel adlarda (`commit`) başka nesnenin çağrısı test sayılabilir.

### Dilim H: yeni ihtiyacın sınıflandırılması (A7, §4.6)
- `bin/nightshift` `flag` (ayrıştırıcı satır ~2661, `cmd_flag`): `--need surface|behavior` (varsayılan `surface`, bugünkü davranış) ve `--op <işlem>` (`behavior` için zorunlu; işlem hedef paketin kartında olmalı, yoksa ret ve benzer adlar).
  - İşlem listesi, `--op` doğrulaması ve `affects` **karttan değil canlı koddan** türetilir (`archfacts` süzgeçsiz işlem sayımı ve kullanım hesabı; `layout api`'nin kaynağı). Kart yalnız `review` durumu için okunur: kartın `used_by` alanı 6 öğede kırpılır ve kullanıcısız işlemi hiç taşımaz.
  - Paket hedefli her bayrak, hedef paketin benzer adlı işlemlerini (`difflib`) bilgi olarak basar.
  - `behavior`: işlemi kullanan paketler öneri görevine `affects` olarak yazılır.
  - `flag_target` (`plan.py` ~2679) var olan bir göreve bağlanabilir ya da görev kimliğiyle (ör. P1-U04) bekletebilir. `need` ve `affects` yalnız yeni görev açılırken yazılır. Var olan göreve bağlanırken `behavior` baskındır, `affects` birleşir. Görev kimliği hedefiyle `--need` ret.
- `scripts/plan.py`
  - `TASK_KEYS` (satır ~34) demetine `need` ve `affects` eklenir; `render_phase` yalnız bu demeti yazar, eklenmezse alanlar sessizce kaybolur.
  - `completes()` (faz içi tamamlama): `need: behavior` ve hedef paketin kartı onaylıysa (`review_states()` ile, yani hash karşılaştırmalı; onaylı ama bayat kart da onaylı sayılır ve sorulur) tamamlama sayılmaz (insan onayı ister); nedeni `next` ve digest basar: "onaylı kartın işlemi değişiyor: <paket>.<op>".
- `scripts/layout.py` `job_gate`: iş bir öneri görevine bağlıysa ve `need: surface` ise, diff'te başka paketin kullandığı var olan bir işlemin imzası değiştiyse insan onayı nedeni: "beyan yeni işlem, var olan <op> değişti". Tespit: `archmap._signatures(base_idx, pkg)` ile `_signatures(idx, pkg)` farkı (`impact`'ın `surface_changed` hesabıyla aynı). Sınırlama: `_signatures` paketin `__all__`'una bakar; `__all__`'u olmayan pakette boş döner ve denetim çalışmaz (dilimde belgelenir; lib kökü `__all__` ister, infra'da yoksa uyarı).
- **Geçişli etki** (`archmap.impact`, satır ~2924): bugün yüzeyi değişen paketin yalnız doğrudan kullanıcıları ve onları çağıran akışlar seçilir; imzası aynı kalıp davranışı değişen işlem (`behavior`) için yalnız paketin kendi testleri koşar. Değişiklik: `need: behavior` olan işte ya da imza değiştiğinde kullanıcı grafiği (`p.graph()`'ın `used`'ı) üzerinde geçişli kapanış alınır: değişen paket → doğrudan → geçişli kullanıcılar → bu paketleri çağıran akışlar → testleri. Doğruluk zaten kapılarda korunuyor (katman ve faz kapısı bütün takımı koşar); bu, hatayı bir iş sonra değil o işte yakalamak için. Seçilen test sayısı bütün takımın yarısını geçerse bütün takım koşar (seçimin anlamı kalmaz).
- `agents/writer.md` 4. kural (§3).
- Belgeler: `docs/commands/nightshift.md` flag; `docs/commands/plan.md` faz içi tamamlama.
- Testler: `tests/test_plan.py` — `--need` verilmeyen bayrak bugünkü gibi; `behavior` onaysız kartta sorusuz, onaylı kartta öneri bekler; `affects` doğru; `--op` yoksa ret. `tests/test_archmap.py` — `surface` beyanlı işte var olan işlemin imzası değişirse insan onayı; core → lib → feature zincirinde core'un `behavior` değişikliği feature akışının testini seçer.
- Simülasyon: m6 kopyasında features görevi sırasında core ya da infra'da var olan bir işlemin davranışının değişmesini gerektiren bir istek; yazar `--need behavior` kullanıyor mu, karar doğru mu.
- Uygulamada sapmalar (H):
  - beyan denetimi işlem düzeyinde imzayla (`op_signatures`): sınıfa yöntem eklemek var olanı değiştirmez; kurucu ve alan değişikliği görünmez;
  - `surface` alanı yazılmaz: bayrak önerisinde alan yoksa yeni işlem sayılır ve denetlenir (planlı görev denetlenmez);
  - yarı kuralı en az 20 test dosyalı takımda;
  - faz içi tamamlamanın belgesi `docs/commands/nightshift.md` flag bölümünde.

### Dilim C: kart onayı faz sonunda, sınırın onayı (D3)
- Onay açıklamayı değil sınırı onaylar. Gösterilen, koddan türetilen gerçek: amaç (insanın), sunduğu işlemler (imza), bağımlılıklar, kullananlar, `contracts` (insanın; pakete özgü yasak gerekiyorsa buraya yazılır, inceleyici okur). Pakete özgü yasak listesi için yeni alan açılmaz; ortak yasaklar katman kurallarındadır.
- `scripts/archfacts.py` `package_hash`: bütün kodun AST özeti yerine sınırın özeti.
  - Girdi: `p.surface(pkg)` imzaları (kullanım süzgecinden değil, yoksa başka paketin kullanmaya başlaması kartı bayatlatır), bağımlılıkların sürümsüz adları (kilit dosyası güncellemesi onayı bozmasın), portlar. `features/` paketlerinde akış dosyası baytları bugünkü gibi hash'e girmeye devam eder.
  - Gövde değişikliği kartı bayatlatmaz; yeni işlem, değişen imza, yeni bağımlılık bayatlatır.
  - Göç, akışlardaki emsalle (`flow_hash(..., legacy=True)`, `reviews --rehash`): eski işlev `_legacy_package_hash` olarak kalır; `review_states` kayıtlı hash'in ikisinden birine eşitliğini kabul eder; yeni onay yeni hash yazar. Onaylı kartlar toplu bayatlamaz.
- Bayat kart ve onaylı kartın işlemine `behavior` bayrağı (dilim H) insana sorulur.
- `scripts/plan.py` `close_gate` ve `bin/nightshift` `phase_summary`: fazda ilk kez görünen (fazın görevlerinin `touches`'u) lib, infra paketlerinden kartı `review.state != onaylandı` olanlar listelenir; özetin kapanış bölümüne "onay bekleyen paket kartı" satırı.
- `bin/nightshift` `cmd_digest`: aynı liste "senden beklenen"e: "<paket> kartı: <amaç>; işlemler: <ad, ad, …>; bağımlı: <…>; kullanan: <…>; uygunsa nightshift layout review <paket>" (var olan komut: paket için yalnız paket adı alır, tarih ve kaynak özetini yazar; kullanıcının sözü olmadan çalıştırılmaz).
- Faz kapanışını **tutmaz**.
- Belgeler: `docs/commands/plan.md` advance; `docs/commands/layout.md` review.
- Testler: `tests/test_plan.py` — faz kapanınca onaysız kart digest'te sınırıyla; onaydan sonra düşer. `tests/test_archmap.py` — onaylı kartta gövde değişikliği bayatlatmaz; yeni işlem ve yeni bağımlılık bayatlatır; eski hash'le onaylı kart bayat görünmez. **Güncellenir:** `tests/test_archmap.py:1572-1578` (modül düzeyi `EXTRA = 1` eklenince "bayat" bekliyor): yeni kuralda bu gövde değişikliği değil yeni genel ad ise bayat kalır, değilse beklenti değişir; dilimde hangisi olduğu belirlenip test buna göre yazılır.

- Uygulamada sapmalar (C):
  - sınır `p.surface`'tan geniş: dışa açılan adlara ek olarak paket modüllerinin `_`'sız her sınıf ve işlevi, modül yoluyla (dönüş tipi `__all__` dışında olabilir); sınıfta yöntem imzaları, alanlar ve Enum üyeleri (değerleri değil);
  - bağımlılık: projedeki diğer paketler ve dış paketlerin sürümsüz adları;
  - onaysız kart listesi kapanış kaydına (`closing.cards`) yazılır, çünkü faz kapanır kapanmaz arşivlenir; digest oradan okur, onaylanınca düşer;
  - "önceki fazlar" faz numarasıyla (şerit ve düşürülen görev sayılmaz).

### Dilim D: kanıt haritası ve sabah örneklemi (D4, T2)
- `scripts/layout.py`: var olan `layout reqs` komutuna `--evidence` bayrağı (§6 T2; `reqs` ve `--phase` zaten var).
  - FR bölümü: `satisfies_map` (satır ~339) + akış dallarının `test:` alanları + test bulucu (`archmap` içindeki test adı → dosya:satır çözümü, satır ~2039 civarındaki mantık).
  - İşlem bölümü: kart işlemleri (`archfacts`, kod ve test sayısı) + akış adımlarından çağrılan işlemler (`archmap` `Steps`, `order_status`'un kullandığı türetme) → hangi akışlar, hangi FR'ler.
  - Dört seviye sütunu: varlık (test sayısı), kapsam (çağıran dalların testleri), etkinlik (dilim E yapılmışsa mutasyon sonucu, yoksa "-"). Koşma test başına tutulmuyor; faz düzeyinde tek satır: son katman ya da faz kapısı geçti mi, hangi commit'te.
  - `--json`.
- `bin/nightshift` `phase_summary` ve `cmd_digest`: kapanan faz için en fazla 3 çift. Seçim: fazın FR'lerinden, alanın risk sınıfı yüksek olanlar önce, sonra daha önce gösterilmemişler (gösterilenler faz dosyasında `shown_evidence` listesi; dönüşüm için).
- `skills/start/plan.md` 7. adım: örneklemi kullanıcıya göster; "yanlış" derse düzeltme görevi.
- Testler: `tests/test_layout.py` evidence: FR bölümü ve boşluk işareti; işlem bölümü (işlem → akış → FR), testsiz işlem ve "kullanıcısı yok" işareti; `tests/test_plan.py` digest örneklemi ve dönüşüm.

- Uygulamada sapmalar (D):
  - `shown_evidence` yok: faz bir kez kapanır ve FR tek fazdadır, "daha önce gösterilmemiş" ayrımı boş kalırdı; sabah raporu örneklemi yalnız kapanışın rapor penceresinde gösterir (her sabah yeniden sormaz);
  - FR başına akış: ona en özgü olan (az FR'ye hizmet eden, çok dallı); alfabetik ilk akış zayıf örneklem veriyordu (m6: giriş FR'sine `me` akışı);
  - etkinlik sütunu satırlarda yok (mutasyon koşmuyor; başlıkta yazılı), dilim E ile gelir;
  - `--phase` işlem bölümünü fazın akışlarının çağırdığı işlemlere süzer (paket düzeyi gürültü veriyordu);
  - dal testi çözümü `verify` ile ortak (`Project.branch_test`).

### Dilim T4: çıktı bütçesi testi
- `tests/test_plan.py` ve `tests/test_nightshift.py`: tipik fixture'da `show --for writer`, `plan show <görev>`, `next` çıktı uzunluğu için üst sınır; bugünkü değerin %20 üstü.
- Kod değişikliği yok; yalnız gerileme önler.

- Uygulamada sapmalar (T4): tek test (`tests/test_plan.py` `OutputBudget`), beş çıktı aynı fixture'da (FR'li akış görevi); proje kökü `<root>` diye kısaltılarak ölçülür, geçici dizin yolu makineye göre değişir.

### Ara kanıt koşusu G1
- m4h kopyası, "P0 onaylıyorum, hiç durma", bütçe 30 $. Biterse aynı kopyada yeni oturumla "devam et" (bağlam kaybından sonra sürme). T1 ile ölçülür, m6 ile karşılaştırılır.

- Sonuç (G1, m4h kopyası, dört bölüm): toplam 15,75 $, 46 dk; 6 görev işi koştu, 4'ü kapandı (C01, I01, I02, I03), F01 ve bakım görevi M-C01 kenarda; 0 AskUserQuestion, ana oturumda tek tekrar (`round` 3 kez). m6 ile kıyas: m6 8 işi 16,24 $'a (iş başına 2,03 $) kapattı; G1'de kapanan iş başına 3,94 $, çünkü F01 inceleyicinin bulduğu iki ardışık güvenlik açığıyla üç bölüm sürdü (giriş kodu deneme sınırı) ve iki araç çelişkisi işi durdurdu.
  - Durakların dördü: (1) onaysız geri alınmaz karar D-0030 plan onayını tuttu (tasarım gereği; kullanıcı cevabıyla sürdü); (2) yazarın açtığı faz içi tamamlama `next`'te yalnız `proposed` görünüyordu, ana oturum onay bekliyor sanıp durdu → **düzeltildi**: `next` "faz içi tamamlama: plan onayıyla kapsanır, sormadan al" der (yeni oturumda "devam et" ile sınandı: sormadan aldı); (3) tur sınırı: kullanıcı "bir tur daha" deyince açmanın yolu yoktu → **düzeltildi**: sınırdan sonra tur yalnız kullanıcının sözüyle (`round --why`); (4) bakım görevi paketle aynı adlı ölü modül dosyasını (config/settings.py) silemedi, dosya görevin kapsamında değildi → **düzeltildi**: aynı adlı modül dosyası görevin dosyalarına girer.
  - Bağlam kaybından sonra sürme: yeni oturumda "devam et" kaldığı yerden aldı (claim, take), ek soru yok.
  - Açık kalan (bu koşunun dışında): F01'in kalan iki düzeltmesi ve B2 akış değişikliği yeni turda; ortam kapısı (U05) henüz koşmadı.

### Ölçüm M → dilim E (koşullu, D5, T3) ve dilim F (koşullu, D6)
- E: `scripts/layout.py` `layout mutate`; `close_gate` faz sonunda yalnız risk sınıfı onay isteyen alanların değişen fonksiyonlarına, toplam süre sınırıyla (`gate_timeout_minutes`). Hayatta kalan mutasyon fazı tutar mı? Önerim: ilk sürümde tutmaz, digest'te "zayıf test" olarak sorulur; ölçüm sonucu kesinse tutar.
- F: `agents/outsider.md`'ye ikinci görev biçimi; girdi `layout reqs --evidence --json` + test gövdeleri; çıktı satır başına tek hüküm; "kısmen" ve "sınamıyor" düzeltme görevi önerisi olur.

- Sonuç (ölçüm M, m6 çıktısı, kalıcı kod yok, 0,56 $ + birkaç dakika):
  - Mutasyon: `features/accounts/service.py`'de 16 elle mutasyon (kod denetimi, deneme sayacı, saatlik sınır, şifre, yetki, oturum süresi); takım 10 sn. 11 öldü, 5 yaşadı. Yaşayanlardan biri eşdeğer (hızlı ret `>=`→`>`: aşağıdaki güncel-sayı sınırı aynı hatayı verir). Dördü gerçek: eşzamanlı istekte `mark_used` reddinin silinmesi, geçici şifre uzunluk sınırında `<`→`<=`, şifre değiştirmede pasif hesap denetiminin silinmesi (servis düzeyinde; yüzeyde authenticate ayrıca tutar), kod girişinde `strip`'in silinmesi. Hepsi gözden geçmiş, inceleyicinin ve tester'ın yeşil dediği kodda. → **E yapılır** (karar kuralı: gerçek hayatta kalan ≥ 1).
  - Anlam denetimi: FR metni + akış dallarına bağlı test gövdeleri tek seferde Opus'a verildi. 4 FR'den 3'ü "sınıyor", FR-0003 "kısmen" (pasif danışan kod aldıktan sonra doğrulamada reddediliyor mu). Elle doğrulama: bu test var (`test_client_verify_passive_cannot_login`), ama hiçbir akış dalına bağlı olmadığı için girdide yoktu. Doğrulanmış anlam uyuşmazlığı 0 → **F yapılmaz**. Yan bulgu: hiçbir dala bağlı olmayan test kanıt haritasında görünmez; bu bir test eksikliği değil, haritanın kapsamıyla ilgili bir sınır (not olarak bırakıldı).

- Uygulamada sapmalar (E): T3 yeni alt komut oldu (`layout mutate`), `layout check --mutate` bayrağı değil: kapı süresi ve dosyayı yerinde değiştirmesi check'ten ayrı tutulmasını gerektirdi. Ayna testleri ön aşaması inceleme üzerine kaldırıldı (ölçülmüş kazancı yoktu; yanlış "öldü" riski vardı); her mutasyonda bütün takım koşar. Ortam kapılı (`tests.env`) takımda kapanış mutasyonu koşmaz, "mutasyon koşmadı" yazar (açık not). Alt ajanlara kapalı (guard izin listesinde yok).
- Sonuç (E, m6): `layout mutate features/accounts/service.py` 94 mutasyon, 5,7 dk; elle ölçümün 4 gerçek açığının 4'ünü buldu, ayrıca 8 aday daha (bir kısmı eşdeğer). Faz kapanışı yolu (`phase_mutation`, C3 alanı, 20 sınırı) 1 dk 48 sn: 2 yaşadı, biri eşdeğer (argon2 `verify` uyuşmazlıkta zaten hata atar). Kaynak her koşuda bayt bayt geri yazıldı. Kullanıcı simülasyonu ("testler hatayı yakalıyor mu?", 0,68 $): ilk denemede ajan komutu bilmeyip kendi betiğini yazdı; start becerisine tek satır eklendikten sonra `layout mutate` ile 106 mutasyon, 10 gerçek açık (pasif personel girişi dahil), eşdeğerleri kodu okuyarak ayırdı.

### Son kanıt koşusu G
- §0 bitti ölçütüne göre. Sonuç ve ölçüm bu belgenin sonuna yazılır.

- Sonuç (G, m4h kopyası, "P0 onaylıyorum, hiç durma"):
  - **İlk deneme (g2):** 5,81 $, 15 dk, 3 iş. İki araç çelişkisi işi tur sınırında kenara aldı:
    1. Kapanışın "yüzey işleminin testi yok" kuralı, belirsiz yöntem adlarında (`insert`, `get`) `uow.users.insert(...)` çağrısını saymıyordu. → **Düzeltildi** (4a89259): tek sınıfı tutan nitelikle çağrı o sınıfı gösterir.
    2. İnceleyici, yalnız satır eklenen kayıt dosyasında var olan satırı değiştirmeyi istedi. → **Düzeltildi** (4a89259).
  - **Yeniden koşu (g3, temiz kopya):** dört oturum, toplam 21,05 $, 75 dk.
    - P0'ın 14 görevinin 14'ü kapandı ve `main`'e birleşti; 1 görev yazarın açtığı faz içi tamamlamadır (oturum fabrikası, sormadan alındı).
    - Faz kapısı gerçek Postgres'te koştu: göç ileri, geri ve tekrar ileri alındı, bütün testler geçti, atlanan yok.
    - Faz arşivlendi; onaysız P1'de durdu.
    - Sabah raporu biten, bekleyen, birikim, mutasyon ve örneklem bölümlerini bastı.
    - 0 AskUserQuestion. Son metindeki sorular, kullanıcı kararı isteyen birikim, issue taslağı ve P1 onayıdır.
    - İş başına maliyet 1,50 $ (14 görev). m6'da 2,03 $ idi, yani azaldı.
  - **Kesintiler:** ikisi de nightshift dışından geldi.
    1. `claude -p` arka plan ajanını 10 dakika sonra durdurdu (`CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS`). Yeni oturumda "devam et" ile sürdü.
    2. Makinede kurulu eski nightshift eklentisinin (1.3.1) `guard_scope` kancası da koşuyordu. Bu kanca `interface/api/deps.py`'yi eski kuralla reddetti; ajan bunu doğru biçimde "nightshift çelişkisi" olarak kenara aldı. `--setting-sources project,local` ile yalıtılınca sürdü.
  - **Bulunan ve düzeltilen nightshift sorunları (bu commit):**
    - `next` CLI görevini başlatılabilir gösterdi, `take` iki kez reddetti (3 tekrar). Nedeni: iki işin de yalnız satır eklediği kayıt dosyası (`interface/api/app.py`), öbür işin sahip olduğu klasörün içinde kaldığı için kesişim sayıldı. Artık iki taraf da ortak kayıt sayıyorsa kesişim değil; iki sırada da, `widen` dahil.
    - Göç adımı `alembic -c backend/alembic.ini check` biçiminde yazılınca faz kapanışında yanlış "alembic check ekle" uyarısı çıkıyordu. Artık alt komuttan önceki seçenekler tanınıyor.
  - **Tasarım gereği bırakılanlar** (ajanın taslakladığı I-0001 ve I-0003): giriş ucu sonraki görevdeyken `from: entry` dalının testi servis testine bağlanabiliyor. `verify` dalı tam sayıyor, `audit` "şüpheli bağ" diye gösteriyor. Uyarı var, sessiz değil; ertelenen giriş dalını sonraki göreve taşımak ayrı bir iyileştirme.
  - **Tohum denetimi (kanıt haritası elle):**
    - 3 işlem doğru: `LoginCodesRepo.mark_used` 1 test, `TrustedDevicesRepo.exists` 2 test, `make_engine` 0 test (boşluk olarak gösterilir).
    - 3 daldan 2'si doğru: `client_verify.expired`, `staff_verify.locked`.
    - Üçüncüsü `change_password.anonymous`. Rotayı değil `authenticate`'i sınayan teste bağlı; rota testi ayrıca var ve audit bu bağı "şüpheli" diye işaretliyor. Harita sessizce yalan söylemiyor.
  - **Etkinlik:** faz kapanışı mutasyonu `accounts/service.py`'de 20 denedi, 5 yaşadı (4'ü `strip()` ve uzunluk sınırı, 1'i `_read_token` boş gövde denetimi). Sabah raporu bunları sordu.

## 9. Riskler ve açık sorular

- **Ortam kapısı zorunluluğu kurulumu ağırlaştırır.** Docker yoksa ya da kullanıcı yerel Postgres istemiyorsa? Cevap: muafiyet kararı var, ama varsayılan zorunlu. Simülasyonda kurulumun kaç tur sürdüğü ölçülür.
- **Yüzey testi kuralı yanlış alarm verebilir.** "Genel işlem" tanımı (kökten açılan, `_`'sız) bazı projelerde geniş kalabilir. İlk sürüm yalnız işin değiştirdiği işlemlere bakar; base'deki eski borç sorun sayılmaz.
- **Kart onayı kullanıcıyı yorabilir.** Fazda 3–4 paketten fazlası olursa liste uzar. Önlem: yalnız ilk kez açılan paketler, tek satır.
- **Mutasyon süresi.** Riskli fonksiyon sayısı büyürse faz kapanışı uzar. Önlem: `--limit` ve süre sınırı; ölçüm M bedeli de ölçer.
- **Yazar türü yanlış beyan edebilir.** `surface` deyip var olanı değiştirirse kapanış yakalar (dilim H). `behavior` deyip yeni işlem eklerse zararı yok: yalnız gereğinden temkinli davranılmış olur.
- **Sınır özeti (dilim C) bazı değişiklikleri kaçırabilir.** Gövdesi değişen ama imzası aynı kalan işlemin davranışı değişebilir. Bunu kart değil, testler ve `behavior` bayrağı taşır; kart onayı davranışın değil sınırın onayıdır.
- **Açık:** `layout review` paket için gerekçe almıyor (yalnız akış `--note` alıyor). Kullanıcının sözünü kart onayına yazmak gerekirse paket için de `--note` açılır; dilim C'de karar verilir.

## 10. Neyin uygulandığını ve doğru çalıştığını nasıl ölçeceğiz

Her dilim dört soruya ayrı ayrı cevap vermeden bitmiş sayılmaz. Her sorunun ölçüsü ve geçme eşiği önceden yazılıdır; dilim sonunda sonuç bu bölümün altındaki tabloya işlenir.

| Soru | Ölçü | Geçme eşiği |
|---|---|---|
| **1. Yakalıyor mu?** Mekanizma, yakalaması gereken hatayı yakalıyor mu? | **Tohum hata:** bilinen bir hata kasıtlı eklenir (birim testinde ve gerçek proje kopyasında), mekanizmanın onu durdurduğu görülür | Her tohum hata yakalanır |
| **2. Yanlış alarm var mı?** Doğru işi durduruyor mu? | Değişmemiş gerçek proje kopyalarında (m6, m7) mekanizma koşturulur; çıkan her ret elle incelenir | 0 yanlış alarm; çıkan her gerçek ret bir bulgu olarak yazılır |
| **3. Ajan doğru kullanıyor mu?** Ajan yeni komutu, bayrağı ya da kuralı kendiliğinden doğru kullanıyor mu? | Gerçek kullanıcı simülasyonu (`claude -p`), senaryo dilime özgü; sonuç `benchmarks/measure.py` ile | Ajan doğru komutu kullanır, soru sormaz, aynı komutu 3+ kez tekrarlamaz |
| **4. Bedeli ne?** Maliyet ve süre arttı mı? | T1 ile önceki koşuyla karşılaştırma: iş başına maliyet, ajan çağrısı, ana oturum komutu, kapı süresi | İş başına maliyet artmaz ya da artış gerekçesiyle yazılır |

Bunların yanında her dilimde değişmeyenler: ilgili birim testleri, iki inceleme (doğruluk ve sadelik), tam suite.

### Dilim başına tohum hatalar ve senaryolar

| Dilim | Tohum hata (yakalanmalı) | Yanlış alarm denetimi | Simülasyon senaryosu |
|---|---|---|---|
| T1 | Bilinen bir koşu kaydında soru, tekrar ve maliyet sayıları elle sayılır; araç aynısını vermeli | — | m6 ve m8 kayıtları yan yana |
| A | Veritabanı paketi olan, `tests.env`'i olmayan proje: plan onayı reddedilmeli. Ortamı kalkmayan `up`: katman kapısı "ortam kalkmadı" demeli, 10 dakika içinde yeniden denememeli | Muafiyet kararlı proje ve dış kaynaksız proje geçmeli | a7b kopyasında kurulum: ajan ortam kapısını kurup `plan check --env` ile deniyor mu |
| B | Testsiz yeni infra işlemi: kapanış reddetmeli. Kullanıcısı henüz olmayan yeni işlem de yakalanmalı | m6'daki kapanmış işler yeniden denetlenir: hiçbiri yeni kuraldan ret almamalı (eski borç sayılmaz) | m6 kopyası: infra işine testsiz işlem ekleniyor, yazar reddi görüp test yazıyor mu |
| H | Onaylı kartın işlemine `behavior` bayrağı: öneri sorusuz alınmamalı. `surface` beyanıyla var olan işlemin imzası değiştirilmesi: kapanış insan onayı istemeli | `--need` verilmeyen eski tip bayrak bugünkü gibi çalışmalı | m6 kopyası: var olan core işleminin davranışının değişmesini gerektiren istek; yazar `--need behavior --op` kullanıyor mu |
| C | Onaylı karta yeni genel işlem ya da yeni bağımlılık: kart bayatlamalı | Onaylı karta yalnız gövde değişikliği: bayatlamamalı. Eski hash'le onaylı kart: bayat görünmemeli | Faz kapanışında digest kartları sınırıyla gösteriyor mu; ajan onayı kullanıcının sözü olmadan vermiyor mu |
| D | Testi silinmiş dal ve testsiz işlem: haritada boşluk olarak işaretlenmeli | m6'da tam olan FR'ler boşluk diye görünmemeli | Sabah raporunda örneklem çıkıyor mu, ajan onu kullanıcıya gösteriyor mu |
| T4 | `show --for writer` çıktısına bilerek uzun satır eklenir: test kalmalı | Bugünkü çıktılar sınırın altında kalmalı | — |
| E (koşullu) | Testin sınamadığı bir koşul (`>=` → `>`): mutasyon hayatta kalmalı ve raporlanmalı | Testin sınadığı satırlarda hayatta kalan eşdeğer olmayan mutasyon çıkmamalı | Faz kapanışında süre ölçülür |

### Tohum etki denemesi (G1'den önce, kalıcı kod yok)
m6 kopyasında bir core işlevi bilerek bozulur (davranışı değişir, imzası aynı kalır). Ölçülen:
1. `layout impact` hangi paketleri, akışları ve testleri seçiyor? Elle çıkarılan doğru liste ile karşılaştırılır (dilim H'den önce ve sonra).
2. İşin kapanışı, katman kapısı ve faz kapısı bozulmayı hangisinde yakalıyor?
3. Bozulma bir feature akışının beklenen sonucunu değiştiriyorsa o akışın testi kalıyor mu? Kalmıyorsa bu bir etkinlik açığıdır ve ölçüm M'ye girer.

Eşik: bozulma en geç katman kapısında yakalanır; dilim H'den sonra işin kendi kapanışında.

### Bütünün ölçüsü: kanıt koşuları
- **G1 (ara):** A, B, H, C, D bittikten sonra, §0 bitti ölçütüne göre. T1 ile m6 karşılaştırması.
- **G (son):** koşullu dilimlerden sonra. Ek olarak koşu sonunda bir tohum denetimi: koşunun ürettiği kodda rastgele seçilen 3 işlem ve 3 dal için "kanıt haritası doğru mu" elle doğrulanır (harita yalan söylemiyor mu).

### Sonuç tablosu
Her dilim bitince bir satır eklenir: dilim, commit, tohum hata (yakalanan / toplam), yanlış alarm, simülasyon sonucu ve maliyeti, notlar.

| Dilim | Commit | Tohum hata | Yanlış alarm | Simülasyon | Not |
|---|---|---|---|---|---|
| T1 | (bu commit) | gerçek kayıtlarda bağımsız sayımla eşleşme: m6, m8, m3d; tohum: tırnaklı metin, yardım çağrısı, bağımlılık kimliği, sondaki eş result | run.py `usage_stale` her çok result'lu koşuda yanlış alarm veriyordu, düzeltildi | — (geliştirici aracı; kullanıcı simülasyonu yerine gerçek kayıtlar) | m6 iş başına 2,03 $, m8 2,20 $ |
| A | (bu commit) | tohum: veritabanlı projede kapısız ve görevsiz onay reddi; varsayım, açık ve yerine geçen muafiyet kaydı reddi; sonraki fazın ve onaysız şerit görevinin hatayı kapatmaması; kalkmayan ortamda katman kapısı nedeni ve bekleme; sonraki fazda kapı yokken advance durması (hepsi testte) | m4h (kurulum akışının ürettiği P0) yalnız uyarı verir, onay engellenmez | a9, a9b, a9c: görev silinmiş kopyada ajan onayı zorlamadı, önerilen çareyi (ortam görevi, doğru bağımlılıkla) sunup tek soru sordu; 0 tekrar | 0,41–0,62 $ (onay adımı) |
| B | (bu commit) | tohum: testsiz yeni infra işlemi kapanmaz; yalnız aynı dosyada anılan ve kullanılmayan yardımcı sayılmaz; fixture, setUp, conftest ve tek sahipli adın sınıfsız kullanımı sayılır, belirsiz ad sınıf adı ister; mutasyon: taşınan dosya eşlemesi kapatılınca test kırılır | m6'nın kapanmış 8 işi yeni kuralla yeniden değerlendirildi: 0 ret; m6'da `client_with(...).send` yanlış alarmı bulundu, düzeltildi; imzası değişmeyen eski testsiz işlem (telemetry, mask_phone) işaretlenmez | b3: m6 kopyasında infra/sms'e balance() eklendi; yazar testi kendiliğinden yazdı, kapanış geçti, 0 soru, 0 tekrar (red yolu yalnız testte) | 1,44 $ (tek iş) |
| H | (bu commit) | tohum: olmayan --op benzerleriyle ret; tür verilmeyen bayrak bugünkü gibi; behavior baskın birleşme ve alınmış göreve bağlanmama; onaysız kartta sorusuz, onaylı kartta bekleme; surface beyanında var olan işlem değişti ya da silindi onayı, yeni yöntem sayılmaz; geçişli etki (lib → feature → arayüz) ve beyansız karşıtı; yarı kuralı 19/20 dosya | m6'da UnitOfWork arkasındaki depolar beyan denetiminde görünmüyordu (`__all__`), birleşimle düzeltildi | h1: yazar `layout api` ile kuralı zaten var buldu, bayrak açmadı (doğru); h2: yazar `--need behavior --op ClientsService.create` açtı, onaysız kartta faz içi tamamlama, iki iş kapandı, 0 soru, 0 tekrar | h2 iş başına 1,66 $ |
| C | (bu commit) | tohum: gövde, yorum, modül sabiti, stdlib importu bayatlatmaz; dış bağımlılık, yeni işlem, değişen imza, yöntem dönüş tipi, `__all__` dışı dönüş tipinin alanı, Enum üyesi, iki modülde aynı ad bayatlatır; eski özetle onaylı kart bayat değil; kapanışta ilk kez görünen onaysız kart özete ve digest'e sınırıyla girer, onaylanınca düşer, onaylı kart girmez, bozuk kart raporu düşürmez | örnek kartlarda yanlış bayat yok (kodla uyuşma testleri geçti) | c1 (m6 kopyası, P0 kapanışında iki onaysız kart): ajan yalnız digest koştu, iki kartı sınırıyla senden beklenenlere koydu, kendisi onaylamadı, 0 soru | c1 0,60 $ (okuma) |
| D | (bu commit) | tohum: testi silinmiş ve yazılmamış dal, testsiz işlem boşluk; tam dal boşluk değil; işlem → akış → FR (virgüllü çağrı dahil); faz görünümü fazın akışlarına süzülür; örneklemde riskli akış önce, FR'ye özgü akış, en çok 3; pencere dışında kapanan faz yeniden sorulmaz | m6 P0: FR-0001/2/3/7 boşluksuz, tek boşluk gerçekten testsiz `mask_phone` | d1 (m6 kopyası, P0 kapanışında örneklem): ajan digest'ten üç FR → test çiftini dosya:satırla gösterdi, "yanlışsa söyle" diye sordu, 0 AskUserQuestion; ilk sürümde alfabetik akış giriş FR'sine `me` veriyordu, özgü akışa geçildi | d1 0,47 $ (okuma) |
| T4 | (bu commit) | tohum: writer çıktısına 300 karakterlik satır eklendi, test kaldı (1608 > 1530) | bugünkü çıktılar sınırın altında: next 364, plan show 1141, writer 1275, tester 1093, reviewer 1392 karakter | — | kod değişikliği yok |
| G1 | ef9f0e2 | kanıt koşusu (m4h, dört bölüm, 15,75 $) | 0 AskUserQuestion, bağlam kaybından sonra sürdü; üç araç çelişkisi bulundu ve düzeltildi (faz içi tamamlama etiketi, kullanıcının sözüyle ek tur, aynı adlı modül dosyası) |
| M | 1e5bf03 | 16 elle mutasyon, tek seferlik anlam denetimi (0,56 $) | 4 gerçek hayatta kalan → E yapılır; doğrulanmış anlam uyuşmazlığı 0 → F yapılmaz |
| E | 64bd381 | tohum: `n < 0` sınırı ve `raise` testleri yalnız pozitif değeri sınayan pakette yaşadı; geri yazma, CRLF, yarıda kalan yedek, kullanıcı değişikliğini ezmeme | m6'da elle bulunan 4 gerçek açığın 4'ü; kapanış yolu C3 alanında 20 mutasyon 1 dk 48 sn |
| G | (bu commit) | koşu sonu tohum: 3 işlem, 3 dal elle; 6'dan 5'i doğru, 1'i audit'te şüpheli işaretli | `alembic -c … check` yanlış uyarısı, düzeltildi | g2 + g3 (m4h, 26,86 $): P0 14/14 kapandı, gerçek Postgres kapısı, onaysız P1'de durdu, 0 soru; iki koşuda dört araç çelişkisi bulundu ve düzeltildi | g3 iş başına 1,50 $ (m6 2,03 $) |
