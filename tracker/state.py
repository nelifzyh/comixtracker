import json
from pathlib import Path

DEFAULT = {"notified": {}, "failures": {}}


def load(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        return json.loads(json.dumps(DEFAULT))
    data = json.loads(p.read_text() or "{}")
    for k, v in DEFAULT.items():
        data.setdefault(k, json.loads(json.dumps(v)))
    return data


def save(path: str | Path, state: dict) -> None:
    Path(path).write_text(json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
