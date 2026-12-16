"""Tests for the resume-lint command: python3 -m unittest test_resume_lint (in scripts/).
The end-to-end tests run on example/ and are skipped when Poppler or pdf.js isn't installed."""
import io, json, shutil, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import report
import resume_lint
from resume_lint import agreement, build_parser, consensus, failed, main, parse_spec, passed
from verify import translate

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "example"
TOOLS = shutil.which("pdftotext") and (HERE / "node_modules" / "pdfjs-dist").exists()


class Specs(unittest.TestCase):
    def test_bare_path_is_a_candidate(self):
        self.assertEqual(parse_spec("resume.pdf"), ("designed", "resume.pdf"))

    def test_kind_prefix(self):
        self.assertEqual(parse_spec("plain:out/plain.pdf"), ("plain", "out/plain.pdf"))
        self.assertEqual(parse_spec("tailored:a.pdf"), ("tailored", "a.pdf"))

    def test_any_word_is_a_kind(self):
        for kind in ["Designed", "v2", "tailored-acme"]:
            self.assertEqual(parse_spec(f"{kind}:x.pdf"), (kind, "x.pdf"))

    def test_paths_that_only_look_like_kinds(self):
        self.assertEqual(parse_spec("C:\\cv.pdf"), ("designed", "C:\\cv.pdf"))  # uppercase drive letter
        with tempfile.TemporaryDirectory() as d:
            odd = Path(d) / "cv:final.pdf"
            odd.write_bytes(b"")
            self.assertEqual(parse_spec(str(odd)), ("designed", str(odd)))  # an existing file wins


class Args(unittest.TestCase):
    def test_json_and_html_paths_are_optional(self):
        a = build_parser().parse_args(["r.pdf", "--source", "s.txt", "--json", "--html"])
        self.assertEqual((a.json, a.html), ("resume-lint.json", "resume-lint.html"))
        a = build_parser().parse_args(["r.pdf", "--source", "s.txt", "--json", "o.json"])
        self.assertEqual((a.json, a.html), ("o.json", None))

    def test_verify_ref_is_source(self):
        self.assertEqual(translate(["--ref", "a.txt", "--ref=b.txt", "--refx"]), ["--source", "a.txt", "--source=b.txt", "--refx"])


class Refusals(unittest.TestCase):
    """Usage errors exit 2 before anything is read or written."""

    def refuse(self, *argv):
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as cm:
            main(list(argv))
        self.assertEqual(cm.exception.code, 2)
        return err.getvalue()

    def test_json_swallowing_a_pdf_is_refused_and_the_pdf_kept(self):
        with tempfile.TemporaryDirectory() as d:
            a, b, src = Path(d, "a.pdf"), Path(d, "b.pdf"), Path(d, "s.txt")
            for f in (a, b, src):
                f.write_text("x")
            self.assertIn("must end in .json", self.refuse("--source", str(src), "--json", str(a), str(b)))
            self.assertIn("must end in .html", self.refuse("--source", str(src), "--html", str(a), str(b)))
            self.assertEqual(a.read_text(), "x")

    def test_output_onto_an_input_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            pdf, src = Path(d, "a.pdf"), Path(d, "s.json")
            pdf.write_text("x")
            src.write_text("x")
            self.assertIn("overwrite an input", self.refuse(str(pdf), "--source", str(src), "--json", str(src)))

    def test_missing_files_are_usage_errors(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "s.txt")
            src.write_text("x")
            self.assertIn("no such file", self.refuse(f"{d}/nope.pdf", "--source", str(src)))
            self.assertIn("no such file", self.refuse(str(src), "--source", f"{d}/nope.txt"))


def result(pages=2, fonts_ok=True, layout=(), **ex):
    e = {"status": "exact", "junk": [], "keywords_missing": [], "lines_broken": []} | ex
    return {"extractors": [e], "pages": pages, "fonts": [{"name": "F", "ok": fonts_ok}], "layout": list(layout)}


class Verdict(unittest.TestCase):
    def test_passes_when_every_check_is_clean(self):
        self.assertTrue(passed(result(), pages=2))
        self.assertTrue(passed(result(status="case"), pages=None))

    def test_each_gate_fails(self):
        self.assertFalse(passed(result(pages=3), pages=2))
        self.assertFalse(passed(result(fonts_ok=False)))
        self.assertFalse(passed(result(layout=["SHORT LAST LINE p1"])))
        self.assertFalse(passed(result(status="differs")))
        self.assertFalse(passed(result(junk=["U+200B"])))
        self.assertFalse(passed(result(keywords_missing=["React"])))
        self.assertFalse(passed(result(lines_broken=["Engineer · 2021"])))

    def test_plain_baseline_never_fails_the_run(self):
        rep = {"pdfs": [{"kind": "plain", "passed": False}, {"kind": "designed", "passed": True}]}
        self.assertEqual(failed(rep), [])
        rep["pdfs"][1]["passed"] = False
        self.assertEqual(len(failed(rep)), 1)


