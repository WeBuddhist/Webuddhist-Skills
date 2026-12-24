---
name: keyword-extractor
description: >
  Run three scripts in order (TF-IDF words, YAKE phrases, merge by block) on an English draft
  translation, to get one keyword list per block ID. English only. It is step 3 of
  `translation-pipeline`, whose keyword map pairs each keyword with its word in the root text.

  Trigger on "run the keyword extractor", "keywords by reference", "keywords per block from the
  English draft". To rank a corpus or build a term registry, use `keyword-extract` instead.
profile: rails-vault
supersedes:
  - abhidhamma-rails/4-SYSTEM/Skills/keyword-extractor/SKILL.md
---
> For WeBuddhist work, apply [Method v2026.12.5](https://github.com/WeBuddhist/method) and [Drive agent playbooks](https://drive.google.com/drive/folders/14yM0cYlgMHHuT75QMe-_WjtKzUyI3eeq) first. Drive alone holds knowledge and evidence. Ignore legacy vault publication steps. Keep user reality separate from solution proposals and obtain pair review for material changes.


# keyword-extractor

> **Locations.** `$SKILL` is this skill's own directory. All other `$NAME`
> paths resolve per repo — see `rails/PROFILES.md`. Block ID and heading rules
> are in `rails/CONVENTIONS.md`.

Takes a finished **English** draft translation and lists the keywords of every block (`[4-1] body, destroyed, kind of person, …`). That list is the input of the next pipeline step, `keyword-equivalence-mapper`, which pairs each keyword with its word in the root language. The skill only runs scripts: no keyword is picked, added or removed by hand, so the same draft always gives the same keywords.

> **The extractor only works on English.** Its word scores come from an English news corpus, and its phrase step runs YAKE in English. It cannot read the root text or any other translation. **That is why every text is translated into English first:** the English draft gives the keywords, the map pairs them with the root text (`<root>=english`), and the root words of that map become the keyword list for every other language.

The root language does not matter here. With a Pāli root the map is `pali=english` and the list is `AI_translation/pali/<text>-keywords-by-reference-pali-<audience>.md`; with a Chinese root, `chinese=english` and `AI_translation/chinese/<text>-keywords-by-reference-chinese-<audience>.md`. `translation-pipeline` has the whole route.

Keywords belong to **one audience profile**, because they come from that profile's English draft. Another profile needs its own draft and its own run.

Not the same as `keyword-extract`, which ranks the vocabulary of a whole corpus and builds the source-term registry. This skill gives a plain list per block and exists to feed `translation-pipeline`.

---

## Inputs

1. **The English draft, merged into one file:** `AI_translation/english/<text>-english-<audience>-zeroshot.md`
   - Every block ends with its block ID (`^4-1`), with a blank line between blocks.
   - No frontmatter: step 2 does not strip it, so its words would be scored as text.
   - The final draft: run the skill after the consistency pass, not before.
2. **Python with `yake`**, called `<python>` below. The vault's annex may say which one has it. If none does, ask before installing (`pip install yake`). The other packages in `scripts/requirements.txt` are for step 0 only.
3. **The English word table:** `scripts/idf_corpus.py` in this skill.

If the draft is missing or still changing, stop and say so.

## Output

All files go to the folder `keywords/` next to the draft, so `AI_translation/english/keywords/`. `<stem>` is the draft's file name without `.md`, e.g. `pi-4-english-plain-zeroshot`.

| Step | Script | Writes | What it holds |
|---|---|---|---|
| 1 | `generate_en_translation_idf.py` | `<stem>_keyword.json` | single words, each with its block IDs |
| 1 | | `<stem>_scores.md` | the same words with their scores, highest first; for reading only |
| 2 | `keywords.py` | `<stem>-keywords.md` | phrases of 2 or 3 words, each with score and block IDs |
| 2 | | `<stem>-raw.json` | the same phrases as JSON |
| 2 | | `<stem>-preview.md` | every phrase before the cut-off; for reading only |
| 3 | `keywords_by_reference.py` | **`<stem>-by-reference.md`** | **the result:** block ID, then all its keywords |

Mind the names: step 1 uses an underscore (`_keyword.json`), step 2 a hyphen (`-keywords.md`). Step 3 needs both files.

---

## Output file format

`<stem>-by-reference.md`, one line per block, sorted by block ID, keywords in alphabetical order and separated by `, `:

```
[4-1] body, destroyed, having, kind, kind of person, liberated, liberations, person, taints, wisdom
[4-1-0] exposition
[4-2] body, destroyed, having, kind, kind of person, liberated, noble, noble persons, wisdom
```

A block with no keyword gets no line. These are usually short headings.

---

## Flow

```
draft (…-zeroshot.md)
  ├─ step 1  generate_en_translation_idf.py  → _keyword.json   (words)   ─┐
  │            (reads idf_corpus.py)                               ├─ step 3  keywords_by_reference.py → -by-reference.md
  └─ step 2  keywords.py                     → -keywords.md    (phrases) ─┘
                                                                              ↓
                                                            keyword-equivalence-mapper
```

- **Step 1, words.** Counts each word and weighs it by how rare it is in ordinary English (TF-IDF against 10,788 Reuters articles). Drops stop words, words of one or two letters, common words (IDF 5.0 or less) and transliterated words, meaning any word with a letter outside a to z (ā, ṣ, ǎ …).
- **Step 2, phrases.** YAKE finds phrases of 2 or 3 words and keeps those with a score of 0.2 or less (lower is better).
- **Step 3, merge.** Turns "keyword → blocks" into "block → keywords". Phrases found in no block are dropped.

Steps 1 and 2 don't depend on each other, so their order does not matter. Step 3 must come last.

---

## Rules

1. **English drafts only.** Never run it on another language or on the root text.
2. **Run all three steps on the same version of the draft.** If the draft changes, run all three again. Don't correct an output by hand.
3. **Step 3 always comes last.** It stops with `Not found` if step 1 or 2 has not run. It can't tell when their files are old, so Rule 2 matters.
4. **Always pass `-X utf8`.** Without it, step 1 crashes on Windows (`UnicodeEncodeError`) before it writes `_scores.md`.
5. **Don't judge or clean the keywords here.** The list has noise ("person is called", and "variant" from bracketed notes). The mapper marks words without a match in the root text `(no direct equivalent)`, and they drop out there.
6. **Outputs overwrite the last run of the same draft.** If the old ones are needed, they must be committed first.
7. **Don't commit unless asked.**

---

## Procedure

Run from the vault root. Replace `<text>` (file name of the root text without `.md`, e.g. `pi-4`) and `<audience>` (profile, e.g. `plain`).

1. **Check the draft.** It exists, its first line is not `---`, and nobody is still editing it.
2. **Check YAKE.** This must print `ok`:
   ```powershell
   <python> -X utf8 -c "import yake; print('ok')"
   ```
3. **Step 1, words:**
   ```powershell
   <python> -X utf8 -B $SKILL/scripts/generate_en_translation_idf.py AI_translation/english/<text>-english-<audience>-zeroshot.md
   ```
   Give it one file only. With two or more, it writes one combined file under another name, and step 3 won't find it.
4. **Step 2, phrases:**
   ```powershell
   <python> -X utf8 -B $SKILL/scripts/keywords.py AI_translation/english/<text>-english-<audience>-zeroshot.md
   ```
5. **Step 3, merge:**
   ```powershell
   <python> -X utf8 -B $SKILL/scripts/keywords_by_reference.py AI_translation/english/<text>-english-<audience>-zeroshot.md
   ```
   It prints how many block IDs the index covers.
6. **Check the result.** Compare that number with the number of blocks in the draft. Only a few blocks, mostly headings, should be missing (in finished books 0 to 2%). Open five blocks of running text and see that their keywords really stand in them.
7. **Report** the counts and the path of `<stem>-by-reference.md`, and name the next step: step 4 of `translation-pipeline`, with this file as its keyword list. After the map is done, `make_root_keywords.py <text> <root> <audience>` (in `translation-pipeline`) keeps its root words for the other languages.

**Step 0, only if `scripts/idf_corpus.py` is lost.** `generate_idf_corpus.py` builds it again. It needs `scikit-learn`, `nltk` and the Reuters corpus (`python -c "import nltk; nltk.download('reuters')"`), so ask before downloading. A new table can change which words pass, so never rebuild it just to tidy up.

---

## Completion check

- [ ] The draft was English, final, merged and without frontmatter.
- [ ] Steps 1, 2 and 3 all ran on the same version of the draft, in that order, with no error.
- [ ] `<stem>_keyword.json`, `<stem>-keywords.md` and `<stem>-by-reference.md` exist and carry this run's date.
- [ ] The blocks without a line were counted and are mostly headings; five blocks were read against the draft.
- [ ] No output was edited by hand.
- [ ] The report names `<stem>-by-reference.md` and the next step.
