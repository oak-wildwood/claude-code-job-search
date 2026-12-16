"""Tests for the known-trap checks: python3 -m unittest test_traps (in scripts/).
The unit tests need nothing installed. The fixture tests run resume-lint on ../fixtures/ and
are skipped when Poppler or pdf.js isn't installed."""
import io, shutil, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

import traps
from resume_lint import lint, passed, tokens

HERE = Path(__file__).resolve().parent
FIXTURES, EXAMPLE = HERE.parent / "fixtures", HERE.parent / "example"
TOOLS = shutil.which("pdftotext") and (HERE / "node_modules" / "pdfjs-dist").exists()
IDS = [t[0] for t in traps.TRAPS]


def ctx(ref_text="", readings=None, status=None, texts=None, layout=(), extractors=(), source=True):
    ref = tokens(ref_text)
    readings = {n: tokens(t) for n, t in (readings or {}).items()}
    return traps.Context(pdf="x.pdf", ref=ref, ref_text=ref_text if source else None, readings=readings,
                         texts=texts or {}, result={"layout": list(layout), "extractors": list(extractors)},
                         tokens=tokens, status=status or {})


class Respacing(unittest.TestCase):
    def test_merged_words(self):
        self.assertEqual(traps.respaced(tokens("built it in TypeScript"), tokens("built it inTypeScript")),
                         [("merged", ["in", "TypeScript"], ["inTypeScript"])])

    def test_hyphen_broken_or_joined(self):
        ref = tokens("building well-tested web")
        self.assertEqual(traps.respaced(ref, tokens("building well- tested web"))[0][0], "hyphen")
        self.assertEqual(traps.respaced(ref, tokens("building welltested web"))[0][0], "hyphen")

    def test_a_long_merge_with_a_hyphen_is_still_merged(self):
        got = traps.respaced(tokens("Full-stack engineer with ten years"), tokens("Full-stackengineerwithtenyears"))
        self.assertEqual(got[0][0], "merged")

    def test_different_words_are_not_respacing(self):
        self.assertEqual(traps.respaced(tokens("a b c"), tokens("a x c")), [])


REF = "Senior Engineer at Acme in TypeScript and React today with " + " ".join(f"w{i}" for i in range(30))


class Detectors(unittest.TestCase):
    def test_missing_versus_vanished_spaces(self):
        few = ctx(REF, {"pdf.js": REF.replace("in TypeScript", "inTypeScript")})
        self.assertTrue(traps.missing_spaces(few))
        self.assertEqual(traps.vanished_spaces(few), [])
        most = ctx(REF, {"pdf.js": REF.replace(" ", "", 30)})
        self.assertEqual(traps.missing_spaces(most), [])
        self.assertTrue(traps.vanished_spaces(most))

    def test_scrambled_file_order_needs_reading_order_right(self):
        swapped = REF.replace("Senior Engineer", "Engineer Senior")
        c = ctx(REF, {traps.FILE_ORDER: swapped, "pdfminer.six": REF},
                status={traps.FILE_ORDER: "differs", "pdfminer.six": "exact"})
        self.assertTrue(traps.scrambled_file_order(c))
        self.assertEqual(traps.fake_columns(c), [])
        c.status["pdfminer.six"] = "differs"
        self.assertEqual(traps.scrambled_file_order(c), [])

    def test_fake_columns(self):
        swapped = REF.replace("TypeScript and React", "React and TypeScript")
        c = ctx(REF, {traps.FILE_ORDER: REF, "pdfminer.six": swapped},
                status={traps.FILE_ORDER: "exact", "pdfminer.six": "differs"})
        self.assertEqual(traps.fake_columns(c), ["pdfminer.six reads side-by-side items as columns"])

    def test_order_traps_skip_without_the_source(self):
        c = ctx(REF, {traps.FILE_ORDER: REF}, source=False)
        self.assertIsNone(traps.scrambled_file_order(c))
        self.assertIsNone(traps.fake_columns(c))

    def test_dropped_symbols_with_and_without_source(self):
        c = ctx("2021 → 2025", texts={"pypdf": "2021 2025", "pdf.js": "2021 → 2025"})
        self.assertEqual(traps.dropped_symbols(c), ["pypdf drops → (U+2192)"])
        c = ctx("", texts={"pypdf": "2021 2025", "pdf.js": "2021 → 2025"}, source=False)
        self.assertEqual(traps.dropped_symbols(c), ["pypdf drops → (U+2192)"])
        self.assertEqual(traps.symbols("a·b • c → d ★"), {"→": 1, "★": 1})  # middots and • are punctuation
        self.assertEqual(traps.symbols("● Led\n  ▪ Built → shipped\n* Ran"), {"→": 1})  # line-leading bullets don't count

    def test_zero_width_ignores_other_junk(self):
        c = ctx(extractors=[{"name": "pypdf", "junk": ["U+200B", "(cid:3)"]}, {"name": "pdf.js", "junk": ["(cid:3)"]}])
        self.assertEqual(traps.zero_width(c), ["pypdf: U+200B"])

    def test_one_word_last_line_from_the_source(self):
        para = "Led the rebuild of the ordering app, cutting load time in half."
        c = ctx(para + "\nSkills\nTypeScript React Node.js Kubernetes",
                texts={"Poppler · reading order": "Led the rebuild of the ordering app, cutting load time in\nhalf.\n"
                       "TypeScript React Node.js\nKubernetes"})
        found = traps.one_word_last_lines(c)
        self.assertEqual(len(found), 1)  # the skills list isn't prose
        self.assertIn('"half" alone', found[0])

    def test_one_word_last_lines_skips_without_the_source(self):
        self.assertIsNone(traps.one_word_last_lines(ctx(texts={"Poppler · reading order": "x"}, source=False)))

    def test_merged_job_line_is_not_a_split_date(self):
        line = "Senior Engineer · Acme · 2021 to 2025"
        c = ctx(line, {"pdf.js": "SeniorEngineer · Acme · 2021 to 2025"},
                extractors=[{"name": "pdf.js", "lines_broken": [line]}])
        self.assertEqual(traps.dates_split(c), [])
        c = ctx(line, {"pdf.js": "Senior Engineer · Acme ·\n2021 to 2025"}, extractors=[{"name": "pdf.js", "lines_broken": [line]}])
        self.assertEqual(len(traps.dates_split(c)), 1)

    def test_thin_rules_are_not_blurry(self):
        real = traps.subprocess.run
        listing = ("page num type width height color comp bpc enc interp object ID x-ppi y-ppi size ratio\n---\n"
                   "1 0 image 600 1 rgb 3 8 image no 4 0 86 86 1K 1%\n1 1 image 24 6 rgb 3 8 image no 5 0 3 44 77B 18%\n")
        traps.subprocess.run = lambda *a, **k: type("R", (), {"stdout": listing})()
        try:
            self.assertEqual(traps.blurry_decoration(ctx()), ["p1: 24×6 px image printed at 3 ppi"])
        finally:
            traps.subprocess.run = real

    def test_crashed_detector_is_found_not_passed(self):
        real = traps.TRAPS
        traps.TRAPS = [("boom", "Boom", "test", lambda c: 1 / 0)]
        try:
            self.assertEqual(traps.check(ctx())[0]["status"], "found")
        finally:
            traps.TRAPS = real

    def test_a_found_trap_fails_the_pdf(self):
        r = {"extractors": [{"status": "exact", "junk": [], "keywords_missing": []}], "pages": 1,
             "fonts": [], "layout": [], "traps": [{"status": "clear"}, {"status": "skipped"}]}
        self.assertTrue(passed(r))
        r["traps"].append({"status": "found"})
        self.assertFalse(passed(r))


