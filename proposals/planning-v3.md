# Planlama akışı v3 (taslak, 4. tur)

Durum: taslak. 1–3. turlarda üç inceleme (doğruluk, gerçek kullanıcı, sadelik) "düzeltilmeli" dedi; bu sürüm bulguları işler. Kod ve beceri metni henüz değişmedi. En altta "1. turdan değişenler" var.

## 0. Amaç ve ilkeler

**Sorun.** Tekrar iş, birden çok özelliği kesen konular geç kararlaştırılınca çıkıyor: roller ve yetki kapsamı, veri modeli, durum geçişleri, dosyalar, bildirimler, ortak iş kuralları, arka plan işleri, dış sözleşmeler. Bugün bunlar ya sorulmuyor ya faz gelince akış yazılırken çıkıyor ve önceki fazın kodunu değiştiriyor.

**İlkeler.**
1. **Kesen konular baştan, bütün fazlar için;** yerel ayrıntı (dal, hata, sınır) faz gelince.
2. **Plan sözleşmedir, kod gerçektir, araç kıyaslar.** Planda yalnız koddan doğrulanabilen ya da açıkça "beyan" diye işaretlenen bilgi durur.
3. **Her bilginin tek sahibi var;** türetilen şey dosyaya yazılmaz, her seferinde hesaplanır.
4. **Her aşama bir araç kapısıyla biter;** fark ya düzeltilir ya kullanıcı kararıyla plan değişir. "Farkı kabul et" listesi yoktur.
5. **Uydurma yok:** dış iddia araçla doğrulanmış kaynağa, kod iddiası araçla türetmeye dayanır.
6. **Yeni yüzey az:** iki yeni dosya (`arch/requirements.yaml`, `arch/data.yaml`), bir kıyas komutu (`layout data-diff`); geri kalanı var olan komutlara bayrak ya da kural olarak girer (`layout check`, `layout draft --data`, `plan check`, `plan tasks --reqs`, `plan approve --scope`, `plan advance`, `show --for`, `digest`). İsteğe bağlı sektör karşılaştırması ayrıca bir ajan (`scout`) ve bir komut (`shape verify-sources`) getirir (5. dilim).

## 1. Dosyalar

### 1.1 Değişenler

| Dosya | Durum | Ne taşır |
|---|---|---|
| `arch/product.md` | değişir | Ürün, sorun, ölçü, özellik kartları (yalnız amaç, kullanan, slug; **faz alanı kalkar**, yetenekler FR'dedir), ekran listesi (düz metin, denetlenmez; rol adları `actors`'tan), riskler, faz başlıkları |
| `arch/requirements.yaml` | **yeni, isteğe bağlı** | `actors` (rollerin tek yeri), `rules` (ortak iş kuralları), `requirements` (FR satırları) |
| `arch/data.yaml` | **yeni, isteğe bağlı** | Planlı veri modeli; varlık sahipliğinin tek yeri (`owns`'un yerine) |
| `arch/architecture.yaml` | değişir | `owns` data.yaml varken durmaz; `layout migrate` taşır, ikisi birden `layout check` hatası (system.yaml/resources örneği gibi) |
| `arch/flows/...` | değişir | Akışa `satisfies: [FR-0014]` |
| `arch/decisions.yaml` | değişmez | Gizlilik, saklama, silme kararları burada (`subject: retention:<varlık>` gibi) |
| `.claude/plan/` | değişir | Faz `exit` akışları elle yazılmaz: fazın FR'lerini `satisfies` eden akışlardan türer; FR'yi önceki bir fazda doğrulanmış akış karşılıyorsa o da sayılır. requirements.yaml varken `plan phase --exit` reddeder; yoksa bugünkü `--exit` sürer (bilinçli iki mod, dosya isteğe bağlı olduğu için). |
| `.claude/plan/archive/P<n>.summary.md` | değişir | Kapanış bölümü: karşılanan FR'ler, veri farkı, plan değişiklikleri ve kararları, sonraki faza taşınanlar, rol başına "kendin dene" adımları. Bölümü `phase_summary` üretir (archive summary'yi baştan yazdığı için sona elle eklenen silinirdi). |

İki dosya da isteğe bağlıdır (system.yaml gibi): yoksa ilgili denetimler kapalıdır. Keşifle gelen projede bir anda yüzlerce "planda yok" hatası çıkmaz.

Koruma: `requirements.yaml` ve `data.yaml` guard'ın korunan dosyalarına (`guard_bash.STATE`) ve `close`'un insan onayı isteyen dosya listesine eklenir; writer onları yalnız `--kind arch` görevinde değiştirir.

### 1.2 requirements.yaml

