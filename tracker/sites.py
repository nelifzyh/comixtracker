"""Preset situs. Di comics.yaml cukup tulis `site: madarascans`.
Bisa di-override per item (adapter, render_list, render_verify, verify)."""
from urllib.parse import urlparse

PRESETS = {
    "ikiru": {"adapter": "ikiru", "render_list": False, "render_verify": False, "verify": True},
    "madarascans": {"adapter": "wp_reader", "render_list": False, "render_verify": True, "verify": True},
    "thunderscans": {"adapter": "wp_reader", "render_list": False, "render_verify": True, "verify": True},
    "kaynscans": {"adapter": "kayn", "render_list": False, "render_verify": True, "verify": True},
    # Semua chapter Comix gratis -> tidak perlu verifikasi gambar. Halamannya butuh JavaScript.
    "comix": {"adapter": "generic", "render_list": True, "render_verify": True, "verify": False, "wait_for": "a.mchap-row__primary, a[href*='-chapter-']"},
    # Vortex memakai halaman yang dirender JavaScript dan dapat menampilkan challenge Cloudflare.
    # Playwright hanya memberi kesempatan challenge ringan selesai; tidak membypass CAPTCHA/anti-bot.
    "vortexscans": {"adapter": "vortex", "render_list": True, "render_verify": True, "verify": True, "wait_for": "a[href*='/chapter-']"},
    # Valir juga diproses sebagai halaman JavaScript; parser generic mengambil link chapter-nya.
    "valirscans": {"adapter": "generic", "render_list": True, "render_verify": True, "verify": True},
    "qimanga": {"adapter": "qimanga", "render_list": False, "render_verify": True, "verify": True},
    "generic": {"adapter": "generic", "render_list": False, "render_verify": True, "verify": True},
}


ALIASES = {"qiscan": "qimanga", "qiscans": "qimanga", "madara": "madarascans", "thunder": "thunderscans", "kayn": "kaynscans"}


def _with_scheme(url: str) -> str:
    url = (url or "").strip()
    return url if url.startswith(("http://", "https://")) else f"https://{url}"


def resolve(item: dict) -> dict:
    """Gabungkan preset + override dari yaml. Hasil selalu punya key 'name'."""
    site = ALIASES.get(item.get("site", "generic"), item.get("site", "generic"))
    if "url" not in item or not item["url"]:
        raise ValueError(f"item '{site}' tidak punya url")
    if site not in PRESETS:
        raise ValueError(f"site '{site}' tidak dikenal. Pilihan: {', '.join(PRESETS)}")
    cfg = dict(PRESETS[site])
    for k in ("adapter", "render_list", "render_verify", "verify", "wait_for"):
        if k in item:
            cfg[k] = item[k]
    cfg["name"] = item.get("name") or site
    cfg["url"] = _with_scheme(item["url"])
    cfg["mirrors"] = [_with_scheme(u) for u in item.get("mirrors", [])]
    cfg["offset"] = float(item.get("offset", 0))
    cfg["host"] = urlparse(cfg["url"]).netloc
    return cfg
