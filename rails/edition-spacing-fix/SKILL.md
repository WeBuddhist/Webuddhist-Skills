---
name: edition-spacing-fix
description: >
  Scan a published edition on the library for spacing errors — words run
  together ("whomI", "forthlike", "ofthe"), no space after punctuation
  ("wheels,fire"), doubled or stray spaces, odd whitespace — record every hit in
  a mapping file, and after human review fix the approved ones in place, so that
  every segment keeps its id and its alignments. Dry-run by default.

  Trigger when a user reports a spacing or run-together-word error in an
  uploaded text, or asks: "check the translation for spacing errors", "users say
  words are stuck together", "fix the missing spaces in the app", "patch the
  typos in the live edition", "whomI should be whom I".
profile: rails-vault
supersedes:
  - Dzongsar-dolma-bumtsok-rails/3-SKILLS/edition-spacing-fix/SKILL.md
---

# edition-spacing-fix

Every reader of the app sees the spacing errors of an uploaded translation, and fixing the vault file alone changes nothing for them. This skill works **on the edition on the library**: it scans the edition line by line, writes every finding to a **mapping** before anything changes, waits for a human to approve issue by issue, and sends only the approved fixes, one segment at a time. Correct output: the edition reads correctly, has the same segments with the same references and line counts, and the mapping records which fixes landed and when.

One script, run from the vault root: `$SKILL/scripts/spacing_fix.py`.

```
scan    <note> --env <dev|testing|prod>     read the edition -> mapping (read-only)
add     <map> --segment --line --original --proposed   record a hand-found issue
decide  <map> --approve ... --reject ... --set ID=text --comment ID=text
apply   <map>                               dry run: check the edition, print the fixes
apply   <map> --yes [--confirm prod]        send them, mark each issue fixed as it lands
verify  <map>                               confirm every fix on the library, count remaining hits
note    <map> [--file F] [--write]          make the fixes in a vault file (dry run by default)
```

---

## Inputs

| Input | Description | Required |
|---|---|---|
| **Uploaded note** | The vault file of the published text, e.g. `$TRANSLATIONS/<file>.md`. `library-upload` recorded its `edition_id` | yes |
| **`library-upload`** | The skill, installed next to this one. Its environments and API keys are used: see its *Inputs* | yes |
| **Word list** | The system dictionary (`/usr/share/dict/words`). Without it `word_join` detection is off and the scan says so | for `word_join` |
| **User reports** | Any specific error a reader reported (segment + text). Check it appears in the mapping; if the detector missed it, record it with `add` | when there are reports |

## Output

- `$WORK/edition-spacing-fix/<note-stem>.spacing-map.json` — the mapping, the source of truth. Updated by every command.
- `$WORK/edition-spacing-fix/<note-stem>.spacing-map.md` — the human review table, regenerated from the JSON on every save.
- On `apply --yes`: the edition fixed in place; each issue's `status: fixed` and `fixed_at` written into the mapping as it lands.
- On `note --write` (only with confirmation): the same fixes in the vault file.

---

## Output file format

The mapping (`*.spacing-map.json`):

```json
{
  "note": "$TRANSLATIONS/<file>.md",
  "note_stem": "<file>",
  "env": "prod", "edition_id": "…", "scanned_at": "2026-09-30T15:02:11+05:30",
  "segments": 332, "lines": 1082,
  "issues": [
    {
      "id": "S005",
      "segment": "I-6", "segment_id": "…", "line": 3, "line_offset": 29,
      "original": "whomI", "proposed": "whom I",
      "categories": ["camel_join"], "confidence": "high",
      "line_before": "You are the true friend in whomI take refuge.",
      "line_after":  "You are the true friend in whom I take refuge.",
      "decision": "pending | approved | rejected",
      "status": "open | fixed | gone",
      "comment": null, "fixed_at": null
    }
  ],
  "history": [ { "at": "…", "action": "scan | add | decide | apply | verify | note", "…": "…" } ]
}
```

`line` is the index of the line in the segment, and `line_offset` the place in the line. An issue in a title has `where` instead of the segment and line: `text`, `table of contents`, or both. The review table (`*.spacing-map.md`) has one row per issue — `ID | Where | Category | Conf. | Found | Proposed | Decision | Status` — then each issue in context (line before → after).

Detector categories:

| Category | Catches | Fix |
|---|---|---|
| `camel_join` | lower→Upper inside a word (`whomI`, `toBuddha`), a one-letter word run into a capitalised one (`OĀryā`) | insert a space |
| `punct_no_space` | `, ; : ! ?` straight into a letter (`wheels,fire`), a sentence period into a capital (`degeneration.By`) | insert a space |
| `word_join` | an unknown word that splits into two real words this text uses (`forthlike`, `ofthe`) — only on English lines, never on mantras | insert a space |
| `double_space`, `space_before_punct`, `edge_space` | doubled spaces, a space before `, ; : . ! ?`, whitespace at a line's edge | delete |
| `odd_space` | no-break / thin / zero-width spaces, tabs | replace with a space, or delete |
| `dash_spacing` | an em dash spaced on one side only, when the text's own style is closed | delete the stray space |
| `manual` | recorded by hand with `add` (user reports, lost letters) | as written |

