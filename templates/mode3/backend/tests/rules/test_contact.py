from datetime import datetime, timezone

import pytest

from app.domain.contact import Contact, ContactArchived

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_arsivlenmis_kisi_degistirilemez_ve_yeniden_arsivlenemez():
    contact = Contact(id="1", tenant_id="t", name="a", owner_id="x")
    contact.ensure_open()
    contact.archive(NOW)
    assert contact.archived_at == NOW
    for change in (contact.ensure_open, lambda: contact.archive(NOW)):
        with pytest.raises(ContactArchived):
            change()
