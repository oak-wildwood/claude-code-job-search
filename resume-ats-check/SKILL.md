---
name: resume-ats-check
description: Check whether a resume PDF parses cleanly for applicant tracking systems (ATS), and write a shareable HTML report. Reads the PDF with five text extractors that resume parsers are built on (Poppler in file and reading order, pdfminer.six, pypdf, pdf.js) and checks that each one reads exactly the words of the source text, in order. Also checks hidden characters, keywords, page count, embedded fonts, tagging, clickable links, one-word last lines and lists split across pages. Use when the user asks "will this pass ATS", "does this PDF parse", "check my resume" or "run the ATS check".
---

# Resume ATS check

Answers one question with evidence: **does every parser read this PDF as exactly the text it
should say?** It gives a pass or fail per PDF and one HTML report the user can open or share.

Scripts live in `scripts/` next to this file:

| Script | Does |
|---|---|
| `resume-lint` | The command: runs every check on each PDF, prints a summary, and writes JSON (`--json`) and a self-contained HTML report (`--html`). Exit 0 if every candidate passes, 1 if any fails, 2 on a usage error. |
| `resume_lint.py` | The checks behind `resume-lint`, importable. |
| `report.py` | Turns one or more JSON files into a single HTML report, one section per file. |
| `verify.py` | The older entry point: `resume-lint` with `--ref` for `--source`. |
| `traps.py` | The known-trap checks (see Known traps). Called by `resume-lint`. |
| `make_fixtures.py` | Rebuilds `fixtures/`, one PDF per trap, with headless Chrome. |
| `check_layout.py` | Layout check (one-word last lines, lists split across pages). Called by `resume-lint`. |
| `pdfjs_text.mjs` | pdf.js extractor. Called by `resume-lint`. |
| `test_*.py` | Tests (`python3 -m unittest` in `scripts/`). The end-to-end ones skip without Poppler and pdf.js. |
| `keywords.example.txt` | Example keywords. Copy to `keywords.txt` (git-ignored) and list the user's own skills. With neither `keywords.txt` nor `--keywords`, no keywords are checked. |

## Inputs

1. **The reference text:** what the PDF should say, as plain text, from the user's source
   document (a Google Docs "Download as plain text", a Markdown or text resume, a Word export).
   Lines starting `* `, `- `, `• ` or `● ` are bullets, which the split-list check uses. Ask the user which source
   the PDF should match; **never use the PDF's own text as the reference**, since that can't fail.
2. **PDFs, each as a path or `kind:path`.** A bare path is a `designed` candidate.
   - `plain:` is a baseline (for example a plain export of the same document). It is reported,
     but never fails the run.
   - Any other kind is a candidate: `designed:`, `tailored:`, or any word. The kind becomes the
     report's column heading.
3. **Thumbnails (optional):** `pdftoppm -r 90 -png <x>.pdf <x>` puts PNGs next to the PDF. The
   report shows pages 1 and 2 when they exist.

## Run

```
S=<this skill's directory>/scripts
$S/resume-lint <resume.pdf> ["plain:<plain.pdf>"] --source <source.txt> --label Resume \
  [--pages 2] [--keywords <file>] --json <out>/report.json --html <out>/ats-report.html
```

`--json` and `--html` take an optional path (default `resume-lint.json` and `resume-lint.html`
in the current folder). For several resume variants, run `resume-lint --json` once per source
text, then pass all the JSON files to one report:
`python3 $S/report.py <out>/ats-report.html <out>/report.json [<out>/report-2.json ...]`,
which gives one section per resume. Tell the user where the report is; it is one HTML file with
the thumbnails inlined, so it can be opened or sent as is.

To try it without a resume of your own, `example/` has an invented one:

```
$S/resume-lint example/resume.pdf --source example/resume.txt --keywords $S/keywords.example.txt
```

## Known traps

Each PDF is also checked for eleven named traps, each one a way a real resume build broke a
parser's reading. A trap found fails the PDF, and the report and JSON (`traps`) say which and why:

| Trap | Usual cause |
|---|---|
| Zero-width spaces | Google Docs export, U+200B after bullets |
| Scrambled file order | positioned text boxes (`position: relative` or `absolute`) |
| Missing spaces | narrow word gaps |
| Fake columns | chips or an aligned label column read as columns |
| Dropped symbols | "→" and other symbols in a fallback font or drawn as graphics |
| Vanished spaces | a variable font in Chrome |
| Split hyphenated words | a line break at a hyphen |
| Dates split from job title | a right-aligned or offset date column |
| List split across pages | a page break inside a bullet group |
| Blurry decoration | small images or rasterized effects printed below 150 ppi |
| One-word last lines | a paragraph wrapping its last word alone |

Scrambled file order, fake columns, dates split, split lists and one-word last lines need `--source` and are skipped
without it. Each trap has a fixture in `fixtures/` (the invented example resume, changed just
enough to spring it), which `test_traps.py` checks. To rebuild them, run
`scripts/make_fixtures.py` (needs Chrome).

## No source text

Leave out `--source` when there's no source to compare against (say, a PDF from someone else).
The parsers are then compared with each other: each must read the same words, in the same
order, as more than half of them (with no majority reading, none passes), and a PDF no parser
reads any words from fails. The JSON and report add a grid of how much each pair agrees
(% of words in the same order). Job lines and split lists need the source, so they're skipped
and the report says so. This can't catch a mistake every parser makes, such as a word missing
from the PDF itself, so prefer a source when there is one.

## What passes

For each candidate PDF, every extractor must:
- **match the words:** exactly the reference's words, in order (punctuation and case ignored)
- **keep job lines whole:** each short source line with a year (a job's title, place and dates,
  up to 16 words) comes out as one line. Longer lines are prose and may wrap.
- **have no junk characters:** zero-width spaces, BOMs, private-use glyphs, `(cid:N)`
- **contain every keyword** in the keyword file, as a whole word (case ignored)

The PDF must also:
- have the required page count, when `--pages` is given
- have every font embedded with a Unicode map
- have no one-word last lines and no bullet list split across a page break (found from the
  reference's bullets, so it works when a design draws bullets as graphics)

Reported but not gating: tagged PDF, and clickable links (the report flags fewer than 3).

These are the open-source extractors resume parsers are built on, not the commercial parsers
inside Workday or Greenhouse. Say so when reporting a pass: an application's autofill is the
final word.

## Reading failures

- **Words differ in one extractor only:** a layout or font quirk that parser reads
  differently. Common causes:
  - boxed "chips" or an aligned label column read as extra columns
  - `position: relative` (in an HTML-to-PDF design) scrambling file order
  - narrow serif word gaps dropping spaces
  - "→" and other symbols lost by pypdf
  - a variable font dropping spaces

  Fix the design or the font, never the wording, unless the user agrees. Plain ASCII in the
  source ("to", not "→") is the durable fix.
- **Junk U+200B on a Google Docs PDF:** Docs adds zero-width spaces after bullets. Strip them
  from the PDF's source or re-export.
- **Keyword missing:** check the reference first. If the source doesn't say it either, the
  keyword list is wrong, not the PDF.

## Setup

- Poppler: `pdftotext`, `pdffonts`, `pdfinfo`, `pdftoppm` (`brew install poppler` or
  `apt install poppler-utils`)
- Python 3.9+: `pip3 install --user pdfminer.six pypdf pikepdf`
- Node 18+: `npm ci` in `scripts/` (installs pdf.js 4.10.38)
