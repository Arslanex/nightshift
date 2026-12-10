# Üçüncü taraf bildirimleri

nightshift yalnız Python standart kütüphanesini kullanır; başka bir paketin kodunu içermez ve kurulum sırasında bir şey indirmez.

| Bileşen | İlişki | Lisans / koşul |
|---|---|---|
| Python standart kütüphanesi | Çalışma zamanı (kullanıcının kurulu Python'u) | PSF License |
| git | Çalışma zamanı (kullanıcının kurulu git'i; worktree ve diff için çağrılır) | GPL-2.0; nightshift git'i dağıtmaz, yalnız komut olarak çağırır |
| Context7 MCP sunucusu | İsteğe bağlı uzak servis (`.mcp.json`); kod dağıtılmaz | Servisin kendi kullanım koşulları: https://context7.com |

`examples/` altındaki örnek projeler bu depo için yazılmıştır ve aynı MIT lisansı altındadır. Örneklerde adı geçen kütüphaneler (FastAPI, httpx vb.) örnek kodda yalnız import olarak geçer; depoya dahil değildir.
