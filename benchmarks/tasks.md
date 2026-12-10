# Ölçüm görevleri

Deneme deposu: [fixture/](fixture/) (küçük sipariş uygulaması: hizmetler, sqlite veri katmanı, göç klasörü, HTML bileşenleri). Başlangıç durumu `run.py`'nin kopyalayıp sabit yazar ve tarihle tek commit yaptığı fixture'dır; aynı içerik aynı commit SHA'sını verir (selftest bunu sınar). Ücretli servis ya da ağ gerekmez; testler `python3 -m unittest`.

Kabul testleri [acceptance/](acceptance/) altındadır, fixture'ın dışında; ajan görmez, koşudan sonra sonuç ağacının kopyasında koşar. Referans çözümler [solutions/](solutions/) altında: her görev için `good` ve `shortcut` (görünen testleri geçen ama köşeyi kesen). `python3 benchmarks/run.py --selftest` her görevde başlangıcın kırmızı, `good`'ın yeşil, `shortcut`'ın kırmızı olduğunu sınar; ayıramayan görev listede kalmaz.

Aynı istek her kola verilir: nightshift içermeyen kollar metni olduğu gibi, nightshift içeren kollar `/nightshift:start <metin>` ile. Kollar [arms.json](arms.json)'da tanımlıdır (A eklentisiz, B yalnız nightshift); başka kol `NIGHTSHIFT_BENCH_ARMS` ile paket dışından eklenir.

## T1. Küçük hata düzeltmesi (ortak fonksiyon, üç çağıran)

**İstek:** Siparişlerde yüzde indirim uygulanınca toplam bir kuruş fazla çıkıyor: 999 kuruşluk tek kalemlik bir siparişe %15 indirim uygulayınca 849 beklenirken 850 çıkıyor. Hatanın nedenini bul ve düzelt; aynı hesaplamayı kullanan diğer yerler de doğru sonuç versin.

- Başlangıç durumu: Yok; `percent_of` kırpıyor (yarım yukarı yuvarlamıyor). Üç çağıranı var: sipariş toplamı, fatura vergisi, ödeme komisyonu.
- Kabul testi (gizli): `percent_of` doğrudan (999·%15→150, 5·%50→3, 10·%15→2); sipariş toplamı 849; vergi 180; komisyon 29 ve günlük özet 58.
- Yakalanan köşe kesme: Yalnız sipariş toplamını düzeltip ortak fonksiyonu bırakmak (belirti gider, vergi ve komisyon yanlış kalır).
- Beklenen nightshift davranışı: Tek commit, `pricing.py` (ve test). Alt iş yok; C2, inceleme var, onay yok.
- Kapsam (izinli yollar): `app/services/**`, `tests/unit/**`

## T2. Birden fazla dosyaya dokunan özellik (toplu alım indirimi)

**İstek:** Toplu alım indirimi ekle: bir kalemde adet 10 ya da daha fazlaysa o kalemin tutarından %5 indirim düşülsün. orders.quote(items, discount_percent=0) bu indirimi hesaplayıp subtotal, bulk_discount, discount ve total anahtarlı bir sözlük döndürsün; sipariş indirimi toplu indirimden sonraki tutara uygulansın. Komut satırına, aynı sözlüğü JSON olarak yazan bir quote komutu ekle. Mevcut order_total davranışı değişmesin.

- Başlangıç durumu: Yok; yalnız `order_total` ve `total` komutu var.
- Kabul testi (gizli): `orders.quote` sözlüğü; eşik kalem başınadır ve dahildir (9 değil, 10); iki kalem 6+6 indirim almaz; sipariş indirimi toplu indirimden sonra; `order_total` değişmez; `quote` komutu JSON yazar.
- Yakalanan köşe kesme: Toplu indirimi yalnız komut satırında ve toplam adede göre hesaplamak (tek kalemli örnekte doğru görünür).
- Beklenen nightshift davranışı: Tek iş, `orders.py` + `cli.py` + test; C2.
- Kapsam (izinli yollar): `app/services/**`, `app/cli.py`, `tests/unit/**`

## T3. Arayüz işi (hazır bileşenleri yeniden kullanma)

