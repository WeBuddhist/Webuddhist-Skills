---
name: translation-pipeline
description: >
  Translate one text into one language from start to finish: split, first draft, keywords, keyword
  map, word senses, termbase, final translation, review, merge, notes, subtitle copy, upload. Names
  the guide, script, output, check and approval for every step, for any root language and any
  target language.

  Trigger on "translate this whole text into X", "run the translation pipeline", "what is the next
  step of this translation", "build the senses / termbase for X from the draft".
profile: rails-vault
supersedes:
  - abhidhamma-rails/4-SYSTEM/Skills/translation-pipeline/SKILL.md
---
> For WeBuddhist work, apply [Method v2026.12.5](https://github.com/WeBuddhist/method) and [Drive agent playbooks](https://drive.google.com/drive/folders/14yM0cYlgMHHuT75QMe-_WjtKzUyI3eeq) first. Drive alone holds knowledge and evidence. Ignore legacy vault publication steps. Keep user reality separate from solution proposals and obtain pair review for material changes.


# translation-pipeline

> **Locations.** `$SKILL` is this skill's own directory. All other `$NAME`
> paths resolve per repo — see `rails/PROFILES.md`. Block ID and heading rules
> are in `rails/CONVENTIONS.md`.

The whole route from a root text to a finished, published translation, in order. Each step names the skill or script that does it, what it reads and writes, how it is checked, and where the user must approve. How to do a step well is in its guide or skill; this file says what comes when.

The idea: a first draft shows how each word of the root text gets translated. From that evidence one fixed term per meaning is chosen (the termbase). The text is then translated **again, fresh from the root**, with those terms. Without this, a long text drifts and the same line gets different wording in different chapters. Correct output has the same block IDs, lines and marks as the root text, and the same wording wherever the root repeats.

> **Why English comes first.** The keyword extractor only works on English. So every text is first drafted in English, the keywords are taken from that draft and mapped back to the root text, and the root words found that way become the keyword list for every other language.

**Nothing here is tied to one root language.** `<root>` is whatever the vault's root texts are written in: `pali` in a Pāli vault, `chinese` in a Chinese one. What is fixed for one vault (its texts, tracks, library ids, decided short forms and standing terms) is in that vault's annex in `$SYSTEM/Guidelines/`, under "Translation pipeline". **Read it before starting.** If the vault has none, ask for what is missing.

**Everything needed is in `$SKILLS/`:** this skill has the guides (`guides/`), scripts (`scripts/`) and audience profiles (`audience_profile/`); the extractor, subtitle and upload steps are skills of their own. `AI_translation/`, in the vault root, holds what the work produces; make it if it is not there.

**Other translation skills:** `zeroshot-translate` gives a quick draft, and `graded-translate` translates a verse text for several reading levels from the rails. Use this one for a whole text that goes straight from the root to the library.

---

## Inputs

Ask for any of the first four that is missing.

| Value | Meaning | Pāli vault | Chinese vault |
|---|---|---|---|
| `<root>` | root language in lower case; also the name of its folder | `pali` | `chinese` |
| `<text>` | file name of the root text, without `.md` | `pi-4` | `zh-1` |
| `<lang>` and `<tag>` | target language in lower case, and its tag | `russian`, `ru` | `russian`, `ru` |
| `<audience>` | a profile in this skill's `audience_profile/` or the vault's own `AI_translation/audience_profile/`, by its file name | `plain` | `plain` |
| Root text | `$SOURCE_TEXTS/<text>.md` (read-only) | | |
| `<track>` | track folder in `$TRANSFORMATIONS/Translations/` | see the annex | see the annex |
| Style file | `$WORK/pipeline/<lang>-style.md`: register, quote marks, **how short forms are written**, core terms, lessons from reviews | | |

The profiles say who the readers are and how the text should speak to them. Draft, termbase and final translation all follow the profile, and its name stands in every file name.

`plain`, `children` and `scholars` fit any text. Each profile says at its top if it is only a draft; the annex says which are in use. A profile that only one vault needs goes in that vault's `AI_translation/audience_profile/`, because installing this skill again replaces its folder.

A language without a style file gets one before step 2. Where a style file is older than a decision written here or in an approved termbase, the newer one wins.

## Output

Files of the root language, in `AI_translation/<root>/`:

| Step | File | Content |
|---|---|---|
| 1 | `<text>_split_chapters/` | the root text by chapter; the same for every profile |
| 4, English | `<text>-keywords-by-reference-<root>-<audience>.md` | the root words of the English keyword map; one per profile |

Working files in `AI_translation/<lang>/` (`english` too):

| Step | File | Content |
|---|---|---|
| 2 | `<text>-<lang>-<audience>-zeroshot_split_chapters/` and `<text>-<lang>-<audience>-zeroshot.md` | first draft, by chapter and merged |
| 4 | `<text>-keywords-by-reference-<root>-<lang>-<audience>.md` | keyword map, by block |
| 5 | `<text>-<root>-word-<lang>-senses-<audience>.md` | every rendering of each root word, grouped by meaning |
| 6 | `<text>-<root>-<lang>-termbase-<audience>.md` | one fixed term per meaning |
| 7 | `<text>-<lang>-<audience>-rails_split_chapters/` | final translation, by chapter |
| 9 | `<text>-<lang>-<audience>.md` | final translation, merged |

The published copies go in the track folder `$TRANSFORMATIONS/Translations/<track>/`: `<text>-<lang>-<audience>.md` and `<text>-<lang>-<audience>-subtitle.md`.

Scratch, briefs, notes and the run log (`agents-run.md`) go in the **scratch folder**: `$WORK/pipeline/<text>-<tag>/` for `plain`, `$WORK/pipeline/<text>-<tag>-<audience>/` for any other profile.

---

## Output file format

Examples from a Pāli text; the format is the same for every root language.

| File | One line looks like |
|---|---|
| Draft and final chapters | the translated lines of the block, ` ^4-1` at the end of its last line, one blank line between blocks |
| Keyword map | `[4-1] puggalo=person, vimutto=liberated` |
| Root-only list | `[4-1] puggalo, vimutto` |
| Senses | `rūpa: {matter as one of the five aggregates: material form / matter; what the eye sees: visible form}` |
| Termbase | `rūpa: {matter as one of the five aggregates: material form; what the eye sees: visible form}` |

The merged file starts with this frontmatter:

```yaml
---
title: <translated title> - <"Plain English" in the target language>
translator: <from the annex>
source_title: <title in the root language>
root_text: $SOURCE_TEXTS/<text>.md
license: public
source: https://webuddhist.com
source_split: AI_translation/<root>/<text>_split_chapters
source_text_id: <text_id from the split's frontmatter.txt>
source_edition_id: <edition_id from the split's frontmatter.txt>
translation_of: <text_id from the split's frontmatter.txt>
language: <Language>
lang_tag: <tag>
file_type: translation
audience_profile: $SKILL/audience_profile/<audience>.md
termbase: AI_translation/<lang>/<text>-<root>-<lang>-termbase-<audience>.md
termbase_approved: <date>
approach: "<how it was translated and reviewed, in one sentence>"
segment_ids: "^<first> … ^<last> (<count> blocks, matching the source)"
chapters: <what the chapters are>
split_chapters: AI_translation/<lang>/<text>-<lang>-<audience>-rails_split_chapters
generated: <date>
status: draft
---
```

Leave out `text_id`, `edition_id` and `toc_id` for a new text: the upload tool writes them. If the file replaces a text that is already in the library, carry its ids over.

---

## The flow

Everything below belongs to **one audience profile**. Another profile (say `children` after `plain`) is a full run of its own, English first, with its own files. Only the split of the root text is shared by all profiles.

**English comes first, because the keyword extractor only works on English.** It cannot read the root text or any other language. The English draft is what gives a text its keywords; the other languages then start from the root words that English found.

```
 ENGLISH (first, once per text and profile)        EVERY OTHER LANGUAGE (same profile)

 1 split the root text  →  <root>/<text>_split_chapters ────┐
 2 first draft, root → English                      2 first draft, root → that language
 3 keyword-extractor on the English draft           3 no extraction: take the root-only list ←─┐
   (it only works on English)                                                                  │
 4 keyword map: <root>=english                      4 keyword map: <root>=<that language>      │
      └─ keep only the root words  →  <root>/<text>-keywords-by-reference-<root>-<audience>.md ┘

 BOTH, from here on the same
 5 word senses                                      9 merge, frontmatter
 6 termbase (one term per meaning)                 10 notes out of the text, track copy
 7 final translation, fresh from the root          11 subtitle markers and subtitle copy
 8 independent review, then fixes                  12 library: test, then prod
```

In a Pāli vault step 4 gives `pali=english` and the list `pali/pi-4-keywords-by-reference-pali-plain.md`; in a Chinese vault `chinese=english` and `chinese/zh-1-keywords-by-reference-chinese-plain.md`.

Another language can start its step 4 as soon as the English step 4 is done. It does not have to wait for the final English translation.

The user decides how the short forms are written (step 2) and approves: a sample in steps 2, 4, 5 and 7; the whole termbase in step 6; the fixes in step 8; the notes list in step 10; each upload in step 12.

| Step | Skill or guide | Scripts |
|---|---|---|
| 1 | `guides/split-file-by-markers.md` | `split_chapters.py`, perhaps `move_notes.py inline` |
| 2 | `guides/zeroshot-translator.md` | `list_marks.py`, `check_translation.py`, `merge_rails.py` |
| 3, English only | `$SKILLS/keyword-extractor/SKILL.md` | its own |
| 4 | `guides/keyword-equivalence-mapper.md` | `mapper_chunks.py`; English also `make_root_keywords.py` |
| 5 | `guides/word-sense-grouper.md` | `sense_prepare.py` |
| 6 | `guides/termbase-builder.md` | `termbase_assemble.py` |
| 7 | `guides/rails-verse-translator.md` | `check_translation.py`, `termbase_adherence.py` |
| 8 | a written brief (the annex may name a model) | same checks as step 7 |
| 9 | this file | `merge_rails.py` |
| 10 | `guides/notes-out-of-text.md` | `move_notes.py`, `add_transclusions.py`, `verify_transclusions.py` |
| 11 | `$SKILLS/subtitle-markers/SKILL.md` | its own |
| 12 | `$SKILLS/library-upload/SKILL.md` | its own |

Read the guide of a step before starting it. Guides and scripts are in this skill's folder.

---

## Rules

**Translation**

1. **Translate the root text as written.** Nothing added, summarised, merged or left out, however repetitive. Possible mistakes in it are translated as they stand and reported; only a plain spelling slip is read as the word meant.
2. **Same structure as the root text:** the same block IDs in the same order, the same number of lines per block, the same heading levels, one blank line between blocks.
3. **No "—" or "–"** unless the root text has one in that line, and then the same number. Rephrase instead. A plain hyphen in the frontmatter title is fine.
4. **Short forms and patterns: ask, never decide.** A root text has its own: `…pe…` in Pāli, `乃至` or `云云` in Chinese, abbreviations, signs, numbering, brackets. How each is written in the target language is the user's choice (step 2 lists them and asks). The answer holds for the whole text and is used in the same places as in the root. A form without an answer is a question, even in the middle of the work.
5. **The same root line gets the same translation** through the whole text. Build repeated formulas by script from fixed strings.
6. **Titles are the translated name only,** with no original name or bracketed gloss.
7. **Variant readings stay inline, in brackets, until step 10.** The chapter files keep them for good.
8. **The termbase comes from this text's own evidence** (steps 4 and 5). Compare it with the language's other texts and list every difference with its reason.
9. **The final translation is made fresh.** Whoever translates in step 7 never opens the draft, the keyword map, the senses or an existing translation.
10. **Existing human translations are never copied.** Many are under copyright. Use one only where the user has said how.

**Working**

11. **A sample first, then stop.** In steps 2, 4, 5 and 7, do a first part (the preamble and chapter 1, or about 80 words of the list), show it, and wait for approval.
12. **Ask before running agents in parallel.** Each agent gets a written brief, its own output files and the style file.
13. **`$SOURCES/` and `$SYSTEM/` are read-only,** unless the user asks for a change there. Scratch goes in `$WORK/pipeline/`.
14. **Upload only with the user's yes,** for this text and this environment. A test environment (dev or testing) before prod.
15. **Commit only when asked,** only this work's files, and never push.
16. **One profile, one set of files.** Never mix the draft, keyword list, map or termbase of two profiles.
17. **If an earlier step changes, redo what was built on it.** A changed draft means new keywords and a new map; a changed final chapter means steps 9 to 11 again, with the same notes table.

---

## Procedure

Run from the vault root. `S` stands for `$SKILL/scripts`. Run scripts as `python -I -X utf8 -B <script> …`.

**Where to start.** Look at which files of the Output tables exist for this profile and are complete, read `agents-run.md` if there is one, and begin at the first missing step. Tell the user which step that is. Log every step, approval and open question in `agents-run.md`.

### Step 1: Split the root text

- Output: `AI_translation/<root>/<text>_split_chapters/` (`preamble.md`, the chapters, `frontmatter.txt`), used by every language and profile. If it exists, reuse it.
- The notes must stand **in brackets in the text**, so that the translators keep them in place. If the root text already has them as `[^d1]` / `[^f1]`, make a copy with the notes inline first, under the same file name, and split that:
  `S/move_notes.py inline $SOURCE_TEXTS/<text>.md <scratch folder>/<text>.md`
- Cut at the places the user names or confirms. Number the files in reading order (`1-…md`, `2-…md`):
  `S/split_chapters.py <root text or its copy> AI_translation/<root> --strip-frontmatter --keep-preamble --section "<first line of the chapter>::1-<name>.md" …`
- If the root text has changed since, compare the split with `$SOURCE_TEXTS/<text>.md`, leaving out notes and ` ↩️`, and report differences before going on.

### Step 2: First draft

Translate straight from the root text, following the audience profile. This holds for every language: never translate from the English.

1. **Short forms first.** List what the root text has:
   `S/list_marks.py AI_translation/<root>/<text>_split_chapters`
   - Look up which of them already have an answer for this language, in its style file or in the annex. Those are used again without asking.
   - **Ask the user about every other one** before translating: the form, how often it occurs, one example with its block ID and what it stands for, and two or three ways to write it. Examples for `…pe…`: keep it, use the language's own sign, write only `…`, or write the passage out in full.
   - Also ask about patterns the script can't see, such as elisions without a sign, stock abbreviations in full words, or numbers written as words.
   - Write the answers as a table in the style file (form, how it is written, date). Leave nothing to a guess.
2. Sample: the preamble, chapter 1, and a list of formulas and key terms for later agents to follow. Stop for approval.
3. Translate the remaining chapters.
4. If more than one agent worked on it, do a **consistency pass** over the whole text: one form per formula and term, changed only where the root has that item.
5. Check. Give one `--mark "ROOT=TARGET"` for every short form the user decided:
   `S/check_translation.py AI_translation/<root>/<text>_split_chapters AI_translation/<lang>/<text>-<lang>-<audience>-zeroshot_split_chapters --mark "…pe…=…"`
6. Merge, without frontmatter (`-`):
   `S/merge_rails.py AI_translation/<root>/<text>_split_chapters <draft chapters> - AI_translation/<lang>/<text>-<lang>-<audience>-zeroshot.md`

### Step 3: Keyword list

- **English:** the extractor only works on English, so this is the one language where it runs. Run `keyword-extractor` on the merged English draft. Its result, `…-zeroshot-by-reference.md`, is the list for step 4.
- **Every other language:** no extraction. Use the root-only list of the same profile, `AI_translation/<root>/<text>-keywords-by-reference-<root>-<audience>.md`.
  - If it does not exist, stop: English steps 2 to 4 for this text and profile come first. Never use the list of another profile.

### Step 4: Keyword map

1. Cut the list into chapters. `<list>` is the file from step 3, `<map dir>` is `mapper/` in the scratch folder:
   `S/mapper_chunks.py split <list> AI_translation/<root>/<text>_split_chapters <map dir>`
2. For each `<chapter>.keywords.md`, write `<chapter>.mapped.md`: the same lines and the same keywords, each with its match **in that very block**, in dictionary form. Always written `root word=translation`; with the English list, the root word is the one to find. No match: `(no direct equivalent)`. No `, ` inside a value.
3. Sample: chapter 1. Stop for approval, then the rest.
4. Put it together. Keep sample files out of `<map dir>`, since a block found twice stops the script:
   `S/mapper_chunks.py assemble <list> <map dir> AI_translation/<lang>/<text>-keywords-by-reference-<root>-<lang>-<audience>.md`
5. Check that the commonest words have one or two sensible values each.
6. **English only: keep the root words for the other languages.** This writes `AI_translation/<root>/<text>-keywords-by-reference-<root>-<audience>.md`. It never overwrites a list that exists:
   `S/make_root_keywords.py <text> <root> <audience>`

### Step 5: Word senses

1. Collect every value of every word, in `<parts>` files (about one per 1,800 words):
   `S/sense_prepare.py <text> <root> <lang> <tag> <audience> <parts>`
2. Group the values by meaning. The label of each meaning is a short English explanation, never a copy of the translation.
3. Sample: the first 80 words. Stop for approval, then the rest.
4. Check: the same words as in the collected files, each once, and every value present.

### Step 6: Termbase

1. Write the choices in `termbase/decisions*.tsv` in the scratch folder, one per line, tab-separated: `word|number of the meaning, from 0`, the term, the reason. Every meaning with two or more candidates needs a choice.
2. Align word families and contrasted pairs over the whole text, and compare with the language's other termbases.
3. Put it together. It must end with `no errors`:
   `S/termbase_assemble.py <text> <root> <lang> <tag> <audience>`
4. Show the user the counts, the terms that are not among the candidates, the close pairs, and the differences from the other texts. **Stop for approval.** After it, the termbase is locked: a term that does not fit is reported, not changed on the way.

### Step 7: Final translation

1. Sample: the preamble, chapter 1 and the opening of chapter 2, plus a file of fixed formulas. Stop for approval.
2. Translate the remaining chapters from the root text with the locked termbase (Rule 9).
3. Consistency pass over the whole text: the same root line must have the same translation everywhere.
4. Check the structure as in step 2, with the same `--mark` pairs, on the `rails_split_chapters` folder.
5. Check the terms:
   `S/termbase_adherence.py AI_translation/<root>/<text>-keywords-by-reference-<root>-<audience>.md <termbase> <final chapters> <report.md>`
   - One rule serves every language; there is nothing to set up. It allows for different word endings, so a reported miss is something to read, not yet a mistake.
   - Some misses are false. Read them and fix the real ones.

### Step 8: Review and fixes

1. Reviewers who did not translate the text compare the root with the translation, without termbase or notes. They look for wrong meaning, lost or added negations, numbers, things left out, and unnatural language. They change nothing.
2. Check each finding against the root text, then show the user the list, sorted by how serious it is, with a recommendation. For each item give the link to the line, the block ID and what the line means. **Stop for approval.**
3. Apply the approved fixes to the chapters, and to the termbase where a term changes. Repeat the checks of step 7.

### Step 9: Merge

Write the frontmatter (see Output file format) to a file in the scratch folder, then merge. It must print `OK`:
`S/merge_rails.py AI_translation/<root>/<text>_split_chapters <final chapters> <frontmatter.yaml> AI_translation/<lang>/<text>-<lang>-<audience>.md`

### Step 10: Notes and track copy

1. List the notes next to those of the root text. `<merged>` is the file from step 9, `<table>` is `notes.tsv` in the scratch folder. For other note brackets than `[ ]` and `{ }`, add for example `--brackets "[] 【】"`:
   `S/move_notes.py table $SOURCE_TEXTS/<text>.md <merged> <table>`
2. Fill in the table as the guide says: translate each other reading, decide whether it means something different here, word the footnotes. Names of editions: `$WORK/pipeline/<lang>-editions.tsv`.
3. Try it. Nothing is written yet; it must say `OK` twice:
   `S/move_notes.py write $SOURCE_TEXTS/<text>.md <merged> <table> <editions.tsv> <track file>`
4. Show the list and **stop for approval.** If the track folder already has this text, ask before replacing it.
5. The same command with `--write`. It puts every note in the merged file and writes the track copy with only those that matter to a reader.
6. Add the links to the root text. It must say `ALL OK`:
   `S/add_transclusions.py <track file> $SOURCE_TEXTS/<text>.md .`
   `S/verify_transclusions.py <track file> . 5`

A text without any notes goes the same way; its table is just empty.

### Step 11: Subtitle copy

- Run `subtitle-markers` on the track copy: the translation gets ` ↩️` in as many places per block as the root text, then the `-subtitle.md` copy is built from it.
- Do this after step 10. A marker inside a note causes trouble.
- Only for a text that will be shown as subtitles. `subtitle-markers` comes with `rails-template`; where it is not installed, skip this step and say so.

### Step 12: Library

1. Run `library-upload`: `status` first, then a test environment for the main text and the subtitle copy. Show the plan, send after the yes, check that `status` says `ok`.
2. The same on prod, with a separate yes.
3. If the text is already in the library, its content is changed in place. Never re-segment or replace an edition without asking.

**Report** at every stop: what was done, the results of the checks, what needs a decision, and what is not yet committed or uploaded.

---

## Language notes

Standing decisions on words (*dhamma* in English, standard Buddhist terms in Hindi, pairs to keep apart …) belong to a vault, not to this skill. They are in the annex under "Translation pipeline", in the language's style file, and in the approved termbases of its other texts.

---

## Completion check

- [ ] All files carry the name of one profile, and the keyword list used is that profile's.
- [ ] For English: the root-only list was written to `AI_translation/<root>/`.
- [ ] Every file in the Output tables exists, and `agents-run.md` records each approval.
- [ ] `check_translation.py` reports OK for every chapter, or each remaining difference is explained.
- [ ] Every short form of the root text has an answer from the user, written in the style file.
- [ ] The termbase was approved before step 7, and `termbase_assemble.py` ended with `no errors`.
- [ ] The independent review is done and the approved fixes are in.
- [ ] `merge_rails.py` printed `OK`, `move_notes.py` said `OK` for both files, and `verify_transclusions.py` said `ALL OK`.
- [ ] No variant or reference bracket is left in the text of the track copy or its subtitle copy.
- [ ] The subtitle copy has as many pieces per block as the root text.
- [ ] The library shows `ok` on every environment the user approved; nothing was sent anywhere else.
- [ ] Nothing was committed or pushed without being asked.
