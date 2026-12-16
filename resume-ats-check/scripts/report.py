#!/usr/bin/env python3
"""Turn out/report-<variant>.json (from verify.py) into one shareable HTML page.

Usage: report.py out/ats-report.html out/report-fullstack.json [out/report-frontend.json ...]
Page thumbnails come from PNG previews next to each PDF or in the report's folder
(<stem>-1.png, <stem>-2.png),
e.g. from `pdftoppm -r 90 -png x.pdf x`; missing previews are skipped.
The output is one self-contained HTML file (thumbnails inlined), ready to open or share.
"""
import base64, html, json, re, sys
from pathlib import Path

E = html.escape


PREVIEW_DIRS = []  # extra folders to look in for previews (set to the report's folder in main)


def thumb(pdf_path, page):
    p = Path(pdf_path)
    png = next((c for c in [p.with_name(f"{p.stem}-{page}.png")] +
                [Path(d) / f"{p.stem}-{page}.png" for d in PREVIEW_DIRS] if c.exists()), None)
    if png is None:
        return ""
    data = base64.b64encode(png.read_bytes()).decode()
    return f'<img src="data:image/png;base64,{data}" alt="Page {page}" loading="lazy">'


def checks(e, kw_total, nosource=False):
    """The checks behind one parser's verdict: [(label, ok, text)]. With no source text the
    words are held to what most parsers read, and job lines can't be checked."""
    words_ok = e["status"] in ("exact", "case")
    diffs = f'{e.get("diff_count", 0)} difference{"s" * (e.get("diff_count") != 1)}'
    if e["status"] == "no-consensus":
        words = "no reading shared by most parsers"
    elif nosource:
        words = "same words as most of the others" if words_ok else diffs + " from most of the others"
    else:
        words = ("every word, in order" if e["status"] == "exact" else "every word, in order (case ignored)") \
            if words_ok else diffs
    lt, li = e.get("lines_total", 0), e.get("lines_intact", 0)
    kw_found = kw_total - len(e.get("keywords_missing", []))
    rows = [
        ("Words", words_ok, words),
        ("Job lines", li == lt, "needs --source" if nosource else f"{li}/{lt} kept whole" if lt else "none in source"),
        ("Keywords", not e.get("keywords_missing"), f"{kw_found}/{kw_total}" + (
            " · missing " + ", ".join(e["keywords_missing"]) if e.get("keywords_missing") else "")),
        ("Hidden chars", not e.get("junk"), ", ".join(e["junk"]) if e.get("junk") else "none"),
    ]
    return rows


CHECK_HEADS = ["Words", "Job lines", "Keywords", "Hidden chars"]


def check_row(e, kw_total, nosource=False):
    """One PDF: a parser per row, one column per check, verdict last."""
    if e["status"] == "error":
        return (f'<td colspan="{len(CHECK_HEADS)}" class="bad">{E(e.get("error", ""))}</td>'
                '<td><span class="pill bad">Crashed</span></td>')
    rows = checks(e, kw_total, nosource)
    ok = all(r[1] for r in rows)
    cells = "".join(f'<td class="c {"" if g else "bad"}">{E(v)}</td>' for _, g, v in rows)
    return cells + f'<td class="r"><span class="pill {"ok" if ok else "bad"}">{"Pass" if ok else "Fail"}</span></td>'


def status_cell(e, kw_total, nosource=False):
    """One parser's verdict in a comparison column, broken into the checks behind it."""
    if e["status"] == "error":
        return f'<td class="bad"><span class="pill bad">Crashed</span><small>{E(e.get("error", ""))}</small></td>'
    rows = checks(e, kw_total, nosource)
    ok = all(r[1] for r in rows)
    items = "".join(f'<li class="{"ok" if g else "bad"}"><span class="k">{E(k)}</span><span>{E(v)}</span></li>'
                    for k, g, v in rows)
    return (f'<td class="{"" if ok else "bad"}"><span class="pill {"ok" if ok else "bad"}">{"Pass" if ok else "Fail"}</span>'
            f'<ul class="mini">{items}</ul></td>')


