from dataclasses import dataclass


@dataclass
class MediaOut:
    id: str
    title: str
    seconds: int


@dataclass
class MediaPage:
    items: list[MediaOut]


@dataclass
class LinkOut:
    url: str
