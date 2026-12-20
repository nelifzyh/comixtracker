"""Tiny JSON API for a dynamic comic catalog and Telegram subscriptions."""
import os
import json
from pathlib import Path

from flask import Flask, jsonify, request

from . import db
from .bot import ComicBot


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__)
    path = db_path or os.environ.get("DATABASE_URL") or os.environ.get("COMIC_DB_PATH", "comic-tracker.sqlite3")

    def connection():
        return db.connect(path)

    @app.get("/api/comics")
    def comics():
        conn = connection()
        try:
            result = []
            for row in db.list_comics(conn):
                result.append({"id": row["id"], "title": row["title"], "current": json.loads(row["current_json"]), "watch": json.loads(row["watch_json"])})
            return jsonify(result)
        finally:
            conn.close()

    @app.post("/api/comics")
    def add_comic():
        body = request.get_json(silent=True) or {}
        title, current, watch = body.get("title"), body.get("current"), body.get("watch")
        if not isinstance(title, str) or not title.strip() or not isinstance(current, dict) or not isinstance(watch, list):
            return jsonify(error="title, current object, dan watch array wajib diisi"), 400
        conn = connection()
        try:
            comic_id = db.add_comic(conn, title, current, watch)
            return jsonify(id=comic_id, title=title.strip()), 201
        except Exception as exc:
            return jsonify(error=str(exc)), 409
        finally:
            conn.close()

    @app.post("/api/subscriptions")
    def add_subscription():
        body = request.get_json(silent=True) or {}
        if not body.get("chat_id") or not body.get("comic_id"):
            return jsonify(error="chat_id dan comic_id wajib diisi"), 400
        conn = connection()
        try:
            db.subscribe(conn, str(body["chat_id"]), int(body["comic_id"]), str(body.get("display_name", "")))
            return jsonify(ok=True)
        except Exception as exc:
            return jsonify(error=str(exc)), 400
        finally:
            conn.close()

    @app.get("/health")
    def health():
        return jsonify(ok=True)

    @app.post("/telegram/webhook")
    def telegram_webhook():
        update = request.get_json(silent=True)
        if not isinstance(update, dict):
            return jsonify(error="invalid Telegram update"), 400
        bot = ComicBot(path)
        try:
            bot.handle(update)
        finally:
            bot.conn.close()
        return jsonify(ok=True)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
