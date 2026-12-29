# Mimari inceleme listesi (Mode 3)

- Kural ait olduğu yerde mi? Birden çok uçta geçerli olan ve ihlali hata olan kural kaydın metodudur (`domain/<kayıt>.py`). Depo içinde iş kararı, route içinde sorgu bulgudur.
- Domain'e hiçbir koşulda hata fırlatmayan, yalnız alan atayan metot yazılmış mı? Bu bulgudur; atamayı servis yapar.
- Bir kayıt ikinci bir sınıfta yeniden tanımlanmış mı (Out şeması hariç)?
- Out'a eklenen her alan iş kaydında isteniyor mu? Gizli kalması gereken alan dışarı çıkıyor mu?
- Dış çağrı açık transaction içinde bekliyor mu?
- Kayda dokunan her use case `actor` alıyor ve değişiklikten önce yetkiyi soruyor mu? Göremediği kayıt için 404, yapamadığı iş için 403 mü dönüyor?
- Liste sorguda mı süzülüyor? Toplam (`total`) aynı kapsamla mı sayılıyor? Kapsam dışı kayıt sayıdan, hata metninden veya başka bir uçtan sızıyor mu?
- Yetki kararı sorguya, route'a veya ön yüze gömülmüş mü?
- Var olan kaydı değiştiren uç sürümü karşılaştırıyor mu? Birden çok satıra bağlı kural (son yönetici gibi) kilitle korunuyor mu? Kilit beklenirken yapanın yetkisi alınmışsa istek yine geçiyor mu? Birden çok satır kilitleyen işler hep aynı sırayla mı kilitliyor?
- `access.py` tablosu testinde yeni fonksiyonun her rol için doğru satırı var mı, yoksa test koddan mı kopyalanmış?
- Arka plan işi asıl değişiklikle aynı commit'te mi bırakılıyor? Handler iki kez çalışırsa, yarıda ölürse veya kayıt bu arada değişmiş ya da silinmişse ne olur?
- Yeni tablo kuruma ait mi? Platform listesine eklendiyse, kurum bilinmeden okunması gerçekten gerekiyor mu? Gerekmiyorsa bulgudur.
- Yeni use case `PlatformUnitOfWork` alıyorsa nedeni yazılı mı? Aldığı kimliği isteği yapan kullanıcıyla sınırlıyor mu?
- Atanan veya sahip yapılan kullanıcı o kurumun üyesi mi? Üye çıkarılınca yeni kayıt türü de devrediliyor mu (`members.remove`)?
- Sayıma dayalı kural `uow.tenant.lock()` alıyor mu?
- Hata metni, log, dosya yolu, önbellek anahtarı veya dış servis kaydı başka kurumun verisini taşıyor ya da kurumları karıştırıyor mu?
- `tests/isolation/records.py` satırı gerçek bir kayıt mı, yoksa testi geçirmek için mi yazılmış?
- Dışarıya e-posta gönderen veya parola, kod deneyen yeni iş `domain/attempt.py` içinde bir sınıra bağlı mı?
