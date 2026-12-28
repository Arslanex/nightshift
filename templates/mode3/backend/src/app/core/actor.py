from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    """İşlemi yapan ve çalıştığı kurum. Kurumu olmayan kimlik Actor değildir; yalnız user_id'dir."""

    user_id: str
    tenant_id: str
    role: str

    @classmethod
    def system(cls, tenant_id: str) -> "Actor":
        """Arka plan işi. Yalnız worker üretir; neyi yapabileceği access.py'dedir."""
        return cls(user_id="system", tenant_id=tenant_id, role="system")
