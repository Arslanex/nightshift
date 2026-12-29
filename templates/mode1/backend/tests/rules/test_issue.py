from datetime import datetime, timezone

import pytest

from app.domain.issue import Issue, IssueAlreadyPublished, IssueStatus

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _draft() -> Issue:
    return Issue(id="1", title="t", body="b", status=IssueStatus.DRAFT)  # veritabanı gerekmez


def test_taslak_yayinlanir():
    issue = _draft()
    issue.publish(NOW)
    assert issue.status == IssueStatus.PUBLISHED
    assert issue.published_at == NOW


def test_yayinlanmis_bulten_ikinci_kez_yayinlanamaz():
    issue = _draft()
    issue.publish(NOW)
    with pytest.raises(IssueAlreadyPublished):
        issue.publish(NOW)


def test_taslak_herkese_acik_degildir():
    assert not _draft().is_public
