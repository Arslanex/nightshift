"""İş kirası: koşullu güncellemeyle kuyruk. Worker Container.queue üzerinden kullanır."""

from datetime import datetime, timedelta

from app.core.ids import new_id


class JobLease:
    """Bellek içi kira: claim pending işi kilitler, süre bitince yeniden alınır."""

    def __init__(self, client, clock) -> None:
        self._rows = client.collection("jobs")
        self._clock = clock

    def enqueue(self, kind: str, payload: str, tenant_id: str | None) -> str:
        job_id = new_id()
        self._rows.append({"id": job_id, "kind": kind, "payload": payload, "tenant_id": tenant_id,
                           "status": "pending", "lease_until": None, "attempts": 0})
        return job_id

    def claim(self) -> dict | None:
        now = self._clock.now()
        for row in self._rows:
            leased = row["status"] == "leased" and row["lease_until"] and row["lease_until"] > now
            if row["status"] == "pending" or (row["status"] == "leased" and not leased):
                row["status"] = "leased"
                row["attempts"] += 1
                row["lease_until"] = now + timedelta(minutes=5)
                return dict(row)
        return None

    def done(self, job_id: str) -> None:
        for row in self._rows:
            if row["id"] == job_id:
                row["status"] = "done"
                row["lease_until"] = None

    def fail(self, job_id: str) -> None:
        for row in self._rows:
            if row["id"] == job_id:
                row["status"] = "failed" if row["attempts"] >= 5 else "pending"
                row["lease_until"] = None
