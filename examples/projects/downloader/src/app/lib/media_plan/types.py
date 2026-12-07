from dataclasses import dataclass


@dataclass(frozen=True)
class MediaPlan:
    url: str
    format: str
