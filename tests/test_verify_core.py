from tracker import core
from tracker.models import Chapter, Verdict
from tracker.verify import count_images

IMGS = "".join(f'<img src="https://cdn.x/ch/{i:03}.avif">' for i in range(1, 6))


def test_count_images_img_tags_and_skips_logo():
    html = IMGS + '<img src="https://x/logo.png"><img src="https://x/avatar.jpg">'
    assert count_images(html) == 5


def test_count_images_from_script_json():
    html = '<script>ts_reader.run({"images":["https:\\/\\/cdn.x\\/a1.jpg","https:\\/\\/cdn.x\\/a2.jpg","https:\\/\\/cdn.x\\/a3.jpg"]})</script>'
    assert count_images(html) == 3


def _cfg(watch):
    return {
        "settings": {"request_delay": 0},
        "comics": [{"title": "T", "current": {"chapter": 130}, "watch": [watch]}],
    }


def _patch(monkeypatch, chapters, verdict=Verdict("ok", 10, "ok")):
    monkeypatch.setattr(core, "get_chapters", lambda item, s: chapters)
    monkeypatch.setattr(core, "verify_chapter", lambda *a, **k: verdict)


W = {"site": "kaynscans", "url": "https://kaynscans.com/series/comic/t"}


def test_no_notify_when_only_locked_above(monkeypatch):
    _patch(monkeypatch, [Chapter(131, None, True), Chapter(130, "u130", False)])
    st = {"notified": {}, "failures": {}}
    assert core.run(_cfg(W), st, lambda m: None) == []


def test_notify_once_then_dedupe(monkeypatch):
    _patch(monkeypatch, [Chapter(131, "u131", False), Chapter(130, "u130", False)])
    st = {"notified": {}, "failures": {}}
    assert len(core.run(_cfg(W), st, lambda m: None)) == 1
    assert st["notified"]["T||kaynscans"] == 131
    assert core.run(_cfg(W), st, lambda m: None) == []  # tidak dobel


def test_verify_locked_skips_and_falls_back_to_lower(monkeypatch):
    chs = [Chapter(132, "u132", False), Chapter(131, "u131", False)]
    monkeypatch.setattr(core, "get_chapters", lambda item, s: chs)
    monkeypatch.setattr(
        core, "verify_chapter",
        lambda url, **k: Verdict("locked", 0, "x") if url == "u132" else Verdict("ok", 9, "ok"),
    )
    st = {"notified": {}, "failures": {}}
    sent = core.run(_cfg(W), st, lambda m: None)
    assert len(sent) == 1 and "131" in sent[0] and st["notified"]["T||kaynscans"] == 131


def test_inconclusive_policy(monkeypatch):
    _patch(monkeypatch, [Chapter(131, "u131", False)], Verdict("inconclusive", 0, "?"))
    cfg = _cfg(W)
    st = {"notified": {}, "failures": {}}
    sent = core.run(cfg, st, lambda m: None)
    assert len(sent) == 1 and "Belum terverifikasi" in sent[0]
    cfg["settings"]["notify_unverified"] = False
    st = {"notified": {}, "failures": {}}
    assert core.run(cfg, st, lambda m: None) == []


def test_null_current_is_skipped_and_dry_run_keeps_state(monkeypatch):
    _patch(monkeypatch, [Chapter(131, "u131", False)])
    cfg = _cfg(W)
    cfg["comics"][0]["current"] = {"chapter": None}
    assert core.run(cfg, {"notified": {}, "failures": {}}, lambda m: None) == []
    cfg["comics"][0]["current"] = {"chapter": 130}
    st = {"notified": {}, "failures": {}}
    assert len(core.run(cfg, st, lambda m: None, dry_run=True)) == 1
    assert st["notified"] == {}


def test_failure_alert_after_three(monkeypatch):
    def boom(item, s):
        raise RuntimeError("diblok")
    monkeypatch.setattr(core, "get_chapters", boom)
    st = {"notified": {}, "failures": {}}
    sent = []
    for _ in range(4):
        core.run(_cfg(W), st, sent.append)
    assert len(sent) == 1 and "Gagal 3x" in sent[0]


