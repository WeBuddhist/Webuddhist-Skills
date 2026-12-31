#!/usr/bin/env python3
"""
segment_tibetan.py — segment a Tibetan liturgical text into chantable units.

  stanzas : groups of verse lines, 4 by default, 3 / 5 (rarely 6) when the
            sense, a refrain, a meter change or the run length demands it;
            a 7-line verse that ends in a refrain is 3 + 4, an 8-line one 4 + 4
  verse or prose is read from the printed shads (--verse-by shad, the default):
            a line that ends in ། ། is verse, a line that ends in one ། is prose,
            and the first ། ། after prose is the end of that prose. After ག / ཀ
            one ། counts as ། །.  --verse-by meter judges by syllable count.
  prose   : one line per segment, up to 65 syllables (--prose line, the default);
            a longer run is cut into as few segments as possible, at a shad, and
            inside a clause only where it has no shad. Older ways: whole clauses of
            25-70 syllables (--prose sense), 30-40 syllables (--prose breath)
  openers : ཨེ་མ་ཧོ༔ ཧཱུྃ༔ ན་མོ། ཨོཾ་སྭསྟི། … standing alone before a verse go on its
            first line, after a space
  embeds  : blocks made only of transclusion lines (![[…]]), such as an
            aligned Sanskrit root, are not barriers: each travels with the
            block it stood above and is re-emitted above the segment that
            now holds that block
  rubrics : instructions, notes and colophons (not chanted) as their own
            segments wrapped in <small>…</small>, laid out like prose; a short rubric that trails a
            verse or prose line (ལན་གསུམ།) stays on that line, in <small>

Subcommands
  segment  <in.md> [--out OUT] [--report TSV] [--map TSV]
           [--verse-by shad|meter] [--prose line|sense|breath]
           [--stanzas-from REVIEWED.md] [--target 35] [--min 30] [--max 40] [--auto-small] [--regroup]
           [--keep-shads]        segment a text that is not grouped yet
  renumber <in.md> (--out OUT | --in-place) [--map TSV]
                                 after hand edits: keep every segment as it is,
                                 renew the block IDs only
  align    <in.md> <segmented.md> <other.md> --out OUT [--cuts TSV]
                                 lay out a translation or transliteration of the
                                 source in the segments of the segmented text
  verify   <in.md> <out.md> [--changes TSV]
                                 no-loss check: same Tibetan character stream
  eval     <gold.md>             re-segment a hand-segmented file's verse and
                                 score boundary agreement against it

Standard library only. Python 3.8+.
"""
import argparse
import collections
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

TIB = re.compile(r"[ༀ-࿿]")
TIB_LETTER = re.compile(r"[ཀ-ྼ]")
ID_RE = re.compile(r"\s*\^([0-9][\w-]*)\s*$")
SMALL_FULL = re.compile(r"^\s*(?:<span[^>]*>\s*)?<small>(.*?)</small>\s*(?:</span>\s*)?$", re.S)
SPAN_OPEN = re.compile(r"<span[^>]*>")
TAG = re.compile(r"</?(?:small|span)[^>]*>")
# Sanskrit-only signs: a-chung (long vowels), reversed i, ai/au, anusvara/candrabindu, visarga,
# retroflexes, ksa, and the aspirated stops gha/dha/bha/dzha (stacked and subjoined)
SKT = re.compile(r"[ཱྀཾྃཿཻཽཊ-ཎཥཀྵགྷདྷབྷཛྷྒྷྡྷྦྷྫྷྐྵ]")

# ---------------------------------------------------------------- lexicon
# endings that close a sense unit (finite verb, optative, imperative, o-final)
CLOSING_TAILS = (
    "ཤོག", "ཅིག", "ཞིག", "ཤིག", "གསོལ", "འདེབས", "འཚལ", "འཚལ་ལོ", "བཤགས", "འབུལ",
    "བསྔོ", "མཛོད", "རློབས", "སྩོལ", "མཆི", "བགྱི", "བགྱིའོ", "ངོ", "སོ", "འོ", "ལོ",
    "ཏོ", "དོ", "ནོ", "རོ", "ཏེ་གསོལ",
)
# verbal -o endings (ལོ་ སོ་ འོ་ ངོ་ …); NOT nominal པོ་ བོ་ མོ་ (ཆེན་པོ, བཟང་མོ)
O_FINAL = re.compile(r"(?:ལོ|སོ|འོ|ངོ|ཏོ|དོ|ནོ|རོ|གོ)$")
# endings that leave a clause open (connectives, case markers)
OPEN_TAILS = {
    "ཀྱང", "ཡང", "འང", "ནས", "ཏེ", "སྟེ", "དེ", "ཞིང", "ཅིང", "ཤིང", "ལ", "དང", "ནི", "ལས",
    "ཀྱི", "གྱི", "གི", "ཡི", "འི", "ཀྱིས", "གྱིས", "གིས", "ཡིས", "ན", "སུ", "ཏུ", "དུ",
    "རུ", "པས", "བས", "པའི", "བའི", "མའི", "ཕྱིར", "ཅན", "བཞིན", "ཚེ", "ཀྱིས་ནི",
}
STRONG_CONNECT = {"ཏེ", "སྟེ", "དེ", "ནས", "ཞིང", "ཅིང", "ཤིང", "ལ", "ན", "ཀྱང", "ཡང", "པས", "བས"}

# rubric / instruction / colophon cues (Tibetan)
# the quotative "thus": ཞེས / ཅེས, and ཤེས — but not the noun/verb ཤེས "know"
# (ཤེས་རབ wisdom, ཤེས་པ knowledge, ཤེས་བྱ knowable, ཤེས་བཞིན awareness)
QUOT = r"(?:ཞེས|ཅེས|ཤེས(?!་(?:རབ|པ|བྱ|བཞིན|ལྡན|ནས)))"
RUBRIC_TRAIL = re.compile(
    r"^(?:" + QUOT + r"[་\s]?)?(?:ལན|ཚར)་(?:གཅིག|གཉིས|གསུམ|བདུན|བརྒྱ|ཅི་རིགས|ཅི་ནུས|མང)[^།]*།?$"
    r"|^" + QUOT + r"[་\s].{0,40}$"
    r"|^(?:ཅི་ནུས|སོགས|གསུམ|བར)།?$"
)
RUBRIC_LINE = re.compile(
    r"^" + QUOT + r"[་\s]"                          # "thus …" — almost always a rubric
    r"|(?:བཟླ|བཟླས|བརྗོད|བྱའོ|བྱ།|བྱས་ལ|བསྔོ་བར་བྱ|འདོན|གདོན|སྦྱར|ཕུལ།|དབུལ།)"  # do / recite / offer
    r"|(?:ལན|ཚར)་(?:གཅིག|གཉིས|གསུམ|བདུན|བརྒྱ|ཅི་རིགས|ཅི་ནུས|མང)"
)
# colophon formulae: "composed / written / translated by … (final)", "complete", "virtue!"
COLOPHON = re.compile(
    r"(?:(?:མཛད|སྦྱར|བྲིས|བགྱིས|བསྒྱུར|བཀོད|བསྡེབས)་(?:པ|བ)(?:འོ|ས|ར་|་དགེ)|ཞུས་ཏེ་གཏན་ལ་ཕབ|"
    r"གཏན་ལ་ཕབ་པ|ཞུས་དག|རྫོགས་སོ|དགེའོ|སརྦ་མངྒ་ལཾ|མངྒ་ལཾ|ལས་བཏུས|ལས།\s*$|ཞེས་པ་འདི)"
)


# ---------------------------------------------------------------- helpers
def syllables(text):
    t = TAG.sub("", text)
    return len([s for s in re.split(r"[་༌།༎༏༐༑༔\s]+", t) if TIB_LETTER.search(s)])


def syl_list(text):
    t = TAG.sub("", text)
    return [s for s in re.split(r"[་༌།༎༏༐༑༔\s]+", t) if TIB_LETTER.search(s)]


def tail(text, n=1):
    s = syl_list(text)
    return "་".join(s[-n:]) if s else ""


def head(text, n=2):
    s = syl_list(text)
    return "་".join(s[:n]) if s else ""


# the mark that opens a title (༈) or a recited text (༄༅། །): it belongs to the line
# it stands on, is not counted, and always begins a new segment
HEAD_MARK = re.compile(r"^\s*(?:༄༅[།༎\s]*|༈\s*)")
# an exclamation or seed syllable that opens a verse: it stands on the first verse line
OPENER = re.compile(
    r"^(?:ཀྱེ་ཀྱེ|ཀྱེ|ཀྱཻ|ཨེ་མ་ཧོ|ཨེ་མ|ཨ་ལ་ལ|བྷོ|ཨ|ན་མོ|ན་མཿ|ཧཱུྃ|ཧཱུཾ|ཧཱུྂ|ཧྲཱིཿ|ཧྲཱི|ཨཱཿ|"
    r"(?:ཨོཾ|ཨོྃ|ༀ)(?:་?སྭསྟི|་?ཨཱཿ་?ཧཱུ[ྃཾྂ])?|སྭསྟི)་?[།༔]+\s*")


def bare(text):
    """The line without tags, opening mark and opening exclamation: what its meter is."""
    t = HEAD_MARK.sub("", TAG.sub("", text)).strip()
    rest = OPENER.sub("", t, count=1)
    return rest if TIB_LETTER.search(rest) else t


def meter_of(text):
    return syllables(bare(text))


def is_mantra(text):
    t = TAG.sub("", text)
    if re.match(r"^(?:(?:ཛ་ཡ་){2}|ན་?མཿ)", HEAD_MARK.sub("", t).strip()):
        return True
    letters = TIB_LETTER.findall(t)
    if len(letters) < 4:
        return False
    return len(SKT.findall(t)) / max(1, len(syl_list(t))) >= 0.35


def ending_class(text):
    """closing / open / neutral for the last word of a line or clause."""
    s = syl_list(text)
    if not s:
        return "neutral"
    last, last2 = s[-1], "་".join(s[-2:])
    if last2 in CLOSING_TAILS or last in CLOSING_TAILS or O_FINAL.search(last):
        return "closing"
    if last in OPEN_TAILS or last2 in OPEN_TAILS:
        return "open"
    if last.endswith("འི") or last.endswith("ས") and len(last) <= 3 and last in ("ཀྱིས", "གྱིས", "གིས", "ཡིས"):
        return "open"
    return "neutral"


def strip_id(line):
    m = ID_RE.search(line)
    if m:
        return line[: m.start()].rstrip(), m.group(1)
    return line.rstrip(), None


VERSE_END = re.compile(r"(?:།\s*།|[གཀ]\s*།|[གཀ][ི-ྼ]\s+།|༔|།༑|(?<=[ཀ-ྼ])(?<!ཱ)ཿ)\s*$")


def split_trailing_small(text):
    """'body <small>ann</small>' -> (body, ann) ; ann may be ''.
    The space (or none) before <small> is kept at the end of body."""
    m = re.search(r"<small>([^<]*)</small>\s*$", text)
    if m and TIB_LETTER.search(text[: m.start()]):
        return text[: m.start()], m.group(1).strip()
    return text, ""


def split_leading_small(text):
    m = re.match(r"^\s*<small>([^<]*)</small>\s*", text)
    if m and TIB_LETTER.search(text[m.end():]):
        return m.group(1).strip(), text[m.end():]
    return "", text


def split_unmarked_trailing_rubric(text):
    """'… འགྲུབ་པར་ཤོག །ལན་གསུམ།' -> ('… འགྲུབ་པར་ཤོག །', 'ལན་གསུམ།')"""
    m = re.search(r"((?:།\s*།|[གཀ]\s*།|།།)\s*)([^།<>]{2,40}།?)\s*$", text)
    if not m:
        m = re.search(r"((?:།\s*།|[གཀ]\s*།|།།)\s*)((?:ཞེས|ཅེས)་[^།<>]{1,20}།\s*[^།<>]{2,20}།)\s*$", text)
        if m and syllables(m.group(2)) <= 8:
            return text[: m.end(1)], m.group(2).strip()
        return text, ""
    cand = m.group(2).strip()
    if syllables(cand) <= 8 and RUBRIC_TRAIL.match(cand):
        return text[: m.end(1)], cand
    return text, ""


RUNON_CUT = re.compile(r"(?:།\s*།|[གཀ]\s*།)(?=\s*[ཀ-ྼ<])")


def explode_runon(text):
    """Verse typed as one paragraph ('…ལ། །…མཆི། །…ཀྱིས། །…ཤོག །ལན་གསུམ།') is cut
    back into lines at each shad pair, when the pieces share a meter. Only
    whitespace changes; a short tail that follows the last line stays on it."""
    cuts = [m.end() for m in RUNON_CUT.finditer(text)]
    if len(cuts) < 2:
        return [text]
    bounds = [0] + cuts + [len(text)]
    pieces = [text[a:b] for a, b in zip(bounds, bounds[1:]) if text[a:b].strip()]
    tail_piece = ""
    if pieces and not VERSE_END.search(TAG.sub("", pieces[-1]).strip()) and syllables(pieces[-1]) <= 8:
        tail_piece = pieces.pop()
    meters = [syllables(p) for p in pieces]
    # two pieces are cut only when they share a meter exactly (±1): 'X། །Y། །' typed without a break
    if len(pieces) == 2 and (abs(meters[0] - meters[1]) > 1 or min(meters) < 5 or max(meters) > 21):
        return [text]
    if len(pieces) < 2 or max(meters) - min(meters) > 2 or min(meters) < 5 or max(meters) > 21:
        return [text]
    lines = [p.strip() for p in pieces]
    if tail_piece:
        lines[-1] = lines[-1] + tail_piece.rstrip()
    return lines


