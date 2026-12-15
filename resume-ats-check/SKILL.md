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
| `verify.py` | Runs every check on each PDF and writes JSON. Exit 1 if any non-baseline PDF fails. |
| `report.py` | Turns one or more JSON files into a single self-contained HTML report. |
| `check_layout.py` | Layout check (one-word last lines, lists split across pages). Called by `verify.py`. |
| `pdfjs_text.mjs` | pdf.js extractor. Called by `verify.py`. |
| `test_verify.py` | Unit tests for the checks (`python3 -m unittest test_verify` in `scripts/`). No PDF tools needed. |
| `keywords.example.txt` | Example keywords. Copy to `keywords.txt` (git-ignored) and list the user's own skills. With neither `keywords.txt` nor `--keywords`, no keywords are checked. |

## Inputs

1. **The reference text:** what the PDF should say, as plain text, from the user's source
   document (a Google Docs "Download as plain text", a Markdown or text resume, a Word export).
   Lines starting `* `, `- `, `• ` or `● ` are bullets, which the split-list check uses. Ask the user which source
   the PDF should match; **never use the PDF's own text as the reference**, since that can't fail.
2. **PDFs, each as `kind:path`.**
   - `plain:` is a baseline (for example a plain export of the same document). It is reported,
     but never fails the run.
   - Any other kind is a candidate: `designed:`, `tailored:`, or any word. The kind becomes the
     report's column heading.
3. **Thumbnails (optional):** `pdftoppm -r 90 -png <x>.pdf <x>` puts PNGs next to the PDF. The
   report shows pages 1 and 2 when they exist.

## Run

```
S=<this skill's directory>/scripts
python3 $S/verify.py --label Resume --ref <source.txt> --json <out>/report.json \
  [--pages 2] [--keywords <file>] designed:<resume.pdf> ["plain:<plain.pdf>"]
python3 $S/report.py <out>/ats-report.html <out>/report.json [<out>/report-2.json ...]
```

Run `verify.py` once per reference text (for example one per resume variant), then pass all
the JSON files to one `report.py` call, which gives one section per resume. Tell the user where
the report is; it is one HTML file with the thumbnails inlined, so it can be opened or sent as is.

To try it without a resume of your own, `example/` has an invented one:

```
python3 $S/verify.py --ref example/resume.txt --keywords $S/keywords.example.txt example:example/resume.pdf
```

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
