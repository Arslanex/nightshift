# Mimari inceleme listesi (Mode 1)

- Kural ait olduğu yerde mi? Birden çok uçta geçerli olan ve ihlali hata olan kural kaydın metodudur (`domain/<kayıt>.py`). Depo içinde iş kararı, route içinde sorgu bulgudur.
- Domain'e hiçbir koşulda hata fırlatmayan, yalnız alan atayan metot yazılmış mı? Bu bulgudur; atamayı servis yapar.
- Bir kayıt ikinci bir sınıfta yeniden tanımlanmış mı (Out şeması hariç)?
- Out'a eklenen her alan iş kaydında isteniyor mu? Gizli kalması gereken alan dışarı çıkıyor mu?
- Dış çağrı açık transaction içinde bekliyor mu?
