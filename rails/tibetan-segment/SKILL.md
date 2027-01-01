---
name: tibetan-segment
description: >
  Segment a Tibetan liturgical or root text (prayers, aspirations, sādhanas, rituals,
  sūtras for recitation) into chantable segments: verse lines grouped into stanzas of
  4 lines (3, 5 or rarely 6 where a refrain, a meter change or the sense requires it;
  7 lines with a refrain as 3 + 4), prose on one line per segment, split only when it
  passes 65–70 syllables, short opening words
  such as ཨེ་མ་ཧོ༔ joined to the first verse line, mantras kept whole, and every
  instruction, note and colophon (yigchung) in <small>…</small>, always in a segment of its
  own: even a short note such as ལན་གསུམ། never shares one with verse, prose or a mantra. Also renews the segment IDs of a
  file that was segmented or edited by hand, without touching its segments, and lays out
  the English translation and the transliteration in the same segments. Verse or prose is
  read from the printed shads: ། ། is verse, one ། is prose. A bundled
  script does the deterministic pass and proves nothing was lost; the model then reviews
  every flagged segment by meaning, rhyme and rhythm.
  Trigger when asked to "segment this Tibetan text", "split into stanzas", "group the
  verses into fours", "make segments for chanting", "re-segment the prose", "update /
  renumber the segment IDs", "mark the annotations small", "correct the double shads",
  "segment the translation / transliteration to match", "སྡེབ་སྦྱོར་/ཚིགས་བཅད་དུ་དབྱེ", "fix the segmentation of the monlam text", or when a
  text has one line per block and needs stanza-level blocks.
profile: rails-vault
supersedes:
  - Guru-Padmasambhava-monlam-rails/4-SYSTEM/Skills/tibetan-segment/SKILL.md
  - Kagyu-monlam-rails/4-SYSTEM/Skills/tibetan-segment/SKILL.md
  - Sakya-monlam-rails/4-SYSTEM/Skills/tibetan-segment/SKILL.md
---

# tibetan-segment

> **Locations.** `$SKILL` is this skill's own directory. All other `$NAME`
> paths resolve per repo — see `rails/PROFILES.md`. Block ID and heading rules
> are in `rails/CONVENTIONS.md`.

Produces a segmented copy of a Tibetan text in which every block is one **chantable unit**: a stanza (normally four lines), one prose segment on one line, one mantra, or one rubric in `<small>`. It exists because the vault's sources arrive segmented by whatever the intake happened to use — one ebook line per block in the Kagyu Monlam files (median 13 syllables of prose, verse split line by line), whole paragraphs per block in the Taklung files (prose blocks of 60–300 syllables), mechanical fours that cut refrains off the lines they close in some Liturgy files. Correct output keeps every character of the source (verified mechanically), puts each stanza boundary where the sense, the refrain and the meter put it, never cuts a prose segment mid-word or mid-phrase, and never leaves an instruction or colophon looking like chanted text.

The rules below were learned from the hand-segmented files in the Kagyu Monlam, Taklung Monlam Chenmo, Liturgy and Bodhicaryāvatāra vaults, and then revised against the 20 texts of `$SOURCE_TEXTS/` in the Shechen vault, which a person corrected segment by segment. Those 20 texts are the model for anything not covered here: open the one nearest in kind to the text at hand.

**How far the script can be trusted.** Measured by flattening each of the 20 texts and segmenting it again (624 segments):

| | Segments exactly right | Boundary F1 |
|---|---|---|
| Before the revision | 64% | 0.77 |
| After the revision | 86% | 0.91 |

These figures are for the older reading (`--verse-by meter --prose sense`); the shad rule (4, 5) has been used on texts 01–10 of the Padma prayer book. The rules were tuned on these same texts, so expect less on a new one. On other vaults' hand-segmented verse, which follows slightly different habits, the script scores F1 0.81–0.93, about what it scored before. Regular verse comes out nearly perfect; the weak kinds are verse whose stanzas follow the sense and not a pattern (`ཀུན་བཟང་སྨོན་ལམ།` 9 of 32, `ཕྱོགས་བཅུ་དུས་བཞི།` 10 of 16), lists of epithets in prose, and litanies. Review those line by line.

---

## Inputs

| Input | Description | Required |
|---|---|---|
| **Source file** | A Tibetan markdown text: frontmatter, `#` headings, blocks separated by blank lines, a block ID `^…` at the end of each block. Raw text with no IDs also works (IDs are then created). Usually `$SOURCE_TEXTS/<collection>/<file>-bo.md`. | yes |
| **Verse or prose** | `--verse-by shad` (default): read from the printed shads (rules 4 and 5). `--verse-by meter`: judged by syllable count, only for a source whose shads are not reliable (ebook or OCR text that prints `།` everywhere). | no |
| **Prose mode** | `--prose line` (default): one line per segment, up to 65–70 syllables. `--prose sense`: whole clauses of 25–70 syllables. `--prose breath`: ~35 syllables with a hard 30–40 limit (`--target`, `--min`, `--max`). The last two only if the person asks. | no |
| **Reviewed copy** | `--stanzas-from <reviewed.segmented.md>`: a copy of the same text whose stanzas a person has already accepted. Its stanzas are kept line for line, also when one line lacks its second shad or looks like a mantra; only prose and small print are laid out again. | no |
| **Translation, transliteration** | Files with the same block IDs as the source, for `align` (step 6). The transliteration also goes to `segment` with `--transliteration <file>`: a closing title that has one is recited (rule 7). | no |
| **Auto-small** | Whether high-confidence rubric lines that the source left unmarked are wrapped in `<small>` automatically (`--auto-small`) or only suggested. Default: suggest, decide in review. | no |

