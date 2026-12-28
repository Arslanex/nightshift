import pytest

from app.domain.login_attempt import MAX_ATTEMPTS, LoginAttempt, TooManyAttempts


def test_sinira_kadar_izin_verilir_sonrasi_reddedilir():
    LoginAttempt(email="a", count=MAX_ATTEMPTS).ensure_allowed()
    with pytest.raises(TooManyAttempts):
        LoginAttempt(email="a", count=MAX_ATTEMPTS + 1).ensure_allowed()
