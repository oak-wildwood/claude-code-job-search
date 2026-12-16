#!/usr/bin/env python3
"""The original entry point, kept so existing commands keep working: same as resume-lint,
with --ref for --source. Writes JSON with --json; render HTML with report.py, or use
resume-lint --html.

Usage:
  verify.py --ref doc.txt --label Fullstack --json out/report-fullstack.json \\
            [--pages 2] [--keywords keywords.txt] designed:resume.pdf "plain:/path/to/plain.pdf"
"""
import sys

from resume_lint import *  # noqa: F401,F403  (re-exported for older imports)
from resume_lint import main


def translate(argv):
    """--ref is resume-lint's --source; everything else is the same flag."""
    return ["--source" + a[5:] if a == "--ref" or a.startswith("--ref=") else a for a in argv]


if __name__ == "__main__":
    sys.exit(main(translate(sys.argv[1:]), prog="verify.py"))
