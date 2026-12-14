# Beceri (skill) mimarisi

Bu belge nightshift'in Claude Code içinde nasıl kurulduğunu anlatır: beceriler, ajanlar, komut satırı aracı ve hook'lar ne iş yapar, birbirine nasıl bağlanır. nightshift'i daha iyi anlamak, davranışını yorumlamak ya da katkı vermek isteyen için.

## Dört parça

```text
 sen ──▶ /nightshift:start            BECERİ (skills/)       ana oturuma adım adım talimat
              │
              ├──▶ nightshift open …   CLI (bin/, scripts/)   durum, kilit, risk, kapılar, plan
              │
              ├──▶ nightshift:writer   AJAN (agents/)         ayrı bağlamda çalışan rol
              ├──▶ nightshift:tester
              └──▶ nightshift:reviewer
                         │
                    her araç çağrısında
                         ▼
                    HOOK (hooks/, scripts/guard_*.py)   kuralı zorla: izin ver ya da reddet
```

| Parça | Nerede | Ne yapar | Kuralı nasıl taşır |
|---|---|---|---|
| **Beceri** | `skills/<ad>/SKILL.md` | Slash komutunun adımları. Ana oturum okur ve izler | Metin: modelin uyması beklenir |
| **Ajan** | `agents/<rol>.md` | Ayrı bağlamda çalışan rol (yazar, tester, inceleyici …); modeli ve araçları sabittir | Metin ve araç listesi |
| **CLI** | `bin/nightshift`, `scripts/*.py` | İşlerin, planın ve haritanın durum makinesi. Yalnız Python standart kütüphanesi | Kod: koşul sağlanmazsa reddeder |
| **Hook** | `hooks/hooks.json`, `scripts/guard_*.py`, `scripts/session_context.py` | Her araç çağrısından önce çalışır; rol ve iş kaydına göre izin verir ya da reddeder | Kod: modelden bağımsız |

Ana ilke: **önemli kurallar yalnız metne emanet edilmez.** Beceri ve ajan metni ne yapılacağını anlatır; kapsam, kilit, onay, kapanış kapıları ve yasak komutlar CLI ve hook'larla zorlanır. Model bir talimatı atlasa bile bu kurallar delinmez.

## Beceriler

| Beceri | Kim başlatır | Ne yapar | Çağırdığı ajanlar |
|---|---|---|---|
| `start` | yalnız sen | Bir işi açar, yazdırır, test ettirir, inceletir, kapatır; onaylı planı döngüyle yürütür | writer, deployer, tester, reviewer |
| `shape` | yalnız sen | Kod yazmadan ürünü ya da özelliği tasarlar, fazlara böler | outsider, scout |
| `discover` | yalnız sen | Var olan projeyi okur, sorar, `arch/` haritasını yazar | — |
| `work` | yalnız sen | Açık işleri, engelleri, bekleyen onayları özetler | — |
| `health` | yalnız sen | Özelliklerin akışlarını ve testlerini seninle gözden geçirir | — |
| `describe` | yalnız sen | Akışlara düz dille açıklama yazar; davranışa dokunmaz | — |
| `issue` | sen ya da model | nightshift'in kendi hatası için issue taslağı; yalnız onayınla gönderir | — |

"Yalnız sen": becerinin başlığında `disable-model-invocation: true` vardır; Claude onu kendiliğinden başlatamaz. `issue` bunun dışındadır: model bir engel gördüğünde önerebilir, ama göndermeden önce sana sorar.

### `start` becerisinin parçaları

`start` en uzun beceridir ve her işte okunur. Bu yüzden parçalara bölünmüştür; ana dosya yalnız her işte gerekeni taşır, gerisi gerektiğinde okunur:

| Dosya | Ne zaman okunur | İçerik |
|---|---|---|
| `skills/start/SKILL.md` | Her `/nightshift:start` | Dosya bulma, alan ve risk, dal kararı, iş açma, ajan çağırma, tur, onay, kapanış |
| `skills/start/plan.md` | Faz planlama, plan onayı ya da "planı yürüt" | Plan komutları, gece döngüsü, kenara alma, sabah raporu |
| `skills/start/flows.md` | İş bir akışı ekliyor ya da değiştiriyorsa | Akış niyeti önce yazılır, niyet değişikliği onay ister |
| `skills/start/deploy.md` | İşin dosyaları dağıtım dosyasıysa | Deployer çağrısı, kullanıcıya kalan dağıtım adımları |

## Ajanlar

