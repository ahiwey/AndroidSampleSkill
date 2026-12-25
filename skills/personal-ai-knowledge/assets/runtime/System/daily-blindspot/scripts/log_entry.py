"""归档已检查的文件。同日同模式的显式重做使用 --replace。"""
import argparse
import datetime as dt
import json
from pathlib import Path
import sys

from memory_store import base_id, ensure_memory, next_id, read_state, recent_ids, today, write_text


def archive(mem, record, date, replace):
    profile, rows = read_state(mem)
    slot = (record["date"], record["type"])
    prior = [r for r in rows if (r["date"], r["type"]) == slot]
    if len(prior) > 1:
        raise ValueError("当天同模式历史记录不唯一，请先核对")
    if prior and not replace:
        raise ValueError("当天同模式已有记录，只有用户要求重做时才传 --replace")
    if replace and not prior:
        raise ValueError("没有可替换的记录")
    if prior:
        rows.remove(prior[0])

    tid = record["topic_id"]
    if base_id(tid) in recent_ids(rows, date):
        raise ValueError("最近 30 天已使用该主题，换版本号也不能重复")
    done = list(profile.get("topics_done") or [])
    if not prior or prior[0]["topic_id"] != tid:
        expected = next_id(tid, set(done) | {r["topic_id"] for r in rows})
        if tid != expected:
            raise ValueError(f"重访请换新角度并使用 {expected}")

    rows.append(record)
    profile["last_dim"] = record["dim"]
    if tid not in done:
        done.append(tid)
    profile["topics_done"] = done
    write_text(mem / "history.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    write_text(mem / "profile.json", json.dumps(profile, ensure_ascii=False, indent=2) + "\n")
    return {"ok": True, "action": "replaced" if prior else "appended",
            "total": len(rows), "record": record}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--type", required=True, choices=["文章", "图", "视频"])
    ap.add_argument("--dim", required=True)
    ap.add_argument("--topic-id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--date", type=dt.date.fromisoformat, default=today())
    ap.add_argument("--ws", type=Path, default=Path.cwd())
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    ws = args.ws.resolve()
    path = (ws / args.file).resolve()
    if not path.is_relative_to(ws) or not path.is_file() or path.stat().st_size == 0:
        ap.error("--file 必须指向工作区内已生成的非空文件")
    record = {
        "date": args.date.isoformat(), "type": args.type, "dim": args.dim,
        "topic_id": args.topic_id, "title": args.title,
        "summary": args.summary, "file": path.relative_to(ws).as_posix(),
    }

    mem = ensure_memory(ws)
    # 同时到达的两个模式不能各自读旧历史后互相覆盖。
    lock = mem / ".daily-blindspot.lock"
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        ap.error("已有归档锁，待其他模式写完后重读历史再试")
    try:
        result = archive(mem, record, args.date, args.replace)
    except ValueError as exc:
        ap.error(str(exc))
    finally:
        lock.unlink()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
