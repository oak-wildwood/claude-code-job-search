#!/usr/bin/env python3
"""Layout check for resume PDFs.

Usage: check_layout.py [--pages N] [--max-words N] PDF [PDF ...]

For each PDF, reports:
  - page count (FAIL if it isn't --pages, default 2)
  - short last lines: a paragraph of 2+ lines whose last line has
    <= --max-words words (default 1, e.g. a bullet ending on "skill.";
    use 2 for a stricter pass that also flags "trace volume.")
  - lists split across a page break: a page that starts with a bullet
    while the previous page ended inside a bullet list (e.g. one
    bullet carried onto page 2), or a bullet broken mid-paragraph.
Exit code 0 if clean, 1 if anything was flagged. Needs poppler (pdftotext).
"""
import argparse, re, subprocess, sys
import xml.etree.ElementTree as ET

NS = "{http://www.w3.org/1999/xhtml}"
BULLETS = ("●", "•", "○", "■")
PARA_GAP = 4.0  # points of vertical gap that start a new paragraph


def clean(s):
    return (s or "").replace("​", "").strip()


def pages_of(pdf):
    xml = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"],
                         capture_output=True, text=True, check=True).stdout
    root = ET.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", xml))
    pages = []
    for page in root.iter(NS + "page"):
        paras = []  # each: {"bullet": bool, "lines": [str]}
        for block in page.iter(NS + "block"):
            prev_bottom = None
            for line in block.iter(NS + "line"):
                words = [clean(w.text) for w in line.iter(NS + "word")]
                words = [w for w in words if w]
                if not words:
                    continue
                text = " ".join(words)
                top, bottom = float(line.get("yMin")), float(line.get("yMax"))
                starts_bullet = words[0] in BULLETS or words[0][:1] in BULLETS
                new_para = (not paras or prev_bottom is None or starts_bullet
                            or top - prev_bottom > PARA_GAP)
                if new_para:
                    paras.append({"bullet": starts_bullet, "lines": [text],
                                  "words_last": len(words)})
                else:
                    paras[-1]["lines"].append(text)
                    paras[-1]["words_last"] = len(words)
                prev_bottom = bottom
        pages.append(paras)
    return pages


def check(pdf, want_pages, max_words):
    pages = pages_of(pdf)
    issues = []
    if len(pages) != want_pages:
        issues.append(f"PAGES: {len(pages)} (want {want_pages})")
    for pno, paras in enumerate(pages, 1):
        for p in paras:
            if len(p["lines"]) >= 2 and p["words_last"] <= max_words:
                lead = re.sub(r"^[●•○■]\s*", "", p["lines"][0])[:60]
                issues.append(f"SHORT LAST LINE p{pno}: \"{p['lines'][-1]}\"  "
                              f"(paragraph: \"{lead}…\")")
        if pno > 1 and paras and pages[pno - 2]:
            prev_last, first = pages[pno - 2][-1], paras[0]
            if prev_last["bullet"] and first["bullet"]:
                n = 0
                for p in paras:
                    if not p["bullet"]:
                        break
                    n += 1
                issues.append(f"LIST SPLIT p{pno - 1}→p{pno}: {n} bullet(s) carried "
                              f"over, starting \"{first['lines'][0][:60]}…\"")
            elif prev_last["bullet"] and not first["bullet"] and len(first["lines"]) <= 2 \
                    and not first["lines"][0][:1].isupper():
                issues.append(f"BULLET BROKEN p{pno - 1}→p{pno}: \"{first['lines'][0][:60]}…\"")
    return len(pages), issues


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--max-words", type=int, default=1)
    a = ap.parse_args()
    bad = False
    for pdf in a.pdfs:
        n, issues = check(pdf, a.pages, a.max_words)
        print(f"== {pdf}: {n} page(s), {'OK' if not issues else f'{len(issues)} issue(s)'}")
        for i in issues:
            print("   " + i)
        bad |= bool(issues)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
