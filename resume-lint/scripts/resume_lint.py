#!/usr/bin/env python3
"""resume-lint: does each PDF's text layer say exactly what the source text says?

Every PDF is read by several text extractors, the kinds of libraries resume
parsers are built on, and each one's word stream is compared with the source's
text. Each dated source line (a job's title, place and dates) must also stay on one line. Also checked: zero-width and junk characters, embedded fonts
with Unicode maps, page count, keywords, tagging, and the layout
checker (one-word last lines, split lists).

Usage:
  resume-lint resume.pdf [--source doc.txt] [--pages 2] [--keywords keywords.txt] \
              [--label Fullstack] [--json [out.json]] [--html [out.html]]
Without --source, the parsers are compared with each other: each must read the same words
as the rest, and the source-only checks (job lines, split lists) are skipped.
A PDF is a path, or `kind:path`. `plain:` marks a baseline (e.g. the Google Docs export):
reported, but it doesn't affect the exit code. Any other kind is a candidate; a bare path
is `designed`. Exit 0 if every candidate passes, 1 if any fails, 2 on a usage error.
"""
import argparse, datetime, difflib, json, logging, re, subprocess, sys
from pathlib import Path

import traps

HERE = Path(__file__).resolve().parent
CHECKER = HERE / "check_layout.py"
JUNK = re.compile(r"[​-‍﻿⁠-�]|\(cid:\d+\)")
__version__ = "0.1.0"
DEFAULT_KIND = "designed"


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def ex_poppler_raw(pdf):
    return sh("pdftotext", "-raw", pdf, "-")


def ex_poppler(pdf):
    return sh("pdftotext", pdf, "-")


def ex_pdfminer(pdf):
    logging.getLogger("pdfminer").setLevel(logging.ERROR)  # Chrome color-pattern noise
    from pdfminer.high_level import extract_text
    return extract_text(pdf)


def ex_pypdf(pdf):
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(pdf).pages)


def ex_pdfjs(pdf):
    return sh("node", str(HERE / "pdfjs_text.mjs"), pdf)


EXTRACTORS = [
    ("Poppler · file order", "pdftotext -raw: the order text is stored in the file", ex_poppler_raw),
    ("Poppler · reading order", "pdftotext default: column-aware reading order", ex_poppler),
    ("pdfminer.six", "Python extractor behind many open-source resume parsers", ex_pdfminer),
    ("pypdf", "Pure-Python PDF library, common in ATS import scripts", ex_pypdf),
    ("pdf.js", "Mozilla's reader, used by browser-based upload previews and parsers", ex_pdfjs),
]


def tokens(text):
    out = []
    for t in text.split():
        t = t.strip(".,;:·|●*•()–—\"'")
        if t and re.search(r"\w", t):
            out.append(t)
    return out


DATE = re.compile(r"\b(19|20)\d{2}\b")
BULLET = re.compile(r"^\s*[*\-•●]\s+")  # "* ", "- ", "• " or "● " starts a bullet
JOB_LINE_MAX = 16  # tokens; a longer dated line is prose (a summary), which may wrap


def is_bullet(line):
    return bool(BULLET.match(line))


def dated_lines(ref_text):
    """Short non-bullet source lines that carry a year: job lines like "Title · Place · Dates".
    Longer lines are prose, which wraps in any PDF, so they aren't held to one line."""
    return [l.strip() for l in ref_text.splitlines()
            if l.strip() and not is_bullet(l) and DATE.search(l) and len(tokens(l)) <= JOB_LINE_MAX]


def lines_intact(text, ref_lines):
    """How many dated source lines a parser keeps on one line. Parsers tie dates to a job
    by line; a date that drifts to its own line can be credited to the wrong job."""
    got = [tokens(l) for l in text.splitlines()]
    ok, broken = 0, []
    for line in ref_lines:
        want = tokens(line)
        n = len(want)
        if any(want == g[i:i + n] for g in got for i in range(len(g) - n + 1)):
            ok += 1
        else:
            broken.append(line[:70])
    return ok, broken


def keywords_missing(flat, keywords):
    """Keywords not found as whole words, case ignored as ATS keyword matching does."""
    return [k for k in keywords if not re.search(r"(?<![\w.])" + re.escape(k) + r"(?!\w)", flat, re.I)]


