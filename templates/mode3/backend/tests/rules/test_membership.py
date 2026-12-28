import pytest

from app.core.clock import utcnow
from app.domain.membership import INVITATION_VALID_FOR, Invitation, LastAdmin, Membership, Role


@pytest.mark.parametrize("change", [lambda m: m.change_role(Role.SALES, 0), lambda m: m.ensure_admin_remains(0)])
def test_son_yonetici_kaldirilamaz(change):
    member = Membership(id="1", role=Role.ADMIN)
    with pytest.raises(LastAdmin):
        change(member)
    assert member.role == Role.ADMIN


def test_baska_yonetici_varsa_veya_yonetici_kaliyorsa_degisir():
    member = Membership(id="1", role=Role.ADMIN)
    member.change_role(Role.ADMIN, 0)
    member.change_role(Role.SALES, 1)
    member.ensure_admin_remains(0)
    member.change_role(Role.MANAGER, 0)
    assert member.role == Role.MANAGER


def test_davet_suresi_dolunca_gecersizdir():
    now = utcnow()
    assert Invitation(id="1", created_at=now).is_valid(now)
    assert not Invitation(id="1", created_at=now - INVITATION_VALID_FOR).is_valid(now)
