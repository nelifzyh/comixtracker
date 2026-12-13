import argparse
import sys
from pathlib import Path

import yaml

from . import core, state as state_mod
from .notify import TelegramNotifier

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pantau chapter komik gratis -> Telegram")
    ap.add_argument("--config", default=str(ROOT / "comics.yaml"))
    ap.add_argument("--state", default=str(ROOT / "state.json"))
    ap.add_argument("--dry-run", action="store_true", help="jangan kirim notif & jangan simpan state")
    ap.add_argument("--only", help="hanya judul yang mengandung teks ini")
    ap.add_argument("--test-telegram", action="store_true", help="kirim pesan tes lalu keluar")
    args = ap.parse_args(argv)

    notifier = TelegramNotifier()
    if args.test_telegram:
        if not notifier.configured:
            print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID belum di-set", file=sys.stderr)
            return 1
        notifier.send("✅ Tes dari comic-tracker berhasil.")
        return 0

    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
    st = state_mod.load(args.state)
    try:
        core.run(config, st, notifier.send, dry_run=args.dry_run, only=args.only)
    finally:  # simpan state walau ada error di tengah, supaya notif yang sudah terkirim tidak dobel
        if not args.dry_run:
            state_mod.save(args.state, st)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())