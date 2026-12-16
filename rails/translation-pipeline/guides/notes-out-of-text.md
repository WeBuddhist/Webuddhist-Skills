# Notes out of the text

> Guide for step 10 (Notes and track copy) of `translation-pipeline`. Where it and [`SKILL.md`](../SKILL.md) differ, `SKILL.md` wins.

Up to here the notes of the root text stand in the translation in brackets, where the root has them. This step moves them out: **variant readings** become durchens `[^d1]`, **the editor's remarks and references** become footnotes `[^f1]`. Run it once per text and language, after the translation is final, because a durchen quotes the translated words, and before the subtitle markers.

`move_notes.py` does the moving and the checks. What needs judgement is the table in between.

## What goes where

| File | What it gets |
|---|---|
| Merged file in `AI_translation/<lang>/` | **every** note, translated. A durchen keeps the number it has in the root text, so the two line up. |
| Track copy (what is uploaded) | **only** the variants that mean something different in this language, and the footnotes; numbered 1, 2, 3 … in reading order. |
| Chapter files | unchanged, with the notes in brackets. After a new merge from them, run this step again with the same table. |

Which notes are dropped is decided in the table, never by editing the track copy, so that a rebuild keeps it.

## Telling the notes apart

- **Variant reading:** another edition or manuscript reads other words here. It names who reads so (an edition, a manuscript, "in many", "all").
- **Footnote:** a reference to another text, a remark of the editor, a pointer such as "so also below". Also a reference or remark at the end of a variant note: that row gets a durchen and a footnote.
- **Neither:** a bracket that belongs to the text, such as words the translator supplied: `leave`.
- **In a heading** there is no note. A note that only concerns spelling is removed; show the user any other one.

Every root text has its own abbreviations for editions. If the vault's annex does not explain one, ask; don't guess.

## Names of the editions

Each edition is named in the target language (for a Pāli text *sī.* is "Sri Lankan edition" in English). Names already approved are in the annex or in `0-INBOX/temp/pipeline/<lang>-editions.tsv`. If a name is missing, propose one and **wait for the user's approval.** The file has one line per edition: name in the root text, tab, name in this language.

## Filling in the table

One row per note. The columns are explained at the top of `move_notes.py`.

- **`lemma`:** the words of the translation that the variant replaces, exactly as they stand just before the note. The library takes the marked words from it.
- **`other`:** the other reading, **translated the way our translation would have rendered it there**: same sentence frame, same termbase words. Put the root line and our line side by side. An omission is `( )`.
- **`same`:**
  - `no` = it means something else in this language: another word, another number of items, something left out or added, a case that changes the sense.
  - `yes` = it reads the same: spelling, joined or separate words, a prefix or particle that the translation does not show, a number or gender that the language does not mark.
- **`reason`:** for every row. Where two people could decide differently, mark the row for the user.
- **`root_keys`:** where the word order of the translation turns two notes of a block round, the script pairs them wrongly. Compare `note` with `root_note` in blocks with more than one note, and correct `root_keys` and `editions`.
- A label the translator wrote in the bracket ("variant", "spelling") is only a hint. Decide from the root text and the translation.
- If the text has been translated into another language already, compare: which variants that language kept is a good check, not a rule.

## Show the user before writing

1. The counts: notes, durchens, footnotes, kept, dropped, left, removed.
2. Ten sample definitions.
3. Everything the track copy keeps, and for the dropped ones the reason, grouped by kind.
4. The rows marked as doubtful, the notes in headings, and new edition names. For each the link to the line, the block ID and what the line means.

**Wait for approval.** Then run the script with `--write`.

## Checks

- The script prints `OK` for both files: the text is otherwise unchanged, every marker has one definition, and no bracket is left but those marked `leave`.
- `add_transclusions.py` and `verify_transclusions.py` pass on the track copy.
- Read five durchens in the text: do the marked words and the other reading fit together?