**Is the file already segmented?** If its verses already stand in stanzas, someone grouped them. Do not segment it again: `segment` stops with a message. If the request is to update or renumber the IDs, go to *Renumbering a hand-edited file* below. Use `--regroup` only when the person wants the present grouping thrown away (for example mechanical fours made by a program).

If the source has no Tibetan text, or is a commentary (long expository prose with embedded root-verse citations), stop: commentaries go to `commentary-pipeline`.

## Output

All written to `$WORK/` — never over the source:

| File | Content |
|---|---|
| `$WORK/<stem>.segmented.md` | The segmented text, same frontmatter, headings unchanged, new block IDs |
| `$WORK/<stem>.segreport.tsv` | One row per segment: new ID, kind, lines, syllables, old IDs, flags, preview |
| `$WORK/<stem>.idmap.tsv` | `old_id → new_id(s)` for every old block — needed by every file that transcludes the source |
| `$WORK/<stem>-en.segmented.md`, `<stem>-bo-phon-en.segmented.md` | The translation and the transliteration in the same segments, with the same new IDs (step 6; `<stem>` here without `-bo`) |

Replacing the file in `$SOURCES/` is a **separate, human-confirmed step** (see Procedure step 9): block IDs are citations, and the translations in `$TRANSLATIONS/` are block-aligned to the old IDs.

---

## Output file format

```markdown
---
(frontmatter carried over unchanged)
---

# ༈སྐྱབས་འགྲོ་སེམས་བསྐྱེད། ^0

བདག་ལ་སྡང་བར་བྱེད་པའི་དགྲ། གནོད་པར་བྱེད་པའི་བགེགས། ཐར་པ་དང་ཐམས་ཅད་མཁྱེན་པའི་བར་དུ་གཅོད་པར་བྱེད་པ་ཐམས་ཅད་ཀྱིས་གཙོ་བྱས་པའི། ^1-1

<span class="ann-repeat" data-from="02-01-refuge-and-bodhichitta#^1-1"><small>ཞེས་ལན་གསུམ་དང༌།</small></span> ^1-3

<small>སྤྱོད་འཇུག་ལས།</small> ^1-10

བྱང་ཆུབ་སྙིང་པོར་མཆིས་ཀྱི་བར། །
སངས་རྒྱས་རྣམས་ལ་སྐྱབས་སུ་མཆི། །
ཆོས་དང་བྱང་ཆུབ་སེམས་དཔའ་ཡི། །
ཚོགས་ལའང་དེ་བཞིན་སྐྱབས་སུ་མཆི། ། ^1-11

སངས་རྒྱས་ཆོས་དང་ཚོགས་ཀྱི་མཆོག་རྣམས་ལ། །
བྱང་ཆུབ་བར་དུ་བདག་ནི་སྐྱབས་སུ་མཆི། །
བདག་གིས་སྦྱིན་སོགས་བགྱིས་པའི་བསོད་ནམས་ཀྱིས། །
འགྲོ་ཕན་ཕྱིར་སངས་རྒྱས་འགྲུབ་པར་ཤོག ། ^1-12

<small>ལན་གསུམ།</small> ^1-13

ཨོཾ་ཨ་མྲྀ་ཏེ་ཧཱུྃ་ཕཊ། ^1-14

<small>གསུམ་གྱིས་བསངས།</small> ^1-15
```

Shape rules:

- **Stanza** — its lines on consecutive lines, the block ID on the last line only.
- **Prose** — one line per segment, never stacked. The clauses follow each other after a space.
- **Small print** — one line per segment too, laid out like prose (rule 23).
- **Shads** — at the end of a stanza line a closed `།།` is written `། །`. The closing mark of a text or section (`། །།`, `།། །།`), prose and small print stay as printed. `--keep-shads` turns this off.
- **Rubric** — `<small>…</small>` alone in its block; an existing `<span class="ann-…">` wrapper is kept.
- **No mixed segment** — small print and recited text never share a segment, however short the note is and even when the source prints it on the same line. (Only with `--prose sense|breath` does a short note stay on its line.)
- **IDs** — `^chapter-n` renumbered from 1 within each chapter (`^n` when the frontmatter says `verse_id_format: verse`); headings and their `-0` IDs are untouched. A same-file reference such as `data-from="<stem>#^1-6"` is rewritten to the new ID.

---

## Rules

### A. Integrity

1. **No loss, no addition.** The Tibetan character stream of the output (markup, IDs and whitespace removed) must equal the source's. `segment_tibetan.py verify` proves it; a FAIL is never accepted or worked around.
2. **Never fix wording.** Spelling, OCR damage and punctuation are `format-commentary` / `clean-raw-text` work. Only whitespace, line breaks, `<small>` tags and IDs may change. A correction the person approves is made by hand and written in a changes file (rule 28), so `verify` can still prove that nothing else moved.
2a. **A person's segmentation wins.** Where the person has joined or split something by hand, keep it, even against a rule below. Before touching a file again, compare it with your last version and carry their edits forward; never regenerate over them.
3. **Never write into `$SOURCES/`** without the person's explicit confirmation of the exact file (the vault's protected-source rule).

### B. Kinds of text

4. **The shads decide.** A line printed with two shads at its end (`། །`, `།།`) is **verse** and stands in a stanza. A line printed with one shad is **prose**.
   - After ག and ཀ one shad counts as two, because the leg of the letter stands for the first: `…མཚུངས་པར་ཤོག།`, `…བདག།` are verse lines.
   - A line ending in `༔` is judged by its meter; terma punctuation has no pairs.
   - A single-shad line in the middle of a stanza, with exactly the meter of the lines around it, is a stanza line printed with one shad too few (`ཀུན་ཏུ་མི་བཟད་ནུས་པར་ལྡན།`). It stays in the stanza, flag `verse-single-shad`, and is **always named to the person**.
