"""İş kirası: koşullu güncellemeyle kuyruk."""


class JobLease:
    """Bellek içi kira: claim pending işi kilitler."""

    def __init__(self, client) -> None:
        self._rows = client.collections.setdefault("jobs", [])

    def enqueue(self, kind: str, payload: str, tenant_id: str | None) -> str:
        job_id = f"j{len(self._rows) + 1}"
        self._rows.append({"id": job_id, "kind": kind, "payload": payload, "tenant_id": tenant_id,
                           "status": "pending"})
        return job_id

    def claim(self) -> dict | None:
        for row in self._rows:
            if row["status"] == "pending":
                row["status"] = "leased"
                return dict(row)
        return None
