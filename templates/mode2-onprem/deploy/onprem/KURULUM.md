# Kurulum

Gerekenler: Linux sunucu, Docker ve Docker Compose. Sunucunun internete çıkması gerekmez.

## İlk kurulum

```
tar xf <paket>.tar && cd <paket>
./manage.sh install /opt/uygulama
```

`/opt/uygulama/.env` dosyasında şunları doldurun:

| Ayar | Ne yazılır |
|---|---|
| `APP_SITE_URL` | Kullanıcıların açtığı adres. E-postadaki bağlantılar bununla başlar |
| `APP_COOKIE_SECURE` | Adres `https://` ile başlıyorsa `true`. Yalnız `http://` ise `false`; aksi halde kimse giriş yapamaz |
| `APP_SMTP_...`, `APP_FROM_EMAIL` | Kurumun e-posta sunucusu. Yoksa "parolamı unuttum" çalışmaz; parolayı yönetici verir |
| `APP_SMTP_CA_FILE` | E-posta sunucusunun sertifikası kurumun kendi imzasıyla verilmişse: imza dosyasını `certs/` altına koyun ve `/certs/<dosya>.pem` yazın |
| `DEPLOY_HTTP_PORT` | Uygulamanın açılacağı port |
| `DEPLOY_HTTP_BIND`, `DEPLOY_TRUSTED_PROXY` | HTTPS sağlayan katman aynı sunucudaysa `127.0.0.1` ve `172.16.0.0/12`. Başka sunucudaysa `0.0.0.0` ve o sunucunun adresi. Yoksa olduğu gibi kalır. Yanlış yazılırsa bütün kullanıcılar tek adres sayılır ve giriş sınırına takılır |

İçinde `$` geçen parola tek tırnak içinde yazılır: `APP_SMTP_PASSWORD='ab$cd'`.

Sonra başlatın ve ilk yöneticiyi açın:

```
cd /opt/uygulama
./manage.sh start
./manage.sh run create-user --email ad@kurum.com --name "Ad Soyad" --role admin
```

`http://` ile çalışan kurulumda parolalar ve oturum ağda okunabilir. Mümkünse öne HTTPS sağlayan bir katman koyun.

## Yedek

`./manage.sh backup` yedeği `backups/` altına yazar. Günlük yedek için `crontab -e`:

```
0 3 * * * /opt/uygulama/manage.sh backup
```

- Yedekler aynı sunucudadır. Sunucu kaybolursa onlar da kaybolur; düzenli olarak başka bir yere kopyalayın.
- Eski yedekler kendiliğinden silinmez; disk alanını izleyin.
- `.env` dosyasını ayrıca saklayın. Yedeğin içinde değildir.

## Yükseltme

```
tar xf <yeni paket>.tar && cd <yeni paket>
./manage.sh upgrade /opt/uygulama
```

Uygulama birkaç dakika kapanır. Önce yedek alınır, yükseltme veritabanının kopyasında yapılır; bu yüzden veritabanı kadar boş disk alanı gerekir. Bir şey ters giderse eski sürüm ve veriler olduğu gibi geri açılır.

Yükseltme sırasında elektrik kesilirse `./manage.sh start` önceki hali geri getirir; yükseltmeyi yeniden çalıştırın.

## Geri dönüş

`./manage.sh restore backups/<dosya>.dump` yedeğe döner. O andaki hal de önce yedeklenir. Yedekten sonra girilen veriler uygulamada görünmez.

## Sorun olursa

- `./manage.sh status`: çalışan parçalar, son yedek ve son kayıtlar
- `./manage.sh run reset-password --email ad@kurum.com`: giremeyen yöneticiye yeni parola
- `./manage.sh run retry-failed-jobs`: gönderilememiş e-postaları yeniden dener
