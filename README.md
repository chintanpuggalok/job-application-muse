# Auto Apply — agent-assisted job applications with an approval gate

An agent (Muse, or any coding agent with browser access) uses your resume
to apply to job portals and LinkedIn for you — but **nothing is ever submitted
without your approval of that specific job**, and you are informed after every
application with confirmation evidence. When a run needs information only you
have (OTP, login, CAPTCHA, an unknown screening question), it pauses
resumably and pings you instead of guessing.

## Architecture

```mermaid
flowchart TD
    A[Collect preferences + data<br/>profile.yaml answers bank + criteria.yaml filters] --> B[Find matching roles<br/>portal registry: Fortune 500 + startups 1000+ hiring in India,<br/>plus LinkedIn / Indeed / Naukri / Wellfound]
    B --> C{Passes hard filters?<br/>title, exclusions, salary floor}
    C -- no --> X[Rejected, never queued]
    C -- yes --> D[Approval queue<br/>fit reason shown to you]
    D -- you skip --> X
    D -- you approve --> E[Autofill preview<br/>exactly what will be filled, per field]
    E --> F[Dry-run fill + screenshot]
    F --> G{Blocker?<br/>OTP / login / CAPTCHA / unknown question}
    G -- yes --> H[needs_user.json -> agent pings you in chat<br/>job paused, resumable]
    H --> F
    G -- no --> I[Submit - live mode only,<br/>approved status required]
    I --> J[Inform you: confirmation text + screenshot<br/>logged in applications tracker]
    F -- run fails --> K[Failure capture: screenshot + HTML + report]
    K --> L[Tweak selectors.yaml - small diff]
    L --> F
```

Two surfaces sit on top of this engine:

- **Auto Apply space (control panel)** — target criteria, approval queue with
  fit reasons, applications log, per-portal script status, and a "needs you"
  inbox for missing info / OTP / login blocks.
- **Job Applications space (tracker)** — pipeline board (Waiting on me /
  Applied / Screening / Interviewing / Offer / Closed), next action per card,
  refreshed from email status changes.

## Workflow

1. **Collect preferences and data once** — target roles, locations, salary
   floor, sponsorship, notice period, LinkedIn/GitHub, screening answers go
   into `profile.yaml` (the answers bank) and `criteria.yaml` (hard filters).
   Unknown fields are marked `needs_user`; the engine refuses to submit while
   required ones are unset. It never invents an answer.
2. **Find roles** — hourly sweep, LinkedIn excluded. Primary discovery is
   search-engine `site:` queries against ATS boards
   (`site:job-boards.greenhouse.io`, `site:jobs.ashbyhq.com`,
   `site:jobs.lever.co`, `site:myworkdayjobs.com`,
   `site:jobs.smartrecruiters.com`) with title ORs, location
   (remote/hybrid, India/APAC/Singapore/EU/US), stack terms, `-intern`,
   and `after:<recent date>` for fresh postings — apply early, on the
   canonical ATS form. Plus the portal registry (`portals.yaml` +
   `portals-singapore.yaml`: 137 companies) and aggregators (Indeed,
   Naukri, Wellfound, MyCareersFuture). Salaries show original currency
   plus an approximate INR equivalent (₹ lakh/yr, rate labelled);
   unlisted salary is assumed to fit and never penalised.
3. **Knockout pre-check + approval** — before applying, work
   authorisation, location, mandatory experience and screening answers
   are checked against the answers bank so auto-rejecting roles are
   skipped, not burned. Accurate terminology only — no keyword stuffing
   or hidden text; clean, parseable resume; outcomes tracked and fit
   scoring adjusted from responses. Fit ≥ 75 auto-applies with
   inform-after; below 75 waits in a swipe deck (right = apply,
   left = skip, undo grace window). Resume upload to application sites
   is whitelisted; other documents still need approval.
4. **Autofill preview + dry-run** — the form is filled from the answers bank
   and screenshotted; you can see exactly what will be submitted.
5. **Submit** — live mode only, approved jobs only, rate-limited and
   human-paced.
6. **Inform you** — confirmation text + screenshot after every application;
   status lands in the applications tracker.
7. **OTP / missing info** — the run writes `needs_user.json` and pauses; your
   agent pings you in chat, you answer, the same job resumes. Secrets are
   passed in-memory for that run only, never written to disk.

## How portal scripts are built

For each common site, the script is built the same way:

1. **Run it once in the browser** — the agent walks one real application flow
   in a live browser (you log in / approve OTP), mapping pages, fields and
   blockers.
2. **Convert to a script** — flow goes in `adapters/<portal>/adapter.py`,
   every selector in `adapters/<portal>/selectors.yaml`, separate from code.
3. **Tweak on failure** — a failed run saves screenshot + HTML + a failure
   report under `runs/<timestamp>-<job>/`; the fix is usually a one-line
   selector change, then re-run dry-run.

Key insight: most companies don't have bespoke forms — they use an ATS.
One form engine per ATS platform (Greenhouse, Lever, Ashby, Workday, …)
covers hundreds of companies, so the registry is grouped by ATS and those
engines are built first. Aggregators (LinkedIn Easy Apply, Indeed, Naukri,
Wellfound) get their own adapters.

## Quickstart

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
cp profile.example.yaml profile.yaml     # fill in; clear needs_user fields
cp criteria.example.yaml criteria.yaml   # set filters, exclusions, limits
cp queue.example.json queue.json

.venv/bin/python run.py add --portal greenhouse --company Acme \
  --title "Senior Backend Engineer" --url <apply-url>
.venv/bin/python run.py list
.venv/bin/python run.py approve <job-id>
.venv/bin/python run.py run <job-id>          # dry-run: fill + screenshot
.venv/bin/python run.py run <job-id> --live   # submit (approved jobs only)
.venv/bin/python tests/test_engine.py         # safety invariants
```

## Safety model

Enforced in `engine/core.py` and unit-tested, not left to agent discretion:

- **Dry-run default ON** — fill-and-screenshot only; submit is refused.
- **Approval gate** — submit refused unless the queue job is `approved`.
- **Incomplete profile = no submit** — unresolved `needs_user` fields block.
- **Hard filters** — title match/blocklist, already-applied companies
  excluded, salary floor; failing jobs never enter the queue.
- **Rate limits** — few applications per day per portal, human-paced delays.
- **No secrets on disk** — passwords/OTPs never written to files; `.gitignore`
  covers `profile.yaml`, `queue.json`, `runs/`, screenshots, `.env`.
- **Unknown question = pause and ping**, never guess on an application.
- **LinkedIn warning** — automated applying on LinkedIn carries real
  account-restriction risk. Keep volume low, pace like a human, and stop on
  any warning/CAPTCHA. See `DECISIONS.md`.

## Layout

```
profile.example.yaml    answers bank template (copy to profile.yaml)
criteria.example.yaml   hard filters, exclusions, rate limits template
portals.yaml            Fortune 500 + startup(1000+) India-hiring registry
engine/core.py          gate, criteria, run log, failure capture, ping protocol
engine/adapter.py       portal adapter interface + shared submit/blocker logic
adapters/<portal>/      adapter.py (flow) + selectors.yaml (selectors)
run.py                  CLI: add / list / approve / run
tests/test_engine.py    safety invariant tests
DECISIONS.md            why it is built this way
docs/connectors.md      connectors, auth model, what each portal needs
SETUP_PROMPT.md         copy-paste prompt to have your agent set this up
```

Personal files (`profile.yaml`, `criteria.yaml`, `queue.json`, `runs/`,
`needs_user.json`, resume PDFs) are gitignored and must never be committed.
