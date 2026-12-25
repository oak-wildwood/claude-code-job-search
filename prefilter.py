#!/usr/bin/env python3
"""
prefilter.py -- cheap second-pass filter between find_jobs.py's coarse gather
and Claude's judge step. Drops over-level titles, enforces the salary floor
(keeping undisclosed as plausible), drops roles with no sign of frontend work,
and dedupes by (company, title).

Usage:
    python3 prefilter.py [in_path] [out_path] [--min-salary N]
Defaults: in_path=job_candidates.json, out_path=job_candidates_prefiltered.json, both
resolved relative to this script's directory. min-salary is requirements.salary_floor
in config.json, or 100000 without one. It drops a posting only when the top of its
disclosed pay is lower; requirements.min_salary is the target the judge scores against.
"""

import argparse
import json
import re
from pathlib import Path

OVER_LEVEL_TERMS = [
    "principal", "distinguished", "director", "vp ", "head of",
    "manager", "architect", "tech lead", "technical lead", "lead engineer",
]


def is_over_level(title):
    tl = title.lower()
    return any(term in tl for term in OVER_LEVEL_TERMS)


# A role with no sign of frontend work: its full JD names no frontend framework (find_jobs.py's
# `stack`) and its title isn't a frontend-shaped one. A role whose title or JD shows frontend
# work without naming a framework is kept for the judge, who scores the framework as unstated.
# `frontend` is frontend work described in words ("front-end", "full stack", "client-side",
# "UI"), so a generic title whose JD describes frontend work without a framework is kept.
FRONTEND_STACK = {"vue", "angular", "react", "svelte", "frontend"}
FRONTEND_TITLE = re.compile(
    r"front\s*-?\s*end|full\s*-?\s*stack|\bweb(?:site|flow)?\b|\bui\b|\bux\b|user interface|"
    r"design (?:engineer|systems?)|product engineer|javascript|typescript|client\s*-?\s*side", re.I)


def no_frontend_signal(j):
    # Records from an older gather have no `stack`; keep them rather than guess.
    if "stack" not in j:
        return False
    return not (FRONTEND_STACK & set(j["stack"])) and not FRONTEND_TITLE.search(j["title"])


DEFAULT_SALARY_FLOOR = 100_000


def salary_floor(config_path):
    """requirements.salary_floor from config.json, or DEFAULT_SALARY_FLOOR when the file or key is missing."""
    try:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return DEFAULT_SALARY_FLOOR
    floor = (config.get("requirements") or {}).get("salary_floor")
    return DEFAULT_SALARY_FLOOR if floor is None else floor


def salary_ok(salary, floor):
    return salary is None or salary >= floor


def norm_title(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())


def main():
    here = Path(__file__).parent
    parser = argparse.ArgumentParser()
    parser.add_argument("in_path", nargs="?", default=str(here / "job_candidates.json"))
    parser.add_argument("out_path", nargs="?", default=str(here / "job_candidates_prefiltered.json"))
    parser.add_argument("--min-salary", type=int, default=None)
    args = parser.parse_args()
    floor = salary_floor(here / "config.json") if args.min_salary is None else args.min_salary

    data = json.loads(Path(args.in_path).read_text(encoding="utf-8"))

    seen = set()
    out = []
    dropped = {"level": 0, "salary": 0, "no frontend": 0, "duplicate": 0}
    for j in data:
        if is_over_level(j["title"]):
            dropped["level"] += 1
            continue
        if not salary_ok(j["salary"], floor):
            dropped["salary"] += 1
            continue
        if no_frontend_signal(j):
            dropped["no frontend"] += 1
            continue
        key = (j["company"].lower(), norm_title(j["title"]))
        if key in seen:
            dropped["duplicate"] += 1
            continue
        seen.add(key)
        out.append(j)

    Path(args.out_path).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{len(data)} -> {len(out)} after the pre-filter; dropped "
          + ", ".join(f"{n} {why}" for why, n in dropped.items()))


if __name__ == "__main__":
    main()
