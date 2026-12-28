"""SmartRecruiters adapter (jobs.smartrecruiters.com).

Flow mapped 2026-12-29 via supervised dry-run browser run (Freshworks
"Lead Software Engineer - Full Stack", Hyderabad; no data entered, nothing
submitted). See selectors.yaml / README.md in this directory for the full
field map. Summary:

  job posting --"I'm interested"--> one-click "Easy apply" profile page
  (personal info, Experience*/Education* "+ Add" entries, profile links,
  Resume* upload, optional hiring-team message) --"Next"--> later step(s)
  with screening/consent/submit (not yet observed: reaching "Next" needs
  required fields that are still missing from profile.yaml).

Safety (inherited + local):
- dry_run default ON: fills known fields, uploads resume, screenshots,
  stops before "Next"/submit.
- live submit only via engine gate: job status "approved" in queue.json
  and profile needs_user resolved (assert_can_submit).
- Missing required answers (phone, experience dates, ...) or unknown
  screening/consent questions on later steps -> NeedsUser pause.
  Answers are never guessed; phone/resume path are never logged.
- Profile data comes from ~/workspace/auto-apply/profile.yaml; resume
  prefers ~/workspace/auto-apply/resume.pdf, else profile resume_path.
  Run logs/screenshots go to ~/workspace/auto-apply/runs/<ts>-<job>/.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from engine.adapter import PortalAdapter
from engine.core import ROOT, Job, NeedsUser, Refused, assert_can_submit, capture_failure, human_delay

# ---------------------------------------------------------------- helpers

def split_name(name: str) -> tuple[str, str]:
    first, _, last = (name or "").strip().partition(" ")
    return first, last.strip()


def normalize_phone_in(raw) -> str | None:
    """National number for the pre-selected 'India +91' country code.
    Returns None if absent/unusable. Never log the return value."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 else None


def parse_education(profile: dict) -> dict:
    """Structured profile['education_entry'] if present, else parse the
    profile.yaml education string, e.g.
    'BTech, Computer Science and Applied Mathematics, IIIT Delhi (2023)'.
    Dates are optional on the form, so none are invented here."""
    entry = profile.get("education_entry")
    if isinstance(entry, dict) and entry.get("institution"):
        return entry
    text = str(profile.get("education") or "")
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) >= 3:
        institution = re.sub(r"\(\d{4}\)\s*$", "", parts[-1]).strip()
        return {"degree": parts[0], "major": ", ".join(parts[1:-1]),
                "institution": institution}
    return {"institution": text} if text else {}


def experience_entries(profile: dict) -> list[dict]:
    """Structured entries only: profile['experience'] = [{title, company,
    location, from, to, current, description}]. The free-text current
    role/company in profile.yaml is used as a partial entry so the form
    can be pre-filled, but its missing From date still blocks 'Next'."""
    entries = profile.get("experience")
    if isinstance(entries, list) and entries:
        return entries
    if profile.get("current_role") or profile.get("current_company"):
        return [{"title": profile.get("current_role"),
                 "company": profile.get("current_company"),
                 "location": profile.get("location"),
                 "current": True}]
    return []


def missing_required(profile: dict) -> list[str]:
    """Required SmartRecruiters fields we have no approved answer for."""
    missing = []
    if not split_name(profile.get("name", ""))[0]:
        missing.append("first name")
    if not profile.get("email"):
        missing.append("email")
    if not profile.get("location"):
        missing.append("city")
    if not normalize_phone_in(profile.get("phone")):
        missing.append("phone number (profile.yaml phone is unset)")
    entries = experience_entries(profile)
    if not entries:
        missing.append("at least one Experience entry (title + From date)")
    else:
        for e in entries:
            if not e.get("title"):
                missing.append("experience title")
            if not e.get("from"):
                missing.append(
                    f"experience From/start date for "
                    f"{e.get('title') or 'current role'} at "
                    f"{e.get('company') or 'current company'}")
            if not e.get("current") and not e.get("to"):
                missing.append("experience To/end date (or 'I currently work here')")
    if not parse_education(profile).get("institution"):
        missing.append("education institution")
    return missing


def resume_file(profile: dict) -> Path | None:
    """Prefer the copy in the engine dir (neutral filename); fall back to
    profile resume_path. Callers must not log the fallback path."""
    local = ROOT / "resume.pdf"
    if local.exists():
        return local
    raw = profile.get("resume_path")
    if raw:
        p = Path(str(raw)).expanduser()
        if p.exists():
            return p
    return None


# ---------------------------------------------------------------- adapter

