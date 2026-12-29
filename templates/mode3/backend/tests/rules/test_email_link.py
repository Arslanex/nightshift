from app.core.clock import utcnow
from app.domain.email_link import VALID_FOR, EmailLink


def test_baglanti_suresi_dolunca_gecersizdir():
    now = utcnow()
    assert EmailLink(email="a", id="1", requested_at=now).is_valid(now)
    assert not EmailLink(email="a", id="1", requested_at=now - VALID_FOR).is_valid(now)
