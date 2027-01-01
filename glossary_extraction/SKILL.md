---
name: glossary-extraction
description: >-
  Reads a Tibetan edition from the WeBuddhist library with its commentary and
  translation segments, runs UCCA (Layer 3 syntactic) and semantic gloss
  generation with the project LLM router, and writes Obsidian markdown (gloss,
  UCCA, segment hub) in one step. Use when building glossary/UCCA notes for
  library editions, Obsidian vaults, interlinear gloss exports, or segment-based
  translation workflows.
---

# Glossary extraction and UCCA to Obsidian

## Quick start

From the **translation_scripts** repository root, with API keys configured for `config` and the repo **model router**, and the key of the library in `PROD_API_KEY`:

```bash
python skill/glossary_extraction/scripts/run_glossary_to_obsidian.py \
  --edition-id <EDITION_ID> \
  --indices 3
```

- **`--edition-id`** is required (ID of the edition on the library).
- **`--env`** is `prod` by default. `dev` and `testing` have their own data, and their keys in `DEV_API_KEY` and `TESTING_API_KEY`.
- Omit **`--indices`** only if you intend to process **all** lines (slow and costly).
- Use **`--dry-run`** to list `(index, segment_id)` without LLM calls.

More examples: [references/examples.md](references/examples.md). The API of the library is documented at https://library.webuddhist.com/api/llms.txt: read it before you change `scripts/library.py`. When things break: [references/troubleshooting.md](references/troubleshooting.md).

## What this skill does

1. **Library** — Read the lines of the edition, and for each line the commentaries and translations that are aligned with its segment (`library.py`).
2. **LLM** — `ucca_generator.generate_ucca_graph` then `gloss.generate_gloss` via `get_model_router()` from the repo `model` package (see `scripts/model.py`).
3. **Obsidian** — Writes notes under `obsidian/<vault_topic_path>/segment-N/` (gloss `.md`, UCCA `.md`, hub `segment-N.md`). Optional legacy disk export: `obsidian_export.export_to_obsidian`.

## Repository layout (this skill)

| Path | Purpose |
| --- | --- |
| `SKILL.md` | This file — agent/human entry point |
| `references/` | Examples, troubleshooting |
| `scripts/` | CLI and Python modules (`run_glossary_to_obsidian.py`, `library.py`, …) |
| `templates/` | Obsidian note shape examples (placeholders; exporter is source of truth) |
| `assets/` | Static examples (`config.json`) |
| `gloss.py` | Gloss prompt + `generate_gloss` (uses repo `models/gloss.py`) |

## Requirements

- Run with **repo root** as `--project-root` (or cwd); the CLI adds `scripts/`, this skill folder, and repo root to `sys.path` so `models`, `config`, and repo **`model`** resolve.
- Network access to the library, and an API key for it.

## Outputs and vault consumption

Vault-relative wikilinks, `kind` frontmatter (`gloss` / `ucca` / `segment`), gloss ↔ UCCA pairing by shared `file_stem`. Open `--obsidian-subdir` inside an Obsidian vault or merge that tree. Template shapes: [templates/](templates/).