class Adapter(PortalAdapter):
    name = "smartrecruiters"

    # --- search: SmartRecruiters is per-company boards, no global search
    def search(self, page, query: str, board_url: str | None = None) -> list[Job]:
        if not board_url:
            raise Refused(
                "SmartRecruiters has per-company boards only "
                "(careers.smartrecruiters.com/<Company>); pass board_url or "
                "queue a direct jobs.smartrecruiters.com job URL")
        page.goto(board_url, wait_until="domcontentloaded")
        human_delay(self.criteria)
        box = page.get_by_placeholder(re.compile("search", re.I)).first
        if box.count() and box.is_visible():
            box.fill(query)
            box.press("Enter")
            human_delay(self.criteria)
        jobs, seen = [], set()
        for link in page.locator("a[href*='jobs.smartrecruiters.com/']").all():
            href = (link.get_attribute("href") or "").split("?")[0]
            title = (link.inner_text() or "").strip().splitlines()
            title = title[0].strip() if title else ""
            if not href or href in seen or not title:
                continue
            seen.add(href)
            company = urlparse(href).path.strip("/").split("/")[0]
            jobs.append(Job(id="", portal=self.name, company=company,
                            title=title, url=href))
        return jobs

    # --- open posting and click through to the application form
    def open_job(self, page, job: Job):
        page.goto(job.url, wait_until="domcontentloaded")
        human_delay(self.criteria)
        self.detect_blockers(page, job)
        if self._on_form(page):
            return
        label = self.selectors.get("apply_button_text", "I'm interested")
        btn = page.get_by_role("button", name=label).first
        if not btn.count():
            btn = page.get_by_role("link", name=label).first
        if not btn.count():
            btn = page.get_by_text(label, exact=True).first
        if not btn.count():
            raise Refused(f"smartrecruiters: no '{label}' button on {job.url} "
                          "(posting may be closed or layout changed; "
                          "re-map selectors.yaml)")
        btn.click()
        page.wait_for_load_state("domcontentloaded")
        human_delay(self.criteria)
        self.detect_blockers(page, job)
        if not self._on_form(page):
            raise Refused("smartrecruiters: apply click did not reach the "
                          "Easy Apply form (possible login/redirect); "
                          "re-map before retrying")

    def _on_form(self, page) -> bool:
        try:
            return page.get_by_label(
                re.compile(r"^First name", re.I)).first.count() > 0
        except Exception:
            return False

    def detect_blockers(self, page, job: Job):
        """Precise blocker check (avoids false positives from job-ad text):
        visible CAPTCHA frames / explicit login-or-OTP prompts only."""
        for frame in page.frames:
            src = (frame.url or "").lower()
            if any(k in src for k in ("recaptcha", "hcaptcha", "turnstile",
                                      "captcha")):
                raise NeedsUser(job.id, "captcha",
                                f"SmartRecruiters CAPTCHA for {job.company} — "
                                f"{job.title}; the user must solve it in the "
                                "browser, automation stops here.")
        text = ""
        try:
            text = page.inner_text("body").lower()
        except Exception:
            pass
        for kind, needles in {
            "otp": ["enter the verification code", "one-time passcode",
                    "enter the otp"],
            "login": ["sign in to continue", "log in to apply",
                      "sign in to apply"],
        }.items():
            if any(n in text for n in needles):
                raise NeedsUser(job.id, kind,
                                f"SmartRecruiters hit a {kind} step for "
                                f"{job.company} — {job.title}. Please "
                                "provide/approve it in chat to resume.")

    # --- field helpers (accessible label first, CSS fallback)
    def _locator(self, page, label: str, nth: int = 0):
        loc = page.get_by_label(re.compile(rf"^{re.escape(label)}\b", re.I))
        if loc.count() > nth:
            return loc.nth(nth)
        return None

    def _fill_text(self, page, label: str, value, nth: int = 0,
                   css_key: str | None = None) -> bool:
        if not value:
            return False
        loc = self._locator(page, label, nth)
        if loc is None and css_key and self.selectors.get(css_key):
            cand = page.locator(self.selectors[css_key])
            loc = cand.nth(nth) if cand.count() > nth else None
        if loc is None:
            return False
        loc.fill(str(value))
        human_delay(self.criteria)
        return True

    def _fill_combobox(self, page, label: str, value, nth: int = 0) -> bool:
        """Autocomplete combobox (City/Title/Company/Institution/...):
        type, then click a matching suggestion if one appears."""
        if not value:
            return False
        loc = self._locator(page, label, nth)
        if loc is None:
            return False
        loc.click()
        loc.fill(str(value))
        page.wait_for_timeout(900)
        token = str(value).split(",")[0].strip()
        options = page.get_by_role("option")
        for i in range(options.count()):
            opt = options.nth(i)
            try:
                if opt.is_visible() and token.lower() in opt.inner_text().lower():
                    opt.click()
                    human_delay(self.criteria)
                    return True
            except Exception:
                continue
        human_delay(self.criteria)
        return True  # typed value left in place; form validation decides

    def _expand_add(self, page, nth: int) -> bool:
        btns = page.get_by_role("button", name=re.compile(r"^\+\s*Add$", re.I))
        if btns.count() <= nth:
            btns = page.get_by_text(re.compile(r"^\+\s*Add$"))
        if btns.count() <= nth:
            return False
        btns.nth(nth).click()
        page.wait_for_timeout(700)
        human_delay(self.criteria)
        return True

    def _click_button(self, page, label: str, nth: int = 0) -> bool:
        btns = page.get_by_role("button", name=re.compile(
            rf"^{re.escape(label)}$", re.I))
        if btns.count() <= nth:
            return False
        btns.nth(nth).click()
        page.wait_for_timeout(700)
        human_delay(self.criteria)
        return True

    # --- fill the profile page with approved profile data only
    def fill_form(self, page, job: Job):
        p = self.profile
        first, last = split_name(p.get("name", ""))
        self._fill_text(page, "First name", first, css_key="first_name")
        self._fill_text(page, "Last name", last, css_key="last_name")
        self._fill_text(page, "Email", p.get("email"), css_key="email")
        self._fill_text(page, "Confirm your email", p.get("email"))
        city = str(p.get("location") or "").split(",")[0].strip()
        self._fill_combobox(page, "City", city)
        phone = normalize_phone_in(p.get("phone"))
        if phone:  # country code is pre-selected "India +91"
            self._fill_text(page, "Phone number", phone, css_key="phone")

        # Experience (first "+ Add"): partial entry is pre-filled even when
        # its From date is missing, so the dry-run screenshot shows exactly
        # what still needs the user; Save is only clicked when complete.
        entries = experience_entries(p)
        if entries and self._expand_add(page, 0):
            e = entries[0]
            self._fill_combobox(page, "Title", e.get("title"))
            self._fill_combobox(page, "Company", e.get("company"))
            self._fill_combobox(page, "Office location", e.get("location"))
            if e.get("description"):
                self._fill_text(page, "Description", e["description"], nth=0)
            if e.get("from"):
                self._fill_text(page, "From", e["from"], nth=0)
            if e.get("current"):
                box = page.get_by_label(
                    re.compile(r"I currently work here", re.I)).first
                if box.count() and not box.is_checked():
                    box.check()
                    human_delay(self.criteria)
            elif e.get("to"):
                self._fill_text(page, "To", e["to"], nth=0)
            if e.get("from") and (e.get("current") or e.get("to")):
                self._click_button(page, "Save", nth=0)

        # Education (second "+ Add"; after Experience Save the Add buttons
        # re-index, so expand the last remaining one).
        edu = parse_education(p)
        if edu.get("institution"):
            add_count = page.get_by_role(
                "button", name=re.compile(r"^\+\s*Add$", re.I)).count()
            if self._expand_add(page, max(add_count - 1, 0)):
                self._fill_combobox(page, "Institution", edu["institution"])
                self._fill_text(page, "Major", edu.get("major"))
                self._fill_text(page, "Degree", edu.get("degree"))
                self._fill_combobox(page, "School location", edu.get("location"))
                # From/To optional for education; only fill if structured.
                if edu.get("from"):
                    self._fill_text(page, "From", edu["from"],
                                    nth=1 if entries else 0)
                if edu.get("to"):
                    self._fill_text(page, "To", edu["to"],
                                    nth=1 if entries else 0)
                # Education Save is the last Save on the page (an unsaved
                # Experience entry keeps its own Save earlier in the DOM).
                saves = page.get_by_role(
                    "button", name=re.compile(r"^Save$", re.I)).count()
                self._click_button(page, "Save", nth=max(saves - 1, 0))

        answers = p.get("answers") or {}
        self._fill_text(page, "LinkedIn", answers.get("linkedin_url"),
                        css_key="linkedin")
        self._fill_text(page, "Website",
                        answers.get("portfolio_url") or answers.get("github_url"))
        # Hiring-team message only if a per-job text was approved; never invent.
        self._fill_text(page, "Let the company know about your interest",
                        answers.get("why_this_company"))

    def upload_resume(self, page, job: Job):
        resume = resume_file(self.profile)
        if resume is None:
            raise NeedsUser(job.id, "info",
                            "SmartRecruiters resume upload: no resume file "
                            "found in ~/workspace/auto-apply/ (resume.pdf) "
                            "or at profile resume_path.")
        if resume.stat().st_size > 10 * 1024 * 1024:
            raise NeedsUser(job.id, "info",
                            "SmartRecruiters resume exceeds the form's "
                            "10MB limit; a smaller PDF is needed.")
        inputs = page.locator(self.selectors.get("resume_upload",
                                                 "input[type=file]"))
        if not inputs.count():
            raise Refused("smartrecruiters: no file input on form; "
                          "re-map selectors.yaml")
        # Two uploads exist: Easy-Apply parse (1st) and required Resume*
        # (2nd). Fill the required one; fall back to the only input.
        target = inputs.nth(1) if inputs.count() > 1 else inputs.first
        target.set_input_files(str(resume))
        human_delay(self.criteria)

    # --- later steps (after "Next"): unknown questions pause, never guess
    def _unknown_required(self, page) -> list[str]:
        return page.evaluate("""() => {
          const out = [];
          const els = document.querySelectorAll(
            '[required], [aria-required="true"]');
          for (const el of els) {
            const r = el.getBoundingClientRect();
            if (r.width === 0 && r.height === 0) continue;
            if (el.type === 'file') continue;
            const filled = el.type === 'checkbox' || el.type === 'radio'
              ? el.checked : (el.value || '').trim() !== '';
            if (filled) continue;
            let label = el.getAttribute('aria-label') || '';
            if (!label && el.id) {
              const l = document.querySelector(`label[for="${el.id}"]`);
              if (l) label = l.innerText;
            }
            out.push((label || el.name || el.id || el.type || '?')
                     .trim().slice(0, 120));
          }
          return [...new Set(out)];
        }""")

    def confirmation_text(self, page) -> str:
        return page.inner_text("body")[:1000]

    def submit(self, page, job: Job, run_dir: Path) -> str:
        assert_can_submit(job, self.profile, self.dry_run)  # gate, always
        btn = page.get_by_role("button", name=re.compile(
            r"^(submit|submit application|apply|send application)$", re.I)).first
        if not btn.count():
            raise Refused("smartrecruiters: no submit button on final step; "
                          "re-map before retrying")
        btn.click()
        human_delay(self.criteria)
        page.wait_for_timeout(2000)
        run_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(run_dir / "confirmation.png"))
        text = self.confirmation_text(page)
        if not re.search(r"thank|submitted|successfully|received your",
                         text, re.I):
            raise NeedsUser(job.id, "info",
                            "SmartRecruiters submit clicked but no clear "
                            "confirmation text seen; the user should verify "
                            "in email/portal before any retry (no resubmit).")
        return text

    def run_job(self, page, job: Job, run_dir: Path, log) -> str:
        try:
            self.open_job(page, job)
            log.event("opened job, reached Easy Apply form")
            self.fill_form(page, job)
            log.event("filled known profile fields")
            self.upload_resume(page, job)
            log.event("resume uploaded to required Resume field")
            run_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(run_dir / "dry-run-filled.png"),
                            full_page=True)
            missing = missing_required(self.profile)
            if missing:
                log.event("paused: missing required info: " + "; ".join(missing))
                raise NeedsUser(
                    job.id, "info",
                    f"SmartRecruiters form for {job.company} — {job.title} "
                    f"needs info not in profile.yaml: {'; '.join(missing)}. "
                    "Provide it in the Auto Apply Space / chat; nothing "
                    "was submitted.")
            if self.dry_run:
                log.event("dry-run: stopped before Next/submit")
                return "dry_run_ok"
            # Live + approved + complete profile: advance past profile page.
            assert_can_submit(job, self.profile, self.dry_run)
            if not self._click_button(
                    page, self.selectors.get("next_button_text", "Next")):
                raise Refused("smartrecruiters: Next button not found")
            page.wait_for_load_state("domcontentloaded")
            human_delay(self.criteria)
            self.detect_blockers(page, job)
            page.screenshot(path=str(run_dir / "step2.png"), full_page=True)
            unknown = self._unknown_required(page)
            if unknown:
                raise NeedsUser(
                    job.id, "info",
                    f"SmartRecruiters step after Next for {job.company} — "
                    f"{job.title} asks required questions with no approved "
                    f"answer: {unknown}. Nothing submitted; what should "
                    "I put?")
            result = self.submit(page, job, run_dir)
            job.status = "applied"
            log.event(f"submitted: {result[:200]}")
            return "applied"
        except NeedsUser:
            job.status = "needs_user"
            raise
        except Exception as e:
            capture_failure(run_dir, page, e, self.name)
            job.status = "failed"
            log.event(f"failed: {e}")
            raise
