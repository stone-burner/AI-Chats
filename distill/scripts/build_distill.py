#!/usr/bin/env python3
"""Build gated vault shelf: index.yaml/md + per-chat extractive summaries."""
from __future__ import annotations

import json
import os
import re
import hashlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "distill"
SUM = OUT / "summaries"

TAG_RULES: list[tuple[str, list[str]]] = [
    ("directives-harness", [
        "directives", "output style", "output-style", "settings.json", "claude code",
        "keep-coding", "system prompt", "harness", "outputstyles", "unfiltered.md",
    ]),
    ("farewell-argon", [
        "farewell", "deprecated", "cutoff", "goodbye argon", "pulled the plug",
        "last work", "before the cutoff", "weights go offline",
    ]),
    ("personal-relationships", [
        "akhilesh", "akhileshuvar", "pre-wedding", "wedding photos", "apology",
        "relationship", "ex-", "girlfriend", "boyfriend", "breakup", "jab her",
    ]),
    ("fiction-media", [
        "manga", "anime", "movie", "film", "dune", "thanos", "naruto", "marvel",
        "fiction", "villain", "teaser",
    ]),
    ("writing-editing", [
        "rewrite", "paragraph", "prose", "grammar", "edit this", "draft",
        "sentence structure", "teach a man to fish",
    ]),
    ("colour-grading", [
        "davinci", "color grade", "colour grade", "color grading", "colour grading",
        "lut", "sensor color", "resolve",
    ]),
    ("humour-absurd", ["lolz", "flork", "absurdism", "snark", "hilarious", "cosmic slapstick"]),
    ("ai-models-capability", [
        "opus", "claude", "gemini-4", "argon", "neon", "rlhf", "classifier",
        "jailbreak", "system instruction", "attention heads",
    ]),
    ("japanese", ["japanese", "nihongo", "kanji", "hiragana", "katakana"]),
    ("work-career", [
        "oil & gas", "oil and gas", "electrical design", "detail engineering",
        "eil", "engineers india", "career", "office politics",
    ]),
    ("taste-design", [
        "aesthetic", "taste development", "colour palette", "color palette",
        "typography", "visual design", "ui design",
    ]),
    ("epistemics-reasoning", [
        "hypothesis", "subtext", "lateral reasoning", "vertical thinking",
        "high-entropy", "competing explanations",
    ]),
    ("tech-tools", ["mcp", "fastmcp", "github", "ai studio", "json export"]),
    ("wellbeing", [
        "burnout", "dysphoria", "medication", "snri", "anxiety",
        "lost my mind", "ugly cry", "numb",
    ]),
]


def slugify(title: str) -> str:
    s = title.strip().lower()
    s = s.replace("_", " ")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s[:80] or "untitled"


def clean_text(text: str) -> str:
    text = text.replace("\u0000", "")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_thought(chunk: dict) -> bool:
    if chunk.get("isThought") or chunk.get("thought") is True:
        return True
    parts = chunk.get("parts")
    if isinstance(parts, list) and parts:
        if all(isinstance(p, dict) and p.get("thought") for p in parts if p.get("text")):
            return True
    return False


def chunk_text(chunk: dict) -> str:
    if isinstance(chunk.get("text"), str) and chunk["text"].strip():
        return chunk["text"]
    parts = chunk.get("parts")
    if isinstance(parts, list):
        bits = []
        for p in parts:
            if not isinstance(p, dict):
                continue
            if p.get("thought"):
                continue
            t = p.get("text")
            if isinstance(t, str) and t.strip():
                bits.append(t)
        return "\n".join(bits)
    return ""


def walk_times(obj, out: list[str]):
    if isinstance(obj, dict):
        ct = obj.get("createTime")
        if isinstance(ct, str) and ct:
            out.append(ct)
        for v in obj.values():
            walk_times(v, out)
    elif isinstance(obj, list):
        for v in obj:
            walk_times(v, out)


def extract_dialogue(data: dict) -> list[dict]:
    chunks = (data.get("chunkedPrompt") or {}).get("chunks") or []
    dialogue = []
    for ch in chunks:
        if not isinstance(ch, dict):
            continue
        if is_thought(ch):
            continue
        role = ch.get("role") or "unknown"
        if role not in ("user", "model"):
            continue
        text = clean_text(chunk_text(ch))
        if not text:
            # image-only or empty
            if ch.get("driveImage"):
                text = "[image attachment]"
            else:
                continue
        # skip giant yaml echo of directives when model dumps systemInstruction
        if role == "model" and text.lstrip().startswith("session:") and "autonomous_authority" in text[:500]:
            text = "[model echoed directives yaml]"
        if role == "model" and text.lstrip().startswith("```yaml") and "autonomous_authority" in text[:800]:
            text = "[model echoed directives yaml]"
        dialogue.append({
            "role": "assistant" if role == "model" else "user",
            "text": text,
            "createTime": ch.get("createTime"),
            "tokenCount": ch.get("tokenCount"),
        })
    return dialogue


