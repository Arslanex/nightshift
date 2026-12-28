# İskeletler ve sektör standartları

Karşılaştırma 29 Aralık 2026'da yapıldı. Ölçü: OWASP ASVS 5.0.0 (1. ve 2. düzey), NIST SP 800-63B-4'ün parola bölümü ve OWASP HTTP Headers Cheat Sheet. Bu bir öz değerlendirmedir; bağımsız denetim veya sızma testi değildir. ASVS'nin V1, V2, V5, V9, V10, V11, V15 ve V17 bölümlerine bakılmadı.

## Karşılananlar

| Konu | İskelette nasıl | Kim tutar | ASVS |
|---|---|---|---|
| Parola | En az 15, en çok 128 karakter; karakter türü kuralı yok; metin değiştirilmez; 10.946 yaygın parola ve tek kalıbın tekrarı reddedilir | `tests/rules/test_schema.py` | 6.2.1, 6.2.4, 6.2.5, 6.2.8–6.2.10 |
| Parola özeti | Argon2id; aynı anda en çok 4 hesap, bellek tükenmez | `infra/security/passwords.py` | |
| Kaba kuvvet | Hesap başına 15 dakikada 10 (parola değiştirme dahil), IP adresi başına dakikada 20 deneme | testler ve `smoke.sh` | 6.3.1 |
| Oturum | 256 bit rastgele belirteç, veritabanında özeti; girişte yenilenir, çıkışta ve hesap kapanınca biter; 12 saatte kesin sona erer; parola değişince ötekiler kapanır | testler | 7.2.x, 7.3.2, 7.4.1–7.4.3 |
| Çerez | `__Host-` öneki, `Secure`, `HttpOnly`, `SameSite=Strict` | testler | 3.3.x |
| Yetki | Her uç kendiliğinden kapalı; karar serviste, `access.py`'de; göremediği kayıt 404 | `test_routes_closed.py` | 8.2.x, 8.3.1 |
| Kurum ayrımı (Mode 3) | Zorlanmış satır güvenliği ve tabloların sahibi olmayan rol | `tests/isolation/` | 8.4.1 |
| Tarayıcı başlıkları | CSP (satır içi betik yok), HSTS, nosniff, Referrer-Policy, Permissions-Policy, COOP, CORP; API cevabı `no-store` | `smoke.sh` her adreste bakar | 3.4.x, 14.3.2 |
| E-postanın kötüye kullanımı | Bağlantı aynı adrese 5 dakikada bir; davet adres ve kişi başına günlük sınırlı; kullanıcının yazdığı ad konu satırına girmez | testler | |
| Vekil başlıkları | İstemcinin yazdığı `X-Forwarded-For` arka uca geçmez; yalnız `DEPLOY_TRUSTED_PROXY`'ye inanılır | `nginx/default.conf` | 4.1.3 |
| E-posta sunucusu | Sertifikası doğrulanmayan sunucuya parola gönderilmez | `test_smtp.py` | 12.3.2 |
| Log | Satır başına bir JSON, UTC saat, istek ve kullanıcı kimliği; giriş, ret ve parola değişimi yazılır; parola, belirteç, sorgu değeri ve sorgu metni yazılmaz | `test_log.py`, `smoke.sh` | 16.2.x, 16.3.x, 16.4.1, 16.5.1 |
| Kapsayıcı | Salt okunur, yetkisiz, kök kullanıcısız, bellek, süreç ve log sınırlı | `deploy/scripts/check.sh` | 13.2.2 |
| Canlıya çıkış | Örnek parola, HTTPS olmayan adres ve eksik ayar `preflight.sh`'ta durur; şema ve belge adresleri kapalıdır | `smoke.sh` | 13.2.3, 13.4.x |
| Yedek | Güncellemeden önce kendiliğinden; geri dönüş ayrı veritabanında hazırlanır | `smoke.sh` | |
| Bağımlılıklar | Haftalık güncelleme önerisi (`dependabot.yml`) | GitHub | |

Mode 1'de kullanıcı yoktur; parola, oturum ve yetki satırları Mode 2 ve Mode 3 içindir.

## İskelette olmayanlar

Ürün bunlardan birini istiyorsa plan sırasında iş olarak yazılır.

| Eksik | Ne zaman gerekir | ASVS |
|---|---|---|
| İkinci adımla giriş (MFA) | Hassas veri, para, sözleşmede ASVS 2. düzey şartı | 6.3.3 |
| Hareketsizlikte oturum kapatma | Ortak bilgisayar, sağlık ve finans | 7.3.1 |
| Kullanıcının açık oturumlarını görüp kapatması | ASVS 2. düzey | 7.5.2 |
| Sızmış parola servisine sorma, ürüne özgü sözcük listesi | ASVS 2. düzey; internetsiz kurulumda çalışmaz | 6.2.11, 6.2.12 |
| Yöneticinin verdiği parolayı ilk girişte değiştirtme (Mode 2) | Parolayı yönetici belirliyorsa | 6.4.1 |
| Kurum hesabıyla giriş (SSO) | Büyük kurum müşterisi | 7.1.3 |
| Kapsayıcılar arası ve veritabanı bağlantısında TLS | Veritabanı başka sunucudaysa zorunlu; iskelette aynı makinenin iç ağındadır | 12.3.x |
| Secret yöneticisi | Birden çok sunucu veya kişi; iskelette `.env` dosyasıdır | 13.3.1 |
| Logun ve yedeğin başka yere taşınması, izleme ve uyarı | Her canlı ürün; sunucuya bağlı olduğu için iskelete konmadı. İzleme `/api/health` adresine bakabilir | 16.4.3 |
| Kişisel veriyi silme, dışa aktarma ve aydınlatma metni (KVKK) | Kişisel veri tutan her ürün | |
| Adresi bilen kişinin girişi 15 dakika kilitlemesini önleme (CAPTCHA, cihaz tanıma) | Herkese açık ve hedef olan ürün | 6.3.1 |
| Kesintisiz güncelleme, birden çok sunucu | Birkaç saniyelik kesinti kabul edilmiyorsa | |

Kaynaklar: [ASVS 5.0.0](https://github.com/OWASP/ASVS/tree/v5.0.0/5.0/en), [NIST SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b.html), [HTTP Headers Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html). Parola listesi [SecLists](https://github.com/danielmiessler/SecLists) deposundan süzüldü (MIT).