5. **The first `། །` after prose ends that prose.** It is the last line of the passage and belongs to it (`སྦྱིན་པའི་གནས་སུ་གྱུར་པ། ཀུན་ཏུ་ཡང་སྦྱིན་པའི་གནས་སུ་གྱུར་པ་ཆེན་པོའོ། །`, flag `closes-prose`). Prose after it starts a **new segment**, even when both are short; `། །` lines after it are verse. If four `། །` lines of one meter follow prose that has no closing pair, they are a whole stanza and the prose simply ends before them (flag `prose-unclosed`).
5a. **`། །` lines of unequal length are still not prose**: the refuges, `…གྱུར་ཅིག །` wishes, the 35 buddhas. They keep one line per member and are grouped like a litany (rule 15a, flag `uneven`). Very short items share a line: `མི་འཆབ་བོ། །མི་སྦེད་དོ། །`. Only a `། །` line of more than 40 syllables is laid out as prose.
5b. **With `--verse-by meter`** the older test applies instead: a verse line has 4–25 syllables and shares its meter with its neighbours, `། །` lines without a steady meter are prose (`ametrical`), and three or more lines of one length beside a prose sentence are a stanza (`verse-in-prose`).
6. A **mantra** (dense Sanskrit marks: ཱ ྀ ཾ ྃ ཿ ཊ ཎ ཥ ཀྵ གྷ དྷ བྷ, or `class="ann-mantra"`, or opening with `ཏདྱཐཱ` / `ཨོཾ`) is its own segment on one line, never merged with Tibetan prose, cut only at a shad and only when it is longer than a prose segment may be. Its opening (`ཏདྱ་ཐཱ།`) stays with it. A mantra written on the same line as a Tibetan lead-in (`…སྔགས་ལ། ཏདྱཐཱ། ག་ཏེ་ག་ཏེ…`) is split from it: the lead-in joins the prose before it, the mantra stands alone.
7. A **rubric** is anything not chanted: instructions (`ཞེས་ལན་གསུམ།`, `ཅི་ནུས་བཟླ།`, `…བྱའོ།`, `…ཕུལ།`), section announcements (`སེམས་བསྐྱེད་ནི།`, `བྱིན་གྱིས་བརླབ་པ་ནི།`), source notes (`སྤྱོད་འཇུག་ལས།`), and colophons (`…མཛད་པའོ།`, `…སྦྱར་བ་དགེའོ།`, `སརྦ་མངྒ་ལཾ།`). Every rubric is wrapped in `<small>`.
   **The end-title of a work follows the book.** A line `<title> རྫོགས་སོ། །` (also `རྫོགས་སྷོ`, `ཚར་རོ`, `གྲུབ་བོ`, `རྫོགས་པའོ`) is recited when the book gives its transliteration: it stays large, in a segment of its own (flag `end-title-recited`; pass the file with `--transliteration`). Without one, it keeps the size it is printed in, in any source that marks small print (flag `check-end-title`). Only a source that shows neither has it wrapped in `<small>` as a colophon (flag `auto-small-colophon`). In the Padma prayer book `བཅོམ་ལྡན་འདས་མ་ཤེས་རབ་ཀྱི་ཕ་རོལ་ཏུ་ཕྱིན་པའི་སྙིང་པོ་…མདོ་རྫོགས་སོ།། །།` is printed like the text and has a transliteration, so it is recited. The matching line of each block-aligned translation has the same size.
7a. **Print size decides what is yigchung**, where the print is at hand: what is set in small type is `<small>`, what is set in large type is not, whatever it means. The formulas of rule 7 are for sources that do not show the size. Rule 7b is the one exception.
7b. **A first line that ends in `ནི།` is yigchung**, in every file, even when the book prints it in large type: `<small>༈ ཀུན་ཏུ་བཟང་པོའི་སྨོན་ལམ་ནི།</small> ^0-1`. It announces the text and is not recited. The whole line goes inside the tag with its opening mark; the ID stays outside. The script does this and flags it `auto-small-first-line`. It does not apply to a `##` heading, nor to the first line of a stanza (`…ཚོགས་གཉིས་ནི། །`). `renumber` changes only IDs, so in a hand-edited file add the tag by hand.
8. **A short opening word goes on the first verse line**, after one space: `ཨེ་མ་ཧོ༔ སྐྱེས་མཆོག་…`, `ཧཱུྃ༔ …`, `ན་མོ། …`, `ཨ། …`, `ཨོཾ་སྭསྟི། …`. It opens the stanza and does not count as a line or in the meter (flag `opener-joined`). Before prose, or with nothing after it, it stays a segment of its own. **Follow the book where the print is at hand:** an opening word printed on a line of its own, at the size of the verse, is a segment of its own (`ཨེ་མ་ཧོ༔` alone, then the stanza). The script joins it, so make this change in the review.
8a. **These stand alone**: a homage `ན་མོ་གུ་རུ༔` / `…ལ་ཕྱག་འཚལ་ལོ། །` before a sūtra, `བམ་པོ་དང་པོ།`, and a title marked with ༈ or ༄༅. The two title formulas `རྒྱ་གར་སྐད་དུ། …` and `བོད་སྐད་དུ། …` are each one segment with the title that follows them.
8b. **A mantra printed over several lines is one segment**: `ཨོཾ་ཡེ་དྷརྨཱ་…`, `ཏདྱ་ཐཱ།` + `ག་ཏེ་ག་ཏེ་…` (flag `mantra-joined`). Two mantras that each end in སྭཱ་ཧཱ / ཧཱུྃ / ཕཊ stay apart.

