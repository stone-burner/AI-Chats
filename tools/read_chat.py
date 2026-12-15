#!/usr/bin/env python3
"""Print one chat as plain text, without thinking chunks or the system prompt.

usage: read_chat.py "<title>" [--grep WORD] [--last N] [--thoughts]
"""
import json, os, re, sys, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument("title")
ap.add_argument("--grep", help="only turns containing this (case-insensitive)")
ap.add_argument("--last", type=int, help="only the last N turns")
ap.add_argument("--thoughts", action="store_true", help="include model thinking")
a = ap.parse_args()

path = os.path.join(ROOT, a.title)
if not os.path.isfile(path):
    hits = [f for f in os.listdir(ROOT) if a.title.lower() in f.lower() and not f.startswith(".")]
    if len(hits) != 1:
        sys.exit("no unique match; candidates: " + ", ".join(hits[:20]))
    path = os.path.join(ROOT, hits[0])

chunks = json.load(open(path, encoding="utf-8"))["chunkedPrompt"]["chunks"]
turns = [c for c in chunks if a.thoughts or not c.get("isThought")]
if a.grep:
    turns = [c for c in turns if re.search(re.escape(a.grep), c.get("text") or "", re.I)]
if a.last:
    turns = turns[-a.last:]
for c in turns:
    tag = "MODEL(thought)" if c.get("isThought") else c.get("role", "?").upper()
    body = c.get("text") or ("[error: %s]" % c["errorMessage"] if c.get("errorMessage") else "[non-text part]")
    print(f"=== {tag} {c.get('createTime','')[:16]}\n{body}\n")
