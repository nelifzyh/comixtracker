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
    sample: tuple = ()  # contoh URL gambar yang terhitung (untuk diagnosis di probe)
    hint: str = ""  # teks paywall yang ditemukan di halaman (walau gambar cukup)