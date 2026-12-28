# Setup prompt — copy, paste to your agent, fill the brackets

Paste everything in the block below to your AI agent (Muse or similar,
with shell + browser access). It sets up the same approval-gated auto-apply
system described in this repo, personalised to you.

```text
Set up an approval-gated auto-apply system for my job search, end to end.
Do not merely explain it — implement, configure and verify it.

ABOUT ME
- Name: [your name]
- Current role/company: [e.g. SDE 2 at <company>, <city>]
- Experience: [years], stack: [e.g. Java, Kotlin, Python, Kafka, AWS]
- Education: [degree, school, year]
- Resume: [path or attach the PDF]
- Target roles: [e.g. Senior Backend Engineer]
- Target regions: [e.g. EU/US remote with sponsorship, plus India senior roles]
- Salary target: [your range]; floor below which to skip: [floor]
- Relocation: [yes/no, constraints]; sponsorship needed: [yes/no]
- Notice period: [days]; earliest start: [date]
- LinkedIn: [url]; GitHub: [url]
- Companies already applied to / in process (exclude): [list]

BUILD THIS
1. Answers bank + criteria. Create profile.yaml from my resume and the
   details above, and criteria.yaml with hard filters (title match/blocklist,
   seniority, salary floor, excluded companies, rate limits). Any field I
   have not given you goes under needs_user — never invent an answer, and
   the engine must refuse to submit while required fields are unset.
   Never store passwords or OTPs in any file; gitignore profile.yaml,
   queue.json, runs/, screenshots, .env and resume PDFs.

2. Engine with safety invariants enforced in code and unit-tested:
   - dry-run by default (fill + screenshot, no submit);
   - approval gate: submit refused unless the queued job is "approved";
   - incomplete profile blocks submission;
   - hard filters keep off-target jobs out of the queue entirely;
   - rate limits: a few applications/day/portal, human-paced delays;
   - unknown screening question, OTP, login or CAPTCHA pauses the job
     resumably and pings me in chat with the exact question — never guess,
     never use a CAPTCHA-solving service.

3. Portal registry. Research Fortune 500 companies and startups/scaleups
   with 1,000+ employees that hire in [my country], and write portals.yaml:
   company, segment, exact careers URL (from search results, never guessed),
   ATS platform (greenhouse/lever/ashby/workday/etc., or "unknown" if
   unverified), India-hiring evidence, relevance to my profile. Summarise
   counts by ATS platform — that decides build order.

4. Portal scripts, built the browser-first way. For each common site
   (LinkedIn Easy Apply, Indeed, Naukri, Wellfound) and each major ATS
   platform from the registry (Greenhouse, Lever, Ashby, Workday):
   first run it once with me in the live browser (I log in / approve OTP)
   to map the real flow, then convert that map into a script —
   adapters/<portal>/adapter.py for flow, adapters/<portal>/selectors.yaml
   for every selector, separate from code. On any failed run, save
   screenshot + HTML + failure report, tweak the broken selector (small
   diff), and re-run dry-run. One engine per ATS platform, not per company.

5. Workflow. Collect my preferences/data once (step 1), find matching roles
   on the registry + aggregators, show me an approval queue with a fit
   reason per job, show an autofill preview of exactly what will be filled,
   submit only what I approve, then inform me after every application with
   confirmation text + screenshot and log it in an applications tracker
   (pipeline stages, next action, stale flags). Re-check my email for
   status changes and update the tracker.

6. Safety warnings to surface to me: automated applying on LinkedIn
   carries real account-restriction risk — keep volume low, pace like a
   human, stop on any warning/CAPTCHA and ping me. Same caution, lesser
   degree, for other aggregators. ATS-hosted forms are the low-risk layer.

VERIFY BEFORE CALLING IT DONE
- Unit tests pass for: approval gate, dry-run refusal, incomplete-profile
  refusal, criteria exclusions, needs_user ping payload.
- One dry-run against a real (approved-by-me) posting fills correctly and
  screenshots the preview; nothing submitted.
- Show me: file tree, registry counts by ATS, what is still needs_user,
  and which portal you recommend building first.
```

## After setup

- Approve jobs in batches from the queue; expect a ping only for OTP /
  missing info and after each submission.
- When a portal redesign breaks a script, the failure report in `runs/`
  tells your agent exactly which selector to tweak.
- Keep `profile.yaml` current (notice period, salary floor, exclusions) —
  it is the single source of truth every form is filled from.