@unittest.skipUnless(TOOLS, "needs Poppler and pdf.js (npm ci in scripts/)")
class EndToEnd(unittest.TestCase):
    def run_lint(self, *args):
        with redirect_stdout(io.StringIO()) as out:
            code = main([str(EXAMPLE / "resume.pdf"), "--source", str(EXAMPLE / "resume.txt"), *args])
        return code, out.getvalue()

    def test_example_passes_and_writes_json_and_html(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = self.run_lint("--keywords", str(HERE / "keywords.example.txt"),
                                      "--json", f"{d}/r.json", "--html", f"{d}/r.html")
            self.assertEqual(code, 0, out)
            rep = json.loads(Path(d, "r.json").read_text())
            self.assertEqual((rep["tool"], rep["pdfs"][0]["kind"]), ("resume-lint", "designed"))
            self.assertTrue(rep["pdfs"][0]["passed"])
            self.assertEqual(len(rep["pdfs"][0]["extractors"]), 5)
            page = Path(d, "r.html").read_text()
            self.assertIn("Resume Lint", page)
            self.assertIn("resume-lint " + rep["version"], page)
            self.assertEqual(page, report.render([rep]))  # --html is report.py on the same JSON

    def test_wrong_page_count_fails_with_exit_1(self):
        code, out = self.run_lint("--pages", "2")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)


class NoSource(unittest.TestCase):
    def test_agreement_is_100_only_for_the_same_words(self):
        self.assertEqual(agreement(["Led", "the", "team"], ["led", "the", "team"]), 100)
        self.assertEqual(agreement("a b c d".split(), "a b d c".split()), 75)
        self.assertEqual(agreement(["w"] * 400, ["w"] * 399), 99)  # rounds down, never up to 100
        self.assertEqual(agreement([], ["a"]), 0)

    def test_consensus_is_the_majority_reading(self):
        streams = [("A", "x y".split()), ("B", "X Y".split()), ("C", "y x".split())]
        self.assertEqual(consensus(streams), (["x", "y"], ["A", "B"]))

    def test_no_majority_means_no_consensus(self):
        self.assertEqual(consensus([("A", ["a"]), ("B", ["b"])]), (None, []))
        two_two_one = [("A", ["a"]), ("B", ["a"]), ("C", ["b"]), ("D", ["b"]), ("E", ["c"])]
        self.assertEqual(consensus(two_two_one), (None, []))
        self.assertEqual(consensus([]), (None, []))

    def test_source_is_optional(self):
        a = build_parser().parse_args(["r.pdf"])
        self.assertIsNone(a.source)


@unittest.skipUnless(TOOLS, "needs Poppler and pdf.js (npm ci in scripts/)")
class NoSourceEndToEnd(unittest.TestCase):
    def fake_lint(self, readings):
        real = resume_lint.EXTRACTORS
        resume_lint.EXTRACTORS = [(n, d, (lambda pdf, t=t: t)) for (n, d, _), t in zip(real, readings)]
        try:
            return resume_lint.lint([str(EXAMPLE / "resume.pdf")], None)
        finally:
            resume_lint.EXTRACTORS = real

    def test_a_pdf_with_no_text_fails(self):
        pdf = self.fake_lint([""] * 5)["pdfs"][0]
        self.assertFalse(pdf["passed"])
        self.assertIn("NO TEXT: no parser read any words", pdf["layout"])

    def test_without_a_majority_every_parser_fails(self):
        rep = self.fake_lint(["a b", "a b", "b a", "b a", "c"])
        pdf = rep["pdfs"][0]
        self.assertFalse(pdf["passed"])
        self.assertEqual(pdf["consensus"], {"parsers": [], "words": None})
        self.assertEqual({e["status"] for e in pdf["extractors"]}, {"no-consensus"})
        self.assertIn("no reading shared by most parsers", report.render([rep]))

    def test_job_lines_are_skipped(self):
        text = (EXAMPLE / "resume.txt").read_text()
        pdf = self.fake_lint([text] * 5)["pdfs"][0]
        self.assertTrue(pdf["passed"])
        self.assertEqual({(e["lines_total"], tuple(e["lines_broken"])) for e in pdf["extractors"]}, {(0, ())})

    def test_example_passes_with_full_agreement(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as out:
            code = main([str(EXAMPLE / "resume.pdf"), "--json", f"{d}/r.json", "--html", f"{d}/r.html"])
            rep = json.loads(Path(d, "r.json").read_text())
            page = Path(d, "r.html").read_text()
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual((rep["mode"], rep["ref_words"]), ("parsers", None))
        pdf = rep["pdfs"][0]
        self.assertEqual(len(pdf["consensus"]["parsers"]), 5)
        self.assertTrue(all(v == 100 for row in pdf["agreement"]["percent"] for v in row))
        self.assertTrue(all(e["lines_total"] == 0 for e in pdf["extractors"]))
        self.assertIn("Do the parsers agree with each other?", page)
        self.assertIn("needs --source", page)

    def test_one_parser_reading_differently_fails(self):
        real = resume_lint.EXTRACTORS
        text = (EXAMPLE / "resume.txt").read_text()
        scrambled = " ".join(reversed(text.split()))
        fake = [(n, d, (lambda pdf, t=text: t)) for n, d, _ in real[:4]] + [(real[4][0], real[4][1], lambda pdf: scrambled)]
        resume_lint.EXTRACTORS = fake
        try:
            rep = resume_lint.lint([str(EXAMPLE / "resume.pdf")], None)
        finally:
            resume_lint.EXTRACTORS = real
        pdf = rep["pdfs"][0]
        self.assertFalse(pdf["passed"])
        self.assertEqual(pdf["consensus"]["parsers"], [n for n, _, _ in real[:4]])
        self.assertEqual([e["status"] for e in pdf["extractors"]], ["exact"] * 4 + ["differs"])
        self.assertLess(pdf["agreement"]["percent"][0][4], 100)
        self.assertIn("Most parsers read", report.render([rep]))


if __name__ == "__main__":
    unittest.main()