```yaml
actors: [student, reviewer, admin, system]     # rollerin tek yeri; product.md tekrar etmez
rules:
  - {id: R-0001, does: "her başvuruyu 3 değerlendirici puanlar; puan ortalaması 1 ondalık; eşitlikte gelir düşük olan önde"}
requirements:
  - {id: FR-0001, feature: accounts, actor: admin, scope: all, does: "değerlendiriciyi davet eder", writes: [user.role=reviewer], uses: [mail], phase: P1}
  - {id: FR-0002, feature: applications, actor: student, scope: own, does: "taslak başvuru oluşturur ve belge yükler", writes: [application, document], uses: [storage], phase: P1}
  - {id: FR-0003, feature: applications, actor: student, scope: own, does: "başvuruyu gönderir; dönem kapalıysa gönderemez", writes: [application.status=submitted], phase: P1}
  - {id: FR-0007, feature: scoring, actor: reviewer, scope: assigned, does: "kendine atanan başvuruyu puanlar; başkasının puanını görmez", reads: [application, document], writes: [score], rules: [R-0001], phase: P1}
  - {id: FR-0012, feature: notices, actor: system, trigger: "event:application.status=submitted", does: "öğrenciye alındı e-postası gönderir; metin şablondan", reads: [notice_template], writes: [notice_log], uses: [mail], phase: P1}
```

Alanlar: `id` (`FR-0001`, `R-0001`), `feature` (özellik slug'ı = feature paketi), `actor` (`actors`'tan), `scope` (`own | assigned | all`; `pii` alanlı varlığı okuyan ya da yazan FR'de zorunlu), `does` (düz cümle; kullanıcıya gösterilen metin budur), `writes` (varlık, `varlık.alan`, ya da durum geçişi `varlık.alan=değer`), isteğe bağlı `reads` (yalnız okuyan FR'ler ve kişisel veri görünürlüğü için; "kim neyi görür / göremez" bundan ve `scope`'tan türer), `uses` (system.yaml kaynak adları: e-posta, dosya deposu, ödeme), `phase` (yalnız `P<n>`; "MVP, v1, v2" konuşma dilidir, goal'daki yayın durağı notunda yaşar), `trigger` (`event:` / `schedule:`; yalnız `system` aktöründe), `rules`. Kuralı kimin kullandığı FR'lerin `rules` alanından hesaplanır (kuralda `used_by` yok). Vazgeçilen FR silinir (geçmiş git'te); değişen FR yerinde düzeltilir.

Durum alanı yoktur: "karşılandı mı" her seferinde hesaplanır (5.2).

### 1.3 data.yaml

```yaml
entities:
  application:
    feature: applications          # tek sahip; shared için "shared"
    fields:
      student_id: {type: ref, to: student, on_delete: restrict}
      period_id:  {type: ref, to: period}
      status:     {type: enum, values: [draft, submitted, under_review, accepted, rejected]}
      income:     {type: decimal, pii: true}
  document:                        # dosyanın kendisi depoda; tabloda anahtar durur
    feature: applications
    fields:
      application_id: {type: ref, to: application, on_delete: cascade}
      kind:           {type: enum, values: [transcript, income_proof, id_card]}
      storage_key:    {type: text, pii: true}
  score:
    feature: scoring
    fields:
      application_id: {type: ref, to: application, on_delete: cascade}
      reviewer_id:    {type: ref, to: user}
      value:          {type: decimal}
    unique: [[application_id, reviewer_id]]
```

**Kıyaslanan** (koddan doğrulanır): varlık (tablo), alan, `type` (kaba tipler: `id, text, int, decimal, bool, date, datetime, enum, json, ref`), `null`, `unique`, `ref.to`, `on_delete`, enum `values`.
**Yalnız beyan** (kodda görünmez, denetimde kullanılır): `feature` (import sahipliğiyle doğrulanır, O1), `pii` (kişisel veri ya da görünürlüğü role göre kısıtlanan her alan, ör. `score.value`; RQ kapsam ve saklama kuralları okur).

Dosyalar ayrı tip değildir: çoklu belge kendi varlığıdır (yukarıda `document`), dosyanın kendisi depoda durur; depoyu FR'nin `uses: [storage]`'ı ister.

Eşleme: varlık adı, sahiplik anahtarının bugünkü köküyle aynıdır (`archmap.dep_key`: `infra/<db paketi>/{models,repos,collections}/<ad>.py`). Model ve repo modülünün adı farklıysa varlığa `modules: [<ad>, …]` diğer adları yazılır; tablo adı farklıysa `table:`. `layout migrate` `owns` anahtarlarını taşırken aynı özelliğe ait repo modülünü, içe aldığı tek model modülüyle import çizgesinden birleştirir (`modules`); birleştiremediğini ayrı varlık yapar ve söyler. Taşınan varlıkta yalnız `feature` ve `modules` olur; **alanı olmayan varlık yalnız sahiplik için durur, DM kıyasına girmez** (alanlar `layout draft --data` ile doldurulunca girer). `shared` sahibi `feature: shared` olur. `tenant_id` yazılmaz: kiracı kararı `multi` ise kod denetimi (bugünkü RLS denetimi) bekler. Varlığın fazı yazılmaz: onu ilk yazan FR'nin fazıdır.

## 2. Aşamalar

