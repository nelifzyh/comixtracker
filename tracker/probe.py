"""Uji sekali jalan: apakah tiap situs bisa diakses (dari GitHub Actions), apakah parser-nya
menemukan chapter, dan apakah deteksi terkunci/gratis masuk akal.

Hasil: probe_out/report.md + HTML mentah tiap halaman (untuk memperbaiki selector)."""
import re
import sys
from pathlib import Path

import yaml

from . import core
from .adapters import ADAPTERS
from .fetch import fetch
from .sites import resolve
from .util import fmt_number, latest_free
from .verify import verify_chapter, visible_text

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "probe_out"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def save_html(name: str, html: str) -> str:
    p = OUT / f"{name}.html"
    p.write_text(html[:600_000], encoding="utf-8", errors="ignore")
    return p.name


def probe_item(label: str, item: dict, settings: dict, lines: list[str], comic: str = "") -> None:
    cfg = resolve(item)
    lines.append(f"\n### {label} — `{cfg['name']}`\n- URL: {cfg['url']}")
    lines.append(f"- adapter: `{cfg['adapter']}`, render_list={cfg['render_list']}, verify={cfg['verify']}")
    try:
        page = fetch(cfg["url"], render=cfg["render_list"], delay=settings["request_delay"], wait_selector=cfg.get("wait_for"))
    except Exception as e:  # noqa: BLE001
        lines.append(f"- ❌ GAGAL mengambil halaman: {e}")
        return
    fname = save_html(f"{slug(comic)}-{slug(label)}-{slug(cfg['name'])}-list", page.html)
    lines.append(f"- ✅ HTTP {page.status}, {len(page.html):,} byte (disimpan: {fname})")

    chapters = ADAPTERS[cfg["adapter"]](page.html, page.final_url, cfg["url"])
    if not chapters:
        lines.append("- ❌ Parser tidak menemukan chapter. Periksa file HTML di atas dan sesuaikan adapter.")
        lines.append(f"- teks halaman (awal): {visible_text(page.html)[:300]!r}")
        return
    free = [c for c in chapters if not c.locked]
    locked = [c for c in chapters if c.locked]
    lines.append(f"- chapter terdeteksi: {len(chapters)} (gratis {len(free)}, terkunci {len(locked)})")
    top = latest_free(chapters)
    lines.append(f"- gratis tertinggi: **{fmt_number(top.number) if top else '-'}**")
    lines.append(
        "- 6 teratas: "
        + ", ".join(
            f"{fmt_number(c.number)}{' 🔒' if c.locked else ''}{' (' + c.note + ')' if c.note else ''}"
            for c in chapters[:6]
        )
    )

    def check(tag: str, ch) -> None:
        if not ch or not ch.url:
            return
        if not cfg["verify"]:
            lines.append(f"- (verifikasi chapter dilewati: verify=false untuk {cfg['name']})")
            return
        v = verify_chapter(
            ch.url,
            render_fallback=cfg["render_verify"],
            min_images=settings["min_images"],
            delay=settings["request_delay"],
        )
        lines.append(f"- verifikasi chapter {tag} {fmt_number(ch.number)}: **{v.status}** — {v.reason} ({ch.url})")
        lines.append(f"  - contoh gambar: {', '.join(v.sample) or '-'}")
        lines.append(f"  - teks paywall di halaman: {v.hint or '(tidak ada)'}")

    check("gratis terbaru", top)
    # contoh chapter terkunci -> memastikan verifikasi memang menolaknya
    check("TERKUNCI (kontrol)", max(locked, key=lambda c: c.number) if locked else None)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    config = yaml.safe_load((ROOT / "comics.yaml").read_text(encoding="utf-8")) or {}
    settings = {**core.DEFAULTS, **(config.get("settings") or {})}
    lines = ["# Laporan probe\n"]
    for comic in config.get("comics") or []:
        lines.append(f"\n## {comic['title']}")
        cur = comic.get("current") or {}
        if cur.get("url"):
            probe_item("saat-ini", cur, settings, lines, comic["title"])
        for w in comic.get("watch") or []:
            probe_item("pantau", w, settings, lines, comic["title"])
    report = "\n".join(lines) + "\n"
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())