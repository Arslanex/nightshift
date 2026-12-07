from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    max_seconds: int = 3 * 60 * 60
    bucket: str = "videos"
