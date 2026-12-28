from datetime import timedelta

from app.core.clock import utcnow
from app.domain.job import LEASE, MAX_ATTEMPTS, Job, JobKind
from app.workers.handlers import PLATFORM_HANDLERS, TENANT_HANDLERS, TENANT_SCHEDULE


def _job(**fields) -> Job:
    return Job(**{"id": "1", "kind": "x", "payload": {}, "status": "pending", "attempts": 0, "run_at": utcnow(), **fields})


def test_her_is_turunun_karsiligi_vardir():
    assert {*PLATFORM_HANDLERS, *TENANT_HANDLERS} == set(JobKind)
    assert not {*PLATFORM_HANDLERS} & {*TENANT_HANDLERS}
    assert {kind for _, kind in TENANT_SCHEDULE} <= {*TENANT_HANDLERS}


def test_alinan_is_sureyle_kilitlenir_ve_deneme_basta_sayilir():
    now, job = utcnow(), _job()
    assert job.take(now) and (job.attempts, job.locked_until) == (1, now + LEASE)


def test_hata_bekletir_son_denemede_birakir():
    now, job = utcnow(), _job(attempts=1)
    job.fail("X", now)
    assert (job.status, job.run_at, job.locked_until) == ("pending", now + timedelta(seconds=30), None)
    job.attempts = MAX_ATTEMPTS
    job.fail("X", now)
    assert job.status == "failed"


def test_sureci_her_seferinde_dusuren_is_sonunda_birakilir():
    job = _job(attempts=MAX_ATTEMPTS)
    assert not job.take(utcnow()) and job.status == "failed"