def compare(ref, got):
    if got == ref:
        return "exact", []
    if [t.lower() for t in got] == [t.lower() for t in ref]:
        return "case", []
    diffs = []
    sm = difflib.SequenceMatcher(a=ref, b=got, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            diffs.append({"op": tag, "doc": " ".join(ref[i1:i2])[:90], "pdf": " ".join(got[j1:j2])[:90]})
    return "differs", diffs


def agreement(a, b):
    """Percent of words two parsers read in the same order (case ignored). 100 only when
    they read the same words; anything short of that rounds down to at most 99."""
    a, b = [t.lower() for t in a], [t.lower() for t in b]
    if a == b:
        return 100
    if not a or not b:
        return 0
    same = sum(m.size for m in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_matching_blocks())
    return min(99, int(200 * same / (len(a) + len(b))))


def consensus(streams):
    """With no source text, the reference is the word stream more than half the parsers read
    (case ignored). Returns (tokens, names of the parsers that read it), or (None, []) when no
    reading has a majority, in which case no parser can pass."""
    groups = {}
    for name, toks in streams:
        groups.setdefault(tuple(t.lower() for t in toks), []).append((name, toks))
    best = max(groups.values(), key=len) if groups else []
    if 2 * len(best) <= len(streams):
        return None, []
    return best[0][1], [n for n, _ in best]


def check_pdf(pdf, ref_tokens, ref_text, keywords=(), pages=None):
    """Every check on one PDF. `pages` is the required page count (None accepts any).
    With ref_tokens None (no source text) the parsers are compared with each other: each is
    held to the consensus, and checks that need the source (job lines, split lists) are skipped."""
    r = {"file": str(pdf), "extractors": []}
    dated = dated_lines(ref_text) if ref_text else []
    texts = []
    for name, desc, fn in EXTRACTORS:
        try:
            texts.append((name, desc, fn(pdf), None))
        except Exception as e:  # an extractor crashing is itself a finding
            texts.append((name, desc, None, str(e)[:200]))
    read = [(n, tokens(t)) for n, _, t, err in texts if err is None]
    if ref_tokens is None:
        ref_tokens, agreed = consensus(read)
        r["consensus"] = {"parsers": agreed, "words": len(ref_tokens) if ref_tokens is not None else None}
        r["agreement"] = {"parsers": [n for n, _ in read],
                          "percent": [[agreement(a, b) for _, b in read] for _, a in read]}
    for name, desc, text, err in texts:
        if err is not None:
            r["extractors"].append({"name": name, "desc": desc, "status": "error", "error": err,
                                    "junk": [], "keywords_missing": []})
            continue
        status, diffs = compare(ref_tokens, tokens(text)) if ref_tokens is not None else ("no-consensus", [])
        junk = sorted({f"U+{ord(c):04X}" if len(c) == 1 else c for c in JUNK.findall(text)})
        flat = " ".join(text.split())  # a keyword may wrap across lines
        missing = keywords_missing(flat, keywords)
        intact, broken = lines_intact(text, dated)
        r["extractors"].append({"name": name, "desc": desc, "status": status, "diffs": diffs[:12],
                                "lines_total": len(dated), "lines_intact": intact, "lines_broken": broken,
                                "diff_count": len(diffs), "junk": junk, "keywords_missing": missing,
                                "words": len(tokens(text))})
    fonts = sh("pdffonts", pdf).splitlines()[2:]
    r["fonts"] = [{"name": re.sub(r"^[A-Z]{6}\+", "", f.split()[0]),
                   "ok": f.split()[-5:-2] == ["yes", "yes", "yes"]} for f in fonts]
    info = sh("pdfinfo", pdf)
    r["pages"] = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    import pikepdf
    with pikepdf.open(pdf) as doc:  # clickable links: URI annotations on any page
        r["links"] = sorted({str(an.A.URI) for pg in doc.pages for an in pg.get("/Annots", [])
                             if an.get("/Subtype") == "/Link" and "/A" in an and "/URI" in an.A})
    tagged = re.search(r"Tagged:\s+(\w+)", info)
    r["tagged"] = bool(tagged) and tagged.group(1) == "yes"
    title = re.search(r"Title:\s+(.*)", info)
    r["title"] = title.group(1).strip() if title else ""
    lay = subprocess.run([sys.executable, str(CHECKER), "--pages", str(pages or r["pages"]), pdf], capture_output=True, text=True)
    if lay.returncode not in (0, 1) or not lay.stdout.strip():  # a crashed check is a failure, not a pass
        r["layout"] = [f"LAYOUT CHECK FAILED: {(lay.stderr.strip().splitlines() or ['no output'])[-1][:200]}"]
    else:
        r["layout"] = [l.strip() for l in lay.stdout.splitlines()[1:] if l.strip()]
    if read and not any(toks for _, toks in read):  # a scan or outlined text: nothing for a parser to read
        r["layout"].insert(0, "NO TEXT: no parser read any words")
    if ref_text:  # split lists are found from the source's bullets
        r["layout"] += [i for i in split_lists(pdf, r["pages"], ref_text) if not any("LIST SPLIT" in l for l in r["layout"])]
    r["traps"] = traps.check(traps.Context(
        pdf=str(pdf), ref=ref_tokens, ref_text=ref_text, readings=dict(read), tokens=tokens,
        texts={n: t for n, _, t, err in texts if err is None}, result=r,
        status={e["name"]: e["status"] for e in r["extractors"]}))
    return r


def page_texts(pdf, pages):
    return [" ".join(tokens(sh("pdftotext", "-raw", "-f", str(n), "-l", str(n), pdf, "-"))).lower()
            for n in range(1, pages + 1)]


def split_lists(pdf, pages, ref_text):
    """Bullet lists that run across a page break, found from the Doc's text, so it works
    whether the PDF draws bullets as glyphs or graphics. Each bullet is located by the
    page that holds its first eight words."""
    groups, cur = [], []
    for line in ref_text.splitlines():
        if is_bullet(line):
            cur.append(BULLET.sub("", line))
        elif line.strip():
            if cur:
                groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    texts, issues = page_texts(pdf, pages), []
    for g in groups:
        where = []
        for b in g:
            key = " ".join(tokens(b)[:8]).lower()
            where.append(next((i + 1 for i, t in enumerate(texts) if key in t), None))
        found = [w for w in where if w]
        if len(set(found)) > 1:
            moved = sum(1 for w in found if w != found[0])
            issues.append(f'LIST SPLIT p{found[0]}→p{found[-1]}: {moved} of {len(g)} bullet(s) carried over '
                          f'(list starting "{g[0][:50]}…")')
    return issues


def passed(r, pages=None):
    ex_ok = all(e["status"] in ("exact", "case") and not e["junk"] and not e["keywords_missing"]
                and not e.get("lines_broken")
                for e in r["extractors"])
    traps_ok = not any(t["status"] == "found" for t in r.get("traps", []))
    return ex_ok and traps_ok and pages in (None, r["pages"]) and all(f["ok"] for f in r["fonts"]) and not r["layout"]


def parse_spec(spec):
    """`kind:path` or a bare path (a `designed` candidate). An existing file always wins, and a
    one-letter prefix is a Windows drive, so `C:\\cv.pdf` and an existing `cv:final.pdf` are paths.
    A kind is any word before the first colon: `plain`, `Designed`, `v2`, `tailored-acme`."""
    m = re.match(r"([^:/\\]{2,}):(.+)", spec)
    if m and not Path(spec).exists():
        return m.group(1), m.group(2)
    return DEFAULT_KIND, spec


def load_keywords(path):
    """Keywords from a file, one per line, `#` for comments. No file means no keyword check."""
    if not path:
        return []
    return [l.strip() for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


def lint(specs, ref_text, ref_name="", label="", pages=None, keywords=()):
    """Check each `kind:path` spec against the source text (or, with ref_text None, the parsers
    against each other) and return the report dict (the JSON that --json writes and report.py renders)."""
    ref_tokens = tokens(ref_text) if ref_text is not None else None
    report = {"tool": "resume-lint", "version": __version__, "mode": "source" if ref_text is not None else "parsers", "pages_required": pages, "keywords_total": len(keywords),
              "generated": datetime.datetime.now().isoformat(timespec="minutes"),
              "label": label, "ref": ref_name, "ref_words": len(ref_tokens) if ref_tokens is not None else None, "pdfs": []}
    for spec in specs:
        kind, path = parse_spec(spec)
        r = check_pdf(path, ref_tokens, ref_text, keywords, pages)
        r["kind"], r["passed"], r["pages_required"] = kind, passed(r, pages), pages
        report["pdfs"].append(r)
    return report


def failed(report):
    """Candidates (any kind but `plain`) that didn't pass."""
    return [p for p in report["pdfs"] if p["kind"] != "plain" and not p["passed"]]


def print_summary(report, out=None):
    out = out or sys.stdout
    for r in report["pdfs"]:
        print(f"== {r['file']} ({r['kind']}): {'PASS' if r['passed'] else 'FAIL'}", file=out)
        for e in r["extractors"]:
            extra = "" if e["status"] in ("exact", "case") else f"  {e.get('diff_count', '')} diffs"
            extra += f"  junk {e['junk']}" if e.get("junk") else ""
            extra += f"  missing {e['keywords_missing']}" if e.get("keywords_missing") else ""
            extra += f"  dated lines {e['lines_intact']}/{e['lines_total']}" if e.get("lines_broken") else ""
            print(f"   {e['name']:<26} {e['status']}{extra}", file=out)
        if "agreement" in r:
            ag, names = r["agreement"]["percent"], r["agreement"]["parsers"]
            low = [f"{names[i]} / {names[j]} {ag[i][j]}%" for i in range(len(names))
                   for j in range(i + 1, len(names)) if ag[i][j] < 100]
            print("   parsers disagree: " + ", ".join(low) if low else "   all parsers read the same words", file=out)
        found = [t for t in r.get("traps", []) if t["status"] == "found"]
        for t in found:
            print(f"   trap: {t['name']} ({t['cause']}): {'; '.join(t['evidence'])}", file=out)
        print(f"   pages {r['pages']}, fonts ok {all(f['ok'] for f in r['fonts'])}, "
              f"tagged {r['tagged']}, layout {r['layout'] or 'clean'}", file=out)


def build_parser(prog="resume-lint"):
    ap = argparse.ArgumentParser(prog=prog, description="Check that resume PDFs read as their source text in "
                                 "the text extractors resume parsers are built on.")
    ap.add_argument("pdfs", nargs="+", metavar="PDF", help="a PDF path, or kind:path (plain: is a baseline that never fails the run)")
    ap.add_argument("--source", metavar="TXT", help="plain text the PDFs should say (never the PDF's own text). "
                    "Without it the parsers are compared with each other, and job-line and split-list checks are skipped")
    ap.add_argument("--pages", type=int, metavar="N", help="required page count (default: any)")
    ap.add_argument("--keywords", metavar="FILE", help="keyword file (default: keywords.txt next to this script, if it exists)")
    ap.add_argument("--label", default="", help="section heading in the report (default: the PDF's name)")
    ap.add_argument("--json", nargs="?", const="resume-lint.json", metavar="PATH", help="write the results as JSON (default path: %(const)s)")
    ap.add_argument("--html", nargs="?", const="resume-lint.html", metavar="PATH", help="write a self-contained HTML report (default path: %(const)s)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return ap


def check_args(ap, a):
    """Refuse (exit 2) a missing input, or an output path that would overwrite an input.
    `--json a.pdf b.pdf` reads a.pdf as the JSON path, so outputs must end in .json / .html."""
    inputs = ([a.source] if a.source else []) + [parse_spec(s)[1] for s in a.pdfs]
    for p in inputs:
        if not Path(p).is_file():
            ap.error(f"no such file: {p}")
    resolved = {Path(p).resolve() for p in inputs}
    for flag, path, ext in (("--json", a.json, ".json"), ("--html", a.html, ".html")):
        if path is None:
            continue
        if not path.lower().endswith(ext):
            ap.error(f"{flag} path must end in {ext} (got {path}); put PDFs before {flag}, or give it a path")
        if Path(path).resolve() in resolved:
            ap.error(f"{flag} would overwrite an input: {path}")


def main(argv=None, prog="resume-lint"):
    ap = build_parser(prog)
    a = ap.parse_args(argv)
    check_args(ap, a)
    kw_file = a.keywords or (HERE / "keywords.txt" if (HERE / "keywords.txt").exists() else None)
    ref_text = Path(a.source).read_text(encoding="utf-8-sig") if a.source else None
    report = lint(a.pdfs, ref_text, ref_name=a.source or "",
                  label=a.label, pages=a.pages, keywords=load_keywords(kw_file))
    print_summary(report)
    if a.json:
        Path(a.json).write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(f"wrote {a.json}")
    if a.html:
        import report as html_report
        html_report.write([report], a.html)
        print(f"wrote {a.html}")
    return 1 if failed(report) else 0


if __name__ == "__main__":
    sys.exit(main())
