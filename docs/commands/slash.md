# Slash komutları

Bu belge nightshift eklentisinin Claude Code içinde yazdığın yedi slash komutunu anlatır: `/nightshift:start`, `/nightshift:shape`, `/nightshift:discover`, `/nightshift:describe`, `/nightshift:health`, `/nightshift:work` ve `/nightshift:issue`. Her komut için ne zaman kullanılacağı, ne sorduğu, ne ürettiği, hangi ajanları çağırdığı ve nerede durup sana sorduğu yazılıdır. Komutları kullanan herkes okumalı. Terminal komutları (`nightshift open`, `nightshift layout ...`) [nightshift.md](nightshift.md)'dedir; ajanların kim olduğu [../architecture/agents.md](../architecture/agents.md)'de.

Genel bilgiler:

- Bu komutları sen yazarsın; Claude kendiliğinden çağırmaz (`/nightshift:issue` hariç, o kendi koşulunda öneri yapabilir ama yine de sana sorar).
- Her komut kendi becerisini (`skills/<ad>/SKILL.md`) yükler ve orada yazan adımları izler.
- Alt ajanları (writer, tester, reviewer, deployer, outsider, scout) yalnız `/nightshift:start` ve `/nightshift:shape` çağırır. Diğer komutlar ana oturumda çalışır.
- `/nightshift:issue` dışındaki her beceri sonunda "nightshift'in kendi engeli" bölümü taşır: nightshift'in kuralı işi yapmaya izin vermezse `/nightshift:issue` akışına yönlendirir.

## /nightshift:start

**Ne zaman.** İstediğin işi yazdırmak için. Kodlama ve değişiklik işlerinin ana girişi.

**Söz dizimi.**

```text
/nightshift:start <istek> [--plan]
```

`--plan` hiçbir şey yazmadan yalnız planı gösterip durur.

**Ne yapar.**

1. İsteğin şekli yeterli mi bakar: belirsizse `/nightshift:shape` önerir.
2. Önce `nightshift layout anchor` ile projeyi tanır, `nightshift area` ile dosyaların alanını ve risk sınıfını bulur. Alanlar ayrışıyorsa işi alt işlere böler.
3. Dalı belirler (ana dal mı, ayrı dal mı) ve gerekirse sana sorar.
4. `nightshift open` ile işi açar, writer ajanını çağırır, `nightshift beat` ile sinyal verir.
5. Writer bitirince tester ajanını çağırır; sınıf istiyorsa reviewer ajanını da.
6. Reviewer "düzeltilmeli" derse `nightshift round` ile turu açıp writer'a geri verir; sınır `max_rounds` (varsayılan 2).
7. Onay isteyen işte `nightshift approve` için senden söz bekler.
8. `nightshift close <W-xxxx>` ile kapatır. Plansız işte birleştirme, push ve PR senin kararındır; komut kendiliğinden birleştirmez.

**Plan varsa** (`.claude/plan/index.yaml`) komut döngüye girer ve onaylı planda işler `nightshift close <W-xxxx> --merge --remove-worktree` ile yerelde birleştirilip kapatılır: `nightshift next` ile aynı anda başlatılabilir görevleri bulur, `nightshift take` ile işe çevirir, kesik ya da bekleyen işleri `nightshift claim` ile devralır, biten fazı `nightshift plan advance` ile geçer ve sonunda `nightshift digest` ile sabah raporunu verir. Onaylı planda sormadan sonuna kadar yürür; ayrıntı [../execution/overnight.md](../execution/overnight.md).

**Ürettiği.** İş kayıtları, `nightshift/W-xxxx` dalları, commit'ler; onaylı plan döngüsünde yerelde birleşmiş değişiklikler (push yok) ve sabah raporu. Plansız işte dal birleştirilmez; birleştirme, push ve PR senin kararındır.

**Çağırdığı ajanlar.** writer, tester, reviewer, deployer (dağıtım dosyaları için).

**Nerede durup sorar.** Belirsiz istek; dal kararı; reviewer tur sınırı aşıldığında (`nightshift round` çıkış 3); `nightshift block` ile gelen her soru (soruyu aynen iletir); insan onayı gereken işte onay; planda onaysız faz ya da öneri; `nightshift cancel` hiç çalıştırılmaz.

