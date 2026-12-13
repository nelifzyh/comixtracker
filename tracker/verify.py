"""Verifikasi bahwa sebuah chapter benar-benar bisa dibaca (ada gambar, bukan paywall/login)."""
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .fetch import BlockedError, FetchError, Page, fetch
from .models import Verdict

IMG_EXT = re.compile(r"\.(?:jpe?g|png|webp|avif)(?:$|[?#])", re.I)
SCRIPT_IMG = re.compile(r"https?://[^\s\"'\\<>]+?\.(?:jpe?g|png|webp|avif)", re.I)
SKIP_IMG = re.compile(
    r"logo|avatar|icon|banner|favicon|sprite|emoji|cover|thumb|donation|gravatar|readerarea|placeholder",
    re.I,
)
PAYWALL_RE = re.compile(
    r"(?:log ?in|sign ?in|masuk)\s+(?:to|untuk)\s+(?:read|unlock|baca|view)"
    r"|unlock (?:this )?chapter|buy (?:with )?coins|this chapter is locked"
    r"|chapter (?:ini )?terkunci|premium (?:only|chapter)",
    re.I,
)
LOGIN_PATH_RE = re.compile(r"/(?:login|signin|sign-in|auth|masuk)(?:/|\?|$)", re.I)


def _skip(url: str) -> bool:
    tail = "/".join(url.split("?")[0].rsplit("/", 2)[-2:])
    return bool(SKIP_IMG.search(tail))


def count_images(html: str) -> int:
    """Hitung gambar halaman komik: dari <img> dan dari URL gambar di dalam <script>
    (banyak tema membaca daftar gambar dari JSON di script)."""
    soup = BeautifulSoup(html, "html.parser")
    urls: set[str] = set()
    for img in soup.find_all("img"):
        for attr in ("src", "data-src", "data-lazy-src", "data-original", "data-cfsrc"):
            v = img.get(attr)
            if v and IMG_EXT.search(v) and not _skip(v):
                urls.add(v.split("?")[0])
    for s in soup.find_all("script"):
        txt = (s.string or s.get_text() or "").replace("\\/", "/")
        for m in SCRIPT_IMG.finditer(txt):
            if not _skip(m.group(0)):
                urls.add(m.group(0).split("?")[0])
    return len(urls)


def visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return soup.get_text(" ", strip=True)


def _judge(page: Page, orig_url: str, min_images: int) -> Verdict:
    n = count_images(page.html)
    if n >= min_images:
        return Verdict("ok", n, f"{n} gambar terdeteksi")
    if LOGIN_PATH_RE.search(urlparse(page.final_url).path) and not LOGIN_PATH_RE.search(
        urlparse(orig_url).path
    ):
        return Verdict("locked", n, "di-redirect ke halaman login")
    m = PAYWALL_RE.search(visible_text(page.html))
    if m:
        return Verdict("locked", n, f"teks paywall: '{m.group(0)}'")
    return Verdict("inconclusive", n, f"hanya {n} gambar terdeteksi")


def verify_chapter(
    url: str, render_fallback: bool = False, min_images: int = 3, delay: float = 1.5
) -> Verdict:
    try:
        verdict = _judge(fetch(url, render=False, delay=delay), url, min_images)
        if verdict.status != "ok" and render_fallback:
            verdict = _judge(fetch(url, render=True, delay=delay), url, min_images)
        return verdict
    except BlockedError as e:
        return Verdict("inconclusive", 0, f"diblok: {e}")
    except FetchError as e:
        return Verdict("inconclusive", 0, f"gagal membuka halaman: {e}")
