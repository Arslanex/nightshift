from dataclasses import dataclass


@dataclass
class MediaIn:
    title: str
    key: str
    seconds: int


@dataclass
class MediaOut:
    id: str
    title: str
    seconds: int


@dataclass
class MediaPageOut:
    items: list[MediaOut]


@dataclass
class LinkOut:
    url: str