---

## Rules

1. **The edition on the library is what gets scanned and fixed** — never infer its state from the vault file.
2. **Map before fixing.** Only issues in the mapping with `decision: approved` are sent.
3. **Report to the human before any write, and wait.** Show the issues (where, found → proposed) and anything the detector could not propose. A dry-run summary is not consent. `apply --yes` needs an explicit yes in the conversation naming the edition and the environment; `note --write` needs its own yes, because it edits a `$SOURCES/` file.
4. **Never re-upload to fix spacing.** A new edition has other segment ids, and loses every alignment.
5. **Only spacing — unless the human decides otherwise.** The detector proposes spaces only. A fix that changes letters (a lost letter, a misspelling) goes in as a `manual` issue with a comment, and is sent only if the human approves that exact text.
6. **Titles are fixed from the note.** `apply` sends the fixes of the text. An approved issue in a title is fixed in the note with `note --write`, and `library-upload` sends it from there.
7. **False positives are rejected in the mapping, not hidden.** A rejection carries over to later scans. Only generic English/Dharma vocabulary goes into `references/allowlist.txt` — never a text-specific name or mantra syllable.

---

## Procedure

### Step 1 — Scan (read-only)

```bash
python3 $SKILL/scripts/spacing_fix.py scan "<uploaded note>" --env prod
```

Read `*.spacing-map.md`. Re-running `scan` reads the edition again and keeps decisions, comments and fixed history.

### Step 2 — Triage (agent)

a. Confirm every error the users reported is in the mapping. If one is missing, record it:
   `spacing_fix.py add <map> --segment I-7 --line 3 --original "godsowered" --proposed "gods cowered" --comment "…"`
b. For each `review` issue, check the proposed text reads correctly in its line. Where the detector's proposal is wrong, correct it with `decide <map> --set ID=<text>` and add a `--comment` saying why.
c. Do not approve anything yourself. Note obvious false positives for the human.

### Step 3 — Report to the human and wait

List per issue: ID, where, found → proposed, and the comment where there is one. Ask which to approve. Record the answer:

```bash
python3 $SKILL/scripts/spacing_fix.py decide <map> --approve S001,S002 --reject S007
# shorthands: --approve all | high | review
```

### Step 4 — Dry run, confirm and send

```bash
python3 $SKILL/scripts/spacing_fix.py apply <map>
```

It stops when a line isn't what was scanned anymore: then go back to Step 1. State the environment, the edition id and the number of issues. After a clear yes:

```bash
python3 $SKILL/scripts/spacing_fix.py apply <map> --yes --confirm prod
```

It stops on the first error. What was sent until then is marked `fixed` in the mapping, and running it again sends the rest. At the end it runs `verify`: every fix must be on the library, and the segment and line counts must equal the scan's.

### Step 5 — Keep the vault in step (with confirmation)

`library-upload` compares the note with the library, so an unfixed note would bring the errors back. Show the dry-run diff, and write only after the human confirms the `$SOURCES/` edit:

```bash
python3 $SKILL/scripts/spacing_fix.py note <map>                  # dry run
python3 $SKILL/scripts/spacing_fix.py note <map> --write
python3 $SKILL/scripts/spacing_fix.py note <map> --file "<copy>.md" --write   # other copies, if any
```

When a title changed, send it with `library-upload`, and run `verify` after it. For the edition of a commentary, the kind is `commentary`:

```bash
python3 $SKILLS/library-upload/scripts/library.py translation update --env prod --only toc "<uploaded note>"      # a heading
python3 $SKILLS/library-upload/scripts/library.py translation update --env prod --only details "<uploaded note>"  # the title of the text
```

### Step 6 — Report

Report: issues found, approved, fixed (with IDs), rejected, and the ones still open, with the mapping's path.

---

## Completion check

- [ ] The mapping and review table exist under `$WORK/edition-spacing-fix/`
- [ ] Every user-reported error is in the mapping (detected or added with `add`)
- [ ] The human saw the issue list and decided each issue; decisions recorded with `decide`
- [ ] The human confirmed `apply --yes` in this conversation, with the environment and edition named
- [ ] `verify` confirms every fix on the library; segment and line counts unchanged
- [ ] The vault note updated with `note --write` only after the human confirmed it, or the gap reported
- [ ] Approved issues in titles sent with `library-upload`, or reported
