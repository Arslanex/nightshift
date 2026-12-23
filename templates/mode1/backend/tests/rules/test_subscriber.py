from datetime import datetime, timezone

from app.domain.subscriber import Subscriber, SubscriberStatus


def _subscriber() -> Subscriber:
    return Subscriber(
        id="1",
        email="a@example.com",
        status=SubscriberStatus.ACTIVE,
        unsubscribe_token="t" * 32,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_cikan_abone_aktif_degildir():
    assert not _subscriber().unsubscribe().is_active


def test_cikan_abone_yeniden_aktif_olur_ve_kimligi_degismez():
    back = _subscriber().unsubscribe().reactivate()
    assert back.is_active
    assert back.id == "1" and back.unsubscribe_token == "t" * 32