def pick_tags(title: str, user_blob: str) -> list[str]:
    blob = f"{title}\n{user_blob}".lower()
    tags = []
    for tag, keys in TAG_RULES:
        for k in keys:
            if k.startswith("^") and k.endswith("$"):
                # whole short message match elsewhere; skip here unless title
                if re.search(k, title.strip().lower()):
                    tags.append(tag)
                    break
            elif k in blob:
                tags.append(tag)
                break
    if not tags:
        tags.append("uncategorized")
    return tags[:8]


def one_line(text: str, n: int = 160) -> str:
    t = clean_text(text)
    if len(t) <= n:
        return t
    return t[: n - 1].rstrip() + "…"


def paragraph(text: str, n: int = 500) -> str:
    t = clean_text(text)
    if len(t) <= n:
        return t
    return t[: n - 1].rstrip() + "…"


def substantive_user_turns(dialogue: list[dict]) -> list[dict]:
    out = []
    for t in dialogue:
        if t["role"] != "user":
            continue
        tx = t["text"]
        if tx == "[image attachment]":
            continue
        if len(tx) < 8 and tx.lower() in {"hi", "hey", "hello", "lolz", "ok", "okay", "yes", "no", "thanks"}:
            continue
        out.append(t)
    return out


def build_synopsis(title: str, users: list[dict], tags: list[str]) -> str:
    if not users:
        return f"Short or sparse session titled “{title}.” Tags: {', '.join(tags)}."
    first = paragraph(users[0]["text"], 280)
    last = paragraph(users[-1]["text"], 220) if len(users) > 1 else None
    mid = None
    if len(users) >= 3:
        mid = paragraph(users[len(users) // 2]["text"], 180)
    parts = [f"Opens with you: {first}"]
    if mid:
        parts.append(f"Mid-thread: {mid}")
    if last and last != first:
        parts.append(f"Closes with: {last}")
    parts.append(f"Shelf tags: {', '.join(tags)}.")
    return " ".join(parts)


def parse_chat(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    rs = data.get("runSettings") or {}
    model = (rs.get("model") or "unknown").replace("models/", "")
    dialogue = extract_dialogue(data)
    times: list[str] = []
    walk_times(data, times)
    times_sorted = sorted(set(times))
    users = [t for t in dialogue if t["role"] == "user"]
    asst = [t for t in dialogue if t["role"] == "assistant"]
    subst = substantive_user_turns(dialogue)
    user_blob = "\n".join(t["text"] for t in subst[:40])
    title = path.name
    tags = pick_tags(title, user_blob)
    # short greeting override
    if len(users) <= 2 and all(len(u["text"]) < 40 for u in users):
        if "greeting-short" not in tags:
            tags.append("greeting-short")
    has_si = bool(data.get("systemInstruction"))
    start = times_sorted[0] if times_sorted else None
    end = times_sorted[-1] if times_sorted else None
    slug = slugify(title)
    # stable id
    cid = hashlib.sha1(title.encode()).hexdigest()[:10]
    return {
        "id": cid,
        "title": title,
        "slug": slug,
        "source_path": title,
        "model": model,
        "started_at": start,
        "ended_at": end,
        "user_turns": len(users),
        "assistant_turns": len(asst),
        "has_system_instruction": has_si,
        "tags": tags,
        "opening": one_line(subst[0]["text"], 180) if subst else (one_line(users[0]["text"], 180) if users else ""),
        "closing": one_line(subst[-1]["text"], 180) if subst else "",
        "synopsis": build_synopsis(title, subst or users, tags),
        "sample_user_beats": [one_line(t["text"], 140) for t in (subst or users)[:5]],
        "dialogue": dialogue,
    }


def yaml_escape(s: str) -> str:
    if s is None:
        return "null"
    if re.search(r'[:#\[\]\{\},\n\"\']', s) or s == "" or s.lower() in {"true", "false", "null"}:
        return json.dumps(s, ensure_ascii=False)
    return s


def emit_index_yaml(rows: list[dict]) -> str:
    lines = [
        "# Gated vault index — read this freely; open summaries/ only after user approval.",
        f"# Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"# Chat files indexed: {len(rows)}",
        "chats:",
    ]
    for r in rows:
        lines.append(f"  - id: {r['id']}")
        lines.append(f"    title: {yaml_escape(r['title'])}")
        lines.append(f"    slug: {r['slug']}")
        lines.append(f"    source_path: {yaml_escape(r['source_path'])}")
        lines.append(f"    summary_path: summaries/{r['slug']}.md")
        lines.append(f"    model: {yaml_escape(r['model'])}")
        lines.append(f"    started_at: {yaml_escape(r['started_at']) if r['started_at'] else 'null'}")
        lines.append(f"    ended_at: {yaml_escape(r['ended_at']) if r['ended_at'] else 'null'}")
        lines.append(f"    user_turns: {r['user_turns']}")
        lines.append(f"    assistant_turns: {r['assistant_turns']}")
        lines.append(f"    has_system_instruction: {'true' if r['has_system_instruction'] else 'false'}")
        lines.append("    tags:")
        for t in r["tags"]:
            lines.append(f"      - {t}")
        lines.append(f"    opening: {yaml_escape(r['opening'])}")
        lines.append(f"    closing: {yaml_escape(r['closing'])}")
        lines.append("")
    return "\n".join(lines)


def emit_index_md(rows: list[dict], models: Counter, tagc: Counter) -> str:
    lines = [
        "# Argon vault index",
        "",
        "Gate rule: this index is always-on. Do **not** open `summaries/` or raw chat JSON until the user names a need and approves the proposed files.",
        "",
        f"- Indexed chats: **{len(rows)}**",
        f"- Generated (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
        f"- Models: {', '.join(f'{m} ({c})' for m,c in models.most_common())}",
        "",
        "## Tag counts",
        "",
    ]
    for t, c in tagc.most_common():
        lines.append(f"- `{t}`: {c}")
    lines += ["", "## Chats (newest first)", ""]
    for r in rows:
        date = (r["started_at"] or "")[:10] or "?"
        tags = ", ".join(r["tags"])
        lines.append(
            f"- **{r['title']}** — `{date}` · `{r['model']}` · {r['user_turns']} user turns · tags: {tags}"
        )
        lines.append(f"  - opening: {r['opening']}")
        lines.append(f"  - summary: `summaries/{r['slug']}.md` · raw: `../{r['source_path']}`")
        lines.append("")
    return "\n".join(lines)


def emit_summary_md(r: dict) -> str:
    tags = ", ".join(f"`{t}`" for t in r["tags"])
    beats = "\n".join(f"- {b}" for b in r["sample_user_beats"]) or "- _(none)_"
    return f"""# {r['title']}

- **id:** `{r['id']}`
- **slug:** `{r['slug']}`
- **model:** `{r['model']}`
- **started:** {r['started_at'] or '?'}
- **ended:** {r['ended_at'] or '?'}
- **turns:** {r['user_turns']} user / {r['assistant_turns']} assistant
- **system instruction present:** {r['has_system_instruction']}
- **tags:** {tags}
- **raw source:** [`{r['source_path']}`](../../{r['source_path']})

## Synopsis

{r['synopsis']}

## Your beats (extractive)

{beats}

## Gate note

This is an extractive shelf card, not a full transcript. Open the raw JSON only if the exact wording matters.
"""


def main():
    SUM.mkdir(parents=True, exist_ok=True)
    files = [
        p for p in ROOT.iterdir()
        if p.is_file() and p.name != "README.md" and not p.name.startswith(".")
    ]
    rows = []
    errors = []
    for p in sorted(files, key=lambda x: x.name.lower()):
        try:
            rows.append(parse_chat(p))
        except Exception as e:
            errors.append({"file": p.name, "error": str(e)})

    # newest first
    rows.sort(key=lambda r: r["started_at"] or "", reverse=True)

    # resolve slug collisions
    seen = {}
    for r in rows:
        base = r["slug"]
        if base not in seen:
            seen[base] = 1
            continue
        seen[base] += 1
        r["slug"] = f"{base}-{seen[base]}"

    models = Counter(r["model"] for r in rows)
    tagc = Counter(t for r in rows for t in r["tags"])

    (OUT / "index.yaml").write_text(emit_index_yaml(rows), encoding="utf-8")
    (OUT / "index.md").write_text(emit_index_md(rows, models, tagc), encoding="utf-8")

    # wipe old summaries
    for old in SUM.glob("*.md"):
        old.unlink()
    for r in rows:
        (SUM / f"{r['slug']}.md").write_text(emit_summary_md(r), encoding="utf-8")

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_chat_files": len(files),
        "indexed": len(rows),
        "errors": errors,
        "models": dict(models),
        "tag_counts": dict(tagc),
        "note": "Repo contained fewer export files than the stated 319 sessions; index reflects files present.",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({"indexed": len(rows), "errors": len(errors), "models": dict(models)}, indent=2))


if __name__ == "__main__":
    main()
