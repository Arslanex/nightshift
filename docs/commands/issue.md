# `crew issue` komut başvurusu

Bu belge crew'un kendi eksiğini, çelişkisini ya da hatasını crew deposuna (github.com/Arslanex/saas-crew) taşıyan `crew issue` komutlarını anlatır. Akışı kullanan herkes ve gönderilecek metni onaylayan kullanıcı okumalı. Diğer komutlar [crew.md](crew.md)'de; slash karşılığı [slash.md](slash.md#crewissue).

## Genel bilgiler

Akış her zaman aynıdır: **taslak yaz → kullanıcıya göster → kullanıcı "evet" derse gönder**. Hiçbir şey kullanıcıya gösterilmeden gitmez. Taslaklar `.claude/crew/issues/I-xxxx.json` dosyalarında durur.

Türler: `hata`, `çelişki`, `eksik`, `öneri`. `hata` ve `çelişki` GitHub'da `bug`, `eksik` ve `öneri` `enhancement` etiketi alır.

**Temizleyici (scrubber).** Taslak metni kaydedilirken proje bilgisi ayıklanır: proje yolları ve adları, ev klasörü, e-postalar, sırlar, IP'ler, adresler, makine adları ve crew sözlüğünde olmayan kod adları. Yerlerine `<proje dosyası (.py)>`, `<ad>`, `<e-posta>` gibi yer tutucular konur. `show` neyin çıkarıldığını sayarak gösterir. Yine de metne proje kodu yapıştırma.

**Tekrar birleştirme.** Aynı türde bir açık taslakla başlık sözcük örtüşmesi %60 ve üstündeyse, ya da aynı `--where` ile %30 ve üstündeyse yeni taslak açılmaz; `benzer açık taslağa eklendi (N. kez)` yazılır ve taslağın "gösterildi" işareti sıfırlanır (kullanıcı yeniden görmeli).

**Güvenlik.** Ana oturum crew deposuna `gh issue` ile doğrudan yazamaz; guard engeller, yol yalnız `crew issue send`'dir. Ajanlar yalnız `draft` ve `list` çalıştırır. Hatalar `crew issue: <mesaj>` biçimindedir ve 1 ile çıkar; argparse hataları (eksik `--kind`/`--title`, bilinmeyen bayrak) 2 ile çıkar.

## Komutlar

### crew issue draft

**Ne yapar.** Taslak yazar. Gönderilmez.

**Kim çalıştırır.** Herkes (ajanlar dahil).

**Söz dizimi.**

```bash
crew issue draft --kind <hata|çelişki|eksik|öneri> --title "<başlık>" (--body "<metin>" | --body-file <dosya>) [--where "<yer>"] [--by <ad>]
```

`--where` sorunun geçtiği yer (komut, belge, aşama); `--by` kimin gördüğü (varsayılan her zaman `ana oturum`).

**Örnek.**

```text
$ crew issue draft --kind eksik --title "Yazar kapı komutunu kendi worktree'sinde çalıştıramıyor" --body "crew gate yalnız tester için yazılmış; writer test komutunu elle koşmak zorunda kalıyor." --where "crew gate"
I-0001 taslak yazıldı (gönderilmedi). Kullanıcıya göstermek için: crew issue show I-0001

$ crew issue draft --kind yanlis --title x --body y
crew issue: tür: hata | çelişki | eksik | öneri

$ crew issue draft --kind eksik --title "Yazar kapı komutunu worktree'sinde çalıştıramıyor" --body "ikinci gözlem" --where "crew gate"
I-0001 benzer açık taslağa eklendi (2. kez; gönderilmedi). Göstermek için: crew issue show I-0001
```

**Çıkış kodları.** 0 · 1 geçersiz tür ya da boş başlık/gövde · 2 `--kind` ya da `--title` verilmedi (argparse).

### crew issue show

**Ne yapar.** Taslağı, gidecek hâliyle gösterir: hedef depo, hesap (`gh` ile), etiket, başlık, temizlenmiş metin, temizleyicinin çıkardıkları ve benzer açık issue'lar. Gösterilen metnin özetini kaydeder; `send` yalnız bu özetle aynı metni gönderir. `--offline` ağa ve `gh`'ye bakmaz (hesap `?`, benzer issue aranmaz).

**Kim çalıştırır.** Ana oturum ya da insan; çıktı kullanıcıya aynen gösterilir.

**Söz dizimi.**

```bash
crew issue show <I-0001> [--offline]
```

**Örnek.**

```text
$ crew issue show I-0001 --offline
── I-0001 · gideceği yer: github.com/Arslanex/saas-crew (herkese açık) · hesap: ? · etiket: enhancement
Başlık: Yazar kapı komutunu kendi worktree'sinde çalıştıramıyor

**Tür:** eksik (crew'un kuralı ya da yapısı istenen işi yapmaya izin vermiyor)
**crew sürümü:** 1.0.0
**Nerede:** crew gate

crew gate yalnız tester için yazılmış; writer test komutunu elle koşmak zorunda kalıyor.

**Tekrar (ana oturum, crew 1.0.0): Yazar kapı komutunu worktree'sinde çalıştıramıyor**
ikinci gözlem

---
_Bu kayıt bir crew ajanı tarafından yazıldı ve kullanıcının onayıyla gönderildi. Projeye ait yollar, adlar ve kod adları otomatik temizlendi._


Kullanıcı onaylarsa: crew issue send I-0001
```

Temizleyici bir şey çıkardıysa `Temizleyicinin çıkardıkları: ...` satırı metnin altına eklenir.

**Çıkış kodları.** 0 · 1 taslak yok.

### crew issue send

**Ne yapar.** Kullanıcı gösterilen metni onayladıysa issue'yu gönderir (`gh issue create`). `--comment N` açık bir benzer issue'ya yeni issue yerine yorum olarak ekler. Taslak gösterilmediyse ya da gösterildikten sonra değiştiyse reddeder. Zaman aşımında sonuç `belirsiz` işaretlenir (gönderilmiş olabilir; tekrar göndermeden önce depoya bak).

**Kim çalıştırır.** Ana oturum, **yalnız kullanıcı "evet" dedikten sonra**. Ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
crew issue send <I-0001> [--comment <N>]
```

**Çıkış kodları.** 0 gönderildi · 1 gösterilmedi/değişti, taslak yok, `gh` yok ya da gönderim başarısız. Başarılı çıktı `I-0001 gönderildi: <issue adresi>` biçimindedir. Bırakılmış taslak gönderilmez: `I-0001 bırakıldı (<neden>); gönderilmez. Yeniden açmak için taslağı yeniden yaz` (çıkış 1). Zaten gönderilmiş taslak (`zaten gönderildi`) ve temizlenmemiş içerik de 1 ile reddedilir.

### crew issue list

**Ne yapar.** Taslakları ve durumlarını listeler (`taslak: kullanıcıya sorulmadı`, gönderildi, bırakıldı; tekrar sayısı `· 2 kez`). `--pending` yalnız gönderilmemiş olanları. Hiç kayıt yoksa `kayıt yok` der (`--pending` ile `taslak yok`). Bırakılmış taslak `--pending` listesinde görünmez.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew issue list [--pending]
```

**Örnek.**

```text
$ crew issue list
I-0001  [eksik]  Yazar kapı komutunu kendi worktree'sinde çalıştıramıyor  · ana oturum · crew 1.0.0 · 2 kez · taslak: gösterildi
```

**Çıkış kodları.** 0.

### crew issue drop

**Ne yapar.** Taslağı bırakır; gönderilmeyecek.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew issue drop <I-0001> [--why "<neden>"]
```

**Örnek.**

```text
$ crew issue drop I-0001
I-0001 bırakıldı (gönderilmeyecek)
```

**Çıkış kodları.** 0 (bırakılmış taslağı yeniden bırakmak da 0) · 1 taslak yok ya da gönderilmiş (`gönderilmiş; bırakılamaz`). **İlgili.** [/crew:issue](slash.md#crewissue), [../safety.md](../safety.md).
