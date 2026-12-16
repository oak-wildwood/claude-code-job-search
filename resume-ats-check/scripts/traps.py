"""Known traps: named checks for the ways real resume builds have broken a parser's reading.

Each trap has an id, a name, the usual cause, and a detector that returns evidence (a list of
short strings: empty means clear) or None when it can't run (it needs the source text, or the
parsers share no reading to compare with). A trap found fails the PDF. Every trap has a fixture
in ../fixtures/<id>.pdf built from the invented resume by make_fixtures.py.

The detectors read what resume_lint.check_pdf already gathered (see Context); only
blurry-decoration reads the PDF again (pdfimages). No UI or report code here.
"""
from __future__ import annotations

import difflib, re, subprocess, unicodedata
from dataclasses import dataclass, field

ZERO_WIDTH = {"U+200B", "U+200C", "U+200D", "U+2060", "U+FEFF"}
FILE_ORDER, READING_ORDER = "Poppler · file order", ("Poppler · reading order", "pdfminer.six")
MIN_PPI = 150  # below this a raster image prints visibly soft
VANISHED_SHARE = 0.3  # spaces lost after this share of the words: the whole text runs together


@dataclass
class Context:
    pdf: str
    ref: list | None  # reference tokens: the source text's, or the parsers' consensus; None if neither
    ref_text: str | None  # the source text, None in no-source mode
    readings: dict  # parser name -> tokens, for parsers that didn't crash
    texts: dict  # parser name -> raw text
    result: dict  # check_pdf's result so far: extractors, layout
    tokens: object = None  # resume_lint.tokens, passed in to avoid a circular import
    status: dict = field(default_factory=dict)  # parser name -> "exact" | "case" | "differs" | ...


def low(ts):
    return [t.lower() for t in ts]


def alnum(ts):
    return re.sub(r"[\W_]+", "", "".join(ts)).lower()


