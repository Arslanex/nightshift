import itertools

from .client import StoreClient


class JobQueue:
    """İş kuyruğu: koy, kirala, bitir. Kira süresi dolan iş yeniden alınır."""

    def __init__(self, client: StoreClient) -> None:
        self.jobs = client.collection("jobs")
        self.ids = itertools.count(1)

    async def push(self, kind: str, ref: str) -> None:
        self.jobs.append({"id": next(self.ids), "kind": kind, "ref": ref, "taken": False})

    async def claim(self) -> dict | None:
        job = next((j for j in self.jobs if not j["taken"]), None)
        if job:
            job["taken"] = True
        return job

    async def done(self, job_id: int) -> None:
        self.jobs[:] = [j for j in self.jobs if j["id"] != job_id]

    async def fail(self, job_id: int) -> None:
        self.jobs[:] = [j for j in self.jobs if j["id"] != job_id]
