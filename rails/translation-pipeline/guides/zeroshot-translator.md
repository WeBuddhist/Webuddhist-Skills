# Zero-Shot Translator

> Guide for step 2 (First draft) of `translation-pipeline`. It explains how to do the step well. Where it and [`SKILL.md`](../SKILL.md) differ, `SKILL.md` wins: file names, what to show for approval, the checks.

Translates a source text directly into a target language named by the user, applying an existing audience profile for register and style. There is no termbase in this step at all — no keyword extraction, no sense-tagging, no locked terminology.

## What the draft is for

It shows how each word of the root text gets translated. In English it is also what the keyword extractor reads. The final translation is made fresh later, with a termbase, so here speed matters more than fixed wording, but the structure must already be right.

## Inputs needed

1. **Source text** (or its split chapters — see `split-file-by-markers` if splitting first is useful for a long text).
2. **Target language**, as the user named it.
3. **The answers on short forms** (`SKILL.md`, step 2): how each elision, abbreviation and sign of the root text is written in this language.
4. **Audience profile** — an existing profile describing the intended readership, register, and translation goals (e.g. `../audience_profile/plain.md`). If none exists yet, that needs to be created first rather than guessed at.

## Workflow

1. Read the audience profile closely — tone, register, how much explanatory latitude is allowed, priority order between understanding/accuracy/readability/consistency, etc.
2. Translate the source into the target language, applying the audience profile's guidance directly. Since there's no termbase, use your own best judgment for terminology, staying consistent within the piece even without an external reference locking word choices in advance.
3. **Translate verse by verse, pada-aligned to the source — this is required, not optional, even without a termbase.** Each segment's translation must mirror its source's exact line count, with each target-language line corresponding to its source line's content, not collapsed into flowing prose or mechanically word-wrapped. Preserve every segment ID exactly, in the same position as the source (typically the end of the last line of its segment). Skipping the termbase step doesn't mean skipping structural fidelity — the two are independent; this one always applies whenever the source has a segment/pada structure.
4. If the source is long, it's still reasonable to work through it in natural chunks (e.g. chapter by chapter) with the user rather than producing the entire thing in one uninterrupted pass — apply the same one-unit-per-turn reasoning as `rails-verse-translator` if the text is large enough that a systemic issue would be expensive to discover late.
5. **Translate chapters one at a time, in sequence, not in parallel unless the user has approved it.** Finish and present the first chapter, then wait for the user's go-ahead. The same reasoning as `rails-verse-translator` applies: a register or structural problem caught after one chapter is cheap to fix; the same problem discovered after several chapters have already been produced in parallel is not, and it also avoids burning a large amount of tokens translating material that hasn't been reviewed yet.

## Notes

- Because there's no locked termbase, re-running a zero-shot translation (or translating the same text for a different audience profile) can legitimately produce different word choices each time — that's expected, not an inconsistency to chase down.
