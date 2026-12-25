"""各模式共享的画像、历史和选题版本规则。"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import uuid

SKILL = Path(__file__).resolve().parents[1]


def today():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()


def ensure_memory(ws):
    mem = Path(ws) / "memory"
    template = SKILL / "assets" / "memory-template"
    mem.mkdir(parents=True, exist_ok=True)
    for name in ("profile.md", "profile.json", "history.jsonl"):
        dest = mem / name
        if not dest.exists():
            shutil.copyfile(template / name, dest)
    (Path(ws) / "daily").mkdir(exist_ok=True)
    return mem


def read_state(mem):
    profile = json.loads((mem / "profile.json").read_text(encoding="utf-8-sig"))
    records = []
    path = mem / "history.jsonl"
    with path.open(encoding="utf-8-sig") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                dt.date.fromisoformat(item["date"])
                if not item.get("topic_id"):
                    raise ValueError("缺少 topic_id")
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"{path} 第 {line_no} 行有误，请先检查历史记录") from exc
            records.append(item)
    return profile, records


def write_text(path, text):
    # 同目录临时文件，避免打断写入时清空原件。
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def base_id(topic_id):
    return re.sub(r"-v[0-9]+$", "", topic_id)


def recent_ids(records, date, window=30):
    return {
        base_id(row["topic_id"]) for row in records
        if 0 <= (date - dt.date.fromisoformat(row["date"])).days < window
    }


def next_id(topic_id, done):
    base = base_id(topic_id)
    versions = [int(item[len(base) + 2:]) if item != base else 1
                for item in done if base_id(item) == base]
    return f"{base}-v{max(versions) + 1}" if versions else base
