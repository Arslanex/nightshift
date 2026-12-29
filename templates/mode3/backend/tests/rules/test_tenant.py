import pytest

from app.domain.tenant import Tenant, TenantSuspended


def test_yalniz_calisan_kuruma_girilir():
    Tenant(id="1", status="active").ensure_active()
    with pytest.raises(TenantSuspended):
        Tenant(id="1", status="suspended").ensure_active()
