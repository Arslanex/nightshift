# Dağıtım işi (nightshift:start 4b)

Bu dosya `SKILL.md`'nin parçasıdır.

İşin bütün dosyaları dağıtım dosyasıysa (`deploy/`, `.github/workflows/`, `Dockerfile`, `.dockerignore`, `.env.example`) aynı görev mesajıyla `nightshift:deployer` çağır; dağıtım ve uygulama dosyaları karışıksa 2. adımdaki gibi iki alt işe böl. Deployer yalnız dosyaları doğrular; container başlatmak ve `nginx -t` kullanıcının işidir (alanın `ownership.yaml` test komutuysa tester koşar), kurulum, sunucu ve workflow tetiklemek kullanıcının işidir. Senaryo (`nightshift layout deploy`) yoksa ya da iş onu değiştiriyorsa önce kullanıcıya `/nightshift:shape` öner.