def file_checks(r):
    fonts_ok = all(f["ok"] for f in r["fonts"])
    rows = [
        ("Pages", r.get("pages_required") in (None, r["pages"]),
         f'{r["pages"]}' + (f' (must be {r["pages_required"]})' if r.get("pages_required") else "")),
        ("Fonts embedded with text maps", fonts_ok,
         f'{len(r["fonts"])} fonts' + ("" if fonts_ok else ": " + ", ".join(f["name"] for f in r["fonts"] if not f["ok"]))),
        ("Tagged PDF (accessibility structure)", r["tagged"], "yes" if r["tagged"] else "no"),
        ("Clickable links", len(r.get("links", [])) >= 3, ", ".join(l.replace("https://", "") for l in r.get("links", [])) or "none"),
        ("Text layer and layout: no lone last words" + (" (split lists need --source)" if "agreement" in r else ", no split lists"), not r["layout"],
         "clean" if not r["layout"] else "; ".join(r["layout"])),
    ]
    return "".join(
        f'<li class="{"ok" if ok else "bad"}"><span class="dot" aria-hidden="true"></span>'
        f'<span class="k">{E(k)}</span><span class="v">{E(v)}</span></li>' for k, ok, v in rows)


def traps_block(r):
    """Known traps: each one broke a real resume build. Found ones fail the PDF."""
    ts = r.get("traps")
    if not ts:
        return ""
    found = sum(t["status"] == "found" for t in ts)
    items = "".join(
        f'<li class="{t["status"]}"><span class="dot" aria-hidden="true"></span><span>{E(t["name"])}'
        f'<span class="vh"> ({t["status"]})</span></span>'
        f'<small>{E("; ".join(t["evidence"]) if t["evidence"] else "needs --source" if t["status"] == "skipped" else t["cause"])}</small></li>'
        for t in ts)
    note = "none found here" if not found else f"{found} found"
    return (f'<div class="sectionhead"><h3>Known traps</h3><span class="aside">Each one broke a real resume build; {note}</span></div>'
            f'<ul class="traps">{items}</ul>')


def agreement_block(r):
    """Percent of words each pair of parsers reads in the same order (no-source mode)."""
    ag = r.get("agreement")
    if not ag:
        return ""
    names = ag["parsers"]
    head = "".join(f'<th scope="col">{E(n)}</th>' for n in names)
    rows = "".join(
        f'<tr><th scope="row">{E(a)}</th>' + "".join(
            '<td class="d">—</td>' if i == j else f'<td class="{"ok" if v == 100 else "bad"}">{v}</td>'
            for j, v in enumerate(ag["percent"][i])) + "</tr>" for i, a in enumerate(names))
    return (f'<h3>Do the parsers agree with each other?</h3><div class="scroll"><table class="agree">'
            f'<thead><tr><th></th>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
            '<p class="aside">% of words in the same order, case ignored.</p>')


def diffs_block(r):
    out = []
    source_head = "Most parsers read" if "agreement" in r else "Source says"
    for e in r["extractors"]:
        if e.get("diffs"):
            items = "".join(
                f'<tr><td>{E(d["op"])}</td><td>{E(d["doc"]) or "—"}</td><td>{E(d["pdf"]) or "—"}</td></tr>'
                for d in e["diffs"])
            out.append(f'<details><summary>{E(e["name"])}: {e["diff_count"]} difference(s)</summary>'
                       f'<div class="scroll"><table class="diff"><thead><tr><th>Change</th><th>{source_head}</th>'
                       f'<th>Parser read</th></tr></thead><tbody>{items}</tbody></table></div></details>')
    return "".join(out)


