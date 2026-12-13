from dataclasses import dataclass


@dataclass
class Chapter:
    number: float
    url: str | None = None
    locked: bool = False
    note: str = ""


@dataclass
class Verdict:
    status: str  # "ok" | "locked" | "inconclusive"
    images: int = 0
    reason: str = ""
