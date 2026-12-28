# SmartRecruiters adapter

Built 2026-12-29 from one supervised dry-run browser mapping run (live
site, via Muse browser), then verified end-to-end against an offline
replica of the observed form (`tests/test_smartrecruiters_fixture.py`:
fill, expanders, resume upload, screenshot, missing-info pause).
A scripted live dry-run from this VM (`adapters/smartrecruiters/dry_run.py`,
logs in `runs/`) currently fails at navigation with
`net::ERR_TUNNEL_CONNECTION_FAILED` — headless Chromium egress from the
VM cannot reach jobs.smartrecruiters.com, even with the proxy env passed
explicitly. That is an environment limit, not a selector failure; the
supervised browser reached the form fine. Re-run `dry_run.py` wherever
browser egress works (or map via Muse browser) before first live use.
Nothing has been submitted.

## Mapped flow (observed, Freshworks board)

1. Company board `careers.smartrecruiters.com/<Company>` → search → job
   posting on `jobs.smartrecruiters.com/<Company>/<id>-<slug>`.
   Mapped job: Freshworks "Lead Software Engineer - Full Stack",
   Hyderabad, India.
2. Apply button is labelled **"I'm interested"** (twice on the posting).
3. One-click "Easy apply" profile page
   (`/oneclick-ui/company/<Company>/publication/<uuid>`), no login wall,
   OTP or CAPTCHA observed. Sections: Easy Apply (resume-parse upload or
   "Apply With Indeed"), Personal information (First/Last name*, Email*,
   Confirm your email*, City* autocomplete, Phone number* with country
   code pre-set to India +91), Experience* ("+ Add": Title*, Company,
   Office location, Description, From*/To* date pickers, "I currently
   work here"), Education* ("+ Add": Institution*, Major, Degree, School
   location, Description, optional From/To), Your Profiles (LinkedIn /
   Facebook / X / Website, all optional), Resume* (second file upload,
   10MB), Message to the Hiring Team (optional).
4. Primary button is **"Next"** — multi-step flow; screening/consent/
   submit are on a later step that has **not yet been observed**, because
   reaching it requires the required phone number and experience dates
   that are still missing from `profile.yaml`. The adapter therefore
   pauses with `NeedsUser(info)` after filling/uploading/screenshotting,
   and its post-"Next" handling (unknown required question → pause,
   submit only through the approval gate, confirmation-text check) is
   implemented but unverified until those fields are supplied.

Full field map: `selectors.yaml` in this directory.

## Data the script reads

- `~/workspace/auto-apply/profile.yaml` — name, email, location (city),
  phone, current role/company, education, answers (LinkedIn/portfolio/
  why-this-company only if approved there; never invented).
- Optional structured entries in profile.yaml for exact form filling:
  `experience: [{title, company, location, from, to, current, description}]`
  and `education_entry: {institution, major, degree, location, from, to}`.
  Without `experience`, the current role/company is pre-filled but the
  missing From date blocks progress (by design — dates are not guessed).
- Resume: `~/workspace/auto-apply/resume.pdf` preferred, else
  `profile.resume_path`. Phone number and resume path are never logged.

## Run it (dry-run default; approval gate enforced for live)

```bash
cd ~/workspace/auto-apply
.venv/bin/python run.py add --portal smartrecruiters --company Freshworks \
  --title "Lead Software Engineer - Full Stack" --url <job-url>
.venv/bin/python run.py list
.venv/bin/python run.py approve <job-id>   # the user's call, via the Space
.venv/bin/python run.py run <job-id>       # dry-run: fill + screenshot, stop
.venv/bin/python run.py run <job-id> --live
```

Run logs, `dry-run-filled.png` and failure captures land in
`runs/<timestamp>-<job-id>/`. On failure, diff `failure.html` against
`selectors.yaml`, tweak the smallest selector/label, re-run dry-run.

## Known blockers to first live run

- `profile.yaml` needs_user still unresolved (phone, notice period,
  LinkedIn/GitHub URL, earliest start) — engine refuses live submit.
- Experience From date for the current Amazon role is not in
  profile.yaml; add the structured `experience:` entry above.
- Post-"Next" step unmapped (see above); first complete dry-run must
  stop there and record its questions before any live submit.
