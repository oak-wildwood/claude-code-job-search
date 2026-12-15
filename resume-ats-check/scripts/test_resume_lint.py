"""Tests for the resume-lint command: python3 -m unittest test_resume_lint (in scripts/).
The end-to-end tests run on example/ and are skipped when Poppler or pdf.js isn't installed."""
import io, json, shutil, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

import report
from resume_lint import build_parser, failed, main, parse_spec, passed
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


if __name__ == "__main__":
    unittest.main()