def test_offset_applied(monkeypatch):
    # get_chapters asli menerapkan offset; cek lewat resolve
    from tracker.sites import resolve
    assert resolve({**W, "offset": 1})["offset"] == 1.0


def test_bad_site_name_does_not_kill_other_watchers(monkeypatch):
    _patch(monkeypatch, [Chapter(131, "u131", False)])
    cfg = _cfg({"site": "typo", "url": "https://x"})
    cfg["comics"][0]["watch"].append(W)
    st = {"notified": {}, "failures": {}}
    sent = core.run(cfg, st, lambda m: None)
    assert len(sent) == 1 and "131" in sent[0]


# --- regresi dari hasil probe -------------------------------------------------
def test_paywall_text_beats_image_count():
    """qimanga chapter terkunci: 9 gambar rekomendasi + 'Premium Chapter' -> harus locked."""
    from tracker.fetch import Page
    from tracker.verify import _judge

    imgs = "".join(f'<img src="https://x.com/a/{i}.webp">' for i in range(9))
    page = Page(f"<html><body>{imgs}<p>Premium Chapter</p></body></html>", 200, "https://x.com/c/137")
    assert _judge(page, "https://x.com/c/137", 3).status == "locked"


def test_cloudflare_interstitial_detected_even_when_large():
    from tracker.fetch import _looks_like_challenge

    html = "<html><head><title>Just a moment...</title></head><body>" + "x" * 45000 + "</body></html>"
    assert _looks_like_challenge(200, html)
    assert not _looks_like_challenge(200, "<html><head><title>Comic</title></head><body>ok</body></html>")


def test_qimanga_flame_icon_means_locked():
    from tracker.adapters import qimanga

    html = (
        '<a href="/series/x/chapter-131"><span>Chapter 131</span><app-flame-icon></app-flame-icon> 50</a>'
        '<a href="/series/x/chapter-130"><span>Chapter 130</span> 4d ago</a>'
    )
    res = {c.number: c.locked for c in qimanga(html, "https://q.com")}
    assert res == {131.0: True, 130.0: False}


# --- skenario utama: ikiru 11, situs lain 12 ------------------------------------
def _scenario(monkeypatch, watch_chapters, verdict):
    from tracker import core
    from tracker.models import Chapter, Verdict

    def fake_get(item, settings):
        if item.get("site") == "ikiru":
            return [Chapter(11, "https://ikiru/11")]
        return watch_chapters

    monkeypatch.setattr(core, "get_chapters", fake_get)
    monkeypatch.setattr(core, "verify_chapter", lambda *a, **k: Verdict(verdict, 10, "t"))
    cfg = {"comics": [{"title": "T", "current": {"site": "ikiru", "url": "u"},
                       "watch": [{"site": "madarascans", "url": "w"}]}]}
    msgs, st = [], {"failures": {}, "notified": {}}
    core.run(cfg, st, msgs.append)
    return msgs, st


def test_notify_when_next_chapter_free(monkeypatch):
    from tracker.models import Chapter
    msgs, st = _scenario(monkeypatch, [Chapter(12, "https://w/12"), Chapter(11, "https://w/11")], "ok")
    assert len(msgs) == 1 and "Chapter 12" in msgs[0]
    assert st["notified"]["T||madarascans"] == 12


def test_no_notify_when_next_chapter_locked(monkeypatch):
    from tracker.models import Chapter
    msgs, _ = _scenario(monkeypatch, [Chapter(12, None, True), Chapter(11, "https://w/11")], "ok")
    assert msgs == []


def test_no_notify_when_page_verifies_locked(monkeypatch):
    from tracker.models import Chapter
    msgs, _ = _scenario(monkeypatch, [Chapter(12, "https://w/12")], "locked")
    assert msgs == []


def test_no_duplicate_notification(monkeypatch):
    from tracker import core
    from tracker.models import Chapter
    msgs, st = _scenario(monkeypatch, [Chapter(12, "https://w/12")], "ok")
    core.run({"comics": [{"title": "T", "current": {"site": "ikiru", "url": "u"},
                          "watch": [{"site": "madarascans", "url": "w"}]}]}, st, msgs.append)
    assert len(msgs) == 1