def split_doubles(text):
    """A block that holds several ། ། is cut after each of them (whitespace only): each
    is a line of its own. Short items printed side by side (མི་འཆབ་བོ། །མི་སྦེད་དོ། །)
    stay on one line, and a short unclosed tail (ཞེས་དང་།) stays on the last line."""
    cuts = [m.end() for m in RUNON_CUT.finditer(text)]
    if not cuts or syllables(text) <= 12:
        return [text]
    bounds = [0] + cuts + [len(text)]
    pieces = [text[a:b] for a, b in zip(bounds, bounds[1:]) if text[a:b].strip()]
    tail_piece = ""
    if len(pieces) > 1 and not VERSE_END.search(TAG.sub("", pieces[-1]).strip()) and syllables(pieces[-1]) <= 8:
        tail_piece = pieces.pop()
    out = []
    for p in pieces:
        if out and syllables(p) < 5 and syllables(out[-1]) < 5:
            out[-1] += p
        else:
            out.append(p)
    out = [p.strip() for p in out]
    out[-1] += tail_piece.rstrip()
    return out


# the prose range, as a hard limit; cmd_segment overrides it from the CLI
LIMITS = {"target": 35, "min": 30, "max": 40}
# prose cut by sense (the default): a soft range, never a reason to cut inside a clause
SENSE = {"target": 48, "min": 25, "max": 70}
# prose on one line (--prose line): a run up to LINE_MAX syllables is one segment;
# when a longer run is cut, pieces above LINE_GOOD are taken only for a better cut
LINE_GOOD, LINE_MAX = 65, 70
# a ། ། line longer than this is a sentence, not a line of verse
VERSE_MAX = 40

# ---------------------------------------------------------------- parsing
class Unit:
    __slots__ = ("kind", "text", "small", "sep", "old", "block", "flags", "force_break", "chapter", "pre",
                 "start", "own", "litany", "dbl")

    def __init__(self, kind, text, old, block, chapter, small=""):
        self.kind = kind          # verse | prose | mantra | rubric | heading | raw
        self.text = text          # visible text (rubric: without <small>)
        self.small = small        # trailing inline rubric (without tags)
        self.sep = ""             # whitespace the source had before that <small>
        self.old = old            # old block id
        self.block = block        # index of original block
        self.chapter = chapter
        self.flags = []
        self.force_break = bool(small)
        self.pre = []             # transclusion lines that stood above this unit
        self.start = False        # always begins a segment (༈ / ༄༅ lines)
        self.own = False          # always a segment of its own (homage, title formula)
        self.litany = False       # a line of a same-ending litany of uneven length
        self.dbl = False          # printed with a closing ། ། (or ག །)


EMBED_LINE = re.compile(r"^\s*!\[\[[^\]]+\]\]\s*$")
# a mantra opening inside a prose line: …སྔགས་ལ། ཏདྱཐཱ། ག་ཏེ་ག་ཏེ…
MANTRA_START = re.compile(r"(?<=[།\s])\s*(?=(?:ཏདྱཱ?་?ཐཱ?|ཨོཾ|ཨོྃ)[་།])")


def split_mantra_tail(text):
    """'Tibetan prose + mantra' on one line -> (prose, mantra); else (text, '')."""
    m = MANTRA_START.search(text)
    if not m:
        return text, ""
    pre, man = text[: m.start()], text[m.start():]
    if OPENER.match(man) and not is_mantra(OPENER.sub("", man, count=1)):
        return text, ""           # ཨོཾ་སྭསྟི། + a Tibetan verse line is not a mantra
    if not syllables(HEAD_MARK.sub("", pre)):
        return text, ""           # only an opening mark stands before it
    if not pre.strip() or syllables(pre) < 1:
        return text, ""
    return pre, man


SENT_CUT = re.compile(r"(?:[།༔]\s*།?)\s+(?=[ཀ-ྼ])")


def split_long(text):
    """One source line over the maximum is broken — whitespace only — at its
    sentence ends, then at a clause end near the middle of any piece still too
    long, so the optimiser can build in-range segments. Tags and mantras are left whole."""
    if "<" in text:
        return [text]
    def cut(s, rx):
        out, a = [], 0
        for m in rx.finditer(s):
            out.append(s[a:m.end()]); a = m.end()
        out.append(s[a:])
        return [x for x in out if x.strip()]
    res = []
    for piece in cut(text, SENT_CUT):
        while syllables(piece) > LIMITS["max"]:
            n = syllables(piece)
            toks = piece.split("་")
            best = None
            for k in range(len(toks) - 1):
                if not _is_cut_point(toks, k):
                    continue
                left = k + 1
                if left >= 12 and n - left >= 12 and (best is None or abs(left - n / 2) < abs(best[0] - n / 2)):
                    best = (left, len("་".join(toks[:left])) + 1)
            if not best:
                break
            res.append(piece[:best[1]].rstrip()); piece = piece[best[1]:]
        res.append(piece.strip())
    return [r for r in res if r] or [text]


def _join_om(units):
    """A ༀ that the source left at the end of the previous line opens the next
    unit: ༀ་ + ཨཱཿཧཱུྃ་བཛྲ… (a mantra), ༀ། + རྗེ་བཙུན་མ… (a homage). With nothing
    chanted after it in the chapter, it stands as a mantra of its own."""
    out = []
    for i, u in enumerate(units):
        if u.kind != "om":
            out.append(u)
            continue
        nxt = units[i + 1] if i + 1 < len(units) else None
        if nxt and nxt.chapter == u.chapter and nxt.kind in ("mantra", "prose", "verse"):
            sep = "" if nxt.kind == "mantra" and nxt.text.startswith("<") is False else " "
            nxt.text = u.text + sep + nxt.text
            nxt.pre = u.pre + nxt.pre
            nxt.flags.append("om-joined")
            if nxt.kind != "mantra":
                nxt.kind = "mantra" if is_mantra(TAG.sub("", nxt.text)) else nxt.kind
        else:
            u.kind = "mantra"
            out.append(u)
    return out


def attach_embeds(units):
    """Fold embed units (transclusion-only blocks) into the unit that follows
    them, so they do not cut a prose run. An embed before a heading, at a
    chapter change or at the end of the file stays where it is."""
    out, pending = [], []
    for u in units:
        if u.kind == "embed":
            pending.append(u)
            continue
        if pending:
            if u.kind in ("heading", "raw") or u.chapter != pending[0].chapter:
                for e in pending:
                    e.kind = "raw"
                    out.append(e)
            else:
                for e in pending:
                    u.pre.extend(e.text.split("\n"))
            pending = []
        out.append(u)
    for e in pending:
        e.kind = "raw"
        out.append(e)
    return out


def _announces_text(lines):
    """The first line of a file that ends in ནི། (༈ ཀུན་ཏུ་བཟང་པོའི་སྨོན་ལམ་ནི།) announces the
    text: yigchung, whatever its print size. A verse line is not meant: it closes
    with ། །, or the line under it in the same block has its meter."""
    t = strip_id(lines[0])[0].strip()
    if "<" in t or not re.search(r"ནི།$", t) or syllables(t) > 60:
        return False
    if len(lines) > 1:
        nxt = TAG.sub("", strip_id(lines[1])[0]).strip()
        if not HEAD_MARK.match(nxt) and meter_of(nxt) == meter_of(t):
            return False
    return True


def parse(path, auto_small=False, verse_by="shad", recited=()):
    by_shad = verse_by == "shad"
    raw = open(path, encoding="utf-8").read().replace("\r\n", "\n")
    fm, body = "", raw
    if raw.startswith("---\n"):
        end = raw.find("\n---\n", 4)
        if end != -1:
            fm, body = raw[: end + 5], raw[end + 5:]
    blocks = [b for b in re.split(r"\n[ \t]*\n", body)]
    units = []
    chapter = "1"
    for bi, b in enumerate(blocks):
        lines = [l for l in b.split("\n") if l.strip()]
        if not lines:
            continue
        _, bid = strip_id(lines[-1])
        if bid and "-" in bid:
            chapter = bid.rsplit("-", 1)[0]
        # transclusion-only block (e.g. the aligned Sanskrit) -> embed
        if not lines[0].lstrip().startswith("#") and all(EMBED_LINE.match(l) for l in lines):
            units.append(Unit("embed", "\n".join(l.strip() for l in lines), None, bi, chapter))
            continue
        # heading or non-Tibetan block -> pass through verbatim
        if lines[0].lstrip().startswith("#") or not TIB.search(b):
            u = Unit("heading" if lines[0].lstrip().startswith("#") else "raw", b.strip("\n"), bid, bi, chapter)
            if bid and bid.endswith("-0"):
                chapter = bid[:-2]
            units.append(u)
            continue
        # whole block in one <small> (possibly spanning lines) -> one rubric unit
        joined = "\n".join(strip_id(l)[0] if i == len(lines) - 1 else l for i, l in enumerate(lines))
        if SMALL_FULL.match(joined) and joined.count("<small>") == 1:
            units.append(Unit("rubric", joined, bid, bi, chapter))
            continue
        phys = []
        opens = all(u.kind in ("heading", "raw", "embed") for u in units)
        for li, line in enumerate(lines):
            text = strip_id(line)[0] if li == len(lines) - 1 else line.rstrip()
            if li == 0 and opens and _announces_text(lines):
                u = Unit("rubric", f"<small>{text.strip()}</small>", bid, bi, chapter)
                u.flags.append("auto-small-first-line")
                units.append(u)
                continue
            om = re.match(r"^(.*?(?:[།༔ཿ]|\S\s))\s*(ༀ[་།]?)\s*$", text)
            if om and TIB_LETTER.search(TAG.sub("", om.group(1))):
                text = om.group(1)
            else:
                om = None
            for piece in (split_doubles(text) if by_shad else explode_runon(text)):
                pro, man = split_mantra_tail(piece)
                if by_shad:
                    # the opening of a mantra (ཏདྱ་ཐཱ།, ན་མོ་རཏྣ་…) stays with it on one line
                    if man and syllables(piece) <= LINE_MAX and (
                            is_mantra(pro) or re.fullmatch(r"\s*ཏ་?དྱཱ?་?ཐཱ?[་།\s]*", pro)):
                        pro, man = piece, ""
                    phys.extend([pro] + ([man] if man else []))
                    continue
                phys.extend((split_long(pro) if syllables(pro) > LIMITS["max"] else [pro]) + ([man] if man else []))
            if om:
                phys.append("\x00" + om.group(2).strip())
        for text in phys:
            if text.startswith("\x00"):
                units.append(Unit("om", text[1:], bid, bi, chapter))
                continue
            if not TIB.search(text):
                continue
            if SMALL_FULL.match(text):
                units.append(Unit("rubric", text.strip(), bid, bi, chapter))
                continue
            lead, text = split_leading_small(text)
            if lead:
                units.append(Unit("rubric", f"<small>{lead}</small>", bid, bi, chapter))
            body_txt, small = split_trailing_small(text)
            if not small:
                body_txt, small = split_unmarked_trailing_rubric(body_txt)
                if small:
                    flag = "auto-small-trailing"
                else:
                    flag = None
            else:
                flag = None
            m = re.match(r"^(.*།\s+)((?:ཞེས|ཅེས)་བརྗོད།)\s*$", body_txt) if by_shad and not small else None
            if m and (is_mantra(bare(m.group(1))) or re.search("[ཾྃཿ]།\\s+$", m.group(1))):
                body_txt, small, flag = m.group(1), m.group(2), "auto-small-trailing"
            plain = TAG.sub("", body_txt).strip()
            core = bare(plain)
            n = syllables(core)
            if "ann-mantra" in body_txt or is_mantra(core) or MANTRA_START.search(" " + core):
                kind = "mantra"
            elif by_shad and VERSE_END.search(plain) and "༔" not in plain[-2:] and 2 <= n <= VERSE_MAX:
                kind = "verse"
            elif VERSE_END.search(plain) and 4 <= n <= 25:
                kind = "verse"
            else:
                kind = "prose"
            u = Unit(kind, body_txt.strip(), bid, bi, chapter, small)
            u.dbl = bool(VERSE_END.search(plain)) and "༔" not in plain[-2:]
            u.start = bool(HEAD_MARK.match(plain))
            if "༴" in plain:
                u.flags.append("abbreviated")
            u.sep = re.search(r"\s*$", body_txt).group() if small else ""
            if flag:
                u.flags.append(flag)
            units.append(u)
    units = attach_embeds(units)
    units = _join_om(units)
    units = _join_openers(units)
    units = _join_mantras(units)
    _mark_litany(units)
    _mantra_words(units)
    if by_shad:
        _single_shad_verse(units)
        _close_prose(units)
        _mark_uneven(units)
    else:
        _promote_verse(units)
        _demote_ametrical(units)
    _mark_rubric_candidates(units, auto_small, recited)
    _suggest_headings(units)
    return fm, units


TITLE_FORMULA = re.compile(r"^(?:རྒྱ་གར་|བོད་|རྒྱ་ནག་)སྐད་དུ།")
HOMAGE = re.compile(r"^ན་མོ་[^།༔]+[།༔]+\s*།?$")
MANTRA_END = re.compile(r"(?:སྭཱ་?ཧཱ|སྭཱཧཱ|ཧཱུ[ྃཾྂ]|ཕཊ|ཧོཿ?|ཛཿ|ཨཱཿ|ཧྲཱིཿ)[་།༔\s]*$")


def _join_openers(units):
    """Lines that belong to the line after them are put on it, with a space:
    a lone opening mark, an exclamation before a verse line (ཨེ་མ་ཧོ༔ ཧཱུྃ༔ ན་མོ།),
    and རྒྱ་གར་སྐད་དུ། / བོད་སྐད་དུ། before the title it announces."""
    out, i = [], 0
    while i < len(units):
        u = units[i]
        nxt = units[i + 1] if i + 1 < len(units) else None
        if nxt is not None and u.kind in ("prose", "verse", "mantra") and not u.small \
                and nxt.chapter == u.chapter and not nxt.start:
            t = TAG.sub("", u.text).strip()
            core = HEAD_MARK.sub("", t).strip()
            mark = bool(HEAD_MARK.match(t)) and not syllables(core)
            opener = bool(core) and OPENER.fullmatch(core) is not None
            formula = TITLE_FORMULA.match(core) is not None and syllables(core) <= 4
            if (mark and nxt.kind in ("prose", "verse", "mantra", "rubric")) \
                    or (opener and nxt.kind == "verse") \
                    or (formula and nxt.kind in ("prose", "verse", "mantra")):
                nxt.text = u.text.rstrip() + " " + nxt.text.lstrip()
                nxt.pre = u.pre + nxt.pre
                nxt.start = nxt.start or u.start or opener
                if opener:
                    nxt.flags.append("opener-joined")
                if formula:
                    nxt.kind = "prose"
                i += 1
                continue
        out.append(u)
        i += 1
    for u in out:
        if u.kind in ("prose", "verse", "mantra"):
            core = HEAD_MARK.sub("", TAG.sub("", u.text)).strip()
            if TITLE_FORMULA.match(core) or core.startswith("བམ་པོ་") or (
                    HOMAGE.match(core) and syllables(core) <= 12):
                u.own, u.kind = True, "prose"
    return out