### C. Stanzas

9. **Four lines is the default.** In a run of uniform meter with no refrain, keep fours; any 3- or 5-line stanza must be justified by rules 10–14.
9a. **Seven lines that end in a refrain are 3 + 4, eight lines are 4 + 4**: in བསམ་པ་ལྷུན་གྲུབ།, three lines, then the last two with `ཨོ་རྒྱན་པདྨ་འབྱུང་གནས་ལ་གསོལ་བ་འདེབས༔ / བསམ་པ་ལྷུན་གྱིས་འགྲུབ་པར་བྱིན་གྱིས་རློབས༔`. The refrain is always in the second part. **Exception, by meaning:** when the sentence runs on to the fourth line, and the fifth is the address `…ཐུགས་རྗེ་ཅན༔` that opens the refrain, divide 4 + 3. In བསམ་པ་ལྷུན་གྲུབ། these are the first, third, fourth and fifth stanzas; the second stays 3 + 4, as its third line already ends in `བྱིན་གྱིས་རློབས༔`. The script always proposes 3 + 4, so make this change in the review. Beside a sung refrain of six or more lines (བར་ཆད་ལམ་སེལ།), six lines are 3 + 3 and nine lines 3 + 3 + 3.
9b. **The Seven-Line Prayer** (`ཨོ་རྒྱན་ཡུལ་གྱི་ནུབ་བྱང་མཚམས། …`) is 4 + 4: `གུ་རུ་པདྨ་སིདྡྷི་ཧཱུྃ༔` counts as its eighth line and closes the second part, which begins with `འཁོར་དུ་མཁའ་འགྲོ་མང་པོས་བསྐོར༔`. Without the mantra it is 4 + 3.
9c. **A passage that returns word for word** is the same segment every time, with a boundary before it and after it.
10. **A refrain closes its stanza.** A tail recurring at a regular interval — `…ལ་ཕྱག་འཚལ་ལོ།`, `…ལ་གསོལ་བ་འདེབས།`, `…མཐོལ་ལོ་བཤགས།`, `…འགྲུབ་པར་ཤོག` — is the **last** line of its stanza, even when that makes the stanza 3 or 5 lines (Taklung: 5-line `…གསོལ་བ་འདེབས།` stanzas; Sukhavati: 3-line homage stanzas). Never leave a refrain as the first line of the next stanza. This is the most common error in mechanically segmented files.
11. **A double refrain stays together**: `བླ་མ་དེ་ལ་གསོལ་བ་འདེབས། / རྗེ་ཡི་བྱིན་གྱིས་བརླབ་ཏུ་གསོལ།` closes a 6-line stanza. A **chorus** — identical whole lines recurring every 3, 5, 6 or 7 lines — sets the stanza length: four lines plus `བླ་མའི་སྐུ་ཚེ་བརྟན་པ་དང༌། / བསྟན་པ་རྒྱས་པར་བྱིན་གྱིས་རློབས།` is a 6-line stanza; a period of 7 or 8 is divided by rule 9a. A shared `…ཤོག` tail is not a chorus.
12. **A stanza ends on a closing line**: optative `ཤོག` `ཅིག`, supplication `གསོལ` `འདེབས` `རློབས` `མཛོད` `སྩོལ`, a finite verb with -o (`…ལོ།` `…སོ།` `…འོ།` `…ངོ།` `…བགྱིའོ།`). It never ends on an open line: converbs and case endings `…ཏེ།` `…ནས།` `…ཞིང་།` `…ཅིང་།` `…ཀྱང་།` `…ལ།` `…དང་།` `…པའི།` `…གིས།` `…ན།`. In a litany where nearly every line ends in `ཤོག`, line endings say nothing — fall back to fours.
13. **Meter changes are boundaries.** A switch between 7-, 9- and 11-syllable lines starts a new stanza.
14. **Anaphora opens stanzas.** A recurring opening (`འཇིག་རྟེན་ཁམས་འདི་དཔག་མེད་ན།`, `ཡེ་ཤེས་མཁའ་འགྲོ་…མཁའ་ལ་ཤར།`, `ཕྱག་འཚལ་…` in the Praises to Tārā) marks the first line of each stanza.
15. **No 1- or 2-line stanzas** except an indivisible closing couplet (`བྱང་ཆུབ་སེམས་དཔའ་གང་ན་སུ་ཞུགས་པ། / དེ་དག་ཀུན་གྱི་སྨོན་ལམ་འགྲུབ་པར་ཤོག`) or a run that is only that long. A remainder is spread out as 3+3 or 5, never left as an orphan; fours with two lines over end in the couplet.
15a. **Litanies** — lines of unequal length that all end alike (the 35 buddhas `…ལ་ཕྱག་འཚལ་ལོ། །`, the refuges) — keep one line per member and are grouped by about four, fewer where the lines are long. A litany line much longer than the others (17 syllables or more) can stand alone. Where to divide is an editor's choice: flag `litany`, always review.
15b. **The count is a segment of its own**: `<small>ལན་གསུམ།</small>` after a stanza is not a line of that stanza. **A count that opens a longer note is not cut off it**: `<small>ལན་གསུམ། ཚད་མེད་བཞི་བསྒོམ་པ་སྔོན་དུ་བཏང་སྟེ།</small>` is one note, in its own segment.
16. **Verse run together as one paragraph** (`…ལ། །…མཆི། །…ཀྱིས། །…ཤོག །ལན་གསུམ།`) is cut back into lines at each shad pair when the pieces share a meter — two pieces only when their meter matches within one syllable (`…རབ་སྟེར། །སྡིག་པ་…ཞི་བ། །`). A line ending in visarga `ཿ` (a slip for `༔` in terma verse) is a verse line.
16a. **Litany lines are not islands** (meter mode). In a litany of `…གྱུར་ཅིག །` lines, a line of odd length between two verse lines stays in its stanza rather than becoming a prose segment under 18 syllables; a run in which most lines have no neighbour within one syllable has no meter and is prose throughout.
16b. **A stray `ༀ` at a line end opens what follows.** `…སྐྱབས་སུ་མཆི༔ ༀ་` + `ཨཱཿཧཱུྃ་བཛྲ་…` → the ༀ joins the mantra (or the homage) that follows it (flag `om-joined`).