| Ajan | Model | Araçlar | Görevi | Yapamadığı |
|---|---|---|---|---|
| `writer` | Sonnet | Okuma, yazma, Bash, Context7 | İş kaydındaki dosyalara kod ve test yazar, commit'ler | Kayıt dışı dosyaya yazmak, push, iş iptali, onay |
| `deployer` | Sonnet | writer ile aynı | Dağıtım dosyalarını yazar ve yerelde doğrular | Sunucuya dokunmak, container başlatmak |
| `tester` | Haiku | Okuma, Bash | Kapıları birer kez koşar, rapor yazar | Dosya değiştirmek, kapı dışı komut |
| `reviewer` | Opus ya da Sonnet (aşağıda) | Okuma, Bash | Değişikliği kural ve kontrol dosyalarına göre inceler, hüküm verir | Dosya değiştirmek |
| `outsider` | Sonnet | Yalnız okuma | Kendisine verilen belgeleri (en çok üç) okur, boşlukları listeler | Kodu ve konuşmayı görmek |
| `scout` | Sonnet | Web arama ve sayfa okuma | Üç benzer ürünü ve yasal kaynakları bağlantı ve alıntıyla listeler | Proje dosyalarını ve konuşmayı görmek |

Her ajan ayrı bir bağlamda başlar ve yalnız görev mesajında yazılanı bilir. Bu yüzden ana oturum her çağrıda iş kimliğini, isteği ve bulguları mesaja yazar; ajan geri kalan bağlamı `nightshift show W-xxxx --for <rol>` ile iş kaydından alır (kararlar kayıttan olduğu gibi alıntılanır, aktarılmaz). Ajanlar birbirinin bağlamını görmez; böylece kimse kendi işini onaylayamaz.

İnceleyici modeli `nightshift open` çıktısındaki `inceleyici:` satırından gelir: onay, akış ya da `arch/` dosyası olan işte Opus, inceleme isteyen öbür işte Sonnet.

Rol başına izinler ve ayrıntı: [agents.md](agents.md).

## CLI

`nightshift` komutu eklentinin `bin/` klasöründen gelir ve bütün durumu projenin kendi klasöründe tutar:

| Durum | Yer |
|---|---|
| İş kayıtları, raporlar, olaylar | `.claude/work/` (kilitler `locks/` altında, git dışı) |
| Plan, fazlar, görevler | `.claude/plan/` |
| Mimari harita | `arch/` |
| Sahiplik, risk, kapı komutları | `.claude/ownership.yaml` |

CLI kararları kodla verir: iş açılırken dosyaların risk sınıfı hesaplanır, aynı dosyada iki iş açılmaz (çıkış 5), kapanışta test raporu, inceleme ve onay commit'e bağlı olarak denetlenir. Komut listesi: [../commands/README.md](../commands/README.md).

## Hook'lar

`hooks/hooks.json` dört hook kurar:

| Hook | Ne zaman | Ne yapar |
|---|---|---|
| `guard_bash.py` | Her Bash komutundan önce | Rol başına komut listesi: ajanlar push, PR, iş iptali, onay, `.env` okuma gibi komutları çalıştıramaz |
| `guard_scope.py` | Her dosya yazımından önce | Yazar yalnız kendi worktree'sinde ve iş kaydındaki dosyalara yazar; tester ve inceleyici hiç yazamaz; ana oturum da bir iş worktree'sinde iş kaydına bağlıdır |
| `guard_read.py` | Her okuma ve aramadan önce | `.env` gibi sır dosyalarını ajanlara kapatır |
| `session_context.py` | Oturum başında | nightshift projesinde ana oturuma izin tablosunu verir: neyi kendisi yapar, neyi sana sorar |

Hook'lar modelden bağımsız çalışır: bir ajan talimatı yanlış anlasa bile reddedilen komut çalışmaz. Ayrıntı: [safety.md](safety.md).

## Bir işin yolculuğu

```text
/nightshift:start <istek>
  │  beceri: dosyaları bul, nightshift area ile risk
  ▼
nightshift open            CLI: iş kaydı, kilit, worktree, dal, kapılar, inceleyici modeli
  ▼
nightshift:writer          ajan: kod ve test yazar      ◀── guard_scope: yalnız kayıttaki dosyalar
  ▼
nightshift:tester          ajan: kapıları koşar, rapor  ◀── guard_bash: yalnız kapı komutları
  ▼
nightshift:reviewer        ajan: inceler, hüküm         (risk sınıfı gerektiriyorsa)
  │  "düzeltilmeli" → nightshift round → writer (en çok 2 tur)
  ▼
onay                       sen (risk sınıfı gerektiriyorsa)
  ▼
nightshift close           CLI: kapsam, kapılar, rapor, inceleme, onay commit'e bağlı mı
```

## Projeye göre ayarlanan yerler

Beceri ve ajan metinleri eklentiyle gelir, projeye göre değişmez. Projeye göre değişen her şey projenin kendi dosyalarındadır:

| Ne | Dosya |
|---|---|
| Hangi klasör hangi alanda, hangi risk sınıfında | `.claude/ownership.yaml` |
| Test ve lint komutları, süre sınırları, tur sınırı | `.claude/ownership.yaml` |
| Alan başına kurallar (yerleşim, yasaklar) | `.claude/rules/*.md` |
| İnceleyicinin diff'e uyguladığı maddeler | `.claude/rules/checks/*.md` |
| Mimari, akışlar, kararlar | `arch/` |
| Claude Code izinleri | `.claude/settings.json` (senin ayarın) |

## İlgili

[agents.md](agents.md), [safety.md](safety.md), [internals.md](internals.md), [../commands/README.md](../commands/README.md).
