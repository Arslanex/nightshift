from datetime import datetime, timezone

import pytest

from app.domain.issue import Issue, IssueAlreadyPublished, IssueStatus

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_taslak_yayinlanir():
    draft = Issue(id="1", title="t", body="b", status=IssueStatus.DRAFT)
    published = draft.publish(NOW)
    assert published.status is IssueStatus.PUBLISHED
    assert published.published_at == NOW
    assert draft.status is IssueStatus.DRAFT  # kayıt değişmez; yenisi döner


def test_yayinlanmis_bulten_ikinci_kez_yayinlanamaz():
    published = Issue(id="1", title="t", body="b", status=IssueStatus.DRAFT).publish(NOW)
    with pytest.raises(IssueAlreadyPublished):
        published.publish(NOW)


def test_taslak_herkese_acik_degildir():
    assert not Issue(id="1", title="t", body="b", status=IssueStatus.DRAFT).is_public
