from app.core.clock import utcnow
from app.domain.password_reset import VALID_FOR, PasswordReset


def test_baglanti_suresi_dolunca_gecersizdir():
    now = utcnow()
    assert PasswordReset(email="a", id="1", requested_at=now).is_valid(now)
    assert not PasswordReset(email="a", id="1", requested_at=now - VALID_FOR).is_valid(now)
