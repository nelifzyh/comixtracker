import re

from .models import Chapter

# "Chapter 31", "Ch. 5.5", "Bab 12" di awal teks
LEAD_RE = re.compile(r"^\s*(?:chapter|ch\.?|bab)\s*(\d+(?:\.\d+)?)", re.I)
# di mana saja dalam teks
TEXT_RE = re.compile(r"(?<![a-z])(?:chapter|ch\.?|bab)\s*(\d+(?:\.\d+)?)", re.I)
# di dalam URL: /chapter/31, -chapter-24/, /123-chapter-5
HREF_RE = re.compile(r"(?<![a-z])(?:chapter|ch|bab)[-_/]?(\d+(?:\.\d+)?)", re.I)

LOCK_CLASS_RE = re.compile(
    r"(?:^|[-_ ])(?:lock|locked|premium|paid|coin|coins|vip)(?:$|[-_ ])", re.I
)
# "Locked", "Terkunci", "Premium", "Unlocks Dec 17", gembok. "Unlocked" TIDAK cocok.
LOCK_TEXT_RE = re.compile(
    r"\blocked\b|\bterkunci\b|\bpremium\b|\bunlocks\b|🔒", re.I
)


def fmt_number(n: float) -> str:
    return "%g" % n


def looks_locked(el) -> bool:
    """Heuristik: elemen (kartu/baris chapter) tampak terkunci/berbayar."""
    if el is None:
        return False
    nodes = [el] + list(el.find_all(True))
    for node in nodes:
        classes = " ".join(node.get("class", []) or [])
        if classes and LOCK_CLASS_RE.search(classes):
            return True
        for attr in node.attrs:
            if "lock" in str(attr).lower() and "unlock" not in str(attr).lower():
                if str(node.get(attr)).lower() not in ("false", "0", ""):
                    return True
    return bool(LOCK_TEXT_RE.search(el.get_text(" ", strip=True)))


def card_of(a, is_chapter_href, max_up: int = 6):
    """Naik dari <a> ke elemen terbesar yang hanya memuat chapter ini
    (supaya kita bisa membaca teks 'Locked', harga, dsb. di sekitarnya)."""
    node = a
    for _ in range(max_up):
        parent = node.parent
        if parent is None or parent.name in ("body", "html", "[document]"):
            break
        hrefs = {
            x["href"].split("?")[0]
            for x in parent.find_all("a", href=True)
            if is_chapter_href(x["href"])
        }
        if len(hrefs) > 1:
            break
        node = parent
    return node


def dedupe(chapters: list[Chapter]) -> list[Chapter]:
    """Satu entri per nomor chapter; kalau dobel, pilih yang tidak terkunci."""
    best: dict[float, Chapter] = {}
    for ch in chapters:
        prev = best.get(ch.number)
        if prev is None or (prev.locked and not ch.locked):
            best[ch.number] = ch
    return sorted(best.values(), key=lambda c: c.number, reverse=True)


def latest_free(chapters: list[Chapter]) -> Chapter | None:
    free = [c for c in chapters if not c.locked and c.url]
    return max(free, key=lambda c: c.number) if free else None
