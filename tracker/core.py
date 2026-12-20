"""Logika utama: bandingkan chapter 'saat ini' (situs A) dengan chapter gratis di situs pantauan."""
from .adapters import ADAPTERS
from .fetch import fetch
from .models import Chapter
from .notify import esc
from .sites import resolve
from .util import fmt_number, latest_free
from .verify import verify_chapter

DEFAULTS = {
    "min_images": 3,
    "notify_unverified": True,
    "alert_after_failures": 3,
    "request_delay": 1.5,
    "max_verify_candidates": 3,
}


def get_chapters(item: dict, settings: dict) -> list[Chapter]:
    """Ambil daftar chapter dari sebuah situs (coba url utama, lalu mirror)."""
    cfg = resolve(item)
    last_err: Exception | None = None
    for url in [cfg["url"], *cfg["mirrors"]]:
        try:
            page = fetch(url, render=cfg["render_list"], delay=settings["request_delay"], wait_selector=cfg.get("wait_for"))
            chapters = ADAPTERS[cfg["adapter"]](page.html, page.final_url or url, url)
            if not chapters:
                raise ValueError(
                    "tidak ada chapter terdeteksi (struktur HTML mungkin berubah, jalankan probe)"
                )
            if cfg["offset"]:
                for c in chapters:
                    c.number += cfg["offset"]
            return chapters
        except Exception as e:  # noqa: BLE001 - kita catat lalu coba mirror berikutnya
            last_err = e
    raise last_err  # type: ignore[misc]


def resolve_current(comic: dict, settings: dict) -> tuple[float | None, str]:
    """Chapter 'saat ini' = otomatis dari situs A, atau angka manual."""
    cur = comic.get("current") or {}
    if cur.get("url"):
        chapters = get_chapters(cur, settings)
        free = [c.number for c in chapters if not c.locked]
        num = max(free) if free else max(c.number for c in chapters)
        return num, resolve(cur)["name"]
    if cur.get("chapter") is not None:
        return float(cur["chapter"]), "manual"
    return None, ""


def _failure(state: dict, key: str, err: Exception, settings: dict, notify) -> None:
    n = state["failures"].get(key, 0) + 1
    state["failures"][key] = n
    print(f"  ! gagal ({n}x): {err}")
    if n == settings["alert_after_failures"]:
        notify(f"⚠️ <b>Pemantauan bermasalah</b>\n{esc(key)}\nGagal {n}x berturut-turut: {esc(err)}")


def run(config: dict, state: dict, notify, dry_run: bool = False, only: str | None = None, notify_event=None) -> list[str]:
    settings = {**DEFAULTS, **(config.get("settings") or {})}
    sent: list[str] = []

    def send(msg: str) -> bool:
        """True kalau terkirim. Gagal kirim Telegram tidak boleh menghentikan komik lain
        (dan state tidak dicatat, jadi dicoba lagi jam berikutnya)."""
        if dry_run:
            sent.append(msg)
            print(f"  [dry-run] {msg}")
            return True
        try:
            notify(msg)
        except Exception as e:  # noqa: BLE001
            print(f"  ! gagal kirim Telegram: {e}")
            return False
        sent.append(msg)
        return True

    for comic in config.get("comics") or []:
        title = comic["title"]
        if only and only.lower() not in title.lower():
            continue
        print(f"\n== {title}")
        cur_key = f"{title} (situs saat ini)"
        try:
            current, cur_name = resolve_current(comic, settings)
            state["failures"].pop(cur_key, None)
        except Exception as e:  # noqa: BLE001
            _failure(state, cur_key, e, settings, send)
            continue
        if current is None:
            print("  - chapter saat ini belum diisi (current.chapter / current.url), dilewati")
            continue
        print(f"  saat ini: chapter {fmt_number(current)} ({cur_name})")

        for w in comic.get("watch") or []:
            try:
                cfg = resolve(w)
            except Exception as e:  # noqa: BLE001 - typo di yaml tidak boleh mematikan komik lain
                _failure(state, f"{title}||konfigurasi {w.get('site', '?')}", e, settings, send)
                continue
            key = f"{title}||{cfg['name']}"
            try:
                chapters = get_chapters(w, settings)
                state["failures"].pop(key, None)
            except Exception as e:  # noqa: BLE001
                _failure(state, key, e, settings, send)
                continue

            top = latest_free(chapters)
            locked_above = [c for c in chapters if c.locked and c.number > current]
            print(
                f"  {cfg['name']}: gratis tertinggi = "
                f"{fmt_number(top.number) if top else '-'}"
                + (f", terkunci di atas: {', '.join(fmt_number(c.number) for c in locked_above)}" if locked_above else "")
            )

            notified = state["notified"].get(key, float("-inf"))
            candidates = sorted(
                (c for c in chapters if not c.locked and c.url and c.number > current and c.number > notified),
                key=lambda c: c.number,
                reverse=True,
            )[: settings["max_verify_candidates"]]

            for cand in candidates:
                if cfg["verify"]:
                    v = verify_chapter(
                        cand.url,
                        render_fallback=cfg["render_verify"],
                        min_images=settings["min_images"],
                        delay=settings["request_delay"],
                    )
                    print(f"    cek chapter {fmt_number(cand.number)}: {v.status} ({v.reason})")
                    if v.status == "locked":
                        continue
                    if v.status == "inconclusive" and not settings["notify_unverified"]:
                        continue
                    warn = "\n⚠️ <i>Belum terverifikasi: gambar tidak terdeteksi, mungkin terkunci.</i>" if v.status == "inconclusive" else ""
                else:
                    warn = ""
                msg = (
                    f"🆕 <b>{esc(title)}</b>\n"
                    f"Chapter {fmt_number(cand.number)} sudah gratis di {esc(cfg['name'])}\n"
                    f"{esc(cand.url)}\n"
                    f"(kamu di chapter {fmt_number(current)} — {esc(cur_name)}){warn}"
                )
                delivered = send(msg)
                if delivered and notify_event and not dry_run:
                    notify_event(title, msg)
                if delivered and not dry_run:
                    state["notified"][key] = cand.number
                break
    return sent