def _join_mantras(units):
    """One mantra written on several lines is one segment: ཏདྱ་ཐཱ། stays on the line it
    introduces, and lines run on until one closes with སྭཱ་ཧཱ / ཧཱུྃ / ཕཊ."""
    out = []
    for u in units:
        p = out[-1] if out else None
        if (p is not None and p.kind == "mantra" and u.kind in ("prose", "verse") and not u.start
                and p.chapter == u.chapter and not p.small):
            t = TAG.sub("", u.text)
            if re.search(r"ཏདྱཱ?་?ཐཱ?[་།\s]*$", TAG.sub("", p.text)) or (
                    not MANTRA_END.search(TAG.sub("", p.text)) and syllables(t) >= 3
                    and len(SKT.findall(t)) / syllables(t) >= 0.2):
                u.kind = "mantra"
        if (p is not None and p.kind == u.kind == "mantra" and p.chapter == u.chapter and not u.start
                and not p.small and not MANTRA_END.search(TAG.sub("", p.text))
                and syllables(p.text) + syllables(u.text) <= 2 * LIMITS["max"]):
            short = syllables(HEAD_MARK.sub("", p.text.split("\n")[-1])) <= 3
            p.text += (" " if short else "\n") + u.text
            p.small, p.sep, p.force_break = u.small, u.sep, u.force_break
            p.flags.append("mantra-joined")
            continue
        out.append(u)
    return out


def _mark_litany(units):
    """Three or more lines in a row with one ending (…ལ་ཕྱག་འཚལ་ལོ། …སྐྱབས་སུ་མཆིའོ།
    …གྱུར་ཅིག།) but no common meter are a litany: they keep their lines and are
    grouped by count and breath, and are not run together as prose."""
    i, n = 0, len(units)
    while i < n:
        if units[i].kind != "verse":
            i += 1
            continue
        key, j = tail(units[i].text, 2), i + 1
        while j < n and units[j].kind == "verse" and units[j].chapter == units[i].chapter \
                and not units[j].start and tail(units[j].text, 2) == key:
            j += 1
        m = [meter_of(u.text) for u in units[i:j]]
        if j - i >= 3 and max(m) - min(m) >= 2 \
                and collections.Counter(m).most_common(1)[0][1] < 0.6 * len(m):
            for u in units[i:j]:
                u.litany = True
        i = j


def _mantra_words(units):
    """A Tibetan verse line that names a mantra (ཕྱག་འཚལ་ཏུཏྟཱ་ར་ཧཱུཾ་ཡི་གེ །) is verse."""
    for a, u, b in zip(units, units[1:], units[2:]):
        k = meter_of(u.text) if u.kind == "mantra" else 0
        if u.kind == "mantra" and a.kind == b.kind == "verse" and "\n" not in u.text and not u.start \
                and abs(k - meter_of(a.text)) <= 1 and abs(k - meter_of(b.text)) <= 1 \
                and not MANTRA_START.search(" " + bare(u.text)) and not MANTRA_END.search(u.text):
            u.kind = "verse"
            u.flags.append("verse-with-mantra-words")


def _promote_verse(units):
    """A line with a single shad inside a verse run, of the run's meter, is verse."""
    for i, u in enumerate(units):
        if u.kind != "prose" or u.own:
            continue
        n = meter_of(u.text)
        nb = [units[j] for j in (i - 2, i - 1, i + 1, i + 2) if 0 <= j < len(units)]
        vs = [meter_of(x.text) for x in nb if x.kind == "verse" and not x.litany]
        if len(vs) >= 2 and any(abs(n - v) <= 1 for v in vs) and n <= 25 and re.search(r"[།ག]\s*$", u.text):
            prev_v = i > 0 and units[i - 1].kind == "verse"
            next_v = i + 1 < len(units) and units[i + 1].kind == "verse"
            if u.start:           # a title before the verse is not a verse line
                prev_v = False
                next_v = next_v and "༄༅" in u.text and not units[i + 1].start
            if prev_v or next_v:
                u.kind = "verse"
                u.flags.append("verse-single-shad")


def _single_shad_verse(units):
    """One ། is prose. The one exception: a line that stands in a stanza and has exactly
    its meter was printed with a shad too few. It touches a ། ། line of the same length,
    two more such lines are near, and no more than two of these slips stand in a row."""
    def cand(u):
        return u.kind == "prose" and not (u.own or u.start or u.dbl) and "༔" not in u.text
    i, n = 0, len(units)
    while i < n:
        j = i
        while j < n and cand(units[j]):
            j += 1
        if 1 <= j - i <= 2:
            m = [meter_of(u.text) for u in units[i:j]]
            sides = [units[k] for k in (i - 1, j) if 0 <= k < n]
            near = [x for x in units[max(0, i - 4):i] + units[j:j + 4] if x.kind == "verse"]
            if len(set(m)) == 1 and 5 <= m[0] <= 15 \
                    and any(s.kind == "verse" and meter_of(s.text) == m[0] for s in sides) \
                    and sum(meter_of(x.text) == m[0] for x in near) >= 3:
                for u in units[i:j]:
                    u.kind = "verse"
                    u.flags.append("verse-single-shad")
        i = max(j, i + 1)


def _close_prose(units):
    """The first ། ། after prose is the end of that prose. A stanza that follows prose
    left without its closing ། ། is not touched: its first lines share one meter."""
    for k in range(len(units) - 1):
        u, v = units[k], units[k + 1]
        if u.kind != "prose" or u.dbl or u.own or u.small or v.kind != "verse" or not v.dbl \
                or v.start or v.chapter != u.chapter or "verse-single-shad" in v.flags:
            continue
        ahead = []
        for x in units[k + 1:k + 5]:
            if x.kind != "verse" or (ahead and x.start):
                break
            ahead.append(meter_of(x.text))
            if x.small:
                break                 # ཞེས་དང་། after it: the run ends here
        if len(ahead) == 4 and len(set(ahead)) == 1 and ahead[0] <= 15 and re.search(r"[།༔]\s*$", u.text):
            u.flags.append("prose-unclosed")
            continue
        v.kind = "prose"
        v.flags.append("closes-prose")


def _mark_uneven(units):
    """། ། lines without a common meter (the refuges, a list, …གྱུར་ཅིག །) keep one line
    each and are grouped by count and breath, like a litany."""
    i, n = 0, len(units)
    while i < n:
        if units[i].kind != "verse" or units[i].litany:
            i += 1
            continue
        j = i + 1
        while j < n and units[j].kind == "verse" and not units[j].litany and not units[j].start:
            j += 1
        run = units[i:j]
        m = [meter_of(u.text) for u in run]
        even = sum(1 for k in range(len(run))
                   if sum(abs(m[k] - w) <= 1 for w in m[max(0, k - 4):k] + m[k + 1:k + 5]) >= min(2, len(run) - 1))
        if len(run) > 1 and even < 0.6 * len(run):
            for u, core in zip(run, _metrical_cores(m)):
                if not core:
                    u.litany = True
                    u.flags.append("uneven")
        i = j


def _is_list_line(text):
    """Short items set side by side (འཁོར་ལོ་རིན་པོ་ཆེ། ནོར་བུ་རིན་པོ་ཆེ།) are a list, not a verse line."""
    parts = [syllables(p) for p in re.split(r"[།༔]", bare(text)) if TIB_LETTER.search(p)]
    return len(parts) > 1 and min(parts) < 6


def _metrical_cores(m):
    """Which lines of a run stand in a real stanza, given the meters of its lines: three
    or more in a row of one length (5-15 syllables), with the lines beside them that differ
    by one syllable, or by two when the meter comes back right after. In 17 9 9 9 9 the
    four nines are a stanza and the 17 is the sentence before it. A couplet of one length
    right after such a stanza closes it (11 11 11 11 7 7)."""
    n, keep, i = len(m), [False] * len(m), 0
    while i < n:
        j = i
        while j < n and m[j] == m[i]:
            j += 1
        if j - i >= 3 and 5 <= m[i] <= 15:
            a, b, w = i, j, m[i]
            while a > 0 and (j - a) % 4 and not keep[a - 1] and abs(m[a - 1] - w) <= 1:
                a -= 1
            while b < n and (abs(m[b] - w) <= 1 or (abs(m[b] - w) == 2 and b + 1 < n and m[b + 1] == w)):
                b += 1
            if b + 1 < n and m[b] == m[b + 1] and 7 <= m[b] <= 15 and (b + 2 == n or abs(m[b + 2] - m[b]) > 1):
                b += 2
            keep[a:b] = [True] * (b - a)
            j = max(j, b)
        i = j
    return keep


def _demote_ametrical(units):
    """Shad-shad lines without a steady meter are prose lines, not verse:
    e.g. the refuge formula ...སྐྱབས་སུ་མཆིའོ། ། in lines of 12/10/8/9 syllables."""
    i, n = 0, len(units)
    while i < n:
        if units[i].kind != "verse":
            i += 1
            continue
        j = i
        if units[i].litany:
            i += 1
            continue
        while j < n and units[j].kind == "verse" and not units[j].litany and (j == i or not units[j].start):
            j += 1
        run = units[i:j]
        m = [meter_of(u.text) for u in run]
        prose_near = (i > 0 and units[i - 1].kind == "prose") or (j < n and units[j].kind == "prose")
        if len(run) == 2 and not prose_near and abs(m[0] - m[1]) <= 1 and max(m) <= 15:
            i = j                 # a couplet on its own between rubrics or headings is verse
            continue
        if len(run) == 1 or (len(run) == 2 and prose_near):
            # a lone '…གྱུར་ཅིག །' between prose sentences is the end of a sentence
            for u in run:
                u.kind = "prose"
                u.flags.append("ametrical")
        elif max(m) - min(m) >= 3 and len(run) <= (8 if prose_near else 6):
            for u in run:
                u.kind = "prose"
                u.flags.append("ametrical")
        elif len(run) >= 5 and sum(1 for k in range(len(run))
                 if sum(m[k] == w for w in m[max(0, k - 4):k] + m[k + 1:k + 5]) >= 2) < 0.5 * len(run):
            # a list of epithets ('…དང་ལྡན་པ། །བདེ་བར་གཤེགས་པ། །') has shad pairs but no meter
            for u in run:
                u.kind = "prose"
                u.flags.append("ametrical")
        elif sum(1 for k in range(len(run))
                 if sum(abs(m[k] - w) <= 1 for w in m[max(0, k - 4):k] + m[k + 1:k + 5]) >= 2) < len(run) / 2:
            # a litany of '…གྱུར་ཅིག །' sentences of 11-30 syllables: most lines have
            # fewer than two neighbours within ±1 syllable, so the run has no meter
            for u in run:
                u.kind = "prose"
                u.flags.append("ametrical")
        else:
            for k, u in enumerate(run):
                win = m[max(0, k - 4):k] + m[k + 1:k + 5]
                if not win:
                    continue
                mode = collections.Counter(win).most_common(1)[0][0]
                if abs(m[k] - mode) >= 4 and all(abs(m[k] - w) >= 3 for w in win):
                    u.kind = "prose"
                    u.flags.append("ametrical")
            # a line demoted on its own between two verse lines would be a prose
            # island under the minimum; it stays in the stanza instead
            for k, u in enumerate(run):
                if ("ametrical" in u.flags and 0 < k < len(run) - 1 and m[k] < LIMITS["min"]
                        and run[k - 1].kind == "verse" and run[k + 1].kind == "verse"):
                    u.kind = "verse"
                    u.flags.remove("ametrical")
        # the whole run was judged prose: a stanza standing inside it is still a stanza
        if all(u.kind == "prose" for u in run):
            for u, core in zip(run, _metrical_cores(
                    [0 if _is_list_line(u.text) else k for u, k in zip(run, m)])):
                if core:
                    u.kind = "verse"
                    u.flags.remove("ametrical")
                    u.flags.append("verse-in-prose")
        i = j
    # a prose line broken mid-clause ('…བྱང་ཆུབ་ཀྱི་') is finished by the next line,
    # even when that line looks like verse ('ཡན་ལག་བདུན་དང་ལྡན་པར་གྱུར་ཅིག །')
    for k in range(len(units) - 1):
        u, v = units[k], units[k + 1]
        if (u.kind == "prose" and v.kind == "verse" and not u.small and v.chapter == u.chapter
                and syllables(u.text) >= 5
                and re.search(r"[ཀ-ྼ]་?\s*$", TAG.sub("", u.text)) and not re.search(r"[།༔]\s*$", u.text)):
            v.kind = "prose"
            v.flags.append("continues-prose")


# the end-title of a work — "<title> རྫོགས་སོ། །" (also རྫོགས་སྷོ / ཚར་རོ / གྲུབ་བོ) — follows
# the book: with a transliteration it is recited; in a source that marks small print it keeps
# the size it is printed in. Only a source that shows neither has it wrapped as a colophon.
END_TITLE = re.compile(r"(?:རྫོགས་(?:སོ|སྷོ)|ཚར་རོ|གྲུབ་བོ|རྫོགས་པའོ)[།༎\s]*$")


# '…མཐུ་ལས།' 'by the power of …' ends a chanted clause; it is not a source note '<title> ལས།'
POWER_LAS = re.compile(r"(?:མཐུ|སྟོབས|བྱིན་རླབས|བྱིན་བརླབས|ནུས་པ|ནུས་མཐུ|བདེན་པ|དབང|མོས་པ|མཐུ་སྟོབས)(?:འི|ཡི)?[་\s]*(?:ལས|ལ་བརྟེན་ནས)།\s*$")
# a short stand-alone section announcement: ཕན་ཡོན་ནི། 'the benefits:'
ANNOUNCE = re.compile(r"ནི།\s*$")


