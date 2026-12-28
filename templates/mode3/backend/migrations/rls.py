"""Kurum tablosunun koruması. Tabloyu açan migration, aynı dosyada bunu çağırır."""

from alembic import op


def protect_tenant_table(table: str) -> None:
    scope = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')"  # kapsam yoksa hiçbir satır
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({scope}) WITH CHECK ({scope})")
