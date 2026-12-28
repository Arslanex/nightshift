from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    """İşlemi yapan. Rolün ne anlama geldiği burada değil, domain/access.py içinde yazar."""

    user_id: str
    role: str

    @classmethod
    def system(cls) -> "Actor":
        """Komut satırı ve arka plan işi. Neyi yapabileceği yine access.py'dedir."""
        return cls(user_id="system", role="system")