def variant_section(rep, n=1):
    designed = [p for p in rep["pdfs"] if p["kind"] != "plain"]
    plain = [p for p in rep["pdfs"] if p["kind"] == "plain"]
    cols = designed + plain
    shown = designed or plain  # file checks, diffs and thumbnails for each candidate
    kw = rep.get("keywords_total", 0)
    nosource = rep.get("mode") == "parsers"
    if len(cols) == 1:  # one PDF: checks as columns, so the table fills its width evenly
        heads = "".join(f'<th scope="col" class="c">{h}</th>' for h in CHECK_HEADS) + '<th scope="col" class="r">Result</th>'
        body = "".join(f'<tr><th scope="row">{E(e["name"])}<small>{E(e["desc"])}</small></th>{check_row(e, kw, nosource)}</tr>'
                       for e in cols[0]["extractors"])
        table_cls = "grid single"
    else:
        heads = "".join(
            f'<th scope="col">{"Plain (baseline)" if p["kind"] == "plain" else E(p["kind"].capitalize())}'
            f'<small>{E(Path(p["file"]).name)}</small></th>' for p in cols)
        body = ""
        for i, e in enumerate(cols[0]["extractors"]):
            cells = "".join(status_cell(p["extractors"][i], kw, nosource) for p in cols)
            body += f'<tr><th scope="row">{E(e["name"])}<small>{E(e["desc"])}</small></th>{cells}</tr>'
        table_cls = "grid"
    verdict_ok = all(p["passed"] for p in designed)
    label = rep["label"] or Path(cols[0]["file"]).stem
    details = "".join(f"""
  <div class="two">
    <div>
      <h3>File checks{f": {E(Path(d['file']).name)}" if len(shown) > 1 else ""}</h3>
      <ul class="checks">{file_checks(d)}</ul>
      {agreement_block(d)}
      {diffs_block(d)}
    </div>
    <figure class="pages">{thumb(d['file'], 1)}{thumb(d['file'], 2)}<figcaption>{E(Path(d['file']).name)}</figcaption></figure>
  </div>
  {traps_block(d)}""" for d in shown)
    plain_note = ""
    if plain and not plain[0]["passed"]:
        plain_note = ('<p class="aside">The plain PDF is a baseline for comparison. Its findings '
                      "don't block the others.</p>")
    return f"""
<section class="variant" id="{E(re.sub(r"[^a-z0-9]+", "-", label.lower()))}-{n}">
  <header class="vhead">
    <div>
      <p class="eyebrow">{E(label)}</p>
      <h2>{('Every parser read the same words' if nosource else 'Every parser read the PDF exactly as the source text')
           if verdict_ok else 'The PDF needs attention'}</h2>
      <p class="sub">{'No source text: the parsers are compared with each other, word by word. Add --source to check job lines and split lists.'
                      if nosource else f"Compared word by word against the source text: {rep['ref_words']} words, in order."}</p>
    </div>
    <span class="verdict {'ok' if verdict_ok else 'bad'}">{'Pass' if verdict_ok else 'Fail'}</span>
  </header>
  <p class="aside">File: <code>{", ".join(E(Path(d['file']).name) for d in shown)}</code></p>
  <div class="scroll"><table class="{table_cls}"><thead><tr><th scope="col">Parser</th>{heads}</tr></thead><tbody>{body}</tbody></table></div>
  {plain_note}{details}
</section>"""


def main():
    out, reports = sys.argv[1], [json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[2:]]
    write(reports, out)
    print(f"wrote {out}")


def write(reports, out):
    """Render report dicts (verify.py / resume-lint JSON) into one HTML file at `out`."""
    out = Path(out)
    if out.parent not in PREVIEW_DIRS:
        PREVIEW_DIRS.append(out.parent)
    out.write_text(render(reports), encoding="utf-8")


