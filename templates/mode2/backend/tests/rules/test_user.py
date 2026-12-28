import pytest

from app.domain.user import LastAdmin, Role, User, token_hash


def _user(role=Role.ADMIN, active=True) -> User:
    return User(id="1", role=role, active=active)


def test_belirtec_ozeti_belirtecin_kendisi_degildir_ve_sabittir():
    assert token_hash("abc") != "abc" and token_hash("abc") == token_hash("abc") and len(token_hash("abc")) == 64


@pytest.mark.parametrize("change", [lambda u: u.change_role(Role.SALES, 0), lambda u: u.deactivate(0)])
def test_son_etkin_yonetici_kaldirilamaz(change):
    user = _user()
    with pytest.raises(LastAdmin):
        change(user)
    assert user.role == Role.ADMIN and user.active


def test_baska_yonetici_varsa_kaldirilir():
    demoted, closed = _user(), _user()
    demoted.change_role(Role.SALES, 1)
    closed.deactivate(1)
    assert demoted.role == Role.SALES and not closed.active


def test_yonetici_olmayan_veya_yonetici_kalan_etkilenmez():
    _user(Role.SALES).deactivate(0)
    _user(active=False).change_role(Role.SALES, 0)
    _user().change_role(Role.ADMIN, 0)