**İlgili.** [../execution/feature-implementation.md](../execution/feature-implementation.md), [nightshift.md](nightshift.md#bir-işin-yaşam-döngüsü).

## /nightshift:shape

**Ne zaman.** Kod yazmadan önce: yeni ürün tasarlarken ya da var olan projeye özellik eklerken.

**Söz dizimi.**

```text
/nightshift:shape <istek>
```

**Ne yapar.** Önce hangi yol olduğunu belirler:

- **Yol A, yeni ürün:** ürünü tanımlar, yetenekleri gereksinim satırlarına (`arch/requirements.yaml`) ve veriyi planlı modele (`arch/data.yaml`) çevirir, onayı rol rol gösterir (`nightshift layout reqs`), katman ve envanteri çıkarır, dağıtım senaryosunu sorar (`single`: tek sunucu; `local-prod`: kendi makinede çalışır, sunucuda docker; `staged`: hazırlık ve üretim).
- **Yol B, var olan ürüne değişiklik:** değişikliği özelliklere böler.
- **Bağlama:** keşifle gelen projede bir kez, projenin ürün özetini yazar.
- **Faz hazırlığı ve özellik tasarımı:** her faz başında o fazın özellikleri için davranış turu, akışlar (`satisfies` ile), `nightshift plan slice` ile görevler, `nightshift plan preview`; kapsam onaylı fazda gece de yapılabilir.

Soru kuralları: her soru bir karardır, 2 ila 4 seçenek ve önerilen seçenek taşır; turda en çok dört soru; yeni üründe en çok 5 tur ve toplam 20 soru (geri alınmaz konu bütçe dolunca açık karar olarak kalır). İşi fazlara böler (faz kuralları beceride).

**Ürettiği.** `arch/product.md` (ürün özeti), `arch/decisions.yaml` (kararlar), akış dosyaları, fazlı plan (`nightshift plan phase`, FR'li özellikte `nightshift plan slice`, dilimin açmadığı işte `nightshift plan add`) ve `deploy:` bloğu (senaryo seçildiyse). Onayından sonra gerekiyorsa iskeleti ve kayıtları kurar: `nightshift layout init` (sahiplik taslağı da gelir), `nightshift layout ownership --refresh`, `nightshift plan init`.

**Çağırdığı ajanlar.** `nightshift:outsider`: yalnız tek bir belgeyi okuyup varsayım, belirsizlik ve çelişki listeleyen taze göz.

**Nerede durup sorar.** Her karar sorusunda; sonunda planın onayında (`nightshift plan approve` ancak senin sözünle). Onaydan sonra `nightshift layout init`, `nightshift layout ownership --refresh` ve `nightshift plan init` komutlarını çalıştırır.

**İlgili.** [../planning/new-project.md](../planning/new-project.md), [plan.md](plan.md).

## /nightshift:discover

**Ne zaman.** Kodu olan ama `arch/` klasörü olmayan projeyi nightshift'e bağlarken, bir kez.

**Söz dizimi.**

```text
/nightshift:discover
```

**Ne yapar.** Ön koşulları denetler, `nightshift discover run` ile keşfi koşar, sonucu düz dille anlatır, `nightshift discover questions` ile açık soruları listeler ve `AskUserQuestion` ile sana sorar (en çok dördü bir arada, önerisi başta, "ortak" her zaman seçenek). Cevapları `nightshift discover answer` ile yazar, yeniden koşar, yazılacak `arch/` dosyalarını söyleyip onayını alır, sonra `finalize` ile haritayı yazar ve yazılanı doğrular. Kod değiştirmez, commit etmez.

**Ürettiği.** `arch/` dosyaları ve `.claude/ownership.yaml`.

**Çağırdığı ajanlar.** Yok.

**Nerede durup sorar.** Her açık soruda; `finalize` yazmadan önce onayda; sonuç özetinden sonra commit kararı sana kalır.

**İlgili.** [discover.md](discover.md), [../planning/existing-project.md](../planning/existing-project.md).

## /nightshift:describe

**Ne zaman.** Bir özelliğin akışlarına insan dilinde açıklama yazdırmak için.

**Söz dizimi.**

```text
/nightshift:describe <özellik>
```

**Ne yapar.** Her akışa tek cümlelik özet, her adıma ne yaptığını söyleyen cümle yazar (`summary` ve `do` alanları). Davranışa dokunmaz. `nightshift layout flow-diff` ile değişikliğin yalnız açıklama olduğunu doğrular.

**Ürettiği.** `arch/flows/<özellik>/` dosyalarında açıklama alanları.

**Çağırdığı ajanlar.** Yok.

**Nerede durup sorar.** Başlarken `git status --short arch/flows` boş değilse durur ve hangi dosyaların değiştiğini söyler (commit'lenmemiş değişiklik kendi değişikliğinden ayrılamaz). Doğrulamada `niyet değişti` ya da `adımlar koda eşitlendi` görürse kendi değişikliğini düzeltip `flow-diff`'i yeniden koşar; geçmeden sonraki dosyaya geçmez.

**İlgili.** [nightshift layout flow-diff](layout.md#nightshift-layout-flow-diff).

## /nightshift:health

**Ne zaman.** Var olan özelliklerin sağlığını gözden geçirmek için: her akış tam mı, testler geçiyor mu, davranış doğru mu.

**Söz dizimi.**

```text
/nightshift:health [özellik]
```

**Ne yapar.** `nightshift layout audit`, `verify` ve `reviews` çıktılarını okur, özetler. "Bu akış doğru mu?" diye toptan sormaz; senaryodan yalnız ürün kararı olan dalları `AskUserQuestion` ile sorar. Cevabını `nightshift layout review <akış> --state ... --note ...` ile kaydeder.

**Ürettiği.** `arch/reviews.yaml` kayıtları; gerekirse düzeltme önerileri.

**Çağırdığı ajanlar.** Yok.

**Nerede durup sorar.** Her ürün kararında; kod değişikliği gerekirse `/nightshift:start` önerir.

**İlgili.** [layout.md](layout.md), [../execution/health.md](../execution/health.md).

## /nightshift:work

**Ne zaman.** Açık işleri, kilitleri, engelleri ve bekleyen onayları görmek için.

**Söz dizimi.**

```text
/nightshift:work
```

**Ne yapar.** `nightshift status` çalıştırır ve sonucu özetler: açık iş, engel ve soruları, kesik işler, onay bekleyenler. Bekleyen onay varsa sana `onay W-xxxx` ya da `ret W-xxxx <neden>` yazmanı söyler; sen yazınca beceri `nightshift approve` ya da `nightshift reject` komutunu senin sözünle çalıştırır.

**Kurallar.** `nightshift approve` ve `nightshift reject` yalnız senin bu oturumdaki sözünle çalışır. `nightshift cancel` yalnız insandır; beceri çalıştırmaz.

**Çağırdığı ajanlar.** Yok. **İlgili.** [nightshift status](nightshift.md#nightshift-status), [nightshift approve](nightshift.md#nightshift-approve).

## /nightshift:issue

**Ne zaman.** nightshift'in kendi kuralı, yapısı ya da aracı verdiğin işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa. Claude bunu fark edince "bunu nightshift deposunda issue olarak açayım mı?" diye sorar.

**Söz dizimi.**

```text
/nightshift:issue [ne oldu, kısaca]
```

**Ne yapar.** Sırayla: `nightshift issue draft` ile taslak yazar, `nightshift issue show` ile sana gösterir, `AskUserQuestion` ile tek soru sorar, evet derse `nightshift issue send` ile gönderir. Taslağa proje bilgisi girmez (temizleyici ayıklar). Aynı sorun tekrar görülürse yeni taslak açmaz, öncekine ekler.

**Ürettiği.** `.claude/nightshift/issues/` taslakları; onayla nightshift deposunda bir issue.

**Çağırdığı ajanlar.** Yok. **Nerede durup sorar.** Gönderimden önce her zaman; "hayır" derse `nightshift issue drop`.

**İlgili.** [issue.md](issue.md), [../architecture/safety.md](../architecture/safety.md).
