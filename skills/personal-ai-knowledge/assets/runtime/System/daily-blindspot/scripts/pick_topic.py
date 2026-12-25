"""按最近覆盖时间、画像和主题族的防重复窗口生成候选。"""
import argparse
import datetime as dt
import json
from pathlib import Path
import sys

from memory_store import SKILL, base_id, ensure_memory, next_id, read_state, recent_ids, today


def suggest(bank, profile, history, date, count, window):
    done = set(profile.get("topics_done") or []) | {r["topic_id"] for r in history}
    seen = {base_id(t) for t in done}
    blocked = recent_ids(history, date, window)
    avoid = set(profile.get("avoid") or [])
    last = profile.get("last_dim")
    dimensions = []
    choices = {}
    for dim in bank["dimensions"]:
        sid = dim["id"]
        if sid in avoid or dim["name"] in avoid:
            continue
        dates = [r["date"] for r in history if r.get("dim") == sid]
        dimensions.append({
            "id": sid, "name": dim["name"], "count": len(dates),
            "last_covered": max(dates, default=None),
        })
        # 同一维度优先选新题。只有跨过窗口才可换角度重访。
        choices[sid] = sorted(
            (t for t in dim["topics"] if base_id(t["id"]) not in blocked),
            key=lambda t: base_id(t["id"]) in seen,
        )
    dimensions.sort(key=lambda d: (
        d["id"] == last, d["last_covered"] or "", d["count"], d["id"],
    ))
    candidates = []
    for index in range(max(map(len, choices.values()), default=0)):
        for dim in dimensions:
            sid = dim["id"]
            if index >= len(choices[sid]):
                continue
            topic = choices[sid][index]
            tid = next_id(topic["id"], done)
            reason = "尚未覆盖" if not dim["count"] else f"上次覆盖于 {dim['last_covered']}"
            if tid != topic["id"]:
                reason += "，重访须换角度"
            candidates.append({
                "dim": sid, "dim_name": dim["name"], "id": tid,
                "title": topic["title"], "hook": topic["hook"], "reason": reason,
            })
            if len(candidates) == count:
                return dimensions, candidates
    return dimensions, candidates


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--ws", type=Path, default=Path.cwd())
    ap.add_argument("--bank", type=Path, default=SKILL / "references" / "blindspot-bank.json")
    ap.add_argument("--window", type=int, default=30)
    ap.add_argument("--date", type=dt.date.fromisoformat, default=today())
    args = ap.parse_args()
    if args.n <= 0 or args.window <= 0:
        ap.error("--n 与 --window 必须为正整数")
    profile, hist = read_state(ensure_memory(args.ws.resolve()))
    bank = json.loads(args.bank.read_text(encoding="utf-8-sig"))
    fresh, candidates = suggest(bank, profile, hist, args.date, args.n, args.window)
    out = {
        "today": args.date.isoformat(),
        "level": profile.get("level", "进阶"),
        "known_domains": profile.get("known_domains", []),
        "interests": profile.get("interests", []),
        "recent_focus": profile.get("recent_focus", []),
        "avoid": profile.get("avoid", []),
        "last_dim": profile.get("last_dim"),
        "fresh_dimensions": fresh,
        "candidates": candidates,
        "today_entries": [r for r in hist if r["date"] == args.date.isoformat()],
        "recent": [{k: r.get(k) for k in ("date", "type", "dim", "topic_id", "title")}
                   for r in hist[-6:]],
        "history_count": len(hist),
    }
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
