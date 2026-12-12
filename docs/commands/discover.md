# `nightshift discover` komut başvurusu

Bu belge kodu olan ama `arch/` klasörü olmayan bir projeyi nightshift'e bağlayan keşif komutlarını anlatır. Var olan projeyi bağlayacak geliştirici ve keşfi yürüten ana oturum okumalı. Adım adım akış: [../planning/existing-project.md](../planning/existing-project.md). Diğer komutlar [nightshift.md](nightshift.md)'de.

## Genel bilgiler

Keşif **LLM çağırmaz**. Betik kodu tarar, aşama aşama bir envanter çıkarır ve tek başına karar veremediği yerleri açık **soru** olarak bırakır. Soruları sen (ya da ana oturum, senin cevabınla) cevaplarsın; sonra keşif yeniden koşar (önbellekli, birkaç saniye) ve `finalize` `arch/` dosyalarını yazar.

Aşamalar: S0 kök, S1 envanter, S2 graf, S3 rol, S4 grup, S5 mimari, S6 eşleme. Ara dosyalar geçici `.claude/discover/` klasöründedir; `finalize` bunu siler (`--keep` korur).

`finalize` şunları yazar: `arch/architecture.yaml`, `arch/flows/`, `arch/decisions.yaml` (yeni cevaplar listeye eklenir, keşfin kendi önceki aynı konulu satırı yenilenir; öteki satırlara, elle yazılmış ve yerine geçmiş kararlar dahil, dokunulmaz; tek satırlık dolu liste önce satırlara açılmalıdır), `arch/baseline.json`, türetilmiş dosyalar (`entries.yaml`, `auth.yaml`, `tests.yaml`, `runtime.yaml`, `packages/`) ve yoksa `.claude/ownership.yaml`.

Guard'a göre ajanlar yalnız `(boş)`, `questions`, `group` ve `files` komutlarını çalıştırır; geri kalanı ana oturum ve insanındır. Hatalar `discover: <mesaj>` biçimindedir.

Soru satırı biçimi:

```text
Q1 app/models.py [model] → orders / - — orders: tablo: orders
```

Sırayla: soru kimliği, dosya, rol, seçenekler (`/` ile ayrılır), gerekçe. `-` seçeneği "ortak/paylaşılan" demektir ve geçerlidir.

## Komutlar

### nightshift discover

**Ne yapar.** Durum özeti: aşama kontrol listesi (`S0 ✓ roots.json` ...), soru sayısı, cevapların son koşudan yeni olup olmadığı. Başlamadıysa bunu söyler.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift discover
```

**Örnek.**

```text
$ nightshift discover
discover: başlamadı (nightshift discover run)
```

Koştuktan sonra satırlar `sorular: 2, açık 1` ve cevaplar son koşudan yeniyse `bayat: cevaplar son koşudan yeni; nightshift discover run` olur. **Çıkış kodları.** 0.

### nightshift discover run

**Ne yapar.** Aşamaları koşar (varsayılan S0'dan S6'ya). `<aşama>` verilirse o aşamaya kadar; `--only` yalnız o aşamayı koşar. Birden çok kaynak kökü adayı varsa S0'da durur ve `nightshift discover root` ister.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift discover run [<S0..S6>] [--only]
```

Her aşama bir özet satırı yazar. **Çıkış kodları.** 0 (kök seçilemediğinde de: çıktıda `S0 kök seçilemedi: adaylar ...; birini seç: nightshift discover root <yol>, sonra nightshift discover run` satırı çıkar ve koşu orada durur) · 1 önceki aşama eksik.

### nightshift discover root

**Ne yapar.** S0 birden çok aday bulduğunda kaynak kökünü seçer. Aday olmayan yol ya da backend olmayan kök reddedilir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift discover root <yol>
```

**Çıkış kodları.** 0 · 2 aday değil ya da backend değil.

### nightshift discover questions

**Ne yapar.** Açık soruları satır başına bir olarak listeler.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift discover questions
```

**Örnek.**

```text
$ nightshift discover questions
Q1 app/models.py [model] → orders / - — orders: tablo: orders
Q2 table:invoices [model] → billing / orders / - — billing: kullanıyor · orders: kullanıyor
```

**Çıkış kodları.** 0 · 1 önceki aşama (`questions.json`) yok.

### nightshift discover answer

**Ne yapar.** Soruyu cevaplar. Cevap seçeneklerden biri olmalıdır; `--why` zorunludur ve kayda gider (kullanıcının sözü).

**Kim çalıştırır.** Ana oturum ya da insan; seçimi kullanıcı yapar.

**Söz dizimi.**

```bash
nightshift discover answer <Q1> <seçenek> --why "<neden>"
```

**Örnek.**

```text
$ nightshift discover answer Q2 - --why "fatura ortak kullanılıyor"
Q2 → -; cevaplar bitince yeniden koş: nightshift discover run (önbellekli, birkaç saniye)
```

**Çıkış kodları.** 0 · 2 geçersiz soru ya da seçenek.

### nightshift discover group

**Ne yapar.** Bir alan (grup) kartı yazar: gruba giren dosyalar, rolleri, bağımlılıklar.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift discover group <ad>
```

**Çıkış kodları.** 0 · 1 alan yok ya da önceki aşama eksik. Alan hatası standart çıktıya, `discover:` öneki olmadan yazılır: `alan yok: <ad>; alanlar: ...`.

### nightshift discover files

**Ne yapar.** Dosya notlarını süzgeçle listeler.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift discover files [--role <rol>] [--domain <alan>] [--limit <n>]
```

`--limit` varsayılanı 40. **Örnek:** `nightshift discover files --role entry-http --limit 5`. **Çıkış kodları.** 0 · 1 önceki aşama eksik.

### nightshift discover report

**Ne yapar.** İnsan için markdown rapor klasörü yazar (`.claude/discover/rapor`, `--out` ile başka yer). Çıktı dosya sayısını söyler.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift discover report [--out <klasör>]
```

**Örnek.**

```text
$ nightshift discover report
rapor: <proje>/.claude/discover/rapor (10 dosya)
```

**Çıkış kodları.** 0.

### nightshift discover finalize

**Ne yapar.** `arch/` dosyalarını ve yoksa `.claude/ownership.yaml`'ı yazar, geçici klasörü siler. Reddeder: açık soru varsa, cevaplar son koşudan yeniyse ya da `arch/architecture.yaml` zaten varsa. Başarılı olunca yazılan dosyaları, karar sayısını, akışları, taban ve risk alanlarını sayar ve "gözden geçir" der; sonuçları kullanıcıya göstermeden commit etme.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift discover finalize [--keep]
```

**Örnek.**

```text
$ nightshift discover finalize
discover: açık soru var: Q1
```

**Çıkış kodları.** 0 · 1 reddedildi.

### nightshift discover clean

**Ne yapar.** Geçici `.claude/discover/` klasörünü siler.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift discover clean
```

**Örnek.**

```text
$ nightshift discover clean
geçici keşif klasörü silindi
```

**Çıkış kodları.** 0. **İlgili.** [/nightshift:discover](slash.md#nightshiftdiscover).
