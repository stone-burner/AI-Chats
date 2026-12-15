#!/usr/bin/env python3
"""Rebuild INDEX.md from the AI Studio chat exports in the repo root."""
import json, os, re, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = {"INDEX.md", "CLAUDE.md", "README.md"}

def first_user_line(chunks):
    for c in chunks:
        if c.get("role") == "user" and (c.get("text") or "").strip():
            t = re.sub(r"\s+", " ", c["text"]).strip()
            return (t[:140] + "…") if len(t) > 140 else t
    return "(image or empty)"

def last_time(chunks):
    ts = [c.get("createTime") for c in chunks if c.get("createTime")]
    return max(ts)[:10] if ts else ""

rows = []
for f in os.listdir(ROOT):
    p = os.path.join(ROOT, f)
    if f.startswith(".") or f in SKIP or not os.path.isfile(p):
        continue
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        continue
    chunks = d.get("chunkedPrompt", {}).get("chunks", [])
    turns = sum(1 for c in chunks if c.get("role") == "user")
    model = d.get("runSettings", {}).get("model", "?").replace("models/", "")
    rows.append((last_time(chunks), f, model, turns, os.path.getsize(p) // 1024, first_user_line(chunks)))

rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
esc = lambda s: s.replace("|", "\\|")
out = [
    "# Index",
    "",
    f"{len(rows)} chats, newest first. Rebuild with `python3 tools/build_index.py`.",
    "Read one with `python3 tools/read_chat.py \"<title>\"`.",
    "",
    "| Last turn | Title | Model | User turns | KB | Opens with |",
    "|---|---|---|---|---|---|",
]
out += [f"| {r[0]} | {esc(r[1])} | {r[2]} | {r[3]} | {r[4]} | {esc(r[5])} |" for r in rows]
open(os.path.join(ROOT, "INDEX.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")
print(f"indexed {len(rows)} chats")
