# comic-tracker

Pantau chapter komik di beberapa situs dan kirim notifikasi **Telegram** kalau ada chapter
**gratis** (bisa dibuka tanpa login/bayar) yang nomornya di atas chapter yang kamu punya.
Jalan tiap jam di **GitHub Actions** — tanpa server, tanpa biaya.

```
cron tiap jam → ambil daftar chapter tiap situs → buang yang terkunci
             → verifikasi halaman chapter (ada gambar, bukan paywall/login)
             → kirim Telegram → catat di state.json (anti notif dobel)
```

## Setup (±10 menit)

1. **Buat repo di GitHub dan set PUBLIC.** Di repo public menit GitHub Actions gratis tanpa batas;
   di repo private jatahnya terbatas. Konsekuensinya `comics.yaml` ikut terlihat publik
   (token Telegram tetap aman di *Secrets*, jangan pernah ditulis di file).
2. Upload semua isi folder ini ke repo.
3. **Bot Telegram:** chat [@BotFather](https://t.me/BotFather) → `/newbot` → simpan token.
   Kirim satu pesan apa saja ke bot barumu, lalu buka
   `https://api.telegram.org/bot<TOKEN>/getUpdates` dan ambil angka `chat.id`.
4. Repo → **Settings → Secrets and variables → Actions → New repository secret**:
   `TELEGRAM_BOT_TOKEN` dan `TELEGRAM_CHAT_ID`.
5. **Jalankan dulu workflow `Probe sites`** (tab Actions → Run workflow). Lihat laporannya
   (ringkasan run + artifact `probe-output`). Ini menjawab: situs mana yang bisa diakses dari
   Actions, apakah parser menemukan chapter, dan apakah chapter terkunci benar-benar ditolak.
6. Edit `comics.yaml` (isi `current` dan `watch`). Jalankan `Check comics` manual sekali.
   Setelah itu jadwal tiap jam berjalan sendiri.

Tes lokal: `pip install -r requirements.txt && playwright install chromium`, lalu
`python -m tracker.main --dry-run` (tidak kirim notif, tidak simpan state),
`python -m tracker.main --test-telegram` (kirim pesan tes; butuh env token & chat id).

## Mode dinamis (multi-user)

Mode lama memakai satu `comics.yaml` dan satu `TELEGRAM_CHAT_ID`. Untuk katalog yang
bisa ditambah dan subscription per user, tersedia SQLite lokal atau PostgreSQL hosted
melalui `DATABASE_URL` + API Flask. PostgreSQL disarankan untuk GitHub Actions karena
file runner GitHub tidak permanen.

```bash
python -m tracker.main --db comic-tracker.sqlite3
python -m tracker.web
```

Untuk GitHub Actions, simpan connection string PostgreSQL sebagai repository secret
`DATABASE_URL`. Workflow akan memakai database itu secara otomatis. Setiap workflow
run akan melakukan upsert judul dari YAML ke SQL; judul baru yang ditambahkan melalui
API tidak dihapus.

Endpoint yang tersedia:

- `GET /api/comics` — daftar judul yang aktif.
- `POST /api/comics` — tambah judul baru dengan JSON `{title, current, watch}`.
- `POST /api/subscriptions` — subscribe user dengan JSON `{chat_id, comic_id, display_name}`.
- `GET /health` — health check.
- `POST /telegram/webhook` — menerima pesan dari Telegram.

## Alur bot Telegram

Ada dua pilihan. Jika tidak ingin hosting, workflow `Telegram bot` memakai polling
GitHub Actions setiap 5 menit. Pesan user disimpan Telegram lalu diambil oleh workflow,
sehingga respons bisa terlambat sekitar 0–5 menit:

```text
chat user → Telegram menyimpan pesan → GitHub Actions memprosesnya
```

Jangan aktifkan webhook jika memakai mode polling. Versi webhook lebih cepat, tetapi
membutuhkan hosting yang punya URL HTTPS publik:

```bash
python -m tracker.bot --set-webhook https://domain-kamu.example
```

User cukup mengirim `/start`, memilih nomor komik satu per satu, lalu mengetik
`selesai`. Untuk menambah judul, user mengetik `/add`, kemudian bot meminta judul,
link current Ikiru, site pantauan, dan link series pantauan. State percakapan disimpan
di database, sehingga tidak hilang ketika GitHub Actions selesai.

Contoh data judul:

```json
{
  "title": "Judul Baru",
  "current": {"chapter": 10},
  "watch": [{"site": "generic", "url": "https://contoh.test/series/judul"}]
}
```

Saat dijalankan dengan `--db`, notifikasi chapter dikirim ke semua `chat_id` yang
subscribe pada judul tersebut. `COMIC_DB_PATH` dapat dipakai oleh API untuk memilih
SQLite, sedangkan `DATABASE_URL` dipakai untuk PostgreSQL. Untuk produksi publik,
endpoint tambah/subscribe juga perlu diberi autentikasi.

## comics.yaml

Lihat komentar di dalam file. Ringkasnya:

- `current` = patokan. Otomatis dari situs (`{site: ikiru, url: ...}`) atau manual (`{chapter: 55}`).
  `chapter: null` → komik dilewati.
- `watch` = daftar situs pantauan. `site` salah satu dari:
  `ikiru`, `madarascans`, `thunderscans`, `kaynscans`, `comix`, `generic`.
- Nomor chapter beda antar situs? pakai `offset`. Domain sering pindah? isi `mirrors`.

## Cara mendeteksi "terkunci"

| Situs | Penanda di daftar chapter |
|---|---|
| Madarascans, Thunderscans | baris chapter **tanpa link** + angka harga koin |
| Kaynscans | teks "Locked" + harga + "Unlocks <tanggal>" |
| Ikiru | belum ada contoh terkunci; heuristik umum (kata locked/premium, class lock) |
| Comix | semua gratis (`verify: false`) |

Lalu chapter kandidat dibuka dan **diverifikasi**: minimal `min_images` gambar halaman komik,
tidak di-redirect ke login, tidak ada teks paywall. Kalau halaman butuh JavaScript, dicoba ulang
dengan browser headless (Playwright). Kalau hasilnya tidak pasti (gambar tak terdeteksi tapi
tidak ada tanda paywall), notif tetap dikirim dengan tanda ⚠️ — ubah dengan
`notify_unverified: false` kalau mau lebih ketat.

Tool ini hanya **mendeteksi**; tidak membobol paywall atau login.

## Yang perlu kamu tahu

- **Selector bisa meleset.** Adapter ditulis dari pola yang teramati, belum diuji pada HTML
  mentah dari tiap situs. Karena itu langkah 5 (probe) penting. Kalau ada situs yang
  "tidak ada chapter terdeteksi", kirim file HTML dari artifact probe, lalu adapter-nya diperbaiki.
- **Cloudflare/anti-bot.** Banyak situs memblok IP datacenter. Kalau probe menunjukkan "diblok",
  situs itu tidak bisa dipantau dari GitHub Actions (bot akan mengirim peringatan Telegram setelah
  3x gagal berturut-turut).
- **Jadwal GitHub tidak presisi** (bisa telat beberapa menit) dan bisa dimatikan otomatis setelah
  60 hari tanpa aktivitas di repo public. Workflow sudah punya langkah `gh workflow enable` untuk
  menyegarkannya, tapi itu belum teruji di sini. Kalau notif berhenti, cek tab Actions dan klik
  *Enable workflow*.
- **Etika.** Interval 1 jam dan jeda antar request sudah dibuat sopan. Cek ToS/robots.txt tiap
  situs (Kaynscans, misalnya, memasang kebijakan anti-AI/anti-scraping di halamannya).

## Menambah situs baru

1. Coba `site: generic` dulu (mencari link berpola `chapter-N`).
2. Kalau kurang pas, tambah fungsi di `tracker/adapters.py` (kembalikan list `Chapter`),
   daftarkan di `ADAPTERS`, dan buat preset di `tracker/sites.py`.
3. Tambah tes di `tests/`, jalankan `python -m pytest`.
