"""Fixture di sini SINTETIS: dibuat dari pola yang teramati di situs asli (tanpa HTML mentah).
Selector sebenarnya divalidasi lewat workflow 'Probe sites'."""
from tracker.adapters import generic, ikiru, kayn, vortex, wp_reader
from tracker.util import latest_free

WP = """
<div class="eplister"><ul>
 <li data-num="24"><div>Chapter 24 <span>December 6, 2026</span> <span class="price">50</span></div></li>
 <li data-num="23"><a href="https://x.net/s-chapter-23/">Chapter 23 <span>November 29, 2026</span></a></li>
 <li data-num="1"><a href="https://x.net/s-chapter-1-2/">Chapter 1</a></li>
 <li data-num="0"><a href="https://x.net/s-chapter-1/">Chapter 0</a></li>
</ul></div>
<a href="https://x.net/s-chapter-24/">New Chapter Chapter 24</a>
"""

KAYN = """
<div>
 <a href="/series/comic/x/chapter/1">Start Reading</a>
 <div class="card"><a href="/series/comic/x/chapter/56">Chapter 56</a><p>Locked,8 days ago</p><p>100</p><p>Unlocks Dec 17</p></div>
 <div class="card"><a href="/series/comic/x/chapter/55">Chapter 55</a><p>8 days ago</p><p>Views: 127</p></div>
 <div class="card"><a href="/series/comic/x/chapter/54">Chapter 54</a><p>8 days ago</p></div>
</div>
"""

IKIRU = """
<a href="/series/hokiku-gacor/chapter/1">Mulai dari chapter 1</a>
<a href="/series/hokiku-gacor/chapter/31"><b>Chapter 31</b> Kemarin 6,2 rb</a>
<a href="/series/hokiku-gacor/chapter/30"><b>Chapter 30</b> 4 hari lalu</a>
"""


def test_wp_reader_locked_has_no_link():
    chs = wp_reader(WP, "https://x.net/series/s/")
    by = {c.number: c for c in chs}
    assert by[24].locked and by[24].url is None
    assert not by[23].locked
    assert 0.0 in by  # "Chapter 0" tetap terbaca, angka dari teks bukan dari URL
    assert latest_free(chs).number == 23


def test_kayn_detects_locked_and_unlock_date():
    chs = kayn(KAYN, "https://kaynscans.com")
    by = {c.number: c for c in chs}
    assert by[56].locked and "Dec 17" in by[56].note
    assert not by[55].locked
    assert 1.0 not in by  # link 'Start Reading' bukan baris chapter, harus diabaikan
    assert latest_free(chs).number == 55


def test_ikiru_latest():
    chs = ikiru(IKIRU, "https://v2.ikiru.wtf")
    assert latest_free(chs).number == 31


def test_ikiru_fallback_text():
    chs = ikiru("<p>Rilis Terbaru chapter 31</p>", "https://v2.ikiru.wtf")
    assert chs and chs[0].number == 31


def test_generic_uses_slug_and_text():
    html = """
    <a href="/title/ab1-cafe/99-chapter-5">Ch. 5</a>
    <a href="/title/ab1-cafe/98-chapter-4">Ch. 4</a>
    <a href="/title/zzz-other/1-chapter-900">Ch. 900</a>"""
    chs = generic(html, "https://comix.li", "https://comix.li/title/ab1-cafe")
    assert [c.number for c in chs] == [5.0, 4.0]


def test_vortex_does_not_treat_newest_card_marker_as_locked():
    html = """
    <div class="chapter-card locked-ui-marker">
      <a href="/series/supernatural-creatures-visit-my-rural-coffee-shop/chapter-12">
        Chapter 12 <span>New</span>
      </a>
    </div>
    <a href="/series/supernatural-creatures-visit-my-rural-coffee-shop/chapter-11">Chapter 11</a>
    """
    chs = vortex(
        html,
        "https://vortexscans.org",
        "https://vortexscans.org/series/supernatural-creatures-visit-my-rural-coffee-shop",
    )
    by = {c.number: c for c in chs}
    assert [c.number for c in chs] == [12.0, 11.0]
    assert not by[12].locked and not by[11].locked


QI = """
<a href="/series/wg/chapter-137">Chapter 137 Chapter 137 10d ago 50</a>
<a href="/series/wg/chapter-131">Chapter 131 Chapter 131 Oct 21 50</a>
<a href="/series/wg/chapter-130">Chapter 130 Chapter 130 4d ago</a>
<a href="/series/wg/chapter-126">Chapter 126 Chapter 126 Nov 11 1</a>
<a href="/series/wg/chapter-125">Chapter 125 Chapter 125 Oct 28 2</a>
"""


def test_qimanga_price_means_locked_small_numbers_do_not():
    from tracker.adapters import qimanga
    by = {c.number: c for c in qimanga(QI, "https://qimanga.com")}
    assert by[137].locked and by[131].locked
    assert not by[130].locked and not by[126].locked and not by[125].locked
    assert latest_free(list(by.values())).number == 130


def test_resolve_adds_scheme_alias_and_unknown_site():
    import pytest
    from tracker.sites import resolve
    c = resolve({"site": "qiscan", "url": "v2.ikiru.wtf/series/x"})
    assert c["adapter"] == "qimanga" and c["url"].startswith("https://")
    with pytest.raises(ValueError):
        resolve({"site": "tidakada", "url": "https://x"})
