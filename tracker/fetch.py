"""Ambil halaman: requests biasa, atau Playwright (browser headless) untuk situs JavaScript."""
import atexit
import re
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import requests

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,id;q=0.8",
}


class FetchError(Exception):
    pass


class BlockedError(FetchError):
    """Situs menolak (Cloudflare / anti-bot / rate limit)."""


@dataclass
class Page:
    html: str
    status: int
    final_url: str


_session = requests.Session()
_session.headers.update(HEADERS)
_last_request = 0.0


def _throttle(delay: float) -> None:
    global _last_request
    wait = delay - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    _last_request = time.time()


_CHALLENGE_TITLE = re.compile(r"<title>\s*(?:just a moment|attention required|performing security verification)", re.I)


def _looks_like_challenge(status: int, html: str) -> bool:
    """Halaman tantangan Cloudflare. Dikenali dari <title> (bukan ukuran: halaman
    tantangan bisa >40KB, dan probe membuktikannya di comix.li)."""
    return status in (403, 429, 503) or _challenge_html(html)


def _challenge_html(html: str) -> bool:
    head = html[:8000].lower()
    if _CHALLENGE_TITLE.search(head):
        return True
    marker = any(m in head for m in ("cf-chl", "cf-browser-verification", "performing security verification"))
    return marker and len(html) < 60000


def fetch_static(url: str, delay: float = 1.5, timeout: int = 30, retries: int = 2) -> Page:
    last: Exception | None = None
    for attempt in range(retries + 1):
        _throttle(delay)
        try:
            r = _session.get(url, timeout=timeout, allow_redirects=True)
        except requests.RequestException as e:
            last = FetchError(f"{urlparse(url).netloc}: {e}")
            time.sleep(2 * (attempt + 1))
            continue
        if _looks_like_challenge(r.status_code, r.text):
            raise BlockedError(f"{urlparse(url).netloc}: diblok (HTTP {r.status_code})")
        if r.status_code >= 400:
            last = FetchError(f"{urlparse(url).netloc}: HTTP {r.status_code}")
            if r.status_code < 500:
                break
            time.sleep(2 * (attempt + 1))
            continue
        return Page(r.text, r.status_code, r.url)
    raise last or FetchError(f"gagal mengambil {url}")


_pw = None
_browser = None


def _close_browser() -> None:
    global _pw, _browser
    try:
        if _browser:
            _browser.close()
        if _pw:
            _pw.stop()
    except Exception:
        pass
    _browser = _pw = None


def fetch_rendered(url: str, delay: float = 1.5, timeout: int = 45, wait_selector: str | None = None) -> Page:
    """Buka halaman seperti browser biasa (tanpa login) dan ambil HTML setelah JS jalan."""
    global _pw, _browser
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise FetchError(
            "Playwright belum terpasang (pip install playwright && playwright install chromium)"
        ) from e

    _throttle(delay)
    if _browser is None:
        _pw = sync_playwright().start()
        _browser = _pw.chromium.launch(headless=True)
        atexit.register(_close_browser)

    ctx = _browser.new_context(user_agent=UA, locale="en-US")
    page = ctx.new_page()
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        # Cloudflare: "Verification successful. Waiting for ..." -> tunggu sampai halaman asli muncul
        for _ in range(20):
            title = (page.title() or "").lower()
            if not re.match(r"\s*(just a moment|attention required|performing security)", title):
                break
            page.wait_for_timeout(1500)
        if wait_selector:  # tunggu sampai daftar chapter benar-benar muncul (dimuat via JS)
            try:
                page.wait_for_selector(wait_selector, timeout=25000)
            except Exception:
                pass
        for _ in range(6):  # scroll supaya gambar lazy-load muncul
            page.mouse.wheel(0, 4000)
            page.wait_for_timeout(400)
        html = page.content()
        status = resp.status if resp else 0
        final = page.url
        # Cloudflare menjawab navigasi awal dengan 403 walau challenge-nya lolos dan halaman asli
        # sudah tampil. Kalau HTML akhir bukan halaman challenge, status awal itu diabaikan.
        if status in (403, 429, 503) and not _challenge_html(html):
            status = 200
    except Exception as e:
        raise FetchError(f"{urlparse(url).netloc}: render gagal: {e}") from e
    finally:
        ctx.close()

    if _looks_like_challenge(status, html):
        raise BlockedError(f"{urlparse(url).netloc}: diblok (HTTP {status})")
    if status >= 400:
        raise FetchError(f"{urlparse(url).netloc}: HTTP {status}")
    return Page(html, status, final)


def fetch(url: str, render: bool = False, delay: float = 1.5, wait_selector: str | None = None) -> Page:
    if render:
        return fetch_rendered(url, delay, wait_selector=wait_selector)
    return fetch_static(url, delay)