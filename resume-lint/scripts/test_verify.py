"""Unit tests for verify.py's pure checks. No PDF tools needed: python3 -m unittest test_verify"""
import unittest

from resume_lint import compare, dated_lines, is_bullet, keywords_missing, lines_intact, tokens


class Tokens(unittest.TestCase):
    def test_strips_punctuation_and_bullets(self):
        self.assertEqual(tokens("● Led the rebuild, (fast). · 2021"), ["Led", "the", "rebuild", "fast", "2021"])


class DatedLines(unittest.TestCase):
    REF = "\n".join([
        "Senior Engineer · Acme Widgets · 2021 to 2025",
        "Full-stack engineer with ten years of work since 2015 building web products from first prototype to steady operations.",
        "* Shipped the 2023 redesign",
        "- Moved deploys in 2022",
        "• Cut costs in 2020",
        "Skills",
    ])

    def test_keeps_short_job_lines_only(self):
        self.assertEqual(dated_lines(self.REF), ["Senior Engineer · Acme Widgets · 2021 to 2025"])

    def test_wrapped_prose_is_not_held_to_one_line(self):
        pdf = "Senior Engineer · Acme Widgets · 2021 to 2025\nFull-stack engineer with ten years of work since\n2015 building web products"
        self.assertEqual(lines_intact(pdf, dated_lines(self.REF)), (1, []))

    def test_job_line_split_across_lines_is_broken(self):
        ok, broken = lines_intact("Senior Engineer · Acme Widgets\n2021 to 2025", dated_lines(self.REF))
        self.assertEqual(ok, 0)
        self.assertEqual(len(broken), 1)

    def test_bullet_markers(self):
        for line in ["* a", "- a", "• a", "● a", "  * a"]:
            self.assertTrue(is_bullet(line), line)
        self.assertFalse(is_bullet("2021-2025 role"))


class Compare(unittest.TestCase):
    def test_exact_case_and_differs(self):
        self.assertEqual(compare(["Skills", "React"], ["Skills", "React"])[0], "exact")
        self.assertEqual(compare(["Skills", "React"], ["SKILLS", "React"])[0], "case")
        status, diffs = compare(["cutting", "page", "load"], ["cutting", "the", "page", "load"])
        self.assertEqual(status, "differs")
        self.assertEqual(diffs[0]["op"], "insert")


class Keywords(unittest.TestCase):
    def test_whole_words_case_ignored(self):
        flat = "SKILLS: TYPESCRIPT, React, ASP.NET, Node.js"
        self.assertEqual(keywords_missing(flat, ["TypeScript", "React", "Node.js"]), [])
        self.assertEqual(keywords_missing(flat, [".NET"]), [".NET"])  # ASP.NET is not .NET on its own
        self.assertEqual(keywords_missing("Reactive", ["React"]), ["React"])


if __name__ == "__main__":
    unittest.main()
