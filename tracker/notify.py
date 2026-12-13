import html
import os

import requests


class TelegramNotifier:
    def __init__(self, token: str | None = None, chat_id: str | None = None):
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID")

    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def send(self, text: str) -> None:
        """text boleh memakai tag HTML Telegram (<b>, <a>). Lempar exception kalau gagal."""
        if not self.configured:
            print(f"[telegram belum dikonfigurasi] {text}")
            return
        r = requests.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            data={
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": "false",
            },
            timeout=20,
        )
        if not r.ok:
            # jangan cetak URL (mengandung token)
            raise RuntimeError(f"Telegram error {r.status_code}: {r.text[:200]}")


def esc(s: str) -> str:
    return html.escape(str(s), quote=True)
