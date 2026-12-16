#!/usr/bin/env python3
"""Build the known-trap fixtures: one PDF per trap in ../fixtures/, each the invented resume in
../example/ changed just enough to spring that trap, plus the source text it should match.

Usage: make_fixtures.py [--chrome PATH] [trap-id ...]
Needs Chrome or Chromium (CHROME env var, --chrome, or on PATH). The PDFs are committed, so
tests don't need Chrome; rerun this only to change a fixture. No real resume data goes here.
"""
import argparse, base64, os, re, shutil, subprocess, sys, tempfile, zlib, struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "example"
OUT = HERE.parent / "fixtures"
CHROMES = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
           "/Applications/Chromium.app/Contents/MacOS/Chromium"]


def png(w, h, rgb_of):
    """A tiny PNG, drawn pixel by pixel, for the low-resolution decoration fixture."""
    raw = b"".join(b"\0" + b"".join(bytes(rgb_of(x, y)) for x in range(w)) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


BAND = base64.b64encode(png(24, 6, lambda x, y: (40 + 8 * x, 90, 160))).decode()
JOB1 = "Senior Software Engineer · Acme Widgets · 2021 to 2025"

# trap id -> (extra CSS, [(old, new) replacements in the HTML], [(old, new) in the source text])
TRAPS = {
    "zero-width-spaces": ("", [("<li>Led", "<li>​Led"), ("<li>Designed", "<li>​Designed")], []),
    "scrambled-file-order": (
        ".job.moved{position:relative;padding-top:1.4em} .moved .when{position:absolute;top:0;left:0}",
        [(f'<p class="job">{JOB1}</p>',
          '<p class="job moved"><span>Senior Software Engineer · Acme Widgets</span> '
          '<span class="when">2021 to 2025</span></p>')],
        [(JOB1, "2021 to 2025\nSenior Software Engineer · Acme Widgets")]),
    "fake-columns": (
        ".chips{display:grid;grid-template-columns:repeat(4,1fr);gap:2pt 40pt}",
        [("<p>TypeScript, JavaScript, React, Node.js, Python, PostgreSQL, AWS, Docker, GraphQL, C#, .NET</p>",
          '<div class="chips">' + "".join(f"<span>{w}</span>" for w in
          "TypeScript JavaScript React Node.js Python PostgreSQL AWS Docker GraphQL C# .NET Kubernetes".split()) + "</div>")],
        [("TypeScript, JavaScript, React, Node.js, Python, PostgreSQL, AWS, Docker, GraphQL, C#, .NET",
          "TypeScript JavaScript React Node.js Python PostgreSQL AWS Docker GraphQL C# .NET Kubernetes")]),
    "missing-spaces": (".tight{word-spacing:-0.24em}", [("<h2>Summary</h2>\n<p>", '<h2>Summary</h2>\n<p class="tight">')], []),
    "vanished-spaces": ("body{word-spacing:-0.3em}", [], []),
    # The arrow is drawn, not typed, so no parser can read it: the same loss as a symbol in a
    # fallback font with no text map, which some parsers drop.
    "dropped-symbols": (
        ".arrow{display:inline-block;width:1em;height:.7em}",
        [("Moved deploys to Docker on AWS", 'Moved deploys from VMs <svg class="arrow" viewBox="0 0 10 7">'
          '<path d="M0 3.5h8M5 0.5l3 3-3 3" stroke="#111" fill="none"/></svg> Docker on AWS')],
        [("Moved deploys to Docker on AWS", "Moved deploys from VMs → Docker on AWS")]),
    "split-hyphenated-words": (
        ".narrow{width:3.6in}",
        [("<h2>Summary</h2>\n<p>", '<h2>Summary</h2>\n<p class="narrow">'),
         ("years building web", "years building well-tested web")],
        [("years building web", "years building well-tested web")]),
    "dates-split-from-title": (
        ".job.split{position:relative} .split .when{position:absolute;right:0;top:5pt;font-size:9pt}",
        [(f'<p class="job">{JOB1}</p>',
          '<p class="job split">Senior Software Engineer · Acme Widgets · <span class="when">2021 to 2025</span></p>')],
        []),
    "list-split-across-pages": ("", [("<h2>Experience</h2>", '<div style="height:6.6in"></div><h2>Experience</h2>')], []),
    "blurry-decoration": (
        ".band{display:block;width:100%;height:10pt;margin-bottom:6pt}",
        [("<h1>", f'<img class="band" alt="" src="data:image/png;base64,{BAND}"><h1>')], []),
    "one-word-last-lines": (".short{width:5.9in}", [("<li>Led", '<li class="short">Led')], []),
}


def find_chrome(given):
    for c in [given, os.environ.get("CHROME"), *CHROMES, shutil.which("google-chrome"),
              shutil.which("chromium"), shutil.which("chrome")]:
        if c and Path(c).exists():
            return c
    sys.exit("no Chrome found: pass --chrome PATH or set CHROME")


def build(trap, chrome):
    css, html_edits, src_edits = TRAPS[trap]
    page = (EXAMPLE / "resume.html").read_text(encoding="utf-8")
    src = (EXAMPLE / "resume.txt").read_text(encoding="utf-8")
    for old, new in html_edits:
        assert old in page, f"{trap}: {old!r} not in resume.html"
        page = page.replace(old, new)
    for old, new in src_edits:
        assert old in src, f"{trap}: {old!r} not in resume.txt"
        src = src.replace(old, new)
    page = page.replace("</style>", css + "</style>", 1)
    page = page.replace("<title>Jordan Example resume</title>", f"<title>Trap fixture: {trap}</title>")
    with tempfile.TemporaryDirectory() as d:
        html = Path(d, "fixture.html")
        html.write_text(page, encoding="utf-8")
        subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={OUT / (trap + '.pdf')}", html.as_uri()],
                       check=True, capture_output=True, timeout=120)
    (OUT / (trap + ".txt")).write_text(src, encoding="utf-8")
    print(f"wrote fixtures/{trap}.pdf and .txt")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--chrome")
    ap.add_argument("traps", nargs="*", help=f"default: all ({', '.join(TRAPS)})")
    a = ap.parse_args()
    chrome = find_chrome(a.chrome)
    OUT.mkdir(exist_ok=True)
    for t in a.traps or TRAPS:
        build(t, chrome)


if __name__ == "__main__":
    main()
