# Slash komutları

Bu belge crew eklentisinin Claude Code içinde yazdığın yedi slash komutunu anlatır: `/crew:start`, `/crew:shape`, `/crew:discover`, `/crew:describe`, `/crew:health`, `/crew:work` ve `/crew:issue`. Her komut için ne zaman kullanılacağı, ne sorduğu, ne ürettiği, hangi ajanları çağırdığı ve nerede durup sana sorduğu yazılıdır. Komutları kullanan herkes okumalı. Terminal komutları (`crew open`, `crew layout ...`) [crew.md](crew.md)'dedir; ajanların kim olduğu [../agents.md](../agents.md)'de.

Genel bilgiler:

- Bu komutları sen yazarsın; Claude kendiliğinden çağırmaz (`/crew:issue` hariç, o kendi koşulunda öneri yapabilir ama yine de sana sorar).
- Her komut kendi becerisini (`skills/<ad>/SKILL.md`) yükler ve orada yazan adımları izler.
- Alt ajanları (writer, tester, reviewer, deployer, outsider) yalnız `/crew:start` ve `/crew:shape` çağırır. Diğer komutlar ana oturumda çalışır.
- `/crew:issue` dışındaki her beceri sonunda "crew'un kendi engeli" bölümü taşır: crew'un kuralı işi yapmaya izin vermezse `/crew:issue` akışına yönlendirir.

## /crew:start

**Ne zaman.** İstediğin işi yazdırmak için. Kodlama ve değişiklik işlerinin ana girişi.

**Söz dizimi.**

```text
/crew:start <istek> [--plan]
```

`--plan` hiçbir şey yazmadan yalnız planı gösterip durur.

**Ne yapar.**

1. İsteğin şekli yeterli mi bakar: belirsizse `/crew:shape` önerir.
2. Önce `crew layout anchor` ile projeyi tanır, `crew area` ile dosyaların alanını ve risk sınıfını bulur. Alanlar ayrışıyorsa işi alt işlere böler.
3. Dalı belirler (ana dal mı, ayrı dal mı) ve gerekirse sana sorar.
4. `crew open` ile işi açar, writer ajanını çağırır, `crew beat` ile sinyal verir.
5. Writer bitirince tester ajanını çağırır; sınıf istiyorsa reviewer ajanını da.
6. Reviewer "düzeltilmeli" derse `crew round` ile turu açıp writer'a geri verir; sınır `max_rounds` (varsayılan 2).
7. Onay isteyen işte `crew approve` için senden söz bekler.
8. `crew close <W-xxxx>` ile kapatır. Plansız işte birleştirme, push ve PR senin kararındır; komut kendiliğinden birleştirmez.

**Plan varsa** (`.claude/plan/index.yaml`) komut döngüye girer ve onaylı planda işler `crew close <W-xxxx> --merge --remove-worktree` ile yerelde birleştirilip kapatılır: `crew next` ile aynı anda başlatılabilir görevleri bulur, `crew take` ile işe çevirir, kesik ya da bekleyen işleri `crew claim` ile devralır, biten fazı `crew plan advance` ile geçer ve sonunda `crew digest` ile sabah raporunu verir. Onaylı planda sormadan sonuna kadar yürür; ayrıntı [../workflows/overnight.md](../workflows/overnight.md).

**Ürettiği.** İş kayıtları, `crew/W-xxxx` dalları, commit'ler; onaylı plan döngüsünde yerelde birleşmiş değişiklikler (push yok) ve sabah raporu. Plansız işte dal birleştirilmez; birleştirme, push ve PR senin kararındır.

**Çağırdığı ajanlar.** writer, tester, reviewer, deployer (dağıtım dosyaları için).

**Nerede durup sorar.** Belirsiz istek; dal kararı; reviewer tur sınırı aşıldığında (`crew round` çıkış 3); `crew block` ile gelen her soru (soruyu aynen iletir); insan onayı gereken işte onay; planda onaysız faz ya da öneri; `crew cancel` hiç çalıştırılmaz.