# the small-print title of a prayer inside a collection: ༄༅། །ཚིག་བདུན་གསོལ་འདེབས།
PRAYER_TITLE = re.compile(
    r"(?:གསོལ་འདེབས|སྨོན་ལམ|སྨོན་ཚིག|བསྟོད་པ|ཞབས་བརྟན|བདེན་ཚིག|བདེན་གསོལ|བསྔོ་བ|བཀྲ་ཤིས|མྱུར་བྱོན)"
    r"(?:་(?:ནི|བཞུགས|བཞུགས་སོ))?[་།༔\s]*$")


def _suggest_headings(units):
    """Small print that names the prayer after it: a heading, if the file holds several."""
    hits = []
    for k, u in enumerate(units[:-1]):
        if u.kind != "rubric" or "\n" in u.text or units[k + 1].kind in ("rubric", "heading", "raw"):
            continue
        t = TAG.sub("", u.text).strip()
        if syllables(bare(t)) <= 16 and PRAYER_TITLE.search(t) and not re.match(r"^(?:ཞེས|ཅེས)", bare(t)):
            hits.append(u)
    if len(hits) >= 2:
        for u in hits:
            u.flags.append("suggest-heading")


def _mark_rubric_candidates(units, auto_small, recited=()):
    sized = any(u.kind == "rubric" or u.small for u in units)     # the source marks small print
    for u in units:
        if u.kind in ("prose", "verse") and not u.small:
            t = TAG.sub("", u.text).strip()
            if END_TITLE.search(t) and 3 <= syllables(t) <= 60:
                if sized or u.old in recited:
                    u.kind, u.own = "prose", True
                    u.flags.append("end-title-recited" if u.old in recited else "check-end-title")
                    continue
                u.kind = "rubric"
                u.text = f"<small>{u.text}</small>"
                u.flags.append("auto-small-colophon")
                continue
        if u.kind != "prose":
            continue
        t = TAG.sub("", u.text)
        n = syllables(t)
        if n <= 6 and ANNOUNCE.search(t.strip()) and not u.small:
            u.kind = "rubric"
            u.text = f"<small>{u.text}</small>"
            u.flags.append("auto-small-announce")
            continue
        strong = bool(re.match(r"^" + QUOT + r"[་\s]", t)) or (n <= 6 and RUBRIC_TRAIL.match(t.strip()))
        colophon = bool(COLOPHON.search(t)) and n >= 6 and not POWER_LAS.search(t)
        weak = bool(RUBRIC_LINE.search(t))
        if strong or colophon:
            if auto_small:
                u.kind = "rubric"
                u.text = f"<small>{u.text}</small>"
                u.flags.append("auto-small")
            else:
                u.flags.append("suggest-small")
        elif weak:
            u.flags.append("check-rubric")


# ---------------------------------------------------------------- verse
SIZE_COST = {1: 30, 2: 10, 3: 3.0, 4: 0.0, 5: 3.0, 6: 8.0, 7: 16.0, 8: 24.0}


def _tail_key(text, n=3):
    return tail(text, n)


STRONG_CLOSE = re.compile(
    r"(?:ཤོག|ཅིག|ཞིག|ཤིག|གསོལ|འདེབས|རློབས|མཛོད|སྩོལ|འཚལ་ལོ|བཤགས|བསྔོའོ|བགྱིའོ|[ལསངཏདནར]ོ|འོ)\s*[།༔]\s*།?\s*(?:<small>.*)?$")
VOCATIVE = re.compile(r"^(?:ཀྱེ|ཀྱཻ|ཀྱེ་ཀྱེ|ཨེ་མ་ཧོ|ཨེ་མ|ཧཱུྃ|ཧཱུཾ|ཧྲཱིཿ|ཨོཾ་ཨཱཿཧཱུྃ|ཨ་ལ་ལ|བྷོ)[་]?[།༔]")


def _periodic_keys(keys, min_occ=3, max_gap=6):
    """keys that recur at one regular gap of 3-max_gap lines (>= 60% of their gaps)."""
    pos = collections.defaultdict(list)
    for i, k in enumerate(keys):
        if k:
            pos[k].append(i)
    out = set()
    for k, ps in pos.items():
        if len(ps) < min_occ:
            continue
        gaps = [b - a for a, b in zip(ps, ps[1:])]
        g, c = collections.Counter(gaps).most_common(1)[0]
        if 3 <= g <= max_gap and c >= max(1, 0.6 * len(gaps)):
            out.add(k)
    return out


def norm_line(text):
    return re.sub(r"[\s།༎༌༔]", "", bare(text))


# prayers with a set division, known by their first line
FIXED_UNITS = {"ཨོ་རྒྱན་ཡུལ་གྱི་ནུབ་བྱང་མཚམས": (4, 3)}     # the Seven-Line Prayer
FIXED_CLOSE = "གུ་རུ་པདྨ་སིདྡྷི"     # its mantra, the eighth line: 4 + 4
BREATH = 46        # syllables a chanter takes in one litany segment


def group_litany(run):
    """Same-ending lines of uneven length: fours, fewer when the lines are long."""
    n = len(run)
    m = [meter_of(u.text) for u in run]
    best, back = [0.0] + [float("inf")] * n, [0] * (n + 1)
    for j in range(1, n + 1):
        for size in range(1, min(5, j) + 1):
            t = sum(m[j - size:j])
            c = best[j - size] + (3 if size == 1 and t >= 18 else {1: 9, 2: 4, 3: 1, 4: 0, 5: 4}[size]) + max(0, t - BREATH)
            if c < best[j]:
                best[j], back[j] = c, size
    sizes, j = [], n
    while j > 0:
        sizes.append(back[j])
        j -= back[j]
    return sizes[::-1]