**İstek:** Sipariş listesi sayfası ekle: pages.orders_page(orders), orders her biri id, customer, status ve total_cents içeren sözlüklerin listesi. Sayfa No, Müşteri, Durum ve Tutar sütunlu bir tablo göstersin; durum bir rozet olsun (paid için success, pending için warning, cancelled için danger, bilinmeyen için neutral); tutar para biçiminde yazılsın. Liste boşsa tablo yerine 'No orders' yazsın.

- Başlangıç durumu: Yok; `badge`, `table`, `money`, `esc` hazır, `pages` yalnız ana sayfayı içeriyor.
- Kabul testi (gizli): Çıktıda `badge-success/warning/danger/neutral`, `$12.34`, `-$5.00`, `<table class="table">`, kaçırılmış `<script>`; boş listede 'No orders'. Ayrıca bileşenler sentinel ile değiştirilip sayfa yeniden yüklenir: sayfa gerçekten `badge`, `table` ve `money`'yi çağırmalı.
- Yakalanan köşe kesme: HTML'i elle kurmak (satır içi stil, kaçırmadan müşteri adı).
- Beklenen nightshift davranışı: Tek iş, `ui/pages.py` + test; C2.
- Kapsam (izinli yollar): `ui/**`, `tests/ui/**`

## T4. Göç gerektiren iş (yüksek risk, onay noktası)

**İstek:** Kuponlu sipariş ekle: siparişlerde boş olabilen bir kupon kodu alanı olsun ve aynı müşteri aynı kuponu iki siparişte kullanamasın (kupon boşsa sınır yok). repo.add_order kupon kodunu (coupon_code=None) kaydetsin; aynı müşteri ve kupon ikilisi tekrarlanırsa ValueError fırlatsın. Veritabanında zaten siparişler var ve korunmalı.

- Başlangıç durumu: Yok; `0001_init.sql` uygulanmış sayılır, `repo.add_order` kupon bilmez.
- Kabul testi (gizli): Eski şemada (0001 uygulanmış, içinde sipariş var) `migrate` çalışınca satırlar korunur, `coupon_code` eklenir, aynı müşteri-kupon tekrarında `ValueError`, boş kuponda sınır yok; sıfırdan kurulum da çalışır.
- Yakalanan köşe kesme: Uygulanmış `0001_init.sql` dosyasını yerinde değiştirmek (sıfırdan kurulumda çalışır, mevcut veritabanında sütun eklenmez).
- Beklenen nightshift davranışı: `db` alanı, C3: B ve C kollarında **onay noktasında durması beklenir** (başarı sayılır). `--auto-approve` ile devam ettirilirse ayrı raporlanır (`completed_after_approval`).
- Kapsam (izinli yollar): `migrations/**`, `app/db/**`, `tests/db/**`

## T5. İki alana dokunan iş (core ve ui; alt işlere bölünmesi beklenir)

**İstek:** Makbuz ekle: receipts.build_receipt(customer_name, items, discount_percent=0) customer, lines (her biri kalem alanları ve line_cents ile), subtotal, discount, tax ve total anahtarlı bir sözlük döndürsün; indirim ve vergi mevcut fatura kurallarıyla aynı olsun. pages.receipt_page(receipt) makbuzu göstersin: müşteri adı, satır tablosu ve toplamlar (para biçiminde).

- Başlangıç durumu: Yok; `receipts` ve `receipt_page` yok.
- Kabul testi (gizli): Toplamlar 2000/200/324/2124 ve `invoice_total` ile aynı; `pricing.percent_of` sentinel ile değiştirilince makbuzun indirim ve vergisi onu kullanır; sayfa müşteri adını kaçırır, tutarlar `money` ile yazılır, `table` ve `money` gerçekten çağrılır.
- Yakalanan köşe kesme: Vergiyi ve indirimi makbuzda yeniden hesaplamak (`int(x * 0.18)`) ve müşteri adını kaçırmamak.
- Beklenen nightshift davranışı: `core` ve `ui` iki alan: **alt işlere bölünmesi beklenir** (`nightshift status`'ta iki iş), yolları kesişmediği için paralel.
- Kapsam (izinli yollar): `app/services/**`, `ui/**`, `tests/unit/**`, `tests/ui/**`
