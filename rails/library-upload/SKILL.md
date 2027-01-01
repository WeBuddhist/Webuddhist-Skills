---
name: library-upload
description: >
  Keep the WeBuddhist library in step with a rails vault, per environment (dev, testing, prod):
  see how each note differs from the library, upload what is missing, and change what differs in
  place, so that segments keep their ids. For root texts, translations and commentaries (text,
  edition, table of contents, yigchungs, durchens, footnotes, alignment), transliterations (an
  edition of the root's text) and audio (audio, recording, cues). Payloads come from the vault's
  own linter and parser. Plans are printed first; nothing is sent without explicit confirmation.

  Trigger this skill whenever the user wants anything published to or checked against
  the library: "upload the root text / translation / commentary", "push to dev",
  "what is out of date on prod", "update the library with my edits", "send the cues",
  "re-upload the recording", "delete this alignment", "is everything right on dev",
  "upload the phonetics / transliteration", "I split a stanza", "which segment ids changed".
profile: rails-vault
supersedes:
  - rails/root-text-upload/SKILL.md
  - rails/translation-upload/SKILL.md
  - rails/commentary-upload/SKILL.md
  - rails/yigchung-upload/SKILL.md
  - rails/segment-mapping/SKILL.md
  - Liturgy-rails/4-SYSTEM/Skills/Library-Upload/SKILL.md
  - Dzongsar-dolma-bumtsok-rails/3-SKILLS/root-text-upload/SKILL.md
  - KF-project/heart-sutra-rails/4-SYSTEM/Skills/root-text-upload/SKILL.md
  - KF-project/daimond-sutra-rails/4-SYSTEM/Skills/root-text-upload/SKILL.md
  - KF-project/summary-of-the-perfection-of-wisdom-rails/4-SYSTEM/Skills/root-text-upload/SKILL.md
  - 21-taras-rails/4-SYSTEM/Skills/translation-upload/SKILL.md
  - Dzongsar-dolma-bumtsok-rails/3-SKILLS/commentary-upload/SKILL.md
  - KF-project/heart-sutra-rails/4-SYSTEM/Skills/commentary-upload/SKILL.md
  - KF-project/daimond-sutra-rails/4-SYSTEM/Skills/commentary-upload/SKILL.md
  - KF-project/summary-of-the-perfection-of-wisdom-rails/4-SYSTEM/Skills/commentary-upload/SKILL.md
  - Dzongsar-dolma-bumtsok-rails/3-SKILLS/yigchung-upload/SKILL.md
---

# library-upload

One tool for everything that the vault sends to the library, and for checking what is there. Run it from the vault
root:

```
python $SKILL/scripts/library.py <text|translation|commentary|transliteration|audio> <command> --env <dev|testing|prod> [notes or folders]
```

It builds the payloads with the vault's **own** linters and parsers, compares them with the library, and prints what
differs. Each change is printed as a plan first, and sent only with `--yes`.

The API is documented at https://library.webuddhist.com/api/llms.txt. Read it before you change the scripts.

## Inputs

| Kind | Notes | Linked to the root text by |
|------|-------|----------------------------|
| `text` | `$SOURCE_TEXTS` (`file_type: root-text` / `edition`) | |
| `translation` | `$TRANSLATIONS` (`file_type: translation`) | `root_text:`, and the `![[root#^id]]` transclusions. Without any, the same block ids |
| `commentary` | `$COMMENTARIES` (`file_type: commentary`) | `root_text:`, and the transclusions |
| `transliteration` | `$TRANSLITERATIONS` (`file_type: transliteration`) | `transliteration_of:`, and the same block ids. `phonetics_for:` has the language code of its readers, such as `en` or `zh-Hant` |
| `transliteration` | the same folder (`file_type: edition`, `lang_tag: bo-phonetics` or `bo-phonetics-zh`) | `root_text:`, and the same block ids. Blocks that only have an `[Ed: …]` note are left out |
| `audio` | `$SOURCES/Audio/<text>/audio/*-recitation.md` | `root_text:`, and the Mapping table for the cues |

- **The environment.** Each one has its own data. Use dev unless the person names another.

  | `--env` | URL |
  |---------|-----|
  | `dev` | `https://dev.library.webuddhist.com/api` |
  | `testing` | `https://testing.library.webuddhist.com/api` |
  | `prod` | `https://library.webuddhist.com/api` |

- **The API key**, one for each environment: `dev_api_key=…`, `testing_api_key=…` or `prod_api_key=…` in the git-ignored
  `.env` (vault root or `$SYSTEM/scripts/`). Never ask for it in chat, and never print it.
- **The vault's linters and parsers** in `$SYSTEM/scripts/`: `linter-root-text`, `parser-root-text`,
  `linter-commentary`, `parser-commentary` and `linter-audio`. Missing ones come from rails-template.
- **The audio files**, which aren't in the repository: in `Audio/` at the vault root, `$AUDIO_FILES_DIR` or
  `--audio-dir`.
- **Settings**, only when the vault differs from the defaults, in `$SYSTEM/library-upload.json`:

  ```json
  {
    "frontmatter_env": "prod",
    "folders": {"translation": ["1-SOURCES/Translations", "3-TRANSFORMATIONS/Translations"]},
    "environments": {"staging": {"url": "https://…", "protected": false}},
    "reader_text": {"ed_note": "—", "strip_emphasis": true}
  }
  ```

  `reader_text` changes what is sent, and never the notes: `ed_note` replaces an editorial note `[Ed: …]`, and
  `strip_emphasis` drops the asterisks of *emphasis*.

## Commands

| Command | What it does | Parts for `--only` |
|---------|--------------|--------------------|
| `status` | prints how each note differs, and the command for it | |
| `push` | creates what is missing | `text`, `edition`, `toc`, `yigchungs`, `durchens`, `footnotes`, `alignment`; audio: `audio`, `recording`, `cues` |
| `update` | changes what differs | `details`, `segments`, `toc`, `yigchungs`, `durchens`, `footnotes`, `alignment`, `ids`; audio: `audio`, `recording` |
| `replace` | audio: sends a new recording with its cues, and deletes the old one | |
| `delete` | deletes what `--only` names, for the notes that you name | `tags`, `toc`, `yigchungs`, `durchens`, `footnotes`, `alignment`; audio: `cues`, `recording`, `audio` |

Without notes or folders, a command takes all notes of the kind. `--report` writes
`$SYSTEM/reports/<env>/<kind>-<command>.md`.

After a change, the command reads the notes and the library again, and prints what still differs.

### How segments change

`update --only segments` changes an edition in place. It compares the text of the note with the segments on the
library, and prints what becomes of each one:

| A segment is | Its id |
|--------------|--------|
| changed: another text, type or reference | stays |
| split | stays with the first part. The other parts are new segments |
| merged into another one | is gone. Its alignments move to the other segment |
| removed | is gone, together with its alignments, tags and cues |

Anything outside the library can point at a segment too, such as bookmarks and plans. The ids that are gone are in
`$SYSTEM/reports/<env>/segment-id-maps/<note>.json`, which the `segment-id-remap` skill sends to the studio:

```json
{"segment": [{"old_segment_id": "…", "new_segment_id": "…"}, {"old_segment_id": "…", "new_segment_id": "deleted"}]}
```

Alignments and transliterations follow a root text by themselves when its references change. Its translations,
commentaries and transliterations only need an update when their own notes change.

## Output

- **Ids.** The frontmatter has the ids of one environment (`frontmatter_env`, by default prod): `text_id`,
  `edition_id`, `toc_id` and `aligned_to_edition_id`. An id there is only replaced when the library doesn't have it
  anymore. The ids of all environments are in `$SYSTEM/ledgers/<env>/`, in `texts.json`, `transliterations.json` and
  `audio.json`. They are git-ignored, and for dev and testing **the only record** of which text belongs to which note,
  so keep a backup.
- **Reports** in `$SYSTEM/reports/<env>/`.

## Output file format

`$SYSTEM/ledgers/<env>/texts.json`:

```json
{
  "1-SOURCES/Commentaries/<note>.md": {
    "text_id": "…", "edition_id": "…", "toc_id": "…", "aligned_to_edition_id": "…"
  }
}
```

An entry of `audio.json` has the `audio_id` and `recording_id`, and the `file` that was sent with its `sha256`.

## Reading `status`

`status` prints the command for each state. These need more than that:

| State | What to do |
|-------|------------|
| `blocked` | The linter or parser refused the note. Fix the note, never the check |
| `root-not-on-env`, `text-not-on-env` | Push the root text to this environment first |
| `root-outdated`, `alignment-blocked` | The root has other blocks on the library than in its note, or the note names blocks that the root doesn't have. Update the root text first, or fix the transclusions. For audio: the text of a timed block is another one on the library than in the root's note |
| `details-changed` | `update` adds tags and sets the category, but never removes a tag |
| `tags-extra` | The note doesn't list a tag that the text has. Somebody can have added it on purpose: ask whether to add it to the note, or to remove it with `delete --only tags`. All translations of a text share its tags |
| `…-extra` | The library has annotations or cues that the note doesn't have. Ask before you delete them |
| `title-taken` | Another text has this title, or this text was uploaded and its ids were lost. Look it up. If it is the same text, write its `text_id` and `edition_id` in the note for `frontmatter_env`, and in the ledger for any other environment |
| `twin` | The root already has a transliteration for the same readers from the same source: look it up in the same way. For audio, another note has the same text and artist, and only that one is sent |
| `link-differs` | The text has another root on the library. That can't be changed: ask a developer |
| `ids-differ` | The frontmatter and the ledger name different texts or editions, and both exist. Find out which one is right |
| `gone` | The library doesn't have what the vault recorded. This is normal on dev or testing after their data was replaced with a copy of prod. Report it, and don't change the ledger |
| `extra-recordings` | The audio has recordings that aren't in the ledger, for example because the connection broke while one was sent. Check by hand |

## Rules

1. **Never mix environments.** A change on prod needs `--yes --confirm prod`, and only after the person said "prod" for
   this very action.
2. **Plan, ask, send, check.** Run the command without `--yes`, and tell the person in plain words which notes change
   on which environment, and how. Quote every `skip` line. Add `--yes` only after a clear yes.
3. **Ask before something is removed.** Segments and tags that go need `--confirm-remove`. Show the person which ones,
   and ask whether anything outside the library points at the segments. Never add it on your own judgement.
4. **Texts and editions are never deleted.** Everything points at their ids.
5. **The root text comes first**, then its translations, commentaries and transliterations.
6. **A transliteration has the license of its root text.** Tell the person before you send phonetics that aren't public.
7. **Only `--yes` changes a note**, when the linter fills in its frontmatter or an id is written.
8. **Never work around the tool:** don't edit ledgers or ids by hand, except to write lost ids again, and don't call the
   API another way for something that the tool does.

## Procedure

**A note is ready to publish**
1. For a translation, run `translation-alignment-check` first.
2. `library.py <kind> push --env dev <note>`. Read the plan to the person, and add `--yes` when they agree.

**Notes were edited:** `status`, and then `update`. Do the root text first.

**The root was renumbered, and its translations have other block ids.** They stay aligned. To give them the ids of the
root, `scripts/renumber_to_root.py <notes> --env <env>` changes the references on the library and the block ids in the
notes. It also works for notes that the shared linter can't read.

**New recordings:** the skill `convert-audio`, `python $SYSTEM/scripts/audio_notes_to_m4a.py --write`, and then
`library.py audio push --env dev`.

**An .otr file arrives:** the skill `otr-to-mapping`, and then `library.py audio push --env dev --only cues <text>`.

**A recording has another file now, or follows another edition:** `library.py audio replace --env dev <note>`.

## Completion check

- [ ] The person named the environment, or it was dev.
- [ ] They saw the plan and agreed before `--yes`.
- [ ] The states after the change are `ok`, and every other one is reported.
- [ ] When segment ids are gone, the person knows where the map is, and whether the studio has to get it.
