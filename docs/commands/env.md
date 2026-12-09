# `crew env` komut başvurusu

Bu belge `.env` dosyalarını **değer göstermeden** okuyan ve değiştiren `crew env` komutlarını anlatır. Uygulamanın ortam değişkenlerini yöneten geliştirici ve ajanların sırlara nasıl dokunduğunu merak eden herkes okuyabilir. Diğer komutlar [crew.md](crew.md)'de; güvenlik gerekçesi [../safety.md](../safety.md)'de.

## Genel bilgiler

Ajanlar `.env` dosyasını doğrudan okuyamaz (guard engeller). Bunun yerine `crew env` anahtar adlarını ve dolu/boş bilgisini verir; **değer hiçbir çıktıya girmez**.

- `.env` dosyaları proje kökünde ve bir alt klasör düzeyinde aranır. `--file` ana proje köküne göre çözülür (iş worktree'sinden bile).
- Örnek dosya: `.env.example`, `.env.sample`, `.env.template` ya da `.env.dist`.
- Alt komut yazılmazsa ya da ilk argüman `-` ile başlıyorsa `keys` çalışır.
- Hata çıkış kodu 2'dir; mesaj `crew env: ...` biçimindedir.
- Rol izni: `keys` ve `check` writer, tester ve reviewer'a açık; `set` ve `unset` ile deployer'ın tüm `crew env` komutları kapalıdır (ana oturum ve insan çalıştırır).

## Komutlar

### crew env keys

**Ne yapar.** Dosyadaki anahtarları ve her birinin `dolu` ya da `boş` olduğunu listeler; örnek dosyada açıklama yorumu varsa yanına yazar.

**Kim çalıştırır.** Deployer hariç herkes.

**Söz dizimi.**

```bash
crew env [keys] [--file <dosya>] [--example <dosya>]
```

**Örnek.** `.env.example` şöyleyken:

```bash
# Postgres bağlantısı (uygulama rolü)
DATABASE_URL=
# oturum imzası
SESSION_SECRET=
MAIL_HOST=
DEBUG=
```

```text
$ crew env keys
.env: 4 anahtar (açıklama: .env.example)
  DATABASE_URL    dolu  # Postgres bağlantısı (uygulama rolü)
  SESSION_SECRET  boş   # oturum imzası
  MAIL_HOST       dolu
  DEBUG           dolu
```

Açıklama, örnek dosyada (ya da `.env`'de) anahtarın hemen üstündeki `#` satırından gelir; satır sonu yorumu (`A=1 # not`) değerden atılır ve açıklama sayılmaz (`--example` ile başka örnek dosya verilebilir). Hem `.env` hem `.env.local` varken `--file` verilmezse hepsi sırayla listelenir.

**Çıkış kodları.** 0 · 2 projede `.env` yok (`crew env: projede .env dosyası yok (örnek dosyalar sayılmaz); --file ile ver`).

### crew env check

**Ne yapar.** `.env`'i örnek dosyayla karşılaştırır: `eksik:` (örnekte var, `.env`'de yok), `fazla (örnekte yok):` ve `boş:` anahtarlar. Yalnız **eksik** anahtar varsa 1 ile çıkar; fazla ve boş anahtar başarısızlık sayılmaz.

**Kim çalıştırır.** Herkes.

**Söz dizimi.**

```bash
crew env check [--file <dosya>] [--example <dosya>]
```

**Örnek.**

```text
$ crew env check
.env ↔ .env.example
  eksik: MAIL_FROM
  fazla (örnekte yok): DEBUG
  boş: SESSION_SECRET
```

Her şey yerindeyse `  tamam` yazılır; örnek dosya yoksa ilk satır `.env (örnek dosya yok: yalnız boşlar)` olur.

**Çıkış kodları.** 0 eksik yok · 1 eksik anahtar var · 2 dosya yok.

### crew env set

**Ne yapar.** Anahtarı yazar ya da günceller. Yeni değer komut satırında görünmesin diye sırlar için `--stdin` kullan; değer çıktıya yazılmaz.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew env set <ANAHTAR> (--value "<değer>" | --stdin) [--file <dosya>]
```

**Örnek.**

```text
$ crew env set SESSION_SECRET --value example-secret
.env: SESSION_SECRET güncellendi (dolu)

$ crew env set SESSION_SECRET
crew env: değer için --value V ya da --stdin (biri)
```

Sır için: `printf '%s' "$DEGER" | crew env set SESSION_SECRET --stdin`. `--stdin` yalnız ilk satırı okur. `--file` verilen dosya yoksa oluşturulur (klasörü olmalı); anahtar yoksa `eklendi` der.

Birden çok `.env` varken (örneğin `.env` ve `.env.local`) ya da hiç yokken `--file` verilmezse komut `crew env: hangi dosya? --file ile ver (.env, .env.local)` (hiç yoksa `(projede .env yok)`) der.

**Çıkış kodları.** 0 · 2 değer yok, `--file` ile dosya seçilmedi (birden çok ya da hiç `.env`), geçersiz anahtar, klasör yok.

### crew env unset

**Ne yapar.** Anahtarı dosyadan siler. Anahtar yoksa `yoktu` der.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
crew env unset <ANAHTAR> [--file <dosya>]
```

**Örnek.**

```text
$ crew env unset MAIL_HOST
.env: MAIL_HOST silindi

$ crew env unset YOK
.env: YOK yoktu
```

**Çıkış kodları.** 0 · 2 `--file` ile verilen dosya yok (`dosya yok: yok.env`) ya da `hangi dosya?` (birden çok ya da hiç `.env`, `--file` yok). **İlgili.** [../safety.md](../safety.md).
