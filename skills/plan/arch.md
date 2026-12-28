# Projenin mimarisi — `.nightshift/arch/`

Ajanların uyduğu mimari projenin içindedir. Hazır modda dolu gelir; `ozel` modda boş taslaktır. Kişi plan aşamasında hepsini değiştirebilir. Gece hiçbir ajan değiştiremez.

| Dosya | Kim okur | İçerik |
|---|---|---|
| `arch.json` | `ns` | Alanlar, komutlar, yazma izinleri, korunan dosyalar, ihlal denemeleri |
| `rules/<alan>.md` | yazar | Alanın kural kartı. En çok 2048 bayt |
| `proje.md` | yazar, inceleyici | Bu projenin ek kuralları. En çok 2048 bayt. Kartla çelişirse bu geçerlidir. İsteğe bağlı |
| `review.md` | inceleyici | Makinenin göremediği mimari kurallar |

## Ne değişiyorsa ne yapılır

**Yalnız ek kural** ("tutarlar kuruş saklanır"): `proje.md` dosyasına yaz. Denetim gerekmez. Makineyle denetlenebiliyorsa denetim betiğine satırını ve `probes` içine denemesini de ekle; denetlenemiyorsa kişiye "bu kuralı yalnız inceleyici görür" de.

**Klasör yapısı veya katman** ("depolar ayrı klasörde olsun"): altısı birlikte değişir:

1. İskeletteki örnek kod yeni yere taşınır. Yazar örneğe bakar; eski düzende kalan örnek kuralı bozar.
2. Denetim betikleri ve import sözleşmeleri yeni düzeni tutar.
3. `rules/<alan>.md` ve `review.md` yeni düzeni anlatır.
4. `arch.json` içindeki `scenarios`, `protected`, `related`, `names` yolları güncellenir.
5. `probes` her yeni sınırı bir kez bozar.
6. `ns arch-check` yeşil olur.

**Bambaşka yapı** (`ozel`): önce kişinin düzeniyle çalışan en küçük proje, testi ve denetim betiği yazılır; sonra `arch.json` doldurulur. Var olan depoda iskelet yazılmaz; deponun kendi komutları kullanılır.

## `arch.json`

```json
{
  "mode": "ozel",
  "summary": "Tek paket: lib/ kod, spec/ test.",
  "areas": {
    "kod": {
      "dir": ".",
      "paths": ["lib/", "spec/"],
      "src": ["lib"],
      "tests_dir": "spec/",
      "test_files": "spec/.*_spec\\.rb",
      "test_hint": "<ad>_spec.rb",
      "prepare": "docker compose up -d --wait",
      "static": "./tools/check.sh --static",
      "full": "./tools/check.sh",
      "test": "bundle exec rspec {tests}",
      "related": [{"files": "lib/([^/]+)\\.rb", "tests": "spec/**/{0}*_spec.rb"}],
      "names": {"in": ["lib/**/*.rb"], "skip": [], "pattern": "^class (\\w+)"}
    }
  },
  "scenarios": {"yeni modül": ["lib/index.rb"]},
  "protected": ["tools/*"],
  "probes": [
    {"rule": "lib, ortam değişkeni okumaz", "area": "kod", "file": "lib/probe.rb",
     "append": "ENV['X']\n", "expect": "ortam değişkeni"}
  ]
}
```

Bütün yollar proje köküne göredir; komutlar kökten çalışır.

| Alan | Zorunlu | Anlamı |
|---|---|---|
| `areas.<ad>.dir` | Evet | Test yollarının göre verildiği dizin |
| `areas.<ad>.paths` | Evet | Alanın bütün yerleri; düzeltme işi buraya yazabilir |
| `areas.<ad>.tests_dir` | Evet | Her işin yazabildiği test dizini |
| `areas.<ad>.static` | Evet | Hızlı yapı denetimi. Her işin sonunda koşar |
| `areas.<ad>.full` | Evet | Yapı denetimi ve bütün testler. Faz sonunda koşar |
| `areas.<ad>.test`, `test_files` | Birlikte | Test komutu (`{tests}` seçilen dosyalardır; boşsa hepsi koşmalı) ve toplanan test dosyalarının düzenli ifadesi. Yoksa o alanın işinden test istenmez |
| `areas.<ad>.related` | Hayır | Değişen dosyadan ilgili teste eşleme; `{0}` ilk gruptur. Eşleşmeyen dosya bütün testleri koşturur |
| `areas.<ad>.prepare` | Hayır | Testten önce koşan komut (veritabanını açmak gibi) |
| `areas.<ad>.names` | Hayır | Yazara "bunlar zaten var" diye gösterilecek adlar |
| `scenarios` | Hayır | Senaryo adı → işin `touches` dışında yazabildiği bağlantı dosyaları |
| `protected` | Evet | Gece yazılamayan dosyalar. Denetim betikleri burada olmak zorundadır |
| `probes` | Evet | Alan başına en az bir bilerek ihlal: `file` sonuna `append` eklenir, denetim çıktısında `expect` aranır, dosya geri alınır |
| `generated`, `regenerate` | Hayır | `ns`'in yenilediği dosyalar. `run` komutu, `needs` ön koşul dosyası, `consumer` bu dosyaları kullanan alan, `consumer_check` onun tip denetimi |
| `ui` | Hayır | Sayfa kayıtları kullanılacaksa: `area`, `layouts`, `components`, `endpoints`, `router`. Yoksa görünüm formu istenmez |
| `env_prefixes`, `setup`, `view` | Hayır | Ortam anahtarı önekleri; kurulum adımları (`[ad, komut]`); sabah raporundaki "görmek için" komutları |
