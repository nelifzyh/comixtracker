"""Parser daftar chapter per jenis situs.

Setiap adapter: (html, base_url, series_url) -> list[Chapter]
Chapter.locked = True kalau berbayar / butuh login / belum dibuka.
"""
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .models import Chapter
from .util import (
    HREF_RE,
    LEAD_RE,
    TEXT_RE,
    card_of,
    dedupe,
    looks_locked,
)

import re


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _real_href(a) -> str:
    href = (a.get("href") if a else "") or ""
    href = href.strip()
    return "" if href.startswith(("#", "javascript:")) else href


# --- Ikiru -------------------------------------------------------------------
_IKIRU_HREF = re.compile(r"/chapter/(\d+(?:\.\d+)?)/?$")


def ikiru(html: str, base: str, series_url: str = "") -> list[Chapter]:
    soup = _soup(html)
    out = []
    for a in soup.find_all("a", href=True):
        m = _IKIRU_HREF.search(a["href"].split("?")[0])
        if not m:
            continue
        out.append(Chapter(float(m.group(1)), urljoin(base, a["href"]), looks_locked(a)))
    if not out:  # cadangan: "Terbaru chapter 31"
        m = re.search(r"Terbaru\s+chapter\s+(\d+(?:\.\d+)?)", soup.get_text(" ", strip=True), re.I)
        if m:
            out.append(Chapter(float(m.group(1)), None, False, "dari teks 'Terbaru chapter'"))
    return dedupe(out)


# --- WordPress tema "mangareader" (Madarascans, Thunderscans, dll) -------------
def wp_reader(html: str, base: str, series_url: str = "") -> list[Chapter]:
    """Chapter terkunci = baris <li> TANPA link (hanya teks + harga koin)."""
    soup = _soup(html)
    out = []
    for li in soup.find_all("li"):
        if li.find("li"):
            continue
        m = LEAD_RE.match(li.get_text(" ", strip=True))
        if not m:
            continue
        href = _real_href(li.find("a", href=True))
        locked = (not href) or looks_locked(li)
        out.append(Chapter(float(m.group(1)), urljoin(base, href) if href else None, locked))
    return dedupe(out)


# --- Kaynscans (Next.js) -------------------------------------------------------
_KAYN_HREF = re.compile(r"/chapter/(\d+(?:\.\d+)?)/?$")
_UNLOCK_RE = re.compile(r"Unlocks\s+([A-Za-z]{3,9}\s+\d{1,2})", re.I)


def kayn(html: str, base: str, series_url: str = "") -> list[Chapter]:
    soup = _soup(html)
    is_ch = lambda h: bool(_KAYN_HREF.search(h.split("?")[0]))  # noqa: E731
    anchors = [a for a in soup.find_all("a", href=True) if is_ch(a["href"])]
    titled = [a for a in anchors if LEAD_RE.match(a.get_text(" ", strip=True))]
    out = []
    for a in titled or anchors:
        m = _KAYN_HREF.search(a["href"].split("?")[0])
        card = card_of(a, is_ch)
        locked = looks_locked(card)
        note = ""
        if locked:
            u = _UNLOCK_RE.search(card.get_text(" ", strip=True))
            note = f"terbuka {u.group(1)}" if u else ""
        out.append(Chapter(float(m.group(1)), urljoin(base, a["href"]), locked, note))
    return dedupe(out)


# --- QiManga ---------------------------------------------------------------------
_QI_HREF = re.compile(r"/chapter-(\d+(?:\.\d+)?)/?$")
# teks kartu: "Chapter 131 Chapter 131 Oct 21 50" -> angka di ujung setelah tanggal = harga koin?
_QI_TRAILING = re.compile(r"(?:\bago|\b[A-Z][a-z]{2}\s+\d{1,2})\s+(\d+)\s*$")
QI_PRICE_MIN = 10  # angka kecil (1, 2, 4) = bukan harga (kemungkinan jumlah komentar)


def qimanga(html: str, base: str, series_url: str = "") -> list[Chapter]:
    """Heuristik: chapter berbayar punya angka harga (>=10) di ujung baris chapter.
    Ini tebakan dari pola teks; konfirmasi lewat probe."""
    soup = _soup(html)
    out = []
    for a in soup.find_all("a", href=True):
        m = _QI_HREF.search(a["href"].split("?")[0])
        if not m:
            continue
        text = a.get_text(" ", strip=True)
        t = _QI_TRAILING.search(text)
        price = int(t.group(1)) if t else 0
        locked = looks_locked(a) or price >= QI_PRICE_MIN or a.find("app-flame-icon") is not None
        out.append(
            Chapter(float(m.group(1)), urljoin(base, a["href"]), locked, f"harga {price}" if price >= QI_PRICE_MIN else "")
        )
    return dedupe(out)


# --- Generic (cadangan untuk situs lain) ---------------------------------------
def generic(html: str, base: str, series_url: str = "") -> list[Chapter]:
    soup = _soup(html)
    slug = urlparse(series_url).path.rstrip("/").split("/")[-1] if series_url else ""
    is_ch = lambda h: bool(HREF_RE.search(h))  # noqa: E731

    def collect(use_slug: bool) -> list[Chapter]:
        res = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if not is_ch(href) or href.startswith(("#", "javascript:")):
                continue
            if use_slug and slug and slug not in href:
                continue
            text = a.get_text(" ", strip=True)
            m = LEAD_RE.match(text) or TEXT_RE.search(text) or HREF_RE.search(href)
            if not m:
                continue
            res.append(
                Chapter(float(m.group(1)), urljoin(base, href), looks_locked(card_of(a, is_ch)))
            )
        return res

    out = collect(True) or collect(False)
    return dedupe(out)


# --- Vortex Scans ------------------------------------------------------------
def vortex(html: str, base: str, series_url: str = "") -> list[Chapter]:
    """Parse Vortex chapter links.

    Vortex adds UI/status markers to the newest chapter card which can make the
    generic ancestor-based lock heuristic report a false positive. Access is
    still checked later by verify_chapter, so chapter links are treated as
    candidates here and the page verifier remains the source of truth.
    """
    soup = _soup(html)
    slug = urlparse(series_url).path.rstrip("/").split("/")[-1] if series_url else ""
    out = []
    for a in soup.find_all("a", href=True):
        href = _real_href(a)
        if not href or "/chapter-" not in href:
            continue
        if slug and slug not in href:
            continue
        m = HREF_RE.search(href)
        if not m:
            continue
        out.append(Chapter(float(m.group(1)), urljoin(base, href), False))
    return dedupe(out)


ADAPTERS = {
    "ikiru": ikiru,
    "wp_reader": wp_reader,
    "kayn": kayn,
    "qimanga": qimanga,
    "generic": generic,
    "vortex": vortex,
}