@unittest.skipUnless(TOOLS, "needs Poppler and pdf.js (npm ci in scripts/)")
class Fixtures(unittest.TestCase):
    def traps_of(self, pdf, src):
        with redirect_stdout(io.StringIO()):
            rep = lint([str(pdf)], src.read_text(encoding="utf-8") if src else None)
        return {t["id"]: t["status"] for t in rep["pdfs"][0]["traps"]}, rep["pdfs"][0]["passed"]

    def test_every_trap_has_a_fixture(self):
        self.assertEqual(sorted(p.stem for p in FIXTURES.glob("*.pdf")), sorted(IDS))

    # Traps a fixture springs besides its own, and why: anything else found is a mislabel.
    ALSO = {
        "dates-split-from-title": {"scrambled-file-order"},  # the offset date is absolutely positioned
        "dropped-symbols": {"fake-columns"},  # pdfminer splits the line around the drawn arrow
    }

    def test_each_fixture_springs_its_trap_and_no_others(self):
        for tid in IDS:
            with self.subTest(tid):
                found, ok = self.traps_of(FIXTURES / f"{tid}.pdf", FIXTURES / f"{tid}.txt")
                self.assertEqual({t for t, s in found.items() if s == "found"}, {tid} | self.ALSO.get(tid, set()))
                self.assertFalse(ok)

    def test_drawn_bullets_in_the_source_are_not_dropped_symbols(self):
        src = (EXAMPLE / "resume.txt").read_text(encoding="utf-8").replace("* ", "● ")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "src.txt").write_text(src, encoding="utf-8")
            found, ok = self.traps_of(EXAMPLE / "resume.pdf", Path(d, "src.txt"))
        self.assertEqual(found["dropped-symbols"], "clear")
        self.assertTrue(ok)

    def test_the_clean_example_springs_none(self):
        found, ok = self.traps_of(EXAMPLE / "resume.pdf", EXAMPLE / "resume.txt")
        self.assertEqual(set(found.values()), {"clear"})
        self.assertTrue(ok)
        found, ok = self.traps_of(EXAMPLE / "resume.pdf", None)
        self.assertEqual({s for s in found.values()} - {"skipped"}, {"clear"})
        self.assertEqual({t for t, s in found.items() if s == "skipped"},
                         {"scrambled-file-order", "fake-columns", "dates-split-from-title", "list-split-across-pages",
                          "one-word-last-lines"})
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