def render(reports):
    generated = reports[0]["generated"].replace("T", " ")
    all_ok = all(p["passed"] for r in reports for p in r["pdfs"] if p["kind"] != "plain")
    sections = "".join(variant_section(r, n) for n, r in enumerate(reports, 1))
    parsers = len(reports[0]["pdfs"][0]["extractors"])
    version = f'<span>resume-lint {E(reports[0]["version"])}</span>' if reports[0].get("version") else ""
    page = f"""<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Resume Lint</title>
<style>
/* Layout: an ink band carrying the verdict, then one ruled section per resume version. */
:root {{
  --ink: #0e1018; --band-fg: #f1eee7; --gold: #e8c98c;
  --bg: #fbfaf7; --fg: #151821; --mute: #5d6273; --line: #e3dfd4; --raise: #ffffff;
  --ok: #1f7a4d; --ok-bg: #e4f3ea; --bad: #b3261e; --bad-bg: #fbe6e4; --accent: #8a6a2f;
  --display: system-ui, sans-serif; --mono: ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #12141c; --fg: #ebe8e1; --mute: #9aa0b2; --line: #2a2f3f; --raise: #181b25;
  --ok: #6fcf9a; --ok-bg: #173226; --bad: #ff8a80; --bad-bg: #3a1c1b; --accent: #e8c98c; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #12141c; --fg: #ebe8e1; --mute: #9aa0b2; --line: #2a2f3f; --raise: #181b25;
  --ok: #6fcf9a; --ok-bg: #173226; --bad: #ff8a80; --bad-bg: #3a1c1b; --accent: #e8c98c; color-scheme: dark; }}
body {{ background: var(--bg); color: var(--fg); font: 400 15px/1.55 var(--display); }}
.wrap {{ max-width: 1040px; margin: 0 auto; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }}
.band {{ background: var(--ink); color: var(--band-fg); border-bottom: 3px solid var(--gold); }}
.band .wrap {{ padding-block: 36px 28px; display: flex; flex-wrap: wrap; gap: 20px; align-items: end; justify-content: space-between; }}
.band h1 {{ font-size: clamp(30px, 6vw, 46px); line-height: 1; letter-spacing: -0.02em; margin: 0; text-wrap: balance; }}
.band p {{ margin: 10px 0 0; color: #c2c6d8; max-width: 60ch; }}
.band .meta {{ font: 400 12px/1.4 var(--mono); color: #9096a8; display: flex; flex-direction: column; align-items: flex-end; gap: 10px; }}
@media (max-width: 640px) {{ .band .meta {{ align-items: flex-start; }} }}
.band .verdict {{ font-size: 15px; }}
.eyebrow {{ font: 500 12px var(--mono); text-transform: uppercase; letter-spacing: 0.08em; color: var(--accent); margin: 0; }}
main {{ display: grid; gap: 48px; padding-block: 36px 64px; }}
.variant {{ display: grid; gap: 20px; }}
.vhead {{ display: flex; gap: 16px; justify-content: space-between; align-items: start; border-top: 1px solid var(--line); padding-top: 24px; }}
.vhead > div {{ min-width: 0; }}
h2 {{ font-size: clamp(20px, 3vw, 26px); line-height: 1.2; margin: 6px 0 4px; text-wrap: balance; }}
h3 {{ font-size: 15px; margin: 0 0 10px; }}
.sub, .aside {{ color: var(--mute); margin: 0; }}
.aside {{ font-size: 13px; }}
.verdict {{ font: 500 14px var(--mono); padding: 6px 14px; border-radius: 999px; white-space: nowrap; }}
.verdict.ok {{ background: var(--ok-bg); color: var(--ok); }}
.verdict.bad {{ background: var(--bad-bg); color: var(--bad); }}
.band .verdict.ok {{ background: #1d3a2b; color: #8fe0b2; }}
.band .verdict.bad {{ background: #4a2220; color: #ffb4ab; }}
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; }}
.grid {{ min-width: 560px; background: var(--raise); border: 1px solid var(--line); }}
.grid th, .grid td {{ text-align: left; vertical-align: top; padding: 12px 14px; border-bottom: 1px solid var(--line); }}
.grid thead th {{ font-size: 13px; background: color-mix(in srgb, var(--raise) 85%, var(--line)); }}
.grid small {{ display: block; font: 400 12px/1.4 var(--mono); color: var(--mute); margin-top: 3px; }}
.grid tbody th {{ font-weight: 500; width: 34%; }}
.single tbody th {{ width: 30%; }}
.single td.c {{ font: 400 13px/1.4 var(--mono); }}
.single td.c.bad {{ color: var(--bad); }}
.single .r {{ text-align: right; white-space: nowrap; }}
.single tbody td {{ vertical-align: middle; }}
.pill {{ font: 500 12px var(--mono); padding: 2px 9px; border-radius: 999px; }}
.mini {{ list-style: none; padding: 0; margin: 8px 0 0; display: grid; gap: 3px; font: 400 12px/1.4 var(--mono); color: var(--mute); }}
.mini li {{ display: grid; grid-template-columns: 7.5em minmax(0, 1fr); gap: 6px; }}
.mini .k {{ color: var(--fg); }}
.mini li.bad, .mini li.bad .k {{ color: var(--bad); }}
.pill.ok {{ background: var(--ok-bg); color: var(--ok); }}
.pill.bad {{ background: var(--bad-bg); color: var(--bad); }}
.two {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); gap: 28px; align-items: start; }}
@media (max-width: 760px) {{ .two {{ grid-template-columns: 1fr; }} }}
.checks {{ list-style: none; padding: 0; margin: 0 0 16px; display: grid; gap: 8px; }}
.checks li {{ display: grid; grid-template-columns: 10px minmax(0, 1fr); column-gap: 10px; }}
.checks .dot {{ width: 10px; height: 10px; border-radius: 50%; margin-top: 6px; grid-row: span 2; }}
.checks .ok .dot {{ background: var(--ok); }}
.checks .bad .dot {{ background: var(--bad); }}
.checks .v {{ font: 400 12px var(--mono); color: var(--mute); }}
.pages {{ margin: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
.pages img {{ width: 100%; border: 1px solid var(--line); box-shadow: 0 6px 18px rgb(0 0 0 / 0.12); background: #fff; }}
.pages figcaption {{ grid-column: 1 / -1; font: 400 12px var(--mono); color: var(--mute); }}
details {{ border: 1px solid var(--line); border-radius: 6px; padding: 8px 12px; margin-top: 8px; background: var(--raise); }}
summary {{ cursor: pointer; font-weight: 500; }}
summary:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
.diff {{ font: 400 12px/1.5 var(--mono); margin-top: 8px; min-width: 480px; }}
.sectionhead {{ display: flex; justify-content: space-between; gap: 12px; align-items: baseline; flex-wrap: wrap; margin-bottom: 10px; }}
.sectionhead h3 {{ margin: 0; }}
.traps {{ list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 8px; }}
.traps li {{ display: grid; grid-template-columns: 10px minmax(0, 1fr); align-content: start; column-gap: 10px; background: var(--raise); border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px; font-size: 13.5px; }}
.traps .dot {{ width: 10px; height: 10px; border-radius: 50%; margin-top: 5px; grid-row: span 2; background: var(--mute); }}
.traps .clear .dot {{ background: var(--ok); }}
.traps .found .dot {{ background: var(--bad); }}
.traps .found {{ border-color: var(--bad); }}
.traps small {{ font: 400 11.5px/1.4 var(--mono); color: var(--mute); overflow-wrap: anywhere; }}
.vh {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }}
.agree {{ font: 400 12px var(--mono); background: var(--raise); border: 1px solid var(--line); margin-bottom: 8px; }}
.agree th, .agree td {{ padding: 6px 8px; border-bottom: 1px solid var(--line); text-align: center; font-variant-numeric: tabular-nums; }}
.agree th {{ font-weight: 500; }}
.agree tbody th {{ text-align: left; }}
.agree td.ok {{ background: var(--ok-bg); color: var(--ok); }}
.agree td.bad {{ background: var(--bad-bg); color: var(--bad); }}
.agree td.d {{ color: var(--mute); }}
.diff th, .diff td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }}
footer {{ color: var(--mute); font-size: 13px; padding-block: 0 48px; }}
footer h3 {{ color: var(--fg); margin-top: 8px; }}
.defs {{ display: grid; grid-template-columns: 8em minmax(0, 1fr); gap: 6px 14px; margin: 0 0 16px; max-width: 75ch; }}
.defs dt {{ font: 500 13px var(--mono); color: var(--fg); }}
.defs dd {{ margin: 0; }}
@media (max-width: 520px) {{ .defs {{ grid-template-columns: 1fr; }} .defs dd {{ margin-bottom: 8px; }} }}
footer code {{ font-family: var(--mono); font-size: 12px; }}
</style>
<div class="band"><div class="wrap">
  <div>
    <p class="eyebrow" style="color: var(--gold)">ATS parser check</p>
    <h1>Resume Lint</h1>
    <p>Each PDF is read by {parsers} text extractors, the libraries resume-screening software is built on. The words each one reads come out the same, in the same order, as the source text, or, with no source text, as the other parsers.</p>
  </div>
  <div class="meta"><span class="verdict {'ok' if all_ok else 'bad'}">{'All PDFs pass' if all_ok else 'Some PDFs fail'}</span><span>Generated {E(generated)}</span>{version}</div>
</div></div>
<main class="wrap">{sections}</main>
<footer class="wrap">
  <h3>What each check means</h3>
  <dl class="defs">
    <dt>Words</dt><dd>The parser's text matches your source text word for word, in order. With no source text, it matches what most of the parsers read. A mismatch means scrambled columns, dropped spaces or missing text.</dd>
    <dt>Job lines</dt><dd>Every source line that has a date (a job's title, place and dates) comes out of the parser as one line. Parsers tie dates to a job by line, so a date that drifts onto its own line can be credited to the wrong job.</dd>
    <dt>Keywords</dt><dd>Each keyword in the list appears as a whole word. Catches words that were split, merged or lost.</dd>
    <dt>Hidden chars</dt><dd>No zero-width spaces, byte-order marks, private-use glyphs or unmapped glyphs. Google Docs exports add zero-width spaces after bullets.</dd>
    <dt>Known traps</dt><dd>Named checks for the ways real resume builds have broken a parser's reading, each with its usual cause. A trap found fails the PDF. Some need the source text and are skipped without it.</dd>
    <dt>File checks</dt><dd>Page count, fonts embedded with text maps (so text can be copied), tagging, clickable links, no lone last words, and no bullet list split across a page break.</dd>
  </dl>
  <p>The source text is the reference; without one, the parsers are checked against each other, which can't catch a mistake they all make. A plain PDF, when included, is a baseline for comparison and never fails the run. These are the text extractors resume parsers are built on, not the commercial parsers inside Workday or Greenhouse; a real application's autofill is the final word. Checked by <code>resume-lint</code>, from the <code>resume-ats-check</code> skill.</p>
</footer>
"""
    return page


if __name__ == "__main__":
    main()