Aşama 1–6 şekillendirmedir (`/nightshift:shape`), kod yazılmaz. 7 kurulum. 8–10 her faz için yinelenir.

**Soru bütçesi (bütün şekillendirme): en çok 5 tur, tur başına en çok 4 soru, toplam en çok 20.** Kalan geri alınır belirsizlik varsayım olur ve onayda listelenir. Geri alınmaz konu bütçe dolunca varsayıma dönmez: `status: open` karar olarak kalır ve bugünkü kuralla planın onayını engeller, onay anında sorulur. Tur planı: Tur 1 sorun ve roller · Tur 2 özellikler ve kanallar · Tur 3 veri, gizlilik, temel öneriler · Tur 4 sektör kararları (aşama 2 yapılırsa) · Tur 5 denetim ve taze göz bulgularından yalnız geri alınmazlar, toplu.

**Taslaklar dosyadadır:** product.md, requirements.yaml, data.yaml, decisions.yaml onaydan önce doğrudan `arch/`'a yazılır, commit edilmez (bugün product.md ve kararlar zaten böyle). Araçlar dosya okur; bağlam sıkışması taslağı silmez. Onay, commit ve `plan approve` kaydıdır.

### Aşama 1. Anlama (Tur 1–3)

| Adım | Ne sorulur ya da önerilir | Nereye yazılır |
|---|---|---|
| 1.1 | Özet ("Şunu anladım: …") | — |
| 1.2 | Kim, hangi sorun, bugün nasıl, başarı ölçüsü, iştah, kapsam dışı | product.md |
| 1.3 | Kimler kullanıyor, kim neyi görür ("Değerlendirici başkasının puanını görsün mü?"), hesap yapısı, hesaplar nasıl açılır (davet, kayıt, ilk admin) | requirements `actors`, kiracı kararı |
| 1.4 | Özellikler ve yetenekleri; her varlık için kontrol: oluştur, düzenle, sil, **listele, ara, dışa aktar, özet**; **dönemsellik** ("başvuru dönemi var mı, kapanınca ne olur?") | product.md kartları (amaç, kullanan, slug); yetenekler aşama 3'te FR olur |
| 1.5 | Kanallar: web, mobil, yönetim ekranı, dış API, webhook; **bildirimler: olay → alıcı → kanal → metni kim düzenler** | product.md, system.yaml taslağı |
| 1.6 | Veri ve gizlilik, sonucuyla: "Reddedilen öğrencinin gelir belgesi ne zaman silinsin?", "Bir hesap silinince başvuruları ne olsun?" | decisions (`retention:`, `delete:`) |
| 1.7 | İşletme: soru değil öneri (ölçek, yedek, dil, saat dilimi, dağıtım senaryosu); yalnız geri alınmazı sorulur | decisions |
| 1.8 | **Ara durak:** "Şimdiye kadar anladığım" tek paragraf; onay değil, düzeltme fırsatı | — |

İlk outsider (bugünkü Yol A 2. adım) korunur: yalnız onaylı özeti görür, soru listesi üretir, listeler birleştirilir.

### Aşama 2. Sektör karşılaştırması (isteğe bağlı, Tur 4)

