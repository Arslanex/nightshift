"""RLS'nin ön koşulları (Postgres). Uygulama rolüyle bağlanan bütünleşik testte ve açılışta çağrılır: boş liste dönmeli.
Superuser ve BYPASSRLS rolü RLS'yi her zaman aşar; tablo sahibi FORCE ROW LEVEL SECURITY yoksa aşar.
Politikası olmayan RLS tablosunu sahibi olmayan rol hiç göremez: hata vermeden boş sonuç.
tenancy (arch/decisions.yaml'daki kiracı modeli): tek kiracılıda ("single") RLS açılmaz, koruma rol yetkileriyledir;
sahip/FORCE ve kiracı sütunu denetimleri atlanır, rol ve politikasız tablo denetimleri kalır."""
from sqlalchemy import Connection, text

MULTI_ONLY = ("sahibi ve FORCE yok", "kiracı sütunu var")

_CHECKS = {
    "bağlanan rol superuser ya da BYPASSRLS: RLS hiç uygulanmaz (uygulama ayrı, yetkisi kısıtlı rolle bağlanır)":
        "select current_user from pg_roles where rolname = current_user and (rolsuper or rolbypassrls)",
    "bağlanan rol bu RLS tablolarının sahibi ve FORCE yok: sahip RLS'yi aşar":
        "select c.relname from pg_class c where c.relrowsecurity and not c.relforcerowsecurity"
        " and pg_has_role(current_user, c.relowner, 'MEMBER')",
    "RLS açık ama politikası yok: sahibi olmayan uygulama rolü hiçbir satır göremez (hata vermeden)":
        "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace where c.relrowsecurity"
        " and n.nspname = any(current_schemas(false))"
        " and not exists (select 1 from pg_policy p where p.polrelid = c.oid)",
    "kiracı sütunu var ama RLS kapalı":
        "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace"
        " join pg_attribute a on a.attrelid = c.oid and a.attname = :col and not a.attisdropped"
        " where c.relkind in ('r', 'p') and not c.relrowsecurity and n.nspname not in ('pg_catalog', 'information_schema')",
}


def rls_problems(conn: Connection, tenant_column: str = "tenant_id", ignore: tuple[str, ...] = (),
                 tenancy: str = "multi") -> list[str]:
    """ignore: bilerek böyle bırakılan tablolar (ör. yalnız sahibinin yazdığı, politikasız kilit tablosu)."""
    out = []
    for why, sql in _CHECKS.items():
        if tenancy == "single" and any(m in why for m in MULTI_ONLY):
            continue
        names = sorted(r[0] for r in conn.execute(text(sql), {"col": tenant_column}) if r[0] not in ignore)
        if names:
            out.append(f"{why}: {', '.join(names)}")
    return out