**İlgili.** [../workflows/new-feature.md](../workflows/new-feature.md), [crew.md](crew.md#bir-işin-yaşam-döngüsü).

## /crew:shape

**Ne zaman.** Kod yazmadan önce: yeni ürün tasarlarken ya da var olan projeye özellik eklerken.

**Söz dizimi.**

```text
/crew:shape <istek>
```

**Ne yapar.** Önce hangi yol olduğunu belirler:

- **Yol A, yeni ürün:** ürünü tanımlar, katman ve envanteri çıkarır, dağıtım senaryosunu sorar (`single`: tek sunucu; `local-prod`: kendi makinede çalışır, sunucuda docker; `staged`: hazırlık ve üretim).
- **Yol B, var olan ürüne değişiklik:** değişikliği özelliklere böler.
- **Bağlama:** keşifle gelen projede bir kez, projenin ürün özetini yazar.
- **Özellik tasarımı:** sırası gelen her özellik için akışları ve kararları çıkarır.

Soru kuralları: her soru bir karardır, 2 ila 4 seçenek ve önerilen seçenek taşır; turda en çok dört soru, en çok dört tur. İşi fazlara böler (faz kuralları beceride).

**Ürettiği.** `arch/product.md` (ürün özeti), `arch/decisions.yaml` (kararlar), akış dosyaları, fazlı plan (`crew plan phase/add`) ve `deploy:` bloğu (senaryo seçildiyse). Onayından sonra gerekiyorsa iskeleti ve kayıtları kurar: `crew layout init`, `crew layout ownership --write`, `crew plan init`.

**Çağırdığı ajanlar.** `crew:outsider`: yalnız tek bir belgeyi okuyup varsayım, belirsizlik ve çelişki listeleyen taze göz.

**Nerede durup sorar.** Her karar sorusunda; sonunda planın onayında (`crew plan approve` ancak senin sözünle). Onaydan sonra `crew layout init`, `crew layout ownership --write` ve `crew plan init` komutlarını çalıştırır.

**İlgili.** [../workflows/new-project.md](../workflows/new-project.md), [plan.md](plan.md).

## /crew:discover

**Ne zaman.** Kodu olan ama `arch/` klasörü olmayan projeyi crew'a bağlarken, bir kez.

**Söz dizimi.**

```text
/crew:discover
```

**Ne yapar.** Ön koşulları denetler, `crew discover run` ile keşfi koşar, sonucu düz dille anlatır, `crew discover questions` ile açık soruları listeler ve `AskUserQuestion` ile sana sorar (en çok dördü bir arada, önerisi başta, "ortak" her zaman seçenek). Cevapları `crew discover answer` ile yazar, yeniden koşar, yazılacak `arch/` dosyalarını söyleyip onayını alır, sonra `finalize` ile haritayı yazar ve yazılanı doğrular. Kod değiştirmez, commit etmez.

**Ürettiği.** `arch/` dosyaları ve `.claude/ownership.yaml`.

**Çağırdığı ajanlar.** Yok.

**Nerede durup sorar.** Her açık soruda; `finalize` yazmadan önce onayda; sonuç özetinden sonra commit kararı sana kalır.

**İlgili.** [discover.md](discover.md), [../workflows/existing-project.md](../workflows/existing-project.md).

## /crew:describe

**Ne zaman.** Bir özelliğin akışlarına insan dilinde açıklama yazdırmak için.

**Söz dizimi.**

```text
/crew:describe <özellik>
```

**Ne yapar.** Her akışa tek cümlelik özet, her adıma ne yaptığını söyleyen cümle yazar (`summary` ve `do` alanları). Davranışa dokunmaz. `crew layout flow-diff` ile değişikliğin yalnız açıklama olduğunu doğrular.

**Ürettiği.** `arch/flows/<özellik>/` dosyalarında açıklama alanları.

**Çağırdığı ajanlar.** Yok.

**Nerede durup sorar.** Başlarken `git status --short arch/flows` boş değilse durur ve hangi dosyaların değiştiğini söyler (commit'lenmemiş değişiklik kendi değişikliğinden ayrılamaz). Doğrulamada `niyet değişti` ya da `adımlar koda eşitlendi` görürse kendi değişikliğini düzeltip `flow-diff`'i yeniden koşar; geçmeden sonraki dosyaya geçmez.

**İlgili.** [crew layout flow-diff](layout.md#crew-layout-flow-diff).

## /crew:health

**Ne zaman.** Var olan özelliklerin sağlığını gözden geçirmek için: her akış tam mı, testler geçiyor mu, davranış doğru mu.

**Söz dizimi.**

```text
/crew:health [özellik]
```

**Ne yapar.** `crew layout audit`, `verify` ve `reviews` çıktılarını okur, özetler. "Bu akış doğru mu?" diye toptan sormaz; senaryodan yalnız ürün kararı olan dalları `AskUserQuestion` ile sorar. Cevabını `crew layout review <akış> --state ... --note ...` ile kaydeder.

**Ürettiği.** `arch/reviews.yaml` kayıtları; gerekirse düzeltme önerileri.

**Çağırdığı ajanlar.** Yok.

**Nerede durup sorar.** Her ürün kararında; kod değişikliği gerekirse `/crew:start` önerir.

**İlgili.** [layout.md](layout.md), [../workflows/health.md](../workflows/health.md).

## /crew:work

**Ne zaman.** Açık işleri, kilitleri, engelleri ve bekleyen onayları görmek için.

**Söz dizimi.**

```text
/crew:work
```

**Ne yapar.** `crew status` çalıştırır ve sonucu özetler: açık iş, engel ve soruları, kesik işler, onay bekleyenler. Bekleyen onay varsa sana `onay W-xxxx` ya da `ret W-xxxx <neden>` yazmanı söyler; sen yazınca beceri `crew approve` ya da `crew reject` komutunu senin sözünle çalıştırır.

**Kurallar.** `crew approve` ve `crew reject` yalnız senin bu oturumdaki sözünle çalışır. `crew cancel` yalnız insandır; beceri çalıştırmaz.

**Çağırdığı ajanlar.** Yok. **İlgili.** [crew status](crew.md#crew-status), [crew approve](crew.md#crew-approve).

## /crew:issue

**Ne zaman.** crew'un kendi kuralı, yapısı ya da aracı verdiğin işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa. Claude bunu fark edince "bunu crew deposunda issue olarak açayım mı?" diye sorar.

**Söz dizimi.**

```text
/crew:issue [ne oldu, kısaca]
```

**Ne yapar.** Sırayla: `crew issue draft` ile taslak yazar, `crew issue show` ile sana gösterir, `AskUserQuestion` ile tek soru sorar, evet derse `crew issue send` ile gönderir. Taslağa proje bilgisi girmez (temizleyici ayıklar). Aynı sorun tekrar görülürse yeni taslak açmaz, öncekine ekler.

**Ürettiği.** `.claude/crew/issues/` taslakları; onayla crew deposunda bir issue.

**Çağırdığı ajanlar.** Yok. **Nerede durup sorar.** Gönderimden önce her zaman; "hayır" derse `crew issue drop`.

**İlgili.** [issue.md](issue.md), [../safety.md](../safety.md).