def group_verse(run, all_lines_freq, grams=None, beside_refrain=False):
    """DP over a run of verse units -> list of segment sizes."""
    n = len(run)
    # a passage of six or more lines that comes back word for word (the refrain of
    # བར་ཆད་ལམ་སེལ) is a unit: a stanza boundary stands before it and after it
    if grams and not all(u.litany for u in run):
        norm0 = [norm_line(u.text) for u in run]
        rep = [False] * n
        for k in range(n - 2):
            if grams[tuple(norm0[k:k + 3])] >= 2:
                rep[k] = rep[k + 1] = rep[k + 2] = True
        edges = [k for k in range(1, n) if rep[k] != rep[k - 1]]
        if edges:
            cuts, sizes = [0] + edges + [n], []
            if all(b - a >= (6 if rep[a] else 3) for a, b in zip(cuts, cuts[1:])):
                for a, b in zip(cuts, cuts[1:]):
                    sizes += group_verse(run[a:b], all_lines_freq, None, not rep[a])
                return sizes
    for first, parts in FIXED_UNITS.items():
        size = sum(parts)
        if n >= size and norm_line(run[0].text).startswith(first):
            parts = list(parts)
            if n > size and norm_line(run[size].text).startswith(FIXED_CLOSE):
                parts[-1] += 1
                size += 1
            return parts + (group_verse(run[size:], all_lines_freq, grams) if n > size else [])
    if n and all(u.litany for u in run):
        return group_litany(run)
    if n <= 5:
        return [n] if n != 0 else []
    if n == 6 and beside_refrain:
        return [3, 3]             # beside a sung refrain, six lines are two breaths of three
    tails3 = [_tail_key(u.text, 3) for u in run]
    heads3 = [head(bare(u.text), 3) for u in run]
    # the same two opening syllables every four lines or so, five times or more
    # (ཕྱག་འཚལ་… in the Praises to Tārā): each one opens a stanza
    heads2 = [head(bare(u.text), 2) for u in run]
    strong_heads = _periodic_keys(heads2, min_occ=5)
    # refrain: a 3-syllable tail that recurs at a regular interval (every 3-6
    # lines) — "…ལ་ཕྱག་འཚལ་ལོ།", "…གསོལ་བ་འདེབས།", "…མཐོལ་ལོ་བཤགས།"
    refrain_keys = _periodic_keys(tails3)
    refrain = [t in refrain_keys and len(syl_list(run[i].text)) > 3 for i, t in enumerate(tails3)]
    # identical whole lines repeated across the file (a chorus)
    norm = [norm_line(u.text) for u in run]
    chorus_keys = _periodic_keys(norm, min_occ=2, max_gap=7)
    chorus = [all_lines_freq[x] >= 2 and x in chorus_keys for x in norm]
    opens = [heads2[i] in strong_heads and not chorus[i] and not refrain[i] for i in range(n)]
    # anaphora: a recurring 3-syllable opening that begins stanzas
    anaphora_keys = _periodic_keys(heads3)
    anaphora = [h in anaphora_keys for h in heads3]
    # a vocative / exclamation opens a new stanza: ཀྱེ། ཀྱཻ། ཨེ་མ་ཧོ། ཧཱུྃ། ཨོཾ་ཨཱཿཧཱུྃ།
    vocative = [bool(VOCATIVE.match(TAG.sub("", u.text).strip())) for u in run]
    meter = [meter_of(u.text) for u in run]
    ends = [ending_class(u.text) for u in run]
    # with no refrain or chorus to justify it, a 3- or 5-line stanza must earn
    # its place: uniform texts stay in fours
    # strong closers (optative ཤོག, supplication གསོལ, ཕྱག་འཚལ་ལོ …) mark stanza ends —
    # unless nearly every line ends that way (a litany), when they say nothing
    strong = [bool(STRONG_CLOSE.search(TAG.sub("", u.text))) for u in run]
    def local_w(k):  # judged in a 16-line window, since one poem changes texture
        win = strong[max(0, k - 8):k + 8]
        return 3.5 if sum(win) / len(win) <= 0.45 else 0.5
    w_close = [local_w(k) for k in range(n)]
    patterned = any(refrain) or any(chorus)
    if not patterned and n % 4 in (0, 2) and max(meter) - min(meter) <= 1 and not any(vocative[1:]) \
            and not any(u.force_break for u in run[:-1]) \
            and sum(ends[k] == "open" for k in range(3, n - 1, 4)) <= 0.12 * (n / 4):
        # plain fours, with a closing couplet if two lines remain, already end
        # where the sense ends: nothing is gained by threes and fives
        return [4] * (n // 4) + ([2] if n % 4 else [])
    chorus_period = 0
    blk = collections.Counter(u.block for u in run)
    size_cost = dict(SIZE_COST)
    if not patterned:
        size_cost[3] = size_cost[5] = 6.0
        size_cost[6] = 12.0
    else:
        # a chorus (identical lines) that recurs every g lines sets the stanza length:
        # four lines + a two-line refrain (བླ་མའི་སྐུ་ཚེ་བརྟན་པ་དང༌། … རློབས།) is a 6-line stanza
        gaps = []
        for i in range(n):
            if chorus[i]:   # whole repeated lines only: a shared ཤོག། tail says nothing
                nxt = next((j for j in range(i + 1, min(n, i + 9)) if norm[j] == norm[i]), None)
                if nxt:
                    gaps.append(nxt - i)
        if gaps:
            g, c = collections.Counter(gaps).most_common(1)[0]
            if g in (3, 5, 6) and c >= 0.6 * len(gaps):
                size_cost[g] = 0.0
                size_cost[4] = 2.0
                chorus_period = g
            elif g in (7, 8) and c >= 0.6 * len(gaps):
                # too long for one breath: 7 = 3 + 4, 8 = 4 + 4, the refrain in the second part
                size_cost[3] = 1.0
                chorus_period = g

    def end_cost(i):  # segment ends after line i
        c = 0.0
        if chorus_period >= 7 and chorus[i] and (i + 1 == n or not chorus[i + 1]):
            c -= 8.0
        if 0 < chorus_period < 7 and i + 1 < n and run[i].block == run[i + 1].block and blk[run[i].block] == chorus_period:
            c += 8.0              # the editor's stanza is exactly one chorus period: keep it whole
        if strong[i]:
            c -= w_close[i]
        elif ends[i] == "closing":
            c -= 2.0
        elif ends[i] == "open":
            c += 3.0
        if refrain[i] or chorus[i]:
            c -= 3.0
        if i + 1 < n:
            if (refrain[i + 1] or chorus[i + 1]) and not (refrain[i] or chorus[i]):
                c += 6.0          # never cut a refrain off the lines it closes
            if (refrain[i] and refrain[i + 1]):
                c += 5.0          # double refrain stays together
            if anaphora[i + 1]:
                c -= 2.0
            if opens[i + 1]:
                c -= 8.0
            if vocative[i + 1]:
                c -= 6.0
            if abs(meter[i] - meter[i + 1]) >= 2:
                c -= 2.5
        return c

    def inner_cost(a, b):  # lines a..b inside one segment
        c = 0.0
        for k in range(a, b):
            if refrain[k] and not refrain[k + 1] and k < b:
                c += 4.0          # a refrain in mid-segment
            if strong[k]:
                c += w_close[k] * 0.6  # a closing line in mid-segment
            if abs(meter[k] - meter[k + 1]) >= 2:
                c += 2.5
            if run[k].force_break:
                c += 50.0
        return c

    INF = float("inf")
    best = [INF] * (n + 1)
    back = [0] * (n + 1)
    best[0] = 0.0
    for j in range(1, n + 1):
        for size in range(1, 9):
            i = j - size
            if i < 0:
                break
            if best[i] == INF:
                continue
            if chorus_period >= 7 and size == 3 and chorus[j - 1]:
                c0 = 8.0          # 3 + 4, not 4 + 3
            elif size == 2 and i == 0:
                c0 = 5.0          # a couplet may close a prayer, it does not open one
            elif size == 2 and j == n and n % 4 == 2 and not patterned:
                c0 = -5.0         # fours and a closing couplet, not a stanza of six
            else:
                c0 = 0.0
            c = c0 + best[i] + size_cost[size] + inner_cost(i, j - 1) + (end_cost(j - 1) if j < n else 0)
            if c < best[j]:
                best[j], back[j] = c, size
    sizes, j = [], n
    while j > 0:
        sizes.append(back[j])
        j -= back[j]
    return sizes[::-1]


# ---------------------------------------------------------------- prose
CLAUSE_SPLIT = re.compile(r"(?<=[།༔])\s*(?=[^\s།])")


def clauses_of(text):
    """Split after each shad, keeping the original spacing on each piece,
    so that "".join(pieces) == text."""
    cuts = [m.end() for m in CLAUSE_SPLIT.finditer(text)]
    bounds = [0] + cuts + [len(text)]
    return [text[a:b] for a, b in zip(bounds, bounds[1:]) if text[a:b].strip()]


def boundary_penalty(clause):
    cls = ending_class(clause)
    last = (syl_list(clause) or [""])[-1]
    if cls == "closing":
        return 0.0
    if last in STRONG_CONNECT:
        return 0.8
    if cls == "open":
        return 2.5
    if not re.search(r"[།༔]\s*$", clause):
        return 6.0
    return 1.2


# clause-final converbs and purposive phrases only: a cut after ལ་ / ན་ / པས་
# would break a phrase such as དཀྱིལ་འཁོར་ལ་གནས་པའི ("residing on the disc")
SPLIT_CONVERBS = {"ནས", "ཏེ", "སྟེ", "དེ", "ཞིང", "ཅིང", "ཤིང", "ཀྱང", "ཡང", "དང"}
# multi-syllable clause ends, matched on the syllables that precede the cut
SPLIT_PHRASES = (("དོན", "དུ"), ("ཆེད", "དུ"), ("སླད", "དུ"), ("ཕྱིར",), ("བཟུང", "ནས"),
                 ("བརྟེན", "ནས"), ("ཐོག", "ནས"), ("ཙམ", "ནས"))


# ཏེ / སྟེ inside a fixed phrase is not a converb: གལ་ཏེ = "if", ཅི་སྟེ = "if"
NOT_AFTER = {("གལ", "ཏེ"), ("གལ", "སྟེ"), ("ཅི", "སྟེ"), ("འོན", "ཏེ"), ("ཅི", "ཏེ")}
# a particle that leans on the syllable before it: never cut it off from that word
NOT_BEFORE = {"ཀྱང", "ཡང", "ནི", "ཀྱི", "གྱི", "གི", "ཡི", "འི", "ལ", "ན", "པས", "བས",
              "སྟེ", "ཏེ", "དེ", "ཅིང", "ཞིང", "ཤིང", "རུང", "གམ", "ངམ", "ཏམ", "དམ",
              "ནམ", "རམ", "སམ", "ཞེས", "ཅེས", "ཤེས", "པ", "བ", "ཅན", "ཙམ"}


def _bare(tok):
    return re.sub(r"[།༎༌\s<>/]|<[^>]*>", "", tok)


# monosyllables that pair across དང་ around one shared head — ཕྱི་དང་ནང་གི་བར་ཆད་
# ("outer and inner obstacles") is one phrase, so དང་ there is not a list boundary
TIGHT_PAIR = {"ཕྱི", "ནང", "གསང", "སྟོད", "སྨད", "གོང", "འོག", "ཡར", "མར", "སྔ", "བདེ",
              "སྡུག", "ཆེ", "ཕྲ", "གསོན", "གཤིན", "ཉེ", "རིང", "མཐོ", "དམན", "མཆོག",
              "ཐུན", "སྐྱེ", "འཆི", "བཟང", "ངན", "དཀར", "ནག", "རྒྱས", "བསྡུས"}


def _is_cut_point(toks, k):
    """Is a cut after toks[k] a clause end?"""
    w = _bare(toks[k])
    if k + 1 < len(toks) and _bare(toks[k + 1]) in NOT_BEFORE:
        return False
    if w == "དང" and k > 0 and _bare(toks[k - 1]) in TIGHT_PAIR:
        return False
    if k > 0 and (_bare(toks[k - 1]), w) in NOT_AFTER:
        return False
    if w in SPLIT_CONVERBS:
        return True
    for ph in SPLIT_PHRASES:
        if len(ph) <= k + 1 and all(_bare(toks[k - len(ph) + 1 + i]) == s
                                    for i, s in enumerate(ph)):
            return True
    return False


def split_long_clause(clause, maxs):
    """A shad-less run longer than max: cut after a converb, keeping >= 12
    syllables on each side (6 for a soft cut), so the optimiser can reach the range.
    "".join(pieces) == clause."""
    if syllables(clause) <= maxs:
        return [clause]
    toks = clause.split("་")
    total = len(toks)
    pieces, cur = [], []
    for k, tok in enumerate(toks):
        cur.append(tok)
        if len(cur) >= 12 and total - k - 1 >= 12 and _is_cut_point(toks, k):
            pieces.append("་".join(cur) + "་")
            cur = []
    if cur:
        pieces.append("་".join(cur))
    return [p for p in pieces if p.strip()]


def _agentive_cut(toks, k):
    """Is a cut after toks[k] the end of an agentive subject phrase?"""
    w = _bare(toks[k])
    if w not in AGENTIVE or k == 0:
        return False
    if w in AGENTIVE_BARE and _bare(toks[k - 1]) not in AGENTIVE_AFTER:
        return False
    return not (k + 1 < len(toks) and _bare(toks[k + 1]) in NOT_BEFORE)


def soft_cuts(clause):
    """Converb cut points inside one clause, as pieces, with >= 10 syllables on
    each side. These are a last resort — the range penalty is the only thing
    that should buy one — so each is charged SOFT_CUT in the optimiser."""
    toks = clause.split("་")
    total = len(toks)
    if total < 10:
        return [clause]
    pieces, cur = [], []
    for k, tok in enumerate(toks):
        cur.append(tok)
        if len(cur) >= 5 and total - k - 1 >= 5 and (_is_cut_point(toks, k) or _agentive_cut(toks, k)):
            weak = not _is_cut_point(toks, k)
            pieces.append(("\x01" if weak else "") + "་".join(cur) + "་")
            cur = []
    if cur:
        pieces.append("་".join(cur))
    return [p for p in pieces if p.strip()] or [clause]


# an agentive ("by …") that closes a subject phrase: a weaker boundary than a
# converb, so it is charged more and only bought when the range needs it
# པས / བས carry their own nominaliser (པ/བ + ས), so they always close a phrase
AGENTIVE_NOMINAL = {"པས", "བས"}
# a bare ergative needs a nominaliser or a plural/person word before it, so that
# it ends a subject phrase and is not inside a fixed verb (བསམ་གྱིས་མི་ཁྱབ་པ
# "inconceivable", བྱིན་གྱིས་བརླབས་ "to bless")
AGENTIVE_BARE = {"གིས", "གྱིས", "ཀྱིས", "ཡིས"}
AGENTIVE = AGENTIVE_NOMINAL | AGENTIVE_BARE
AGENTIVE_AFTER = {"པ", "བ", "པོ", "བོ", "མོ", "མ", "རྣམས", "ཅད", "དག", "ཀུན", "ང",
                  "བདག", "ཁོ", "ཁྱོད", "སུ", "ཚོ", "ཉིད"}
SOFT_CUT = 5.0
SOFT_CUT_WEAK = 20.0


def group_prose(items, target, mins, maxs):
    """items: list of (text, unit). Returns list of lists of clause strings + unit indices."""
    clauses = []  # (text, syl, unit_idx, is_block_end, ends_at_shad)
    for ui, (text, unit) in enumerate(items):
        cl = clauses_of(text)
        for ci, c in enumerate(cl):
            for piece in split_long_clause(c, maxs):
                parts = soft_cuts(piece)
                for pi, part in enumerate(parts):
                    weak = part.startswith("\x01")
                    part = part.lstrip("\x01")
                    clauses.append([part, syllables(part), ui, False,
                                    pi == len(parts) - 1, weak])
        if clauses:
            clauses[-1][3] = True
            # an old line break becomes a space — except after a tsheg, where it
            # only wrapped a word-run (…ལ་སོགས་པ་|སངས་རྒྱས…) and leaves nothing
            if not clauses[-1][0][-1:].isspace() and not clauses[-1][0].endswith("་"):
                clauses[-1][0] += " "
    n = len(clauses)
    if n == 0:
        return []
    INF = float("inf")
    best = [INF] * (n + 1)
    back = [0] * (n + 1)
    best[0] = 0.0
    pre = [0]
    for c in clauses:
        pre.append(pre[-1] + c[1])
    # an editor's block that already fits the range is not cut inside: a cut
    # there tends to part members of a parallel (གཟུགས་སྟོང་པ་ཉིད་དེ། | སྟོང་པ་ཉིད་ཀྱང་གཟུགས་སོ།)
    unit_syl = collections.Counter()
    for c in clauses:
        unit_syl[c[2]] += c[1]
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            syl = pre[j] - pre[i]
            if syl > maxs * 2.2 and j - i > 1:
                break
            if best[i] == INF:
                continue
            dev = (syl - target) / 9.0
            c = dev * dev
            # mins..maxs is a hard limit: the penalties dwarf every preference
            # below, so a segment leaves the range only when no cut of the run
            # can keep it inside (a run shorter than mins; one clause > maxs)
            # the range dominates every preference below, however many tsheg
            # cuts an in-range partition needs; and it is quadratic, so a run
            # that cannot be partitioned inside the range spreads the miss over
            # its segments instead of paying for one extreme segment (54 + 29)
            # one flat charge per segment outside the range, so the optimiser
            # first maximises how many segments comply; then severity, steeper
            # above the maximum, since an over-long segment is the one a chanter
            # cannot take in a breath
            if syl > maxs:
                c += 5000 + (syl - maxs) ** 2 * 60
            if syl < mins:
                c += 5000 + (mins - syl) ** 2 * 10
            if j < n:
                c += boundary_penalty(clauses[j - 1][0])
                if not clauses[j - 1][4]:
                    # a cut inside a clause: at a converb, or (dearer) at an agentive
                    c += SOFT_CUT_WEAK if clauses[j - 1][5] else SOFT_CUT
                if clauses[j - 1][3] and syl >= mins:
                    # the editor's own block end: preferred once the segment
                    # is long enough to stand alone, never below the minimum
                    c -= 2.0
                elif not clauses[j - 1][3] and unit_syl[clauses[j - 1][2]] <= maxs:
                    c += 4.0
            c += best[i]
            if c < best[j]:
                best[j], back[j] = c, i
    segs, j = [], n
    while j > 0:
        i = back[j]
        segs.append(clauses[i:j])
        j = i
    return segs[::-1]


# a clause that opens a new step of the discourse: a segment may well begin here
NEW_STEP = re.compile(
    r"^\s*(?:དེ་ནས་|དེའི་ཚེ་|ཡང་དེའི་|དེ་ལྟ་བས་|དེ་ལྟར་|དེ་བཞིན་དུ|དེ་དག་ལ་སོགས|དེ་སྐད་|ཤཱ་རིའི་བུ|འདི་ལྟར་|འདི་སྐད་|"
    r"ཇི་ལྟར་སྔོན་|བཅོམ་ལྡན་འདས་|སངས་རྒྱས་བཅོམ་ལྡན་འདས་དེ་|དུས་གསུམ་|ཐེག་པ་ཆེན་པོའི་|དམ་པའི་ཆོས་|ལེགས་སོ)")
# … or it names its topic: དམ་པའི་ཆོས་ནི། དེ་བཞིན་གཤེགས་པ་དེ་ནི་
TOPIC = re.compile(r"^\s*(?:[^་།\s]+་){1,7}ནི[་།]")
SENTENCE_END = re.compile(r"(?:[ལསངཏདནརགབམ]ོ|འོ|ཤོག|ཅིག|ཤིག|གསོལ|བྱ)་?\s*[།༔]")


def sense_break(clause, nxt):
    """Cost of ending a segment after clause (0 = the sentence ends here)."""
    last = (syl_list(clause) or [""])[-1]
    if SENTENCE_END.search(clause) and not last.endswith(("པོ", "བོ", "མོ")):
        c = 0.0
    elif last.endswith("འམ") or last in ("བམ", "རམ", "ངམ", "སམ"):
        c = 2.5                   # …བའམ། the member of a list of alternatives
    elif last in ("ནས", "ཏེ", "སྟེ", "དེ"):
        c = 3.0
    elif last == "དང":
        c = 4.0
    elif last in ("ན", "ལ", "ནི", "ཕྱིར", "བུ", "ཞིང", "ཅིང", "ཤིང", "མཐུས", "དུ"):
        c = 9.0                   # the sense hangs on what follows
    else:
        c = 3.0
    if re.search(r"(?:འདི་སྐད་ཅེས་|ཞེས་|ཅེས་)(?:སྨྲས|གསུངས|གསོལ)[^།]*།", clause):
        c += 3.0                  # the words that follow are what was said
    if (NEW_STEP.match(nxt) or TOPIC.match(nxt)) and not (clause.strip().startswith("ལེགས་སོ") and nxt.startswith("ལེགས་སོ")):
        c -= 4.0
    return c


def group_prose_sense(items):
    """Chanted prose cut where the sense ends. Whole clauses only: a segment is a
    sentence, or the short sentences and list members that belong together, usually
    25-70 syllables; a long sentence stays whole rather than being cut in a phrase.
    Same return value as group_prose."""
    clauses = []
    for ui, (text, unit) in enumerate(items):
        for c in clauses_of(text):
            clauses.append([c, syllables(c), ui, False, True, False])
        if clauses:
            clauses[-1][3] = True
            if not clauses[-1][0][-1:].isspace() and not clauses[-1][0].endswith("་"):
                clauses[-1][0] += " "
    n = len(clauses)
    best, back = [0.0] + [float("inf")] * n, [0] * (n + 1)
    pre = [0]
    for c in clauses:
        pre.append(pre[-1] + c[1])
    ends = [sense_break(clauses[k][0], clauses[k + 1][0]) if k + 1 < n else 0.0 for k in range(n)]
    # a clause ending that comes back three times or more closes each member of a
    # confession or dedication (…རྗེས་སུ་ཡི་རང་བའམ། …དགེ་བའི་རྩ་བ་གང་ལགས་པ་དང་།)
    key = [tail(c[0], 4) if c[1] >= 4 else "" for c in clauses]
    cnt = collections.Counter(key)
    for k in range(n):
        if key[k] and cnt[key[k]] >= 3:
            ends[k] = min(ends[k], 1.0) - 2.0
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            t = pre[j] - pre[i]
            if t > 110 and j - i > 1:
                break
            c = best[i] + 2.0 + (ends[j - 1] if j < n else 0.0)
            if t < SENSE["min"]:
                c += 2.0 + (SENSE["min"] - t) * 0.35
            elif t > SENSE["max"]:
                c += (t - SENSE["max"]) * 0.6
            elif t > SENSE["target"]:
                c += (t - SENSE["target"]) * 0.08
            # a sentence that ends in mid-segment, with enough on both sides to stand alone
            for k in range(i, j - 1):
                if ends[k] <= 0 and pre[k + 1] - pre[i] >= SENSE["min"] and pre[j] - pre[k + 1] >= SENSE["min"]:
                    c += 3.0
            if c < best[j]:
                best[j], back[j] = c, i
    segs, j = [], n
    while j > 0:
        segs.append(clauses[back[j]:j])
        j = back[j]
    return segs[::-1]


def group_prose_line(items):
    """Prose on one line: a run of up to LINE_MAX syllables is one segment. A longer run is
    cut into as few segments as possible, of about equal length, at a shad where the sense
    pauses; a clause that is too long by itself is cut after a pausing word (…ནས་ …ཏེ་ …དང་).
    Same return value as group_prose."""
    clauses = []
    for ui, (text, unit) in enumerate(items):
        for c in clauses_of(text):
            parts = [c]
            if syllables(c) > LINE_MAX:
                parts = split_long_clause(c, LINE_MAX)
                if max(map(syllables, parts)) > LINE_MAX:
                    parts = [q for x in parts for q in (soft_cuts(x) if syllables(x) > LINE_MAX else [x])]
            for k, x in enumerate(parts):
                clauses.append([x.lstrip("\x01"), syllables(x), ui, False, k == len(parts) - 1, x.startswith("\x01")])
        if clauses:
            clauses[-1][3] = True
            if not clauses[-1][0][-1:].isspace() and not clauses[-1][0].endswith("་"):
                clauses[-1][0] += " "
    n = len(clauses)
    pre = [0]
    for c in clauses:
        pre.append(pre[-1] + c[1])
    total = pre[-1]
    if total <= LINE_MAX or n < 2:
        return [clauses]
    key = [tail(c[0], 4) if c[1] >= 4 else "" for c in clauses]
    cnt = collections.Counter(key)
    ends = []
    for k in range(n - 1):
        a, b = clauses[k][0], clauses[k + 1][0]
        c = sense_break(a, b)
        quoted = any(re.match(r"^\s*" + QUOT + r"[་\s]", clauses[x][0]) for x in range(k + 1, min(n, k + 6)))
        if quoted and syllables(a) == syllables(b) in (7, 9, 11):
            c = 8.0                            # a quoted verse keeps together up to its ཞེས་…
        elif VERSE_END.search(a):
            c = 5.0 if quoted else min(c, 1.0)
        elif re.match(r"^\s*" + QUOT + r"[་\s]", a):
            c = min(c, 1.0)                    # the quotation is closed
        if tail(a) == tail(b) == "དང" and min(syllables(a), syllables(b)) <= 5:
            c += 15.0                          # never between the short members of one list
        if key[k] and cnt[key[k]] >= 3:
            c = min(c, 1.0) - 2.0             # it closes a member of a series
        if not clauses[k][4]:
            c += 20.0 if clauses[k][5] else 12.0   # inside a clause: only where no shad serves
        if re.match(r"^\s*" + QUOT + r"[་\s]", b):
            c += 15.0                          # ཞེས་… belongs to the words it closes
        if re.search(r"ལས།[\s།]*$", a) and not POWER_LAS.search(a.strip()):
            c += 9.0                           # མདོ་ལས། belongs to the words it opens
        ends.append(c)
    ends.append(0.0)
    INF, best = float("inf"), None
    k0 = -(-total // 60)
    for parts in range(k0, k0 + 3):
        mean = total / parts
        cost = [[INF] * (n + 1) for _ in range(parts + 1)]
        back = [[0] * (n + 1) for _ in range(parts + 1)]
        cost[0][0] = 0.0
        for p in range(1, parts + 1):
            for j in range(1, n + 1):
                for i in range(j):
                    if cost[p - 1][i] == INF:
                        continue
                    t = pre[j] - pre[i]
                    c = cost[p - 1][i] + ends[j - 1] + ((t - mean) / 10) ** 2
                    if t > LINE_GOOD:
                        c += (t - LINE_GOOD) * 0.8
                    if t > LINE_MAX:
                        c += 200 + (t - LINE_MAX) * 10
                    if t < 20:
                        c += 8.0
                    if c < cost[p][j]:
                        cost[p][j], back[p][j] = c, i
        c = cost[parts][n] + 6.0 * parts
        if best is None or c < best[0]:
            segs, j = [], n
            for p in range(parts, 0, -1):
                segs.append(clauses[back[p][j]:j])
                j = back[p][j]
            best = (c, segs[::-1])
    return best[1]


def stanza_lines(part, starts=None, pair=True):
    """The lines of a stanza. Short items (མི་ཆབ་བོ། །མི་སྦེད་དོ། །) share a line; with a
    reviewed copy (starts: the offsets at which its lines begin) the lines are as there."""
    lines, last = [], None
    for p, off in part:
        ln = space_shads(p.text) if starts is not None else p.text
        if lines and (off not in starts if starts is not None else
                      pair and p.dbl and last.dbl and not last.small and max(syllables(p.text), syllables(last.text)) <= 4
                      and syllables(lines[-1]) <= 8):
            head = space_shads(lines[-1]).rstrip()
            lines[-1] = head + ("" if re.search(r"།\s+།$", head) else " ") + ln
        else:
            lines.append(ln)
        if p.small:
            note = f"<small>{p.small}</small>"
            if starts is not None and off + len(TIB.findall(TAG.sub("", p.text))) in starts:
                lines.append(note)
            else:
                lines[-1] += p.sep + note
        last = p
    return lines


def one_line(text):
    """The lines of a block on one line: a space between them, nothing after a tsheg."""
    return re.sub(r"(?<=་)[ \t]*\n\s*", "", text).replace("\n", " ")


# ---------------------------------------------------------------- driver
class Seg:
    def __init__(self, kind, lines, olds, chapter, flags=None, verbatim=False):
        self.kind, self.lines, self.olds, self.chapter = kind, lines, olds, chapter
        self.flags = flags or []
        self.verbatim = verbatim
        self.new = None
        self.pre = []             # transclusion lines rendered above the segment


def _verse_shaped(text):
    inner = TAG.sub("", text).strip()
    return "\n" not in inner and bool(VERSE_END.search(inner)) and 4 <= syllables(inner) <= 25


def line_stats(units):
    """How often each verse line, and each group of three lines in a row, occurs."""
    freq = collections.Counter(norm_line(u.text) for u in units if u.kind == "verse")
    grams, row = collections.Counter(), []
    for u in list(units) + [None]:
        if u is not None and u.kind == "verse":
            row.append(norm_line(u.text))
            continue
        grams.update(tuple(row[k:k + 3]) for k in range(len(row) - 2))
        row = []
    return freq, grams


COUNT_NOTE = re.compile(r"^<small>(?:ལན|ཚར)་[^<།]{2,30}།?</small>$")


def build_segments(units, target, mins, maxs, prose="line", keep=None, starts=None):
    """keep, starts: character offsets at which a reviewed copy starts a segment, and a line
    (--stanzas-from); stanzas are then divided as in that copy."""
    freq, grams = line_stats(units)
    if prose == "line":
        # a note never shares a segment with recited text (…ཤོག །ཞེས་དང་།)
        out = []
        for u in units:
            out.append(u)
            if u.small:
                note = Unit("rubric", f"<small>{u.small}</small>", u.old, u.block, u.chapter)
                note.flags = [f for f in u.flags if f == "auto-small-trailing"]
                u.flags = [f for f in u.flags if f != "auto-small-trailing"]
                u.small = ""
                out.append(note)
        units = out
    offs, pos = {}, 0
    for u in units:
        offs[id(u)] = pos
        if u.kind not in ("heading", "raw"):
            pos += len(TIB.findall(TAG.sub("", u.text + u.small)))
    segs = []
    seen = set()

    def take_pre(seg, parts):
        """Give seg the embeds of the units it holds, the first time each
        unit appears; an identical line repeated in the stack is kept once."""
        for p in parts:
            if id(p) in seen:
                continue
            seen.add(id(p))
            for ln in p.pre:
                if ln not in seg.pre:
                    seg.pre.append(ln)
        segs.append(seg)

    i, n = 0, len(units)
    while i < n:
        u = units[i]
        if u.kind in ("heading", "raw"):
            segs.append(Seg(u.kind, [u.text], [u.old], u.chapter, verbatim=True))
            i += 1
            continue
        if u.kind == "rubric" and prose == "line":
            # small print is laid out as prose: one line a segment, cut only when it is long;
            # note lines in verse form that follow each other are one note
            j = i + 1
            while j < n and units[j].kind == "rubric" and units[j].chapter == u.chapter and not units[j].start:
                a = TAG.sub("", units[j - 1].text).strip()
                if keep:
                    if offs[id(units[j])] in keep:
                        break
                # a short closing note (ལན་གསུམ། ཞེས་དང་།) goes with the note that follows it
                elif not (_verse_shaped(units[j - 1].text) and _verse_shaped(units[j].text)) \
                        and not (syllables(a) <= 8 and re.match(r"(?:ལན|ཚར)་|" + QUOT + r"[་\s]", a)):
                    break
                j += 1
            run = units[i:j]
            m = re.fullmatch(r"\s*((?:<span[^>]*>\s*)?)<small>([^<]*)</small>((?:\s*</span>)?)\s*", u.text)
            if len(run) == 1 and (not m or m.group(1)):
                take_pre(Seg("rubric", [one_line(u.text)], [u.old], u.chapter, list(u.flags)), [u])
                i = j
                continue
            groups = group_prose_line([(one_line(TAG.sub("", p.text)).strip(), p) for p in run])
            for g in groups:
                piece = "".join(c[0] for c in g).strip()
                parts = [run[x] for x in sorted(set(c[2] for c in g))]
                fl = sorted(set(f for p in parts for f in p.flags))
                if len(groups) > 1:
                    fl.append("rubric-split")
                if not g[-1][4]:
                    fl.append("agentive-cut" if g[-1][5] else "tsheg-cut")
                take_pre(Seg("rubric", [f"<small>{piece}</small>"], [p.old for p in parts], u.chapter, fl), parts)
            i = j
            continue
        if u.kind == "rubric":
            # rubric lines in verse form (a colophon in verse, each line in <small>)
            # are grouped like stanzas; everything else is one segment per rubric
            j = i
            while j < n and units[j].kind == "rubric" and units[j].chapter == u.chapter \
                    and _verse_shaped(units[j].text):
                j += 1
            if j - i >= 3 and j < n and units[j].kind == "rubric" and units[j].chapter == u.chapter \
                    and "\n" not in units[j].text \
                    and abs(meter_of(units[j].text) - meter_of(units[j - 1].text)) <= 1:
                j += 1            # the last verse line, closed with a single shad
            if j - i >= 3:
                run = units[i:j]
                k = 0
                for s in group_verse(run, freq, grams):
                    part = run[k:k + s]
                    k += s
                    take_pre(Seg("rubric", [p.text for p in part], [p.old for p in part],
                                 u.chapter, ["rubric-verse"]), part)
                i = j
                continue
            m = re.fullmatch(r"<small>([^<\n]*)</small>", u.text.strip())
            long_note = 130 if prose == "sense" else maxs * 2
            if m and syllables(m.group(1)) > long_note:
                # a long note or colophon: cut at sentence ends into ~prose-sized
                # pieces, each its own segment in its own <small>
                for g in (group_prose_sense([(m.group(1), u)]) if prose == "sense" else
                          group_prose([(m.group(1), u)], target + 10, mins, maxs + 15)):
                    piece = "".join(c[0] for c in g).strip()
                    take_pre(Seg("rubric", [f"<small>{piece}</small>"], [u.old], u.chapter,
                                 list(u.flags) + ["rubric-split"]), [u])
                i += 1
                continue
            take_pre(Seg("rubric", [u.text], [u.old], u.chapter, list(u.flags)), [u])
            i += 1
            continue
        if u.kind == "verse":
            j = i
            while j < n and units[j].kind == "verse" and units[j].chapter == u.chapter \
                    and (j == i or not units[j].start) and (keep or units[j].litany == u.litany):
                j += 1
                if units[j - 1].force_break:
                    break
            run = units[i:j]
            if keep:
                cut = [k for k in range(1, len(run)) if offs[id(run[k])] in keep]
                sizes = [b - a for a, b in zip([0] + cut, cut + [len(run)])]
            else:
                sizes = group_verse(run, freq, grams)
            # the count (<small>ལན་གསུམ།</small>) on the line after a stanza belongs to it;
            # the mantra that ends the Seven-Line Prayer is its last line
            extra = None
            if j < n and units[j].chapter == u.chapter and not units[j].start:
                if prose == "line" and units[j].kind == "rubric":
                    pass
                elif COUNT_NOTE.match(units[j].text.strip()) and not run[-1].small:
                    extra = units[j]
                elif len(run) in map(sum, FIXED_UNITS.values()) and units[j].kind == "mantra" \
                        and any(norm_line(run[0].text).startswith(f) for f in FIXED_UNITS):
                    extra = units[j]
            k = 0
            for s in sizes:
                part = run[k:k + s]
                k += s
                lines = stanza_lines([(p, offs[id(p)]) for p in part], starts, prose == "line")
                fl = [f for p in part for f in p.flags]
                if any(STRONG_CLOSE.search(TAG.sub("", p.text)) for p in part[:-1]) \
                        and not STRONG_CLOSE.search(TAG.sub("", part[-1].text)):
                    fl.append("closer-mid-stanza")
                if s in (2, 6, 7, 8) or (s == 1 and len(run) > 1):
                    fl.append(f"stanza-{s}-lines")
                if part[0].litany:
                    fl.append("litany")
                if extra is not None and k == len(run):
                    ln = extra.text
                    if extra.small:
                        ln = f"{ln}{extra.sep}<small>{extra.small}</small>"
                    lines.append(ln)
                    part = part + [extra]
                take_pre(Seg("stanza", lines, [p.old for p in part], u.chapter, sorted(set(fl))), part)
            i = j + (1 if extra is not None else 0)
            continue
        # prose / mantra run: same kind, same chapter, stop after a trailing rubric
        kind = u.kind
        j = i
        while j < n and units[j].kind == kind and units[j].chapter == u.chapter \
                and "suggest-small" not in units[j].flags \
                and (j == i or not (units[j].start or units[j].own)):
            j += 1
            if units[j - 1].force_break or units[j - 1].own or (prose == "line" and units[j - 1].dbl):
                break
        if j == i:  # a suggest-small prose line stands alone
            j = i + 1
        run = units[i:j]
        if kind == "mantra":
            # mantras: keep each original line; split only if very long
            for p in run:
                pieces = [p.text]
                if prose == "line":
                    p.text = one_line(p.text)
                    pieces = ["".join(c[0] for c in g).strip() for g in group_prose_line([(p.text, p)])]
                elif syllables(p.text) > maxs * 2:
                    pieces = ["".join(c[0] for c in g).strip() for g in group_prose([(p.text, p)], target * 2, mins, maxs * 2)]
                for pi, pc in enumerate(pieces):
                    ln = pc
                    if p.small and pi == len(pieces) - 1:
                        ln = f"{ln}{p.sep}<small>{p.small}</small>"
                    take_pre(Seg("mantra", [ln], [p.old], u.chapter, list(p.flags)), [p])
            i = j
            continue
        run_syl = sum(syllables(p.text) for p in run)
        if prose == "line":
            groups = group_prose_line([(one_line(p.text), p) for p in run])
            lo, hi = 0, LINE_MAX
        elif prose == "sense":
            groups = group_prose_sense([(p.text, p) for p in run])
            lo, hi = SENSE["min"], SENSE["max"]
        else:
            groups = group_prose([(p.text, p) for p in run], target, mins, maxs)
            lo, hi = mins, maxs
        for g in groups:
            text = "".join(c[0] for c in g).strip()
            uidx = sorted(set(c[2] for c in g))
            last_unit = run[uidx[-1]]
            ends_unit = g[-1][3]
            if last_unit.small and ends_unit:
                text = f"{text}{last_unit.sep}<small>{last_unit.small}</small>"
            fl = sorted(set(f for x in uidx for f in run[x].flags))
            if not g[-1][4]:
                fl.append("agentive-cut" if g[-1][5] else "tsheg-cut")
            syl = sum(c[1] for c in g)
            if syl > hi:
                fl.append("long-prose")
            elif syl < lo and not run[0].own:
                # the whole run between two barriers is itself under the minimum:
                # rule 17's first exception, not a cut the optimiser could avoid
                fl.append("short-run" if run_syl < lo else "short-prose")
            take_pre(Seg("prose", [text], [run[x].old for x in uidx], u.chapter, fl), [run[x] for x in uidx])
        i = j
    return segs


def space_shads(line):
    """།། at the end of a stanza line -> ། ། (a space only). Closing marks (།། །།) and
    small print stay as printed."""
    body, cut, rest = line.partition("<small>")
    if not re.search(r"།\s+།།\s*$", body):
        body = re.sub(r"།།(\s*)$", r"། །\1", body)
    return body + cut + rest


def already_grouped(units):
    """True when most verse blocks of the source are stanzas of 3-8 lines."""
    size = collections.Counter(u.block for u in units if u.kind == "verse")
    return len(size) >= 4 and sum(3 <= v <= 8 for v in size.values()) >= 0.6 * len(size)


def assign_ids(segs, fmt_single):
    counters = collections.defaultdict(int)
    for s in segs:
        if s.verbatim:
            continue
        ch = s.chapter or "1"
        counters[ch] += 1
        s.new = str(counters[ch]) if fmt_single else f"{ch}-{counters[ch]}"


def own_ref(stem):
    """Matches a reference to a block of this same file: [[#^1-6]], "<stem>#^1-6",
    [[path/<stem>.md#^1-6]]; a reference to another file never matches."""
    names = "|".join(re.escape(x) for x in sorted({stem, re.sub(r"-bo$", "", stem)}, key=len, reverse=True))
    return re.compile(r"((?:(?<=\[\[)|(?<=\")|(?<![^/\[\"\s])(?:" + names + r")(?:\.md)?)#)\^([0-9][\w-]*)")


def remap_internal_refs(segs, stem):
    """Rewrite same-file references (data-from="<stem>#^OLD", [[#^OLD]]) to the new ids."""
    first = {}
    for s in segs:
        if s.verbatim:
            continue
        for o in s.olds:
            if o and o not in first:
                first[o] = s.new

    def sub(m):
        pre, old = m.group(1), m.group(2)
        return f"{pre}^{first.get(old, old)}"

    pat = own_ref(stem)
    for s in segs:
        if s.verbatim:
            continue
        s.lines = [pat.sub(sub, ln) for ln in s.lines]


def render(fm, segs):
    out = [fm.rstrip("\n"), ""] if fm else []
    for s in segs:
        if s.pre:
            out.append("\n".join(s.pre))
            out.append("")
        if s.verbatim:
            out.append(s.lines[0])
        else:
            lines = list(s.lines)
            lines[-1] = f"{lines[-1]} ^{s.new}"
            out.append("\n".join(lines))
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def stream(path):
    raw = open(path, encoding="utf-8").read()
    if raw.startswith("---\n"):
        end = raw.find("\n---\n", 4)
        if end != -1:
            raw = raw[end + 5:]
    raw = re.sub(r"(?m)\s*\^[0-9][\w-]*\s*$", "", raw)
    raw = TAG.sub("", raw)
    return "".join(TIB.findall(raw.replace("༌", "་")))


HEAD_NOTE = re.compile(r"(<small>[^<\n]{1,80}[^<\n.:;,!?…’”]</small>)[ \t]*\n\s*")


TAIL_NOTE = re.compile(r"(?<=\S)\s*(<small>[^<]+</small>)\s*$")


def body_blocks(path):
    """[(id, text)] of the blocks of a file, without frontmatter, headings and embeds."""
    raw = open(path, encoding="utf-8").read().replace("\r\n", "\n")
    if raw.startswith("---\n"):
        end = raw.find("\n---\n", 4)
        raw = raw[end + 5:] if end != -1 else raw
    out = []
    for b in re.split(r"\n[ \t]*\n", raw):
        lines = [l for l in b.split("\n") if l.strip()]
        if not lines or lines[0].startswith("#") or all(EMBED_LINE.match(l) for l in lines):
            continue
        last, bid = strip_id(lines[-1])
        out.append((bid, "\n".join(lines[:-1] + [last])))
    return out


def spans(path):
    """[(id, start, end)] of every block, counted in Tibetan characters."""
    pos, out = 0, []
    for bid, b in body_blocks(path):
        n = len(TIB.findall(TAG.sub("", b)))
        out.append((bid, pos, pos + n))
        pos += n
    return out


def line_starts(path):
    """The offsets, in Tibetan characters, at which a line of the body starts."""
    pos, out = 0, set()
    for _, b in body_blocks(path):
        for ln in b.split("\n"):
            out.add(pos)
            pos += len(TIB.findall(TAG.sub("", ln)))
    return out


def cmd_align(a):
    """Lay out a translation or transliteration (same block IDs as the source) in the
    segments of the segmented text. Words are never changed, only joined and divided."""
    if stream(a.input) != stream(a.segmented):
        print("STOP  the segmented file does not hold the source's text")
        return 3
    raw = open(a.other, encoding="utf-8").read().replace("\r\n", "\n")
    end = raw.find("\n---\n", 4) if raw.startswith("---\n") else -1
    fm, body = (raw[:end + 5], raw[end + 5:]) if end != -1 else ("", raw)
    # a table [[id, text]] of the other file; its headings go by their ID
    other = dict(body_blocks(a.other))
    heads = {strip_id(l)[1]: l for l in body.split("\n") if l.startswith("#")}
    if None in other:
        print("STOP  a block of the translation has no ID")
        return 3
    cuts = collections.defaultdict(list)
    if a.cuts:
        for ln in open(a.cuts, encoding="utf-8-sig"):
            if ln.strip() and not ln.startswith("#"):
                c = ln.rstrip("\r\n").split("\t")
                cuts[c[0].strip().lstrip("^")].append(c[1])
    src, seg = spans(a.input), spans(a.segmented)
    segtext = dict(body_blocks(a.segmented))
    small = lambda t: bool(SMALL_FULL.match(t))
    order = [i for i, _, _ in seg]
    near = lambda h, d: order[order.index(h) + d] if 0 <= order.index(h) + d < len(order) else None
    is_note = lambda h: h is not None and small(segtext[h])
    phon = bool(re.search(r"(?m)^file_type:\s*[\"']?transliteration", fm))
    parts, need = {}, []
    for o, x, y in src:
        if o not in other:
            continue
        hold = [i for i, p, q in seg if p < y and q > x]
        t = other[o]
        tn = TAIL_NOTE.search(t)
        if len(hold) == 1:
            h, parts[o] = hold[0], {hold[0]: t}
            if not is_note(h):
                # small print beside a verse goes to the note next to it, where there is one
                m = HEAD_NOTE.match(t)
                if m and is_note(near(h, -1)):
                    parts[o] = {near(h, -1): m.group(1), h: t[m.end():]}
                elif tn and is_note(near(h, 1)):
                    parts[o] = {h: t[:tn.start()], near(h, 1): tn.group(1)}
            continue
        if o not in cuts and len(hold) == 2 and is_note(hold[1]) and not is_note(hold[0]) and (tn or phon):
            parts[o] = {hold[0]: t[:tn.start()], hold[1]: tn.group(1)} if tn else {hold[0]: t}
            continue
        wrap, t0 = small(t), TAG.sub("", t) if small(t) else t
        at, pos = [0], 0
        for c in cuts.get(o, []):
            if c.strip() == "-":          # nothing in the translation answers this segment
                at.append(None)
                continue
            k = t0.find(c, pos)
            if k < 0:
                print(f"STOP  cut not found in ^{o}: {c}")
                return 3
            at.append(k)
            pos = k
        if len(at) != len(hold):
            need.append((o, hold, t))
            parts[o] = {hold[0]: t}
            continue
        real = [k for k in at if k is not None] + [len(t0)]
        res, r_ = {}, 0
        for h, k in zip(hold, at):
            if k is None:
                continue
            r_ += 1
            piece = t0[k:real[r_]].strip()
            if piece:
                res[h] = f"<small>{piece}</small>" if wrap or (is_note(h) and "<" not in piece) else piece
        parts[o] = res
    link = a.link or a.segmented.replace("\\", "/")
    out = [fm.rstrip("\n"), ""] if fm else []
    empty, got = [], []
    seg_raw = open(a.segmented, encoding="utf-8").read().replace("\r\n", "\n")
    seg_raw = seg_raw[seg_raw.find("\n---\n", 4) + 5:] if seg_raw.startswith("---\n") else seg_raw
    for b in re.split(r"\n[ \t]*\n", seg_raw.strip("\n")):
        if b.startswith("#"):
            h = strip_id(b)[1]
            if h in heads:
                out += [heads[h], ""]
            continue
        sid = strip_id(b)[1]
        mine = [(o, parts[o][sid]) for o, p, q in src if o in parts and sid in parts[o]]
        if not mine:
            empty.append(sid)
            continue
        got.append(sid)
        multi = "\n" in segtext[sid]
        lines = []
        for o, t in mine:
            # a heading the translator added (<small>1. Prostration</small>) keeps its line
            m = HEAD_NOTE.match(t)
            if m:
                lines.append(m.group(1) + "\x02")
                t = t[m.end():]
            m = TAIL_NOTE.search(t)
            t = one_line(t) if not m else one_line(t[:m.start()]) + "\n" + one_line(m.group(1))
            if lines and small(t) and re.search(r"[^.:;,!?…’”)—\s]</small>$", lines[-1]):
                lines[-1] += "\x02"      # a count or heading without a stop keeps its line
            if lines and small(t) and small(lines[-1]) and not lines[-1].endswith("\x02"):
                lines[-1] = lines[-1].replace("</small>", " ") + t.replace("<small>", "")
            else:
                lines.append(t)
        txt = ("\n".join(lines) if multi else " ".join(lines)).replace("\x02 ", "\n").replace("\x02", "")
        if is_note(sid) and "<span" not in txt and re.sub(r"<small>.*?</small>", "", txt, flags=re.S).strip():
            txt = f"<small>{one_line(TAG.sub('', txt))}</small>"   # small in the Tibetan, small here
        out += [f"![[{link}#^{sid}]]", "", f"{txt} ^{sid}", ""]
    text = "\n".join(out).rstrip("\n") + "\n"
    if got:
        text = re.sub(r"(?m)^covers_verses:.*$", f"covers_verses: {got[0]}–{got[-1]}", text, count=1)
    open(a.out, "w", encoding="utf-8", newline="\n").write(text)
    words = lambda bl: re.sub(r"\s+", "", TAG.sub("", "".join(t for _, t in bl)))
    ok = words(body_blocks(a.other)) == words(body_blocks(a.out))
    print(f"wrote {a.out}: {len(got)} segments")
    if empty:
        print(f"  segments with no text here: {', '.join('^' + i for i in empty)}")
    for o, hold, t in need:
        print(f"  NEEDS {len(hold) - 1} CUT(S)  ^{o} -> {', '.join('^' + h for h in hold)}: {t}")
    print(f"no-loss check: {'PASS' if ok else 'FAIL'}")
    return 0 if ok and not need else 2


def _restore_stanzas(units, blocks):
    """A stanza of the reviewed copy stays whole when most of its lines are ། ། lines of one
    meter: one line printed with a shad too few, or one that looks like a mantra, and the
    exclamation before the first line (ཨ་ཧོ༔) do not break it."""
    pos, at = 0, []
    for u in units:
        if u.kind not in ("heading", "raw"):
            at.append((pos, u))
            pos += len(TIB.findall(TAG.sub("", u.text + u.small)))
    k = 0
    for _, a, b in blocks:
        while k < len(at) and at[k][0] < a:
            k += 1
        x = k
        run = []
        while x < len(at) and at[x][0] < b:
            run.append(at[x][1])
            x += 1
        while run and run[-1].kind == "rubric":
            run.pop()
        if len(run) < 3 or any(u.kind == "rubric" or u.own or u.small for u in run[:-1]) \
                or any(_is_list_line(u.text) for u in run):
            continue
        m = [meter_of(u.text) for u in run]
        mode = max(set(m), key=lambda w: (sum(abs(v - w) <= 1 for v in m), m.count(w)))
        good = sum(1 for u, v in zip(run, m) if abs(v - mode) <= 1 and (u.dbl or u.kind == "verse"))
        if not 5 <= mode <= 15 or good < 3 or good < 0.7 * len(run):
            continue
        for q, u in enumerate(run):
            if u.kind != "verse":
                u.kind = "verse"
                u.flags = [f for f in u.flags if f != "closes-prose"] + ["stanza-kept"]
            if q:
                u.start = False


def _block_ids(path):
    """The block IDs of a transliteration: what has one is recited."""
    if not path:
        return set()
    with open(path, encoding="utf-8") as f:
        return set(re.findall(r"\^([0-9][\w-]*)[ \t]*$", f.read(), re.M))


def cmd_segment(a):
    LIMITS.update(target=a.target, min=a.min, max=a.max)
    fm, units = parse(a.input, a.auto_small, a.verse_by, _block_ids(a.transliteration))
    fmt_single = bool(re.search(r"verse_id_format:\s*verse\b", fm))
    if already_grouped(units) and not a.regroup:
        print("STOP  the verses of this file are already grouped in stanzas; nothing was written.\n"
              "      If a person grouped them, keep them and run `renumber` to renew the IDs.\n"
              "      To discard the grouping and segment again, add --regroup.")
        return 3
    keep = starts = None
    if a.stanzas_from:
        if stream(a.input) != stream(a.stanzas_from):
            print("STOP  --stanzas-from: that file does not hold the same Tibetan text; nothing was written.")
            return 3
        keep, starts = {x for _, x, _ in spans(a.stanzas_from)}, line_starts(a.stanzas_from)
        _restore_stanzas(units, spans(a.stanzas_from))
    segs = build_segments(units, a.target, a.min, a.max, a.prose, keep, starts)
    if not a.keep_shads:
        for s in segs:
            if s.kind == "stanza" or (s.kind in ("prose", "mantra") and a.prose == "line"):
                s.lines = [space_shads(ln) for ln in s.lines]
    assign_ids(segs, fmt_single)
    stem = os.path.splitext(os.path.basename(a.input))[0]
    remap_internal_refs(segs, stem)
    out = a.out or os.path.join(os.path.dirname(a.input), f"{stem}.segmented.md")
    open(out, "w", encoding="utf-8", newline="\n").write(render(fm, segs))
    rep = a.report or os.path.splitext(out)[0] + ".segreport.tsv"
    mp = a.map or os.path.splitext(out)[0] + ".idmap.tsv"
    with open(rep, "w", encoding="utf-8", newline="\n") as f:
        f.write("new_id\tkind\tlines\tsyllables\told_ids\tflags\tpreview\n")
        for s in segs:
            if s.verbatim:
                continue
            txt = " / ".join(s.lines)
            f.write(f"{s.new}\t{s.kind}\t{len(s.lines)}\t{syllables(txt)}\t"
                    f"{','.join(sorted(set(o for o in s.olds if o), key=s.olds.index))}\t"
                    f"{','.join(s.flags)}\t{TAG.sub('', txt)[:90]}\n")
    with open(mp, "w", encoding="utf-8", newline="\n") as f:
        f.write("old_id\tnew_ids\n")
        m = collections.OrderedDict()
        for s in segs:
            if s.verbatim:
                continue
            for o in s.olds:
                if o:
                    m.setdefault(o, [])
                    if s.new not in m[o]:
                        m[o].append(s.new)
        for o, ns in m.items():
            f.write(f"{o}\t{','.join(ns)}\n")
    kinds = collections.Counter(s.kind for s in segs if not s.verbatim)
    sizes = collections.Counter(len(s.lines) for s in segs if s.kind == "stanza")
    flags = collections.Counter(fl for s in segs for fl in s.flags)
    ok = stream(a.input) == stream(out)
    print(f"wrote {out}\n      {rep}\n      {mp}")
    print(f"segments: {dict(kinds)}  stanza sizes: {dict(sorted(sizes.items()))}")
    print(f"flags: {dict(flags)}")
    print(f"no-loss check: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 2


STRAY_ID = re.compile(r"[ \t]*(?<![#\w])\^([0-9][\w-]*)(?=\s|$)")


def cmd_renumber(a):
    """Keep every segment as it stands; give the blocks of each chapter 1, 2, 3 … again."""
    with open(a.input, encoding="utf-8", newline="") as f:
        raw = f.read()
    eol = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.replace("\r\n", "\n").split("\n")
    start = 0
    if lines and lines[0] == "---" and "---" in lines[1:]:
        start = lines.index("---", 1) + 1
    blocks, cur = [], []
    for k in range(start, len(lines) + 1):
        if k < len(lines) and lines[k].strip():
            # a heading is a block of its own even when no blank line follows it
            if cur and (lines[k].startswith("#") or lines[cur[0]].startswith("#")):
                blocks.append(cur)
                cur = []
            cur.append(k)
        elif cur:
            blocks.append(cur)
            cur = []
    ids = [STRAY_ID.findall("\n".join(lines[k] for k in b)) for b in blocks]
    content = []
    for b, found in zip(blocks, ids):
        txt = "\n".join(lines[k] for k in b)
        content.append(not txt.startswith("#") and not all(EMBED_LINE.match(lines[k]) for k in b)
                       and bool(found or TIB.search(txt)))
    used = [i for i, c in zip(ids, content) if c and i]
    # how many numbers stand before the last one in this file's IDs (1 in ^2-5): deeper
    # sub-headings (^2-1-0) do not start the count again
    depth = collections.Counter(x.count("-") for i in used for x in i).most_common(1)[0][0] if used else 1
    single = bool(used) and all("-" not in x for i in used for x in i)
    chapter, governed, counters = None, False, collections.Counter()
    mapping, no_id, warn, new_ids = collections.OrderedDict(), [], [], []
    for n, (b, found, is_content) in enumerate(zip(blocks, ids, content)):
        if not is_content:
            new_ids.append(None)
            if lines[b[0]].startswith("#"):
                if found and found[-1].endswith("-0"):
                    chapter, governed = "-".join(found[-1][:-2].split("-")[:max(1, depth)]), True
                elif not lines[b[0]].startswith("# "):
                    warn.append(f"heading without a ^N-0 ID, so it starts no chapter: {lines[b[0]][:60]}")
            continue
        own = [x.rsplit("-", 1)[0] for x in found if "-" in x]
        if not governed:
            if own:
                chapter = own[-1]
            elif chapter is None:      # the first block lost its ID: take the next one's chapter
                chapter = next((x.rsplit("-", 1)[0] for i, c in zip(ids[n:], content[n:]) if c
                                for x in i if "-" in x), "1")
        counters[chapter] += 1
        new = str(sum(counters.values())) if single else f"{chapter}-{counters[chapter]}"
        new_ids.append(new)
        for x in found:
            mapping.setdefault(x, []).append(new)
        if not found:
            no_id.append(new)
        for k in b:
            lines[k] = STRAY_ID.sub("", lines[k]).rstrip()
        lines[b[-1]] += f" ^{new}"
    stem = os.path.splitext(os.path.basename(a.input))[0]
    pat = own_ref(stem)
    for k in range(start, len(lines)):
        lines[k] = pat.sub(lambda m: f"{m.group(1)}^{mapping.get(m.group(2), [m.group(2)])[0]}", lines[k])
    text = eol.join(lines)
    before = "".join(TIB.findall(raw))
    if before != "".join(TIB.findall(text)):
        print("FAIL  the Tibetan text would change; nothing was written")
        return 2
    out = a.input if a.in_place else a.out
    with open(out, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    moved = [(o, n) for o, n in mapping.items() if n != [o]]
    if a.map:
        with open(a.map, "w", encoding="utf-8", newline="\n") as f:
            f.write("old_id\tnew_ids\n")
            for o, n in mapping.items():
                f.write(f"{o}\t{','.join(n)}\n")
    print(f"wrote {out}")
    print(f"segments: {sum(1 for x in new_ids if x)} in chapters {dict(counters)}; IDs changed: {len(moved)}")
    for o, n in moved[:200]:
        print(f"  ^{o} -> {', '.join('^' + x for x in n)}")
    if no_id:
        print(f"blocks that had no ID (split or added by hand; an old ID may belong here too): {', '.join('^' + x for x in no_id)}")
    for w in warn:
        print("WARNING  " + w)
    print("no-loss check: PASS")
    return 0


def cmd_verify(a):
    s1, s2 = stream(a.input), stream(a.output)
    done = 0
    if a.changes:
        # approved changes, one a line: source text <TAB> output text [<TAB> times it occurs]
        squeeze = lambda t: "".join(TIB.findall(TAG.sub("", t).replace("༌", "་")))
        with open(a.changes, encoding="utf-8-sig") as f:
            for ln in f:
                if not ln.strip() or ln.startswith("#"):
                    continue
                c = ln.rstrip("\r\n").split("\t")
                old, new = squeeze(c[0]), squeeze(c[1]) if len(c) > 1 else ""
                times = int(c[2]) if len(c) > 2 and c[2].strip().isdigit() else 1
                if not old or s1.count(old) != times:
                    print(f"FAIL  this change should match the source {times} time(s), found {s1.count(old) if old else 0}: {c[0]}")
                    return 1
                s1 = s1.replace(old, new)
                done += times
    if s1 == s2:
        print(f"PASS  {len(s2)} Tibetan characters identical" + (f", apart from {done} approved change(s)" if a.changes else ""))
        return 0
    k = next((i for i in range(min(len(s1), len(s2))) if s1[i] != s2[i]), min(len(s1), len(s2)))
    print(f"FAIL  first difference at char {k}\n  in : …{s1[max(0,k-40):k+40]}\n  out: …{s2[max(0,k-40):k+40]}")
    return 1


def cmd_eval(a):
    """Gold: blocks of verse lines. Flatten, re-segment verse runs, compare boundaries."""
    fm, units = parse(a.input, verse_by=a.verse_by)
    freq, grams = line_stats(units)
    tp = fp = fn = 0
    exact = total = 0
    i, n = 0, len(units)
    sizes_gold, sizes_pred = collections.Counter(), collections.Counter()
    while i < n:
        if units[i].kind != "verse":
            i += 1
            continue
        j = i
        while j < n and units[j].kind == "verse":
            j += 1
            if units[j - 1].force_break:
                break
        run = units[i:j]
        gold = set(k for k in range(1, len(run)) if run[k].block != run[k - 1].block)
        sizes = group_verse(run, freq, grams)
        pred, acc = set(), 0
        for s in sizes[:-1]:
            acc += s
            pred.add(acc)
        tp += len(gold & pred)
        fp += len(pred - gold)
        fn += len(gold - pred)
        gb = [0] + sorted(gold) + [len(run)]
        pb = [0] + sorted(pred) + [len(run)]
        gs = set(zip(gb, gb[1:]))
        ps = set(zip(pb, pb[1:]))
        exact += len(gs & ps)
        total += len(gs)
        for x, y in gs:
            sizes_gold[y - x] += 1
        for x, y in ps:
            sizes_pred[y - x] += 1
        i = max(j, i + 1)
    p = tp / max(1, tp + fp)
    r = tp / max(1, tp + fn)
    print(f"boundary precision {p:.3f}  recall {r:.3f}  F1 {2*p*r/max(1e-9,p+r):.3f}")
    print(f"stanzas reproduced exactly: {exact}/{total} ({exact/max(1,total):.1%})")
    print(f"gold sizes {dict(sorted(sizes_gold.items()))}\npred sizes {dict(sorted(sizes_pred.items()))}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("segment")
    s.add_argument("input")
    s.add_argument("--out")
    s.add_argument("--report")
    s.add_argument("--map")
    s.add_argument("--target", type=int, default=35)
    s.add_argument("--min", type=int, default=30)
    s.add_argument("--max", type=int, default=40)
    s.add_argument("--auto-small", action="store_true")
    s.add_argument("--verse-by", choices=("shad", "meter"), default="shad",
                   help="shad: ། ། is verse, one ། is prose (default); meter: by syllable count")
    s.add_argument("--prose", choices=("line", "sense", "breath"), default="line",
                   help="line: one line, up to 65 syllables (default); sense: whole clauses, 25-70; "
                        "breath: 30-40 syllables, hard limit")
    s.add_argument("--stanzas-from", metavar="REVIEWED.md",
                   help="divide the stanzas as in this reviewed copy of the same text; only prose and small print are redone")
    s.add_argument("--transliteration", metavar="PHON.md",
                   help="the transliteration with the same block IDs: a closing title that has one is recited, not small")
    s.add_argument("--regroup", action="store_true",
                   help="segment again although the source is already grouped in stanzas")
    s.add_argument("--keep-shads", action="store_true",
                   help="leave a closed །། at the end of a stanza line as it is")
    r = sub.add_parser("renumber")
    r.add_argument("input")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--out")
    g.add_argument("--in-place", action="store_true")
    r.add_argument("--map")
    l = sub.add_parser("align")
    l.add_argument("input")
    l.add_argument("segmented")
    l.add_argument("other")
    l.add_argument("--out", required=True)
    l.add_argument("--cuts", help="TSV: source block ID, the words a later part starts with (one row per cut, in order; - = no text)")
    l.add_argument("--link", help="path for the ![[…]] links (default: the segmented file)")
    v = sub.add_parser("verify")
    v.add_argument("input")
    v.add_argument("output")
    v.add_argument("--changes", help="TSV of approved corrections: source text, output text, times")
    e = sub.add_parser("eval")
    e.add_argument("input")
    e.add_argument("--verse-by", choices=("shad", "meter"), default="shad")
    a = ap.parse_args()
    return {"segment": cmd_segment, "renumber": cmd_renumber, "align": cmd_align, "verify": cmd_verify, "eval": cmd_eval}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
