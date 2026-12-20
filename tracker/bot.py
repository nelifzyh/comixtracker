"""Telegram bot conversation flow for subscriptions and adding comics."""
import argparse
import os
import sys
from urllib.parse import urlparse

import requests

from . import db

SITES = {"qimanga", "madarascans", "thunderscans", "kaynscans", "comix", "generic"}


class ComicBot:
    def __init__(self, database: str, token: str | None = None):
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
        if not self.token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN belum di-set")
        self.conn = db.connect(database)

    def send(self, chat_id: str, text: str) -> None:
        response = requests.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            json={"chat_id": chat_id, "text": text}, timeout=20,
        )
        response.raise_for_status()

    def comics_text(self) -> str:
        comics = db.list_comics(self.conn)
        if not comics:
            return "Belum ada judul pantauan. Ketik /add untuk menambahkan."
        return "\n".join(f"{i}. {row['title']}" for i, row in enumerate(comics, 1))

    def start(self, chat_id: str, name: str) -> str:
        db.ensure_user(self.conn, chat_id, name)
        db.clear_session(self.conn, chat_id)
        db.set_session(self.conn, chat_id, "selecting", {"selected": []})
        return "Daftar komik:\n" + self.comics_text() + "\n\nKirim nomor satu per satu. Ketik selesai jika sudah."

    def handle(self, update: dict) -> None:
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = str(chat.get("id", ""))
        text = (message.get("text") or "").strip()
        if not chat_id or not text:
            return
        name = (message.get("from") or {}).get("first_name", "")
        if text == "/start":
            self.send(chat_id, self.start(chat_id, name)); return
        if text == "/cancel":
            db.clear_session(self.conn, chat_id); self.send(chat_id, "Dibatalkan."); return
        if text == "/add":
            db.set_session(self.conn, chat_id, "add_title", {})
            self.send(chat_id, "Kirim judul komik baru:"); return
        session = db.get_session(self.conn, chat_id)
        if not session:
            self.send(chat_id, "Ketik /start untuk melihat daftar pantauan."); return
        state, data = session["state"], session["data"]
        if state == "selecting":
            if text.lower() == "selesai":
                db.clear_session(self.conn, chat_id); self.send(chat_id, "Selesai. Notifikasi akan dikirim untuk judul pilihanmu."); return
            comics = db.list_comics(self.conn)
            try:
                index = int(text) - 1
                comic = comics[index]
            except (ValueError, IndexError):
                self.send(chat_id, "Nomor tidak valid. Kirim nomor dari daftar atau ketik selesai."); return
            db.subscribe(self.conn, chat_id, comic["id"], name)
            self.send(chat_id, f"✅ {comic['title']} dipantau. Kirim nomor lain atau selesai."); return
        if state == "add_title":
            data["title"] = text; db.set_session(self.conn, chat_id, "add_current", data)
            self.send(chat_id, "Kirim link current Ikiru:"); return
        if state == "add_current":
            if not urlparse(text).scheme:
                self.send(chat_id, "Link harus diawali http:// atau https://"); return
            data["current"] = {"site": "ikiru", "url": text}; db.set_session(self.conn, chat_id, "add_site", data)
            self.send(chat_id, "Pilih site pantauan (qimanga/madarascans/thunderscans/kaynscans/comix/generic):"); return
        if state == "add_site":
            site = text.lower()
            if site not in SITES:
                self.send(chat_id, "Site tidak dikenal. Pilih qimanga, madarascans, thunderscans, kaynscans, comix, atau generic."); return
            data["site"] = site; db.set_session(self.conn, chat_id, "add_watch", data)
            self.send(chat_id, "Kirim link series di site tersebut:"); return
        if state == "add_watch":
            if not urlparse(text).scheme:
                self.send(chat_id, "Link harus diawali http:// atau https://"); return
            comic_id = db.add_comic(self.conn, data["title"], data["current"], [{"site": data["site"], "url": text}])
            db.clear_session(self.conn, chat_id)
            db.subscribe(self.conn, chat_id, comic_id, name)
            self.send(chat_id, f"✅ {data['title']} berhasil ditambahkan dan langsung dipantau.")

    def poll_once(self) -> int:
        """Read pending Telegram messages once; resume from the SQL offset next run."""
        session = db.get_session(self.conn, "__telegram_updates__")
        offset = int((session or {}).get("data", {}).get("offset", 0))
        response = requests.get(
            f"https://api.telegram.org/bot{self.token}/getUpdates",
            params={"offset": offset, "timeout": 1, "allowed_updates": '["message"]'},
            timeout=15,
        )
        response.raise_for_status()
        updates = response.json().get("result", [])
        for update in updates:
            self.handle(update)
            offset = max(offset, int(update["update_id"]) + 1)
        if updates:
            db.set_session(self.conn, "__telegram_updates__", "offset", {"offset": offset})
        return len(updates)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=os.environ.get("DATABASE_URL", "comic-tracker.sqlite3"))
    parser.add_argument("--update-json", help="proses satu update Telegram dari file JSON")
    parser.add_argument("--set-webhook", help="URL publik endpoint /telegram/webhook")
    parser.add_argument("--poll-once", action="store_true", help="ambil pesan Telegram yang pending lalu keluar")
    args = parser.parse_args(argv)
    if args.set_webhook:
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            parser.error("TELEGRAM_BOT_TOKEN belum di-set")
        response = requests.post(f"https://api.telegram.org/bot{token}/setWebhook", json={"url": args.set_webhook.rstrip("/") + "/telegram/webhook"}, timeout=20)
        response.raise_for_status()
        print(response.json())
        return 0
    bot = ComicBot(args.db)
    if args.poll_once:
        print(f"processed={bot.poll_once()}")
        return 0
    if args.update_json:
        import json
        bot.handle(json.loads(open(args.update_json, encoding="utf-8").read()))
        return 0
    print("Gunakan endpoint /telegram/webhook pada tracker.web untuk menerima update Telegram.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
