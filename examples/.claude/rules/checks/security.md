# Kontrol: güvenlik (reviewer)
Maddeyi diff'te bir satıra bağlayamıyorsan bulgu yazma.

| # | Kontrol | Zorlayan |
|---|---|---|
| 1 | Her yeni rota kimlik doğrulamasını açıkça belirtir (açık ya da korumalı) | `tests/test_routes.py::test_every_route_declares_auth` |
| 2 | Kullanıcı girdisi sorguya birleştirilmez; parametre kullanılır | `layout check` C1 (SQL birleştirme) |
| 3 | Hata gövdesi iç yol ya da yığın izi sızdırmaz | `tests/test_errors.py::test_error_body_has_no_internals` |