| Adım | Ne | Kim |
|---|---|---|
| 2.1 | Üç yaşayan ürün; özellikleri ve nasıl çalıştıkları; yasal ve güvenlik standartları resmî kaynaktan | `nightshift:scout` (yalnız özet, roller, özellik listesi; kişi ve şirket adı yok) |
| 2.2 | Her satır: link, tarih, birebir kısa alıntı; "nasıl çalışır" çıkarımı `inferred` | scout |
| 2.3 | Araç her linki çeker, alıntıyı arar; bulunamayan satır silinir, açılmayan `unverified` | `nightshift shape verify-sources` |
| 2.4 | Masa bedeli yalnız doğrulanmış ve `inferred` olmayan 3/3 satırdan ya da yasal kaynaktan | ana oturum |
| 2.5 | Kullanıcıya en çok 3 karar (Tur 4'ün kalanı: tur başına 4 sorudan biri açılış sorusudur), her biri iştaha etkisiyle ("MVP'yi yaklaşık bir hafta büyütür"); kalan varsayım listesinde | kullanıcı |

Araştırma kaydı ayrı dosyada durmaz: eklenen özellik kartına ve kararın `why` alanına link ve alıntıyla girer. Ağ yoksa ya da kullanıcı istemezse aşama kararla atlanır (`subject: research, choice: skipped`). Kopyalama: davranış serbest; marka, logo, arayüz metni, birebir görsel alınmaz. "Kaynakta görülmedi" yazılır, "üründe yok" yazılmaz.

### Aşama 3. Ayrıntılandırma (ajan çıkarır, soru yok)

| Adım | Ne | Dosya |
|---|---|---|
| 3.1 | Her yetenek bir FR; durum geçişleri birer FR (`writes: [x.status=y]`); bildirimler `system` FR'si; metni düzenlenebilen bildirimde şablon varlığı ve onu düzenleyen FR; `scope: assigned` kullanan rol için atamayı yazan FR (ajanın kontrol listesi) | requirements |
| 3.2 | Varlıklar, alanlar, ilişkiler, sahip; ilerideki fazların varlıkları da | data |
| 3.3 | Ortak iş kuralları `rules`'a; kullanan FR'ler `rules:` ile anar; kural lib paket adayıdır | requirements |
| 3.4 | Ekran listesi (frontend varsa) | product.md |
| 3.5 | **Kapı:** `nightshift layout check` (RQ kodları; manifest olmadan da koşar) | — |

RQ kuralları (yalnız yapısal alanlardan, serbest metinden çıkarım yok):
- hata: FR'nin `reads`/`writes`'ında anılan varlık, alan ya da enum değeri data.yaml'da yok; `actors`'ta olmayan aktör; `rules`'ta olmayan kural; `uses`'ta kaynak kaydında olmayan ad;
- hata: hiçbir FR'nin yazmadığı varlık; `reads` ve `writes` ikisi de boş FR;
- hata: `ref.to` hedefi yok; ref hedefini yazan ilk FR'nin fazı, ref'i yazan FR'nin fazından sonra;
- hata: `pii` alanlı varlık için `retention:<varlık>` kararı yok; `pii` alanlı varlığı okuyan ya da yazan FR'de `scope` yok;
- hata: `user` varlığının `role` enum'u varsa, `actors`'taki her insan rolü bir FR'nin `writes`'ında `user.role=<rol>` olarak geçmiyor (hesabı açan yol yok);
- uyarı: enum alanında hiçbir FR'nin `writes` ile ulaşmadığı değer (varsayılan hariç);
- uyarı: FR'nin `feature`'ı yazdığı varlığın sahibi değil (meşru: sahibin servisiyle yazar; uyarı, FR'nin doğru özelliğe yazıldığını gözden geçirtir).

**Döngü:** bulgu taslakta düzeltilir; geri alınmazsa Tur 5'e eklenir. `layout check` sıfır RQ hatası verene kadar.

### Aşama 4. Mimari eşleme ve fazlama

| Adım | Ne |
|---|---|
| 4.1 | Paketler: özellik → features; kaynak → infra; kural → lib; kanal → interface; `system` FR'leri → worker; system.yaml apps/processes/resources |
| 4.2 | Bağımlılık sırası ve döngü yokluğu |
| 4.3 | Fazlar: P0 iskelet; P1 ilk kullanılabilir sürüm (MVP); sonrakiler yayın durağıyla; büyüklük vekili: faz başına FR sayısı (görev sayısı henüz yok) |
| 4.4 | Her fazın goal'u kullanıcı cümlesiyle; en riskli varsayım; kontrol ve yayın durağı sorusu |

**Kapı:** `layout check` (RQ faz sırası kuralları). Paket ve sistem harita kuralları kurulumdan sonra (aşama 7) koşar.

### Aşama 5. Taze göz

`nightshift:outsider`'a üç dosya verilir: product.md, requirements.yaml, data.yaml (ajanın "yalnız verilen belgeler" kuralı tek dosyadan üç dosyaya genişler). Bulgular aşama 3'e döner, sonra `layout check` yeniden. İkinci tur yok.

### Aşama 6. Onay

Kullanıcı görür (ajan dosyalardan düz dille yazar, kimlik ve YAML göstermez):
- ürün paragrafı;
- **role göre "kim ne yapabilir"**, sürüm sürüm (MVP / sonraki): "Öğrenci: başvuru oluşturur, belge yükler, gönderir…";
- veri özeti: "Başvuru öğrenciye ait; öğrenci silinirse başvuru kalır; gelir belgesi dönem bitince 6 ay sonra silinir";
- kim neyi göremez;
- geri alınmaz kararlar tek tek; varsayımlar listesi;
- **neyi ne zaman onaylayacağı:** "Şimdi kapsamı onaylıyorsun; her fazın görevlerini faz başında görürsün (ya da gece kendiliğinden hazırlanır, bkz. 6)."

### Aşama 7. Kurulum

`git init` → `layout init` → `resource add` → araç zinciri → `layout ownership --write` → `layout check` temiz (RQ + yerleşim + SY + DM) → `plan init` → bütün fazlar `--title --goal` → P0 hazırlığı (aşama 8) → commit (kullanıcının aşama 6 onayından sonra; kapsam kaydı bu commit'i anar) → plan onayı (P0 görevli, sonraki fazlar `--scope`).

### Aşama 8. Faz hazırlığı (her faz etkinleşmeden önce)

| Adım | Ne | Kapı |
|---|---|---|
| 8.1 | Önceki fazın summary'sindeki kapanış bölümünü oku; bayat FR/varlık varsa düzelt, kullanıcıya söyle | — |
| 8.2 | Fazın özellikleri için davranış turu (en çok 4 soru) | — |
| 8.3 | Akışları yaz, her akış `satisfies` | `layout check` F |
| 8.4 | Görevler: `layout data-diff --phase P<n>` eksikleri (veri görevi, önce), açılacak planlı paketler (`--kind arch`), `layout plan <akış>` eksikleri | — |
| 8.5 | `plan check`: **fazın her FR'si bir görevin akışında `satisfies` ile var** (FR'nin yazdığı varlık böylece akışın `uses`'una, oradan göreve bağlanır; görev–varlık için ayrı alan yok) — yoksa onaydan önce hata | `plan check` |

### Aşama 9. Yürütme

Bugünkü döngü. Ek: `show --for writer|reviewer` işin dokunduğu varlıkların data.yaml dilimini ve akışlarının FR satırlarını (kurallarıyla) kayıttan alıntılar. Writer modeli planlandığı gibi yazar; reviewer diff'i dilimle karşılaştırır. Planda olmayan alan, tablo ya da kural gerekiyorsa writer durur (`block yetki-yok`, notta `mimari öneri: …`); iş kenara alınır, gece döngüsü planı değiştirmez, sabah raporuna girer.

### Aşama 10. Faz kapanışı

`phase_complete` görev tabanlı kalır (her plan okumasında koşar; AST okuma ve test burada koşmaz): bütün görevler bitmiş ve türetilmiş `exit` akışları bitmiş görevlerde. Faz böylece `done` olur ve advance dallarını birleştirir.

Kapı ortak işlevde durur; hem `plan advance` hem `nightshift archive` **birleştirmeden sonra**, ana dalda aynı kapıyı koşar:
1. bugünkü kapılar (birikim, ortam kapısı, bütün testler);
2. `data-diff --phase P<n>` açık fark yok;
3. fazın her FR'si karşılanmış: `satisfies` eden akış var, `verify` temiz, akışın testleri 1'deki koşuda geçmiş;
4. summary.md kapanış bölümü yazılır.

Kilitlenme olmaz:
- FR kapsamı eksikleri 8.5'te `plan check` ile onaydan önce yakalanır.
- 2 ya da 3 düşerse faz arşivlenmez ve durumu `active`'e geri döner; böylece `plan add` düzeltme görevini (`fix`) kabul eder (bugünkü "bitmiş faza görev eklenmez" kuralı `done` faza uygulanır). `nightshift next` bu durumu "faz kapısında açık fark: <özet>" diye söyler; döngü açıklamasız durmaz. Görev onay kuralı 6'daki gibidir.
- Kullanıcı düzeltmek istemezse tek yol plan değişikliğidir: FR'nin `phase`'i sonraki faza taşınır (varlığın fazı FR'den türediği için onunla gider) ya da data.yaml kararla kodla eşitlenir.
Kapı çıkış 3 verir, sabah raporuna girer.

## 3. Veri kıyası (`nightshift layout data-diff`)

### 3.1 Gerçek nereden okunur
- **Statik, her zaman:** model sınıfları AST ile, yalnız standardın dayattığı tek yazım biçiminden: `__tablename__`; `Mapped[...]` + `mapped_column(...)` (`nullable`, `unique`, `ForeignKey(..., ondelete=)`); `nullable` verilmemişse ek açıklamadaki `Optional[...]` ya da `| None` null sayılır; `Enum(<PyEnum>)` değerleri aynı projede sınıfı tanımlayan modülden çözülür; `__table_args__` içindeki `UniqueConstraint`; `relationship()` alan sayılmaz. Okuyamadığını (klasik `Column`, başka paketten mixin, çözülemeyen enum) "okunamadı: <dosya:satır>" diye raporlar, tahmin etmez. Bellekte hesaplanır, dosyaya yazılmaz.
- **Model ve göç ayrışması:** nightshift'in işi değil; sql profilinde ortam kapısının `migrate` zincirine projenin kendi `alembic check` komutu eklenir (standart örnekte yazar; veritabanına bağlanacağı için yalnız kapıda koşar).
- **Canlı şema** ve **nosql:** sonraki dilim.

### 3.2 Sonuçlar

| Fark | Sonuç |
|---|---|
| planlı, kodda yok; FR'si gelecek fazda | bilgi |
| planlı, kodda yok; FR'si etkin ya da geçmiş fazda | `layout check` DM uyarısı; faz kapanışında hata |
| kodda var, planda yok | DM hatası: plana ekle (karar) ya da koddan çıkar |
| tip, null, unique, ref, on_delete, enum değeri farklı | DM hatası: kodu düzelt ya da data.yaml'ı kararla değiştir |
| sahip dışı özelliğin modeli import etmesi | bugünkü O1, sahiplik artık data.yaml'dan |

## 4. İş mimarisi ajanlara nasıl çıkar

Zincir: **FR (ne) → akış (nasıl; `satisfies`) → paket (akışın `uses`'u ve varlığın sahibi) → görev (tek paket, alttan üste) → iş (`take`)**. Ajan iç tasarıma kendisi karar vermez: her paket, varlık, alan, kural, kaynak bir dosyada planlıdır; değilse `mimari öneri` ile kullanıcıya döner.

## 5. Takip

| Düzey | Nerede | Nasıl |
|---|---|---|
| İş | `.claude/work/`, `nightshift status` | Bugünkü gibi |
| Görev ve faz | `nightshift plan` tahtası | Satıra "FR 12/15 · veri farkı 0" eklenir |
| Gereksinim | `nightshift plan tasks --reqs` (ya da tahtada ayrıntı) | FR başına: akış var mı, verify, test; hesaplanır |
| Veri | `nightshift layout data-diff` | 3.2 tablosu |
| **Kullanıcı** | `nightshift digest` | Role göre düz liste: "Öğrenci: başvuru gönderebiliyor ✓ · belge yükleyebiliyor ✓ · sonucu görebiliyor: P2"; plan değişiklikleri cümleyle ("Başvuruya tek belge planlanmıştı, artık çoklu; karar D-0012"); planlı fazlar başlık ve FR sayısıyla |

## 6. İlerideki fazlar

- `index.yaml`'da bütün fazlar baştan (`planned`, başlık + goal). Fazın kapsamı FR'lerin `phase` alanıdır; ayrı liste yok.
- Görevler faz hazırlığında (aşama 8) yazılır. (Bugün shape "yalnız etkin fazın görevleri" derken plan.md "bütün fazları baştan planla" diyor; bu çelişki burada çözülür.)
- **Bir kerede onay:** yeni kayıt `nightshift plan approve P<n> --scope --why "<kullanıcının sözü>"`: görevi olmayan fazı da onaylar; kayıt `{scope: {commit, classes}}` biçimindedir: onaylanan commit (fazın FR listesi ve varlıkları oradan okunur, kopyalanmaz) ve kullanıcının açıkça onayladığı risk sınıfları (türetilemez, kullanıcının seçimi), artı bugünkü onay alanları (an, söz, dal). Muafiyet şu yerlerde uygulanır: `approval()` (`tasks` ya da `scope` taşıyan kayıt onay sayılır; advance ve `phase_summary` onayı buradan görür), `approval_gaps` (onaydan sonra eklenen görev, kapsam koşullarını sağlıyorsa onaysız sayılmaz; advance bu yüzden sıradaki fazı tutmaz), `close`'un plan onayı araması (görev listesi yerine kapsam kaydıyla eşleşir), `plan check` onay satırları (kapsam içi görev "kapsam onayı" diye gösterilir). `modules:` yalnız `dep_key` eşlemesinde okunur. Onay anında kullanıcıya fazın risk sınıfları (şema, kimlik, ödeme, yetki) ayrı satırlarla gösterilir.
- Onaylı fazın hazırlığı gece yapılabilir: davranış soruları varsayıma döner; onay anında bunun bir takas olduğu söylenir ("Gece hazırlanan fazda davranış ayrıntısını ben varsayarım; sabah değiştirirsen ilgili akışlar yeniden yazılır") ve sabah raporu varsayım başına etkilenen akışları listeler.
- Hazırlıkta eklenen görev şu koşulların hepsinde yeniden onay istemez: FR'si onaylı kapsamda; yeni paket ya da kaynak açmıyor; risk sınıfı onay istemiyor, ya da onay isteyen sınıf kapsam onayında ayrı satır olarak gösterilip onaylandı ve görev o sınıfta (şema görevi ayrıca data-diff'i onaylı data.yaml'a eşitliyor, yeni fark yaratmıyor). Geri alınmaz soru, kapsam dışı görev ve durak fazı her zaman durur.
- Bu, start/plan.md'deki "döngüde `plan add` kullanıcıya kalır" kuralını kapsam onaylı fazın hazırlığı için değiştirir. Kural FR dilimi (dilim 2) ve 3. dilim bitince gelir; o zamana kadar bugünkü yeniden onay kuralı sürer.

## 7. Biten fazların dosyaları

| Ne | Nerede |
|---|---|
| Faz ve görevler | `.claude/plan/archive/P<n>.yaml` (bugünkü gibi) |
| İş özeti + kapanış bölümü | `.claude/plan/archive/P<n>.summary.md` |
| İş kayıtları | `.claude/work/archive/P<n>.jsonl` (bugünkü gibi) |
| FR, varlık, akış, karar | Yaşayan dosyalarda kalır; vazgeçilen FR silinir, değişen düzeltilir, geçmiş git'te ve kararlarda |

İlke: **niyet dosyaları yaşar ve gerçeğe eşit kalır; olay kayıtları arşive gider.**

## 8. Var olan proje ve küçük işler

- **Keşifle gelen proje:** data.yaml yoksa DM kapalı. `nightshift layout draft --data` koddan data.yaml taslağı basar (yazmaz); Bağlama adımında kullanıcıya düz dille gösterilir, onaylanınca yazılır. requirements.yaml isteğe bağlı kalır; yeni özellikle başlar.
- **Yol B orta risk:** özellik tasarımında yalnız o özelliğin FR satırları ve varlıkları eklenir; sektör karşılaştırması yalnız yüksek riskte ve yalnız o özellik için.

## 9. Uygulama dilimleri (her biri test + üç inceleme + commit)

1. **Veri:** data.yaml okuyucu; `owns` göçü (`layout migrate`, ikisi birden hata; owns okuyan bütün yerler: archmap, discover, layout anchor ve iki sahip denetimi); statik sql okuma; `layout data-diff`; DM kodları `layout check` içinde; guard ve close listeleri.
2. **Gereksinim:** requirements.yaml okuyucu; RQ kodları (manifestsiz de); akışta `satisfies`; `exit` türetme; `plan check` kapsam kuralı; ortak faz kapanış kapısı (advance + archive, birleştirmeden sonra; düşerse faz `active`'e döner, `next` söyler); `phase_summary` kapanış bölümü.
3. **Ajanlara ve kullanıcıya:** `show --for` veri ve FR dilimi; `digest` role göre liste; `plan` tahtası satırı ve commit'siz `requirements.yaml`/`data.yaml` için "onaysız taslak" satırı; `plan approve --scope` ve kapsam içi görev onay kuralı; `layout draft --data`.
4. **Beceri ve belgeler:** shape aşama 1–8 ve soru bütçesi; start/plan.md; outsider üç dosya; arch-files, commands.
5. **Sektör karşılaştırması:** scout ajanı, `shape verify-sources`.
6. **Sonra:** canlı şema, nosql.

Her dilim kendi belgesini birlikte günceller; 4. dilim bütün akışı tek metinde toplar.

## 10. 6. dilim tasarımı: nosql ve kapı veritabanı (2. sürüm, inceleme sonrası)

**Karar 1. Veritabanına bağlanan yeni araç yok.** Plan ↔ kod kıyası statiktir (`data-diff`). Kod ↔ kapı veritabanı (faz kapısında kaldırılan, yayındaki değil) farkını projenin aracı bulur: sql profilinde `alembic check` (1.9+; modelleri `upgrade` edilmiş veritabanıyla autogenerate üzerinden kıyaslar, fark varsa sıfır dışı çıkar). Yapılan:
- Ortam kapısı örneği `tests.env.migrate` `... && alembic check` ile biter.
- `layout check` DM uyarısı (hata değil; metinde arama kırılgandır): sql profili, data.yaml ve `alembic.ini` var, `tests.env.migrate` tanımlı ama `alembic check` geçmiyor → "model değişip göç yazılmadıysa faz kapısı fark etmez: migrate adımının sonuna `alembic check` ekle".
- Belge sınırları yazar: `env.py`'de `target_metadata` bütün modelleri almalı (`alembic init` `None` bırakır); autogenerate enum değer değişikliğini, CHECK kısıtını, `server_default`'u ve RLS politikasını görmez.
- nosql'de şema göçü yok; indeks kaydını uygulama açılışta kurar. Kapı denetimi yok.

**Karar 2. nosql statik okuma, var olan yazımdan** (`examples/projects/identity`): yeni bildirim yok.
- **Koleksiyon adı dosya adıdır:** `infra/store/collections/<ad>.py` → `<ad>` (repo'nun `collection = "<ad>"`'ı ve `INDEXES` anahtarı aynı adı taşır). Belge sınıfı modüldeki tek üst düzey sınıftır (Enum ve aynı modülde alan tipi olarak kullanılan gömülü sınıflar hariç); birden çoksa "okunamadı".
- **Sınıf:** dataclass ya da pydantic `BaseModel` (taban/mixin çözümü sql'deki gibi). Yalnız ek açıklamalı alanlar okunur; `ClassVar`, `model_config`, dunder atamalar, varsayılan değer ve `Field(...)` yok sayılır (yalnız `alias="_id"` okunur).
- **Kimlik:** `id` ya da `_id` adlı ya da `alias="_id"` taşıyan alan `id` tipidir (`ObjectId`, `PydanticObjectId`, `str`, `UUID`).
- **Tipler:** `Optional`/`| None` null; `Literal["a", "b"]` ya da proje Enum'u enum, **değerleriyle** (Mongo değeri saklar; sql'deki ad okuması burada yok); `list`, `dict`, gömülü sınıf `json`; başvuru listesi de `json` (data.yaml'da çoklu başvuru yok).
- **Başvuru:** `Annotated[str, Ref("<koleksiyon>")]` (`ObjectId` de olur). `Ref` `collections/__init__.py`'deki etkisiz işarettir (iskelet yazar). Silinince davranışı kodda yoktur: nosql kıyasında `on_delete` karşılaştırılmaz, onay ekranında "(uygulama kuralı)" diye gösterilir; uygulandığını akışın testi gösterir.
- **Tekillik:** `indexes.py` `INDEXES = {"<koleksiyon>": [{"keys": [...], "unique": True}]}`; anahtar `"email"` ya da pymongo biçimi `("email", 1)` (ada indirgenir). `partialFilterExpression` ya da `sparse` taşıyan unique sql unique'ine eşit değildir: okunamadı. Literal değilse okunamadı.
- **Kiracı:** `tenant_id` (IMPLICIT) tekillik gruplarında iki yanda da yok sayılır (sql'de de: kiracı kapsamlı unique planda `email: unique` diye yazılır).
- **Beanie kapsam dışı:** `Document` tabanlı sınıf (`Settings.name`, `Indexed`, `Link`) "okunamadı: beanie belge sınıfı okunmaz" olur; beanie istemci olarak kullanılabilir, kıyas için belge dataclass/pydantic yazılır.
- Okuyucu sql okuyucusunun kayıt biçimini üretir (`module, table, file, fields, unique, partial`): `diff`, `draft --data`, `data-diff`, DM ve faz kapısı nosql'de de çalışır.

**Kapsam dışı:** eşlemeli yerleşim, DynamoDB tek tablo tasarımı, beanie belge sınıfı.

**Testler:** identity örneği ile `data-diff`; Enum değer kıyası; `_id` alias'ı; Ref ve on_delete atlanması; tuple ve partial indeks; beanie "okunamadı"; kiracılı unique (sql ve nosql); `alembic check` uyarısı (alembic.ini varken).

## 3. turdan değişenler

- Kapanış: `phase_complete` görev tabanlı kaldı; data-diff ve FR kapsamı advance/archive içinde, birleştirmeden sonra; düşen kapı fazı `active`'e döndürür, `next` söyler.
- `--scope` kaydı `{scope: {commit, classes}}`; muafiyetin uygulandığı yerler adıyla (`approval_gaps`, close, `plan check`).
- migrate repo ve model modüllerini import çizgesinden birleştirir; alanı olmayan varlık DM kıyasına girmez.
- `pii` görünürlüğü kısıtlı alanları da kapsar; `reads` ve `writes` boş FR hata.
- `approval()` kapsam kaydını onay sayar; kurulumda commit plan onayından önce.

## 2. turdan değişenler

- `rules.used_by` kalktı (FR'lerden hesaplanır).
- RQ yalnız yapısal alanlara dayanır: hesap açma `writes: [user.role=<rol>]`, dış kaynak ihtiyacı `uses: [mail|storage|…]`; serbest metinden çıkarım yok. "Başka özelliğin varlığına yazma" hata değil uyarı.
- `reads` isteğe bağlı olarak geri geldi (okuma görünürlüğü; `pii` okuyan FR'de `scope` zorunlu).
- `file` tipi ve `many` kalktı: çoklu belge kendi varlığı, depo `uses: [storage]`.
- Varlık–modül eşlemesi models/repos/collections kökleriyle; `modules:` diğer adları; migrate'in owns anahtarlarını nasıl taşıdığı yazıldı.
- 8.5 görev–varlık kuralı kalktı (FR → akış `uses` zinciriyle bağlanır).
- Kapanış: data-diff ve FR kapsamı `phase_complete`'te; faz etkin kalır, düzeltme görevi eklenebilir. Kapanış bölümünü `phase_summary` üretir.
- `plan approve --scope` kaydı; kapsam içi görev muafiyeti yalnız onaylanmış risk sınıflarında; gece varsayımlarının takası onayda söylenir.
- Statik okuma ayrıntıları (Optional → null, enum çözme, relationship).
- Geri alınmaz konu bütçe dışı (`status: open`).
- `exit`: önceki fazda doğrulanmış akış sayılır; requirements varken `--exit` reddedilir.
- Kartta yetenek yok; ekran listesi denetlenmeyen düz metin.
- `layout draft --data` 3. dilime.

## 1. turdan değişenler

- `schema.yaml`, `close.md`, `arch/research/`, `shape check`, `shape coverage`, `shape brief`, `plan draft` kaldırıldı; işleri var olan komutlara girdi.
- requirements: `status`, `source`, `reads` kalktı; `scope`, `rules`, `actors` eklendi; durum geçişi `writes: [x.status=y]`.
- data: `states`, `retention`, varlık `delete` ve `phase` kalktı (kararlara ve FR'den türetmeye gitti); `file` tipi; kıyaslanan / beyan ayrımı; varlık → modül eşlemesi.
- `owns` iki modlu değil: migrate ile taşınır.
- Faz kimliği yalnız `P<n>`; kimlikler `FR-0001`.
- Soru bütçesi: 5 tur, 20 soru; ara durak; onay ekranı role göre.
- Kapanış kilitlenmesi: kapsam `plan check`'te onaydan önce; kapı advance ve archive'da ortak.
- Gece plan değişikliği: writer durur, iş kenara.
- Keşifli proje ve Yol B yolu eklendi.
- Sektör karşılaştırması isteğe bağlı, atlanabilir, `inferred` satırlar sayılmaz, en çok 3 karar.
