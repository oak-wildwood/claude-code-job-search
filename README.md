# claude-code-job-search

Based on [Tom Colarusso's claude-code-job-search](https://github.com/Yodablues/claude-code-job-search) (MIT), and extended well past it (see [What's different from the original](#whats-different-from-the-original)). See `LICENSE` for copyright details.

A [Claude Code](https://claude.ai/code) skill that finds remote software engineering jobs — full-time or contract — filters them against your resume and salary/rate requirements, and walks you through a triage workflow — all from your terminal.

It queries public job APIs (RemoteOK, Remotive, Greenhouse, Ashby, Lever, Himalayas, the VueJobs RSS feed, and — contract mode only — We Work Remotely), applies a coarse keyword filter, then hands the results to Claude to judge real fit against your profile. You get a ranked shortlist and go through it one-by-one: apply or reject.

**Tuned for frontend and full-stack roles.** The pre-filter and the `has_frontend_work` gate drop roles whose title and job description show no frontend work (and frontend stacks you don't use), the rubric weights `frontend_fit` above `backend_fit`, and the search terms lean Vue, Angular and React. For backend or other roles, change `TECH`, `UNLEVELED_STACK` and the two `HIMALAYAS_` query lists in `find_jobs.py`, `FRONTEND_STACK` and `FRONTEND_TITLE` in `prefilter.py`, and in your `config.json` remove `has_frontend_work` from `hard_gates` and rebalance the `frontend_fit` and `backend_fit` weights under `judge_rubric.dimensions`.

## What's different from the original

**Finds more jobs, and finds them reliably**
- **Contract mode** (`--mode contract`) looks for contract, 1099 and C2C language instead of seniority, adds We Work Remotely as a source, and keeps hourly rates apart from annualized salaries.
- **Dead feeds pruned and reported.** 435 of about 620 Greenhouse, Ashby and Lever tokens were returning 404, and each fetcher swallowed the error, so a run silently searched a fraction of its list. The dead ones are gone, 79 companies found under another ATS or slug were added (about 220 company feeds today), and every run now ends with an `Unreachable feeds (N)` line. That line also caught a crash on a null location that dropped a company's whole board.
- **Salary parsing fixed.** "401k" in benefits text was read as a $401,000 salary on most postings that mentioned it.

**Judges fit better**
- **A cheap pre-filter** (`prefilter.py`) sits between gathering and Claude's judgment: it drops over-level titles, roles under the pay floor, roles with no sign of frontend work and duplicates. A typical full-time run goes from about 800 postings to under 300 to judge.
- **Stack tags from the full job description.** Claude used to see only a 700-character snippet, usually the company intro, so a role asking for Vue scored as "framework unstated". Each posting now carries the stack terms its full description names.
- **A weighted fit rubric.** Hard gates decide keep or drop; eight weighted 1–5 dimensions (frontend fit, backend fit, scope, comp, freshness, remote durability, network, company health) rank the rest into bands A to D, with freshness scored from each feed's real posting dates. Weights and bands live in `config.json`.

**Fits a real workflow**
- **`resume-cover` writes Markdown first**, with a submission-ready PDF from headless Chrome on request, replacing the python-docx path. Cover letter openings vary instead of repeating.
- **Personal settings stay out of the code.** Paths and filename patterns come from the git-ignored `config.json`, and your network list from a git-ignored `network.local.json`.
- **An optional tracker backend** (below) for anyone who keeps their search in a database.

## Skills included

### `/job-search` — Find and triage jobs

- **Two modes:** `--mode fulltime` (default) or `--mode contract` — contract mode drops the seniority requirement, requires contract/1099/C2C language instead, and adds We Work Remotely as a source. Outputs go to separate files (`job_candidates.json` vs. `job_candidates_contract.json`) so gathering one never clobbers the other.
- **Automated sourcing** from 200+ company ATS feeds + RemoteOK + Remotive + Himalayas + VueJobs (+ We Work Remotely in contract mode), parallelized
- **Coarse pre-filter** by seniority (or contract language; a full-time title that names no level is kept when the posting names Vue or Angular), role type, tech stack, and remote status
- **Claude-powered fit scoring** against your actual profile (not just keyword matching)
- **Already-applied detection** — skips companies you've already applied to (via tailored resume files on disk or a manual exclusion list), or, with the optional job-funnel backend, via its filter and company blocklist
- **Not covered:** pure W-2 staffing agencies (Kforce, TEKsystems, Insight Global, Robert Half, Dexian) and vetted marketplaces (Braintrust, Toptal) have no public feed to query — those stay a manual registration step.

### `/resume-cover` — Tailored resume & cover letter

- **Fetches the job posting** and extracts requirements automatically
- **Reads your master resume** as the single source of truth
- **Tailors the resume** — rewrites summary, reorders bullets, mirrors the JD's language
- **Writes a cover letter** with bold lead-in paragraphs mapping your experience to their requirements
- **Outputs Markdown** (source of truth) with a submission-ready PDF rendered on demand via headless Chrome
- Never fabricates experience — addresses gaps honestly

### `/resume-lint` — Does your resume PDF survive the parsers?

- **Reads your PDF with five text extractors** that resume parsers are built on (Poppler in file order and in reading order, pdfminer.six, pypdf, pdf.js)
- **Checks each one reads exactly your source text**, word for word and in order, and keeps every dated job line on one line so dates stay tied to the right job
- **Catches the quiet failures:** zero-width spaces from Google Docs, unmapped fonts, missing keywords, a lone last word, a bullet list split across a page break
- **Names eleven known traps** (vanished spaces, fake columns, dates split from the job title and more), each with its usual cause and a test PDF built from an invented resume
- **Works without source text too:** it then checks the five parsers agree with each other
- **Writes one self-contained HTML report** with page thumbnails, to open or send
- Not the commercial parsers inside Workday or Greenhouse; a real application's autofill is the final word

![The resume-lint HTML report for the invented example resume: one PDF fails because three parsers lost its word spaces, and the Known traps grid names the cause](resume-lint/docs/report.png)

See [`resume-lint/SKILL.md`](resume-lint/SKILL.md). To try it on the invented resume in `resume-lint/example/`:

```bash
cd resume-lint/scripts && npm ci && pip3 install --user pdfminer.six pypdf pikepdf
cd .. && scripts/resume-lint example/resume.pdf --source example/resume.txt --keywords scripts/keywords.example.txt --html
```

It needs Poppler (`brew install poppler` or `apt install poppler-utils`).

To check your own resume, run it from anywhere with your PDF and, if you have one, a plain-text copy of the same resume (the words you meant to put in the PDF). Without the text file it still runs, and compares the parsers with each other. If your resume is a Google Doc, use **File → Download → Plain text (.txt)** for the source and **File → Download → PDF** for the PDF, and download both again after each edit. Expect the Docs PDF to fail on zero-width spaces: Docs adds them after bullets, and they're real junk in the PDF, not a false alarm. A Markdown or Word resume saved as plain text works the same way.

Put the command on your PATH once, so `resume-lint` works from any folder: link `resume-lint/scripts/resume-lint` into any directory on your PATH (the script finds its own files through the link). For example:

```bash
ln -s ~/.claude/skills/job-search/resume-lint/scripts/resume-lint ~/.local/bin/resume-lint
```

Then:

```bash
resume-lint my-resume.pdf --source my-resume.txt --html
open resume-lint.html
```

To also flag keywords missing from the PDF, pass `--keywords my-keywords.txt` (one per line; see `resume-lint/scripts/keywords.example.txt`), or save the list as `resume-lint/scripts/keywords.txt` to use it every run. With neither, keywords aren't checked.

Or ask Claude Code with `/resume-lint` and it runs the same checks for you. To use it as its own skill, link it into your skills directory:

```bash
ln -s ~/.claude/skills/job-search/resume-lint ~/.claude/skills/resume-lint
```

## Installation

```bash
# Clone into your Claude Code skills directory
git clone https://github.com/oak-wildwood/claude-code-job-search ~/.claude/skills/job-search
```

### Job search setup

Edit the CONFIG section at the top of `find_jobs.py`:

- `SENIORITY`, `ROLE`, `TECH` — coarse keyword filters for titles and descriptions (fulltime mode)
- `CONTRACT_TERMS` — coarse keyword filter that replaces `SENIORITY` in contract mode
- `requirements.salary_floor` (in `config.json`) — postings whose disclosed pay tops out below this are dropped (100000 when unset); `requirements.min_salary` is the target the rubric scores pay against
- `WWR_FEEDS` — We Work Remotely RSS category URLs queried in contract mode
- `GREENHOUSE`, `ASHBY`, `LEVER` — company ATS tokens (200+ included, add more freely — unknown tokens are skipped; used in both modes)
- `MANUAL_APPLIED` — set of company name tokens to exclude (already applied)
- `APPLIED_DIR` — directory to scan for tailored resume/cover letter files (auto-exclusion)

Both of the last two are kept for users without job-funnel and are skipped when `config.json` has a `job_funnel` section.

### Optional: job-funnel backend

job-funnel is the author's personal job-search tracker (a CLI and web UI over SQLite). It isn't public, so most users can skip this. With a `job_funnel` section in `config.json`, a run filters out postings already applied to or passed on, records each pick with its rubric scores, and ends with a link to the tracker's To Apply page instead of a terminal triage. `SKILL.md` documents the section and the commands it uses. Set `cli` to an absolute path (`~` is not expanded), and point it at a pinned checkout rather than a working tree, so unmerged branches never touch real data.

**Without a `job_funnel` section, nothing changes**, and `config.example.json` deliberately leaves it out.

### Resume & cover letter setup

```bash
cd ~/.claude/skills/job-search/resume-cover
cp config.example.json config.json
```

Edit `config.json` with your details:

```json
{
  "name": "Your Name",
  "location": "City, State",
  "email": "you@example.com",
  "phone": "555-555-5555",
  "linkedin": "linkedin.com/in/your-profile",
  "website": "yoursite.com",
  "github": "github.com/you",
  "source_resume": "/path/to/Your_Resume.md",
  "output_dir": "/path/to/output/directory"
}
```

## Usage

In Claude Code, just say:

```
find me jobs
```

Or any variation: "go find jobs", "any new roles", "search for jobs".

For contract work, say so explicitly: "find me contract work" / "go find
contract roles" (runs `find_jobs.py --mode contract`, a separate lane from
the full-time search).

Claude will:
1. Run the gather script to pull fresh postings
2. Read the results and aggressively filter against your profile
3. Present a ranked shortlist
4. Walk through each match for you to apply or reject

When you say "apply" on a role:

```
/resume-cover <job-posting-url>
```

Claude will fetch the JD, tailor your resume and cover letter, and output Markdown files (plus PDFs, ready to submit).

## Requirements

- [Claude Code](https://claude.ai/code) (CLI, desktop app, or IDE extension)
- Python 3.8+ (stdlib only — no pip installs needed) for `/job-search` and `/resume-cover`
- `/resume-lint` only: Python 3.9+ with `pdfminer.six`, `pypdf` and `pikepdf`, Node 18+, and Poppler (see its section above)
- Google Chrome or Chromium (macOS only, for PDF rendering via `--pdf`; Markdown output works without it)

## Adding company ATS feeds

The script queries company career pages via their public ATS APIs. To add companies, put their board token/name in the appropriate list in `find_jobs.py`:

- **Greenhouse**: The URL slug from `boards.greenhouse.io/{token}` — e.g. `"stripe"`, `"discord"`
- **Ashby**: The company name from their job board — e.g. `"Linear"`, `"Vercel"`
- **Lever**: The URL slug from `jobs.lever.co/{token}` — e.g. `"netflix"`

Unknown or invalid tokens are silently skipped, so it's safe to add speculative entries. 200+ companies are included out of the box.

## How it works

```
"find me jobs"
    │
    ├── find_jobs.py              # GATHER: hits APIs, coarse keyword filter
    │   └── job_candidates.json   # raw candidates (gitignored)
    │
    └── Claude (SKILL.md)         # JUDGE: reads candidates, scores fit,
                                  # presents shortlist, drives triage

/resume-cover <url>
    │
    ├── WebFetch                  # Fetch & parse the job posting
    ├── Source resume             # Read master resume as truth
    ├── Claude                    # Tailor content to the JD
    └── generate_resume_cover.py  # Write .md (+ .pdf via headless Chrome)
```

## License

MIT