### D. Prose

17. **Prose goes on one line** (default). A prose passage runs from its first single-shad line to its closing `། །` (rule 5). Up to 65–70 syllables it is **one segment on one line**, however many clauses it has.
    - Longer than that, it is divided into as few segments as possible, of about equal length.
    - **Cut at a shad first**, where the sense pauses: after a finished sentence, after `…ཏེ།` / `…ནས།`, between the members of a list. Not between the short items of one list (`འདོད་ཆགས་དང་། ཞེ་སྡང་དང་། གཏི་མུག་…`), not before `ཞེས་…`, not after `མདོ་ལས།`, and not inside a quoted verse.
    - **Only a stretch with no shad that is itself too long** is cut inside, by meaning or after a pausing word: `ནས་ ཏེ་ སྟེ་ ཞིང་ ཅིང་ དང་`, a purposive phrase, `…པས་`. Flags `tsheg-cut`, `agentive-cut`.
17-sense. **Sense mode** (`--prose sense`), only when asked for: every segment is one or more whole clauses, normally 25–70 syllables. It ends where a sentence or a step of the narrative ends (`…སོ། །`, `…འོ། །`, `…གྱུར་ཅིག །`, `…ཏེ།`, `…ནས།`), before a new step or topic (`དེ་ནས་…`, `དེའི་ཚེ་…`, `…ནི།`), and never inside a phrase. Speech formulas (`…ལ་འདི་སྐད་ཅེས་སྨྲས་སོ། །`) stay with what leads up to them, and an ending that returns three times or more (`…རྗེས་སུ་ཡི་རང་བའམ།`) closes each member. One clause longer than 70 syllables is left whole and flagged `long-prose`; no segment is ever cut at a tsheg in this mode.
17-breath. **Breath mode** (`--prose breath`), only when asked for. The rest of this rule applies to that mode alone. Chanted prose: about 35 syllables per segment, never fewer than 30 nor more than 40 (a syllable is one tsheg unit, so བཀྲ་ཤིས་ = 2). The range is a **hard limit**, not a preference: being a "complete sentence", a parallel member or one of the editor's own blocks is **not** a reason to leave a segment at 20 or 25 syllables — it is merged with its neighbour. Segments end at a shad, preferring in this order: a sentence end (`…ཐོབ་པར་བྱ།` `…མཆིའོ།` `…གྱུར་ཅིག`), a clause-final converb (`…ཏེ།` `…ནས།` `…ཞིང་།` `…ཅིང་།`), any other shad.

    **Cutting inside a clause.** Where no arrangement of shad boundaries reaches the range, cut at a tsheg — but only after one of these, with at least 5 syllables on each side:
    - a clause-final converb `ནས་ ཏེ་ སྟེ་ ཞིང་ ཅིང་ ཤིང་ ཀྱང་ ཡང་`,
    - a purposive phrase `དོན་དུ་ ཆེད་དུ་ སླད་དུ་ ཕྱིར་ ལ་བརྟེན་ནས་ ནས་བཟུང་`,
    - the coordinator `དང་` between members of a series that the source wrote without a shad (rule 19's boundary, in its shad-less form) — but **not** between two monosyllables that share one head: `ཕྱི་དང་ནང་གི་བར་ཆད་` ("outer and inner obstacles") is a single phrase, as are `བདེ་དང་སྡུག་`, `གསོན་དང་གཤིན་`, `བཟང་དང་ངན་`,
    - an **agentive** ending a subject phrase — `…བས་ …པས་` always, and a bare ergative `…ཀྱིས་ …གྱིས་ …གིས་` only after a nominaliser or a plural/person word (`རྣམས་ཀྱིས་`, `ཐམས་ཅད་ཀྱིས་`, `བདག་གིས་`). This is a weaker boundary than a converb, so it costs the optimiser more and is bought only when the range needs it, and it is flagged `agentive-cut` separately. It must never fall inside a fixed verb phrase — `བསམ་གྱིས་|མི་ཁྱབ་པ་` ("inconceivable") and `བྱིན་གྱིས་|བརླབས་` ("to bless") are wrong, which is what the nominaliser condition rules out.

    Never after `ལ་`, `ན་`, or a genitive `ཀྱི་ གྱི་ འི་` (`…དཀྱིལ་འཁོར་ལ་|གནས་པའི…` would break "residing on the disc"), and never cut a leaning particle off the word it follows (`…ཐོབ་ནས་|ཀྱང་…`: cut after `ཀྱང་`, not before it). A shad cut always wins over a tsheg cut; the tsheg cut exists to bring a segment into the range, not to balance it more neatly. Every segment that ends on one is flagged `tsheg-cut` / `agentive-cut` and read aloud in review.

    **When the range cannot be met.** Two cases, and no others:
    - **The run is too short.** A prose run between two barriers (heading, rubric, stanza, mantra) totalling under 30 syllables is one segment of its own length. It is never merged across a barrier.
    - **No partition of the run fits.** A run's total decides this before any cutting: a run of 41–59 syllables can be neither one segment (over 40) nor two (under 30 each), and one of 81–89 neither two nor three. The same happens when the clause lengths give no boundary at the needed place. In such a run the optimiser **first maximises how many of its segments comply**, then keeps the miss small, and it treats going over the maximum as worse than falling under it — an over-long segment is the one a chanter cannot take in a breath, while a short one is merely inelegant. So a run of 51 that can be cut 35 + 16 is cut there, not 29 + 22: one compliant segment beats two near misses.

    The second case is the only reason a segment of 2 or more clauses may sit outside the range, so **before leaving one outside, check that no other partition of its whole run works** — the script's optimiser does this exhaustively, and a hand edit must not undo it. A segment outside 30–40 is flagged `short-prose` / `long-prose` (a whole run under 30: `short-run`), is checked in review, and is named in the report to the person with which case it falls under.
17a. **A line broken mid-clause continues.** A prose line ending on a bare tsheg (`…བྱང་ཆུབ་ཀྱི་`) is finished by the next line, even when that line looks like verse (`ཡན་ལག་བདུན་དང་ལྡན་པར་གྱུར་ཅིག །`): flag `continues-prose`. In breath mode a source line over 40 syllables is broken (whitespace only) at its sentence ends and then at a clause end.
17b. **`…མཐུ་ལས།` is chanted.** "By the power of …" (`མཐུ་ / སྟོབས་ / བྱིན་རླབས་ / བདེན་པ་ / ནུས་པ་ …ལས།`) closes a chanted clause; it is never a source note `<title> ལས།`. A stand-alone announcement of up to 6 syllables ending `ནི།` (`ཕན་ཡོན་ནི།`) is a rubric (flag `auto-small-announce`).
18. **Every prose segment is independent.** Prose is never merged into a stanza, a rubric or a mantra, and never across a heading.
19. **Parallel members stay parallel.** A series such as the three refuges, the four immeasurables, or `བདེ་བ་དང་ལྡན། / སྡུག་བསྔལ་དང་བྲལ།` is cut between members, not inside one. Where the source writes the series without a shad, the boundary is the tsheg after `དང་`.
20. **Respect the editor's sentence blocks — inside the range** (breath mode). Where the source already separates sentences of 30–40 syllables (Taklung), keep those boundaries; such a block is not cut inside, because the cut tends to part the members of a parallel (`གཟུགས་སྟོང་པ་ཉིད་དེ། | སྟོང་པ་ཉིད་ཀྱང་གཟུགས་སོ།`). A block under 30 syllables (Kagyu ebook lines) is always merged with its neighbours, and one over 40 is always cut.
21. **Transclusions are not barriers.** A block made only of transclusion lines — the aligned Sanskrit root `![[…-sa#^…]]` above each Tibetan block — never stops a prose run. Each such line travels with the block it stood above and is printed above the segment that now holds that block; when several merge, their lines stack in order, and a line repeated inside one stack is kept once. Every distinct transclusion target of the source must still be in the output.

### E. Rubrics

22. **Short trailing rubric → its own segment**: `…འགྲུབ་པར་ཤོག །<small>ལན་གསུམ།</small>` and `ཨོཾ་ཨ་མྲྀ་ཏེ་ཧཱུྃ་ཕཊ། <small>གསུམ་གྱིས་བསངས།</small>` each become two segments. An unmarked one (`ལན་གསུམ།`, `ཚར་གསུམ།`, `ཞེས་…`, `ཅི་ནུས།`, up to ~8 syllables after the final shad of a line) is wrapped in `<small>` and cut off in the same way.
23. **Any other rubric → its own segment** in `<small>`, never inside a chanted segment. **Small print is laid out as prose** (rule 17): one line; a long note or colophon is divided at its shads, and by meaning or at a pausing word where it has none, each piece in its own `<small>` (flag `rubric-split`). A `། །` inside a note is a good place to cut a long one, but does not force a cut.
24. **Small print in verse form** (a colophon or a quoted stanza ending `། །`) is one line too, not a stanza. In `--prose sense` it is grouped into stanzas.
25. **Prose that is clearly not chanted but unmarked** — opens with `ཞེས་`/`ཅེས་`, or is a colophon formula — is flagged `suggest-small`. The model decides; when in doubt, ask the person rather than shrink chanted text.

### F. The finished source file

The script does not do these; they are part of formatting a new text by hand or from a PDF.

26. **Headings.** One file that holds several prayers gets a level-2 heading for each, taken from its small-print title without the ༄༅: `## 2. ཚིག་བདུན་གསོལ་འདེབས། ^2-0`, and its segments run `^2-1, ^2-2 …`. Flag `suggest-heading` marks the candidates; a lone prayer keeps its title as small print.
27. **`^0-N` is for what comes before the recited text**: the printed heading, the title line, an introduction. The recitation starts at `^1-1`.
28. **Shortened lines are written in full.** A line the print cuts short with ༴ is completed only from wording printed elsewhere in the same text, and only with the person's approval (flag `abbreviated`). Each such line, and every approved correction, goes into a changes file, one a line: `source text<TAB>text in the file<TAB>times it occurs`.
29. **Names in the frontmatter.** A Tibetan title or name ends in a shad, except after ག: `ཐུབ་བསྟོད།`, but `བདེ་གཤེགས་སོ་ལྔའི་མཆོད་ཆོག`.
30. **Nothing from memory.** Never complete, correct or supply a line because you know the prayer; another edition may be worded differently.

---

## Procedure

1. **Pre-flight.**
   a. Confirm the source exists and contains Tibetan. Open its frontmatter: note `verse_id_format` and whether it carries `protected: true`.
   b. Search `$TRANSLATIONS/` and `$RAILS/` for files that transclude the source (`grep -rl "<stem>#^"`). List them for the person: they will need the ID map.

   c. If the verses are already in stanzas, stop here and read *Is the file already segmented?* above.

2. **Run the deterministic pass.**
   ```bash
   python $SKILL/scripts/segment_tibetan.py segment "<source>" \
       --out "$WORK/<stem>.segmented.md"
   ```
   Add `--stanzas-from "<reviewed copy>"` when an earlier segmented copy has been reviewed: its stanzas are kept. Add `--verse-by meter`, `--prose sense|breath`, `--target N`, `--min`, `--max`, `--auto-small` or `--regroup` only if the person asked. The script prints the segment counts, the stanza-size histogram, the flag counts and `no-loss check: PASS|FAIL`. On FAIL, stop and report the first difference (`verify` prints it); do not hand-edit around it.

3. **Read the report.** Open `<stem>.segreport.tsv`. Every row with a flag must be reviewed in step 4. Also scan for stanza sizes other than 4 and prose rows over 70 syllables (outside 25–70 in sense mode, 30–40 in breath mode).

4. **Review each flagged segment by meaning.** Read it in the segmented file with its neighbours and decide:

   | Flag | What to check | Typical fix |
   |---|---|---|
   | `closer-mid-stanza` | A `ཤོག`/`ཕྱག་འཚལ་ལོ`/`གསོལ` line sits inside a stanza whose last line is open | Move the boundary so the closing line ends its stanza (rule 10/12) — re-balance the neighbours as 3/4/5 |
   | `stanza-N-lines` (1, 2, 6, 7, 8) | Is it an indivisible couplet / double refrain (rules 11, 15)? | Otherwise merge or re-split with a neighbour |
   | `long-prose`, `short-prose`, `short-run` | Prose outside 25–70, or outside 30–40 in breath mode (`short-run`: the whole run between two barriers is under the minimum) | Sense mode: keep it if it is a complete sentence; otherwise merge or cut at a clause. Breath mode: only the cases rule 17 lists may stay outside, each named in the report |
   | `opener-joined`, `mantra-joined` | Rules 8 / 8b applied | Undo if the word was a title or homage, or the two lines are separate mantras |
   | `litany` | Lines of unequal length with one ending, grouped by about four (rule 15a) | Divide where the list itself divides |
   | `verse-with-mantra-words` | A verse line full of Sanskrit (`ཨོཾ་ཨཱཿཧཱུྃ་བཛྲ་གུ་རུ་…`) kept in its stanza | If it is recited as a mantra, give it its own segment |
   | `suggest-heading` | A small-print prayer title in a file with several prayers (rule 26) | Make it a `## N. … ^N-0` heading and start its segments at `^N-1` |
   | `abbreviated` | The line is cut short with ༴ (rule 28) | Show the person the full wording found in the same text; complete it only on their yes |
   | `suggest-small`, `check-rubric` | Is the line chanted or an instruction / colophon? | Wrap in `<small>` if not chanted (rule 7); otherwise leave |
   | `auto-small-trailing` | Was the trailing text really an instruction? | Unwrap if it is part of the chanted line |
   | `tsheg-cut`, `agentive-cut` | The segment ends inside a clause — at a converb, `དང་` or a purposive phrase; `agentive-cut`: at `…པས་ / …རྣམས་ཀྱིས་` (rule 17) | Read it aloud: the break must fall where a chanter would breathe, and never inside a fixed phrase |
   | `om-joined` / `continues-prose` / `auto-small-announce` | Rules 16b / 17a / 17b applied | Check the join or the small reads right |
   | `auto-small-first-line` | The first line of the file ends in `ནི།` and was wrapped (rule 7b) | Keep it small; unwrap only if it is the first line of a verse |
   | `auto-small-colophon` | An end-title `…རྫོགས་སོ། །` wrapped as a colophon, because the source shows neither print size nor transliteration (rule 7) | Look at the print if it is at hand; unwrap if it is set like the text |
   | `check-end-title` | An end-title that the source prints large and that has no transliteration, or none was passed (rule 7) | Pass `--transliteration` if there is one; otherwise leave it as printed |
   | `end-title-recited` | An end-title with a transliteration (rule 7) | Nothing; it is recited |
   | `closes-prose`, `prose-unclosed` | Rule 5: a `། །` line taken as the end of the prose before it, or prose left without one | Check that the closing line belongs to the prose and is not the first line of a stanza |
   | `uneven` | `། །` lines of unequal length kept as lines (rule 5a) | Divide where the sense divides |
   | `ametrical` | Meter mode: shad-pair lines treated as prose | Confirm they are prose; if they are a real stanza of irregular meter, regroup |
   | `verse-in-prose` | A stanza found in the middle of prose (rule 5a) | Confirm its first and last lines belong to it, and that the sentence beside it is left outside |
   | `verse-single-shad` | A single-shad line pulled into verse | Confirm it is a verse line, and name it to the person (rule 4) |
   | `rubric-split`, `rubric-verse` | Long note cut / verse colophon grouped | Confirm the cuts fall at sentence ends |

   Also read the whole file once, top to bottom, as a chanter would: each stanza must read as one complete thought ending on its closing word; each prose segment must begin and end where the sense allows a pause.

   Edit only `$WORK/<stem>.segmented.md`, moving line breaks, blank lines, `<small>` tags and IDs. After moving boundaries, run `renumber` on it (see below). Its map leads from the script's IDs to the final ones: combine it with `<stem>.idmap.tsv`, so that the map you hand over still starts from the source's IDs.

5. **Verify no loss after review.**
   ```bash
   python $SKILL/scripts/segment_tibetan.py verify "<source>" "$WORK/<stem>.segmented.md"
   ```
   Must print `PASS`. If the person approved corrections or completed ༴ lines, add `--changes "$WORK/<stem>.changes.tsv"` (rule 28): it must then say how many approved changes were applied.

6. **Lay out the translation and the transliteration in the same segments** (when the text has them, or the person asks). Both have the source's block IDs, so do this after the Tibetan is final:
   ```bash
   python $SKILL/scripts/segment_tibetan.py align "<source-bo>" \
       "$WORK/<stem>-bo.segmented.md" "<translation or transliteration>" \
       --out "$WORK/<stem>-en.segmented.md" [--cuts "<cuts.tsv>"]
   ```
   Stanzas keep one line per verse line, prose and small print are one line, and each block links to its Tibetan segment. No word is changed; the script proves it.
   - Small print is kept apart from recited text here too. A translator's heading or note printed with a verse goes to the Tibetan note beside that verse. When there is no Tibetan note there, no segment exists for it: it stays with the verse, on a line of its own in `<small>`. Tell the person which ones.
   - Where one source block now stands in several segments, the script prints `NEEDS n CUT(S)`. Read both languages and write a cuts file, one row per cut: `source block ID<TAB>the words the next part starts with` (`-` when nothing answers that segment). Cut where the **meaning** of the Tibetan segment ends, then run it again. Never leave a `NEEDS` line open.
   - `segments with no text here` is normal for small print in a transliteration. In a translation, check that the source translation really lacks that block.
   - The links point to the copy in `$INBOX/`. At promotion run `align` again with `--link "$SOURCE_TEXTS/<stem>-bo.md"` (give the resolved path: it is written into the links).

7. **Optional calibration.** When working on a text family the script has not seen, run `eval` on any hand-segmented file of that family to see how closely the script matches its editors:
   ```bash
   python $SKILL/scripts/segment_tibetan.py eval "<hand-segmented file>"
   ```

8. **Report to the person**: counts by kind, stanza-size histogram, the segments you changed in review and why (one line each), anything you were unsure of (especially chanted-or-rubric decisions), the verify result, and the list of files from step 1b that transclude the source.

9. **Promotion (only on explicit confirmation).** Replacing `$SOURCES/...` with the segmented file changes its block IDs. Ask the person first, naming the file. After they approve: copy the file over the source, then hand the ID map to whoever re-aligns the dependent translations (`translation-alignment-check`), and, if the text is published on the library, update it there with `library-upload`, which keeps the ids of the segments that stay. The translation and transliteration laid out in step 6 are promoted together with the text; other files are not re-aligned inside this skill.

---

## Renumbering a hand-edited file

For "update the segment IDs on this file": the person has joined, split or moved segments, and the IDs no longer run in order. Their segments are right; only the IDs are out of date.

1. Look at what they changed (`git diff -- "<file>"`, or against your last version), so you can report it and so a slip of the keyboard is noticed: a lost character, a line left on its own.
2. Try it on a copy first, then read the printed list of changed IDs:
   ```bash
   python $SKILL/scripts/segment_tibetan.py renumber "<file>" \
       --out "$WORK/<stem>.renumbered.md" --map "$WORK/<stem>.idmap.tsv"
   ```
3. If the person named this file and asked for its IDs to be updated, that is the confirmation rule 3 needs: run it again with `--in-place`. Otherwise ask.
4. Tell them what moved, and name any odd spot (a single line standing alone, a stanza of unusual length) as a question. Do not fix it unasked. Pass the map on if other files link to this one.

`renumber` keeps every segment, heading and character. It removes an old ID left in the middle of a joined segment, gives an ID to a block that has none, starts again from 1 under each `^N-0` heading, and updates links inside the same file. A block without an ID is listed, because the map cannot tell which old segment it came from.

---

## Completion check

- [ ] Output written to `$WORK/<stem>.segmented.md`, `.segreport.tsv` and `.idmap.tsv`; the source file is untouched
- [ ] `verify` prints `PASS` after the review edits
- [ ] Every flagged row in the report was reviewed and either fixed or consciously kept
- [ ] No refrain line (`…ཕྱག་འཚལ་ལོ།`, `…གསོལ་བ་འདེབས།`, `…ཤོག`) begins a stanza whose previous stanza it closes
- [ ] No stanza ends on an open line (`…ཏེ།` `…ནས།` `…ཞིང་།` `…ལ།` `…དང་།` `…པའི།`) unless the text gives no alternative, and each such case is in the report to the person
- [ ] Stanzas of other than 4 lines are each justified by a refrain, a meter change, a closing line or an indivisible couplet
- [ ] Every `། །` line stands in a stanza or closes a prose passage; every single-shad line is prose, except the `verse-single-shad` lines named in the report
- [ ] Every prose and small-print segment is on one line, at most 70 syllables, cut at a shad wherever there is one; nothing follows a closing `། །` in the same prose segment (breath mode: 30–40 syllables, each exception named in the report)
- [ ] The translation and the transliteration, if aligned, have the same IDs in the same order, no open `NEEDS` line, and `no-loss check: PASS`
- [ ] Opening words are on the first verse line; stanza lines end `། །`, not `།།`; closing marks are as printed
- [ ] No segment the person made by hand was changed, and every approved correction is in the changes file
- [ ] Every distinct transclusion target of the source is still in the output, above the segment that holds its block
- [ ] Every instruction, note and colophon is in `<small>`; no segment holds both small print and recited text
- [ ] Block IDs run in order within each chapter; headings and `-0` IDs unchanged; same-file `data-from` references point at the new IDs
- [ ] The person has the list of dependent files and the ID map; nothing in `$SOURCES/` was replaced without their explicit confirmation
