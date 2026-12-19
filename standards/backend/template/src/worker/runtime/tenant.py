"""İş koşmadan önce kiracı ve istek bağlamını kurar."""

from app.core.context import bound


def wrap(handler):
    def inner(container, job):
        tenant = job.get("tenant_id") if isinstance(job, dict) else None
        job_id = job.get("id") if isinstance(job, dict) else None
        with bound(tenant_id=tenant, request_id=job_id, correlation_id=job_id):
            return handler(container, job)
    return inner