def regions(ref, got):
    """Spans where a parser's tokens differ from the reference: (ref tokens, parser tokens)."""
    sm = difflib.SequenceMatcher(a=low(ref), b=low(got), autojunk=False)
    return [(ref[i1:i2], got[j1:j2]) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


def respaced(ref, got):
    """Regions with the same letters but different word breaks: [(kind, ref words, parser words)],
    kind "merged" (spaces lost) or "hyphen" (a hyphenated word broken or joined)."""
    out = []
    for a, b in regions(ref, got):
        if not a or not b or alnum(a) != alnum(b):
            continue
        hyphens = sum("-" in t for t in a + b)
        if hyphens and abs(len(a) - len(b)) <= hyphens:  # "well-tested" read as "well- tested" or "welltested"
            out.append(("hyphen", a, b))
        elif len(b) < len(a):
            out.append(("merged", a, b))
    return out


def ok(ctx, name):
    return ctx.status.get(name) in ("exact", "case")


def reordered(ctx, name):
    """The parser read the reference's words, but not in the reference's order."""
    got = ctx.readings.get(name)
    return got is not None and not ok(ctx, name) and sorted(low(got)) == sorted(low(ctx.ref))


def show(words, n=8):
    s = " ".join(words)
    return s if len(words) <= n else " ".join(words[:n]) + " …"


# Detectors: ctx -> list of evidence strings, or None when the trap can't be checked.

def zero_width(ctx):
    return [f"{e['name']}: {', '.join(sorted(ZERO_WIDTH & set(e['junk'])))}"
            for e in ctx.result["extractors"] if ZERO_WIDTH & set(e.get("junk", []))]


# Order traps need the source: without it the majority may be the scrambled reading.
def scrambled_file_order(ctx):
    if ctx.ref_text is None or FILE_ORDER not in ctx.readings:
        return None
    if reordered(ctx, FILE_ORDER) and any(ok(ctx, n) for n in READING_ORDER):
        return [f"{FILE_ORDER} reads the words out of order; reading-order parsers read them right"]
    return []


def fake_columns(ctx):
    if ctx.ref_text is None or FILE_ORDER not in ctx.readings:
        return None
    if not ok(ctx, FILE_ORDER):
        return []
    return [f"{n} reads side-by-side items as columns" for n in READING_ORDER if reordered(ctx, n)]


def _merges(ctx):
    """Per parser: (words that lost the space after them, examples)."""
    out = {}
    for name, got in ctx.readings.items():
        lost, ex = 0, []
        for kind, a, b in respaced(ctx.ref, got):
            if kind == "merged":
                lost += len(a) - len(b)
                ex.append(" ".join(b))
        if lost:
            out[name] = (lost, ex)
    return out


def missing_spaces(ctx):
    if ctx.ref is None:
        return None
    return [f"{n}: {lost} space(s) lost, e.g. \"{show(ex[0].split(), 3)[:40]}\"" for n, (lost, ex) in _merges(ctx).items()
            if lost < VANISHED_SHARE * len(ctx.ref)]


def vanished_spaces(ctx):
    if ctx.ref is None:
        return None
    return [f"{n}: spaces lost after {lost} of {len(ctx.ref)} words" for n, (lost, ex) in _merges(ctx).items()
            if lost >= VANISHED_SHARE * len(ctx.ref)]


LINE_MARKER = re.compile(r"^\s*[^\w\s]\s+", re.M)  # "● ", "▪ ", "* ": a bullet, often drawn as a graphic


def symbols(text):
    """Counts of non-ASCII symbols (arrows, stars, check marks) in a text, leaving out a marker
    that starts a line: bullets are usually drawn, not typed, so no parser reads them back."""
    counts = {}
    for c in LINE_MARKER.sub("", text or ""):
        if ord(c) > 127 and unicodedata.category(c).startswith("S"):
            counts[c] = counts.get(c, 0) + 1
    return counts


def dropped_symbols(ctx):
    if ctx.ref_text is not None:
        want = symbols(ctx.ref_text)
    else:  # no source: a symbol some parser reads that another doesn't
        per = [symbols(t) for t in ctx.texts.values()]
        want = {c: max(p.get(c, 0) for p in per) for p in per for c in p}
    out = []
    for name, text in ctx.texts.items():
        got = symbols(text)
        lost = [f"{c} (U+{ord(c):04X})" for c, n in want.items() if got.get(c, 0) < n]
        if lost:
            out.append(f"{name} drops {', '.join(lost)}")
    return out


def split_hyphenated(ctx):
    if ctx.ref is None:
        return None
    out = []
    for name, got in ctx.readings.items():
        ex = [f"\"{' '.join(a)}\" read as \"{' '.join(b)}\"" for kind, a, b in respaced(ctx.ref, got) if kind == "hyphen"]
        if ex:
            out.append(f"{name}: {ex[0]}" + (f" (+{len(ex) - 1} more)" if len(ex) > 1 else ""))
    return out


def dates_split(ctx):
    """Job lines a parser broke, leaving out lines it broke only by losing spaces (that's a
    spacing trap, not a date column)."""
    if ctx.ref_text is None:
        return None
    out = []
    for e in ctx.result["extractors"]:
        got = ctx.readings.get(e["name"])
        merged = {t.lower() for kind, a, _ in respaced(ctx.ref, got) if kind == "merged" for t in a} if got and ctx.ref else set()
        broken = [l for l in e.get("lines_broken", []) if not merged & set(low(ctx.tokens(l)))]
        if broken:
            out.append(f"{e['name']}: {len(broken)} job line(s) broken, e.g. \"{broken[0][:50]}\"")
    return out


def list_split(ctx):
    found = [l for l in ctx.result["layout"] if l.startswith(("LIST SPLIT", "BULLET BROKEN"))]
    if found or ctx.ref_text is not None:
        return found
    return None  # without the source, a list drawn with graphic bullets can't be traced


def blurry_decoration(ctx):
    out = subprocess.run(["pdfimages", "-list", ctx.pdf], capture_output=True, text=True, check=True).stdout
    found = []
    for line in out.splitlines()[2:]:
        f = line.split()
        if len(f) >= 14 and f[2] == "image":
            ppi = min(int(f[12]), int(f[13]))
            if ppi < MIN_PPI and min(int(f[3]), int(f[4])) > 2:  # a 1-2 px rule or strip prints sharp
                found.append(f"p{f[0]}: {f[3]}×{f[4]} px image printed at {ppi} ppi")
    return found


def one_word_last_lines(ctx):
    """From the layout check, plus, with the source, any prose paragraph whose last word sits
    alone on a parser's line after the line with the word before it (bullets drawn as graphics
    hide paragraph ends from the layout check)."""
    found = [l for l in ctx.result["layout"] if l.startswith("SHORT LAST LINE")]
    text = ctx.texts.get("Poppler · reading order")
    if ctx.ref_text is None or text is None:
        return found or None  # graphic bullets hide paragraph ends from the layout check
    lines = [low(ctx.tokens(l)) for l in text.splitlines()]
    lines = [l for l in lines if l]
    for para in ctx.ref_text.splitlines():
        t = low(ctx.tokens(para))
        if len(t) < 4 or not para.rstrip().endswith((".", "!", "?")):  # prose only, not a skills list
            continue
        for i in range(1, len(lines)):
            if lines[i] == [t[-1]] and lines[i - 1][-1:] == [t[-2]] and set(lines[i - 1]) <= set(t):
                hit = f"\"{t[-1]}\" alone (paragraph: \"{show(ctx.tokens(para), 6)}\")"
                if not any(t[-1] in f for f in found):
                    found.append(hit)
                break
    return found


TRAPS = [
    ("zero-width-spaces", "Zero-width spaces", "Google Docs export, U+200B after bullets", zero_width),
    ("scrambled-file-order", "Scrambled file order", "positioned text boxes (position: relative or absolute)", scrambled_file_order),
    ("missing-spaces", "Missing spaces", "narrow word gaps", missing_spaces),
    ("fake-columns", "Fake columns", "chips or an aligned label column read as columns", fake_columns),
    ("dropped-symbols", "Dropped symbols", "\"→\" and other symbols in a fallback font or drawn as graphics", dropped_symbols),
    ("vanished-spaces", "Vanished spaces", "a variable font in Chrome", vanished_spaces),
    ("split-hyphenated-words", "Split hyphenated words", "a line break at a hyphen", split_hyphenated),
    ("dates-split-from-title", "Dates split from job title", "a right-aligned or offset date column", dates_split),
    ("list-split-across-pages", "List split across pages", "a page break inside a bullet group", list_split),
    ("blurry-decoration", "Blurry decoration", "small images or rasterized effects printed below 150 ppi", blurry_decoration),
    ("one-word-last-lines", "One-word last lines", "a paragraph wrapping its last word alone", one_word_last_lines),
]


def check(ctx):
    """Run every trap: [{"id", "name", "cause", "status": "clear" | "found" | "skipped", "evidence"}]."""
    out = []
    for tid, name, cause, fn in TRAPS:
        try:
            ev = fn(ctx)
        except Exception as e:  # a crashed detector is reported, not passed
            ev = [f"check failed: {str(e)[:120]}"]
        status = "skipped" if ev is None else "found" if ev else "clear"
        out.append({"id": tid, "name": name, "cause": cause, "status": status, "evidence": (ev or [])[:5]})
    return out
