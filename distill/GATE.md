# How to use this vault (gate protocol)

This folder is the **warm shelf**. Raw AI Studio exports stay at the repo root as **cold storage**.

## Always allowed

- Read `distill/index.md` or `distill/index.yaml`
- Read this file
- Read `distill/meta.json` for counts/models

## Ask first

Do **not** open anything under `distill/summaries/` or any raw chat file at the repo root until:

1. The user names today’s need (topic, mood, or a known chat)
2. You propose **1–3** matching rows from the index (title + why)
3. The user approves

Only then open the approved `summaries/<slug>.md` files. Open raw JSON only if exact wording is required.

## Daily pattern

```text
User: today's need → …
You: index-only scan → propose 1–3 → wait
User: yes / no / different ones
You: open approved summaries only
```

## Rebuild

```bash
python3 distill/scripts/build_distill.py
```

Summaries are **extractive shelf cards** (opening/mid/close + tags), not full rewrites of Argon.
