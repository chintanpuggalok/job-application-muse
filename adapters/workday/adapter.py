"""Workday adapter (*.wd<N>.myworkdayjobs.com, one account per employer tenant).

Mapped 2026-12-29 by a supervised dry-run browser run on the Target tenant
(Sr Engineer - Ad Tech, Bangalore, R0000443600), stopping at the account wall:
  search -> job detail "Apply" -> modal "Start Your Application"
  ("Autofill with Resume" / "Apply Manually" / "Use My Last Application")
  -> /apply/applyManually -> 6-step wizard: Create Account/Sign In,
     My Information, My Experience, Application Questions,
     Voluntary Disclosures, Review.
No guest apply. The Create Account form (Email Address*, Password*,
Verify New Password*, privacy-notice checkbox) is NEVER filled by this
script: passwords are the user's to set, never stored or typed by the engine.
The run pauses with NeedsUser(kind="login") there; after the user creates /
signs into that tenant's account in the browser, re-running the same job
walks the wizard.

Post-login steps are coded against Workday's standard data-automation-id
attributes (see selectors.yaml; UNVERIFIED live until a signed-in dry-run).
Safety, inherited and local:
- dry-run stops at the Review step, screenshot taken, Submit never clicked;
- live submit goes through engine.assert_can_submit (approved + complete
  profile + not dry-run) and only from the Review step;
- any required field/question without an approved answer in profile.yaml
  pauses with NeedsUser listing the exact labels - answers are never guessed
  (salary/CTC, notice period, start date, "how did you hear", prior-employee
  and demographic questions included; demographics get "prefer not to say"
  only when that option is actually offered);
- the honeypot field is never touched; CAPTCHA/OTP pause, never solved;
- the phone number is never logged.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlparse

from engine.adapter import PortalAdapter
from engine.core import ROOT, Job, NeedsUser, Refused, assert_can_submit, human_delay, passes_criteria

HOST_RE = re.compile(r"^([a-z0-9-]+\.wd\d+\.myworkdayjobs\.com|wd\d+\.myworkdaysite\.com)$")
CLOSED_NEEDLES = ("no longer open", "no longer available", "job has been filled",
                  "posting has closed", "position has been filled")
STEP_NAMES = ("create account", "sign in", "my information", "my experience",
              "application questions", "voluntary disclosures",
              "self identification", "review")
PREFER_NOT = "__prefer_not_to_say__"


def validate_job_url(url: str) -> str:
    """Workday only: https on a real tenant host. file:// is for the local
    test fixture and requires an explicit env opt-in."""
    parsed = urlparse(url or "")
    if parsed.scheme == "file" and os.environ.get("WORKDAY_ALLOW_FIXTURE") == "1":
        return url
    if parsed.scheme != "https" or not HOST_RE.match(parsed.hostname or ""):
        raise Refused(
            f"workday: refusing non-Workday URL {url!r} "
            "(expected https://<company>.wd<N>.myworkdayjobs.com/... or "
            "https://wd<N>.myworkdaysite.com/...)")
    return url


def tenant_of(url: str) -> str:
    return urlparse(url or "").hostname or "workday tenant"


def resolve_resume(profile: dict) -> Path:
    """Prefer the clean-named copy in the engine root; never log the profile
    resume filename (it embeds personal data)."""
    local = ROOT / "resume.pdf"
    if local.exists():
        return local
    configured = Path(str(profile.get("resume_path", ""))).expanduser()
    if configured.exists():
        return configured
    raise Refused("workday: resume not found (expected resume.pdf in "
                  "~/workspace/auto-apply/ or profile.yaml resume_path)")


def answer_for_question(question: str, profile: dict, job_context: str = ""):
    """Approved answer for a screening question, or None = ask the user.

    Only facts the user has actually stated (profile.yaml / Auto Apply Space
    criteria) are answered. India context flips work-auth/sponsorship.
    """
    q = " ".join((question or "").lower().split())
    ctx = f"{q} {job_context.lower()}"
    in_india = "india" in ctx or "bengaluru" in ctx or "bangalore" in ctx
    answers = profile.get("answers", {}) or {}

    if any(k in q for k in ("gender", "ethnicity", "race", "veteran",
                            "disability", "sexual orientation", "pronoun")):
        return PREFER_NOT
    if "sponsorship" in q or "sponsor" in q or ("visa" in q and "require" in q):
        return "No" if in_india else "Yes"
    if "authorized to work" in q or "authorised to work" in q or "legally authorized" in q \
            or "work authorization" in q or "right to work" in q:
        if in_india:
            return "Yes"
        if any(k in ctx for k in ("united states", "u.s.", "usa", "europe", "eu ",
                                  "united kingdom", "uk ", "germany", "canada",
                                  "without sponsorship", "without the need")):
            return "No"
        return None  # country unclear - ask, a wrong answer auto-rejects
    if "relocat" in q:
        return "Yes"
    if "years" in q and "experience" in q:
        years = profile.get("years_experience")
        return str(years) if years else None
    if "notice period" in q:
        return answers.get("notice_period") or None
    if any(k in q for k in ("salary", "compensation", "ctc", "pay expectation")):
        return answers.get("expected_ctc") or None
    if "start date" in q or "earliest" in q and "start" in q or "when can you start" in q:
        return answers.get("earliest_start") or None
    if "linkedin" in q:
        return answers.get("linkedin_url") or None
    if "github" in q:
        return answers.get("github_url") or None
    if "portfolio" in q or "website" in q:
        return answers.get("portfolio_url") or None
    # "how did you hear", prior/former employee, onsite/hybrid willingness,
    # non-compete, criminal history, anything else: no approved answer.
    return None


class Adapter(PortalAdapter):
    name = "workday"

    def __init__(self, profile, criteria, dry_run=True):
        super().__init__(profile, criteria, dry_run=dry_run)
        self._resume_uploaded = False
        self._reached_review = False
        self._run_dir: Path | None = None
        self._log = None

    # -- small helpers ---------------------------------------------------
    def _event(self, msg: str):
        if self._log is not None:
            self._log.event(msg)

    def _first_visible(self, page, selector_key: str):
        sel = self.selectors.get(selector_key)
        if not sel:
            return None
        for part in [s.strip() for s in sel.split(",")]:
            try:
                locs = page.locator(part)
                for i in range(min(locs.count(), 20)):
                    loc = locs.nth(i)
                    if loc.is_visible():
                        return loc
            except Exception:
                continue
        return None

    def _body_text(self, page) -> str:
        try:
            return page.inner_text("body")
        except Exception:
            return ""

    def _screenshot(self, page, name: str):
        if self._run_dir is not None:
            try:
                self._run_dir.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(self._run_dir / name))
            except Exception:
                pass

    # -- search (per-tenant board; Workday has no global job search) -----
    def search(self, page, query: str) -> list[Job]:
        if "::" in query:
            board_url, keywords = [p.strip() for p in query.split("::", 1)]
        elif query.startswith("http"):
            board_url, keywords = query.strip(), "Senior Backend Engineer"
        else:
            raise Refused(
                "workday search is per-employer-tenant: pass "
                "'<board_url> :: <keywords>', e.g. "
                "'https://target.wd5.myworkdayjobs.com/en-US/targetcareers "
                ":: Senior Engineer Bengaluru'")
        validate_job_url(board_url)
        page.goto(board_url, wait_until="domcontentloaded")
        human_delay(self.criteria)
        box = self._first_visible(page, "search_input")
        if box is not None and keywords:
            box.fill(keywords)
            human_delay(self.criteria)
            btn = self._first_visible(page, "search_button")
            if btn is not None:
                btn.click()
                page.wait_for_load_state("domcontentloaded")
                human_delay(self.criteria)
        rows = page.evaluate("""() => Array.from(
            document.querySelectorAll('a[data-automation-id="jobTitle"]'))
            .slice(0, 40).map(a => {
              const li = a.closest('li') || a.parentElement;
              return {title: a.innerText.trim(), href: a.href,
                      text: li ? li.innerText.trim().slice(0, 300) : ''};
            })""")
        jobs = []
        for row in rows:
            job = Job(id="", portal="workday", company=tenant_of(board_url),
                      title=row["title"], url=row["href"], notes=row["text"])
            ok, _ = passes_criteria(job, self.criteria)
            if ok:
                jobs.append(job)
            if len(jobs) >= 20:
                break
        self._event(f"workday search {keywords!r} on {tenant_of(board_url)}: "
                    f"{len(rows)} results, {len(jobs)} pass criteria")
        return jobs

    # -- open job -> Apply -> Apply Manually -----------------------------
    def open_job(self, page, job: Job):
        validate_job_url(job.url)
        page.goto(job.url, wait_until="domcontentloaded")
        human_delay(self.criteria)
        text = self._body_text(page).lower()
        if any(n in text for n in CLOSED_NEEDLES):
            raise Refused(f"workday: posting closed for {job.company} - "
                          f"{job.title} ('no longer open'); not applying")
        if "already applied" in text or "you have already applied" in text:
            raise Refused(f"workday: already applied to {job.company} - "
                          f"{job.title}; not re-applying")
        if "/apply" in urlparse(page.url).path and self._current_step(page):
            self._event("workday: already in application wizard")
            return
        apply_btn = self._first_visible(page, "apply_button")
        if apply_btn is None:
            raise NeedsUser(job.id, "info",
                            f"Workday page for {job.company} - {job.title} "
                            f"({job.url}) shows no Apply button I can find. "
                            "Please check the posting in the browser.")
        apply_btn.click()
        human_delay(self.criteria)
        # "Start Your Application" modal: Apply Manually is deterministic;
        # Autofill-with-Resume parsing is verified on My Experience instead,
        # and Use My Last Application can carry stale answers.
        manual = self._first_visible(page, "apply_manually")
        if manual is not None:
            manual.click()
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            human_delay(self.criteria)
        self._event(f"workday: opened apply flow on {tenant_of(job.url)}")

    # -- blockers: login wall / OTP / CAPTCHA ----------------------------
    def _is_login_wall(self, page) -> bool:
        if self._first_visible(page, "create_account_submit") is not None:
            return True
        if self._first_visible(page, "sign_in_submit") is not None:
            return True
        if self._first_visible(page, "account_verify_password") is not None:
            return True
        text = self._body_text(page).lower()
        return ("create account" in text or "sign in" in text) and \
            self._first_visible(page, "account_password") is not None

    def detect_blockers(self, page, job: Job):
        text = self._body_text(page).lower()
        if "captcha" in text or "verify you are human" in text or \
                page.locator("iframe[src*='recaptcha'], iframe[src*='hcaptcha']").count():
            raise NeedsUser(job.id, "captcha",
                            f"Workday ({tenant_of(job.url)}) shows a CAPTCHA for "
                            f"{job.company} - {job.title}. Please solve it in the "
                            "browser, then re-run; the script never solves CAPTCHAs.")
        if any(n in text for n in ("one-time code", "one time code",
                                   "verification code", "enter the code",
                                   "enter otp", "otp sent")):
            raise NeedsUser(job.id, "otp",
                            f"Workday ({tenant_of(job.url)}) asks for a one-time / "
                            f"verification code for {job.company} - {job.title}. "
                            "Please provide/approve it in chat to resume.")
        if self._is_login_wall(page):
            raise NeedsUser(
                job.id, "login",
                f"Workday tenant {tenant_of(job.url)} requires a per-employer "
                f"account before the application form ({job.company} - "
                f"{job.title}). Steps seen: Create Account/Sign In -> My "
                "Information -> My Experience -> Application Questions -> "
                "Voluntary Disclosures -> Review. Please create the account "
                "(username = the email in profile.yaml; password rules: "
                "special + upper + lower + numeric + alphabetic, min 8 chars) "
                "or sign in yourself in the browser - the script never types "
                "or stores passwords - then re-run this job to continue.")

    # -- wizard ------------------------------------------------------------
    def _current_step(self, page) -> str:
        for key, step in (("page_my_information", "my information"),
                          ("page_my_experience", "my experience"),
                          ("page_voluntary_disclosures", "voluntary disclosures"),
                          ("page_self_identification", "self identification")):
            sel = self.selectors.get(key)
            if sel and page.locator(sel).count():
                return step
        text = self._body_text(page).lower()
        # Progress indicator lists every step, so mere presence of e.g.
        # "Review" in the body proves nothing: use the explicit
        # "current step" marker, else a real heading.
        m = re.search(r"current step \d+ of \d+[^a-z]*([a-z /]+)", text)
        if m:
            for step in STEP_NAMES:
                if step in m.group(1):
                    return step
        try:
            headings = page.evaluate(
                "() => Array.from(document.querySelectorAll('h1,h2'))"
                ".filter(h => h.offsetWidth || h.offsetHeight ||"
                "             h.getClientRects().length)"
                ".map(h => h.innerText.trim().toLowerCase())")
        except Exception:
            headings = []
        for heading in headings:
            for step in STEP_NAMES:
                if heading == step or heading.startswith(step):
                    return step
        return ""

    def _fill_if_empty(self, page, selector_key, value, label):
        if not value:
            return False
        loc = self._first_visible(page, selector_key)
        if loc is None:
            return False
        try:
            if loc.input_value():
                return False  # keep account/parsed value; Review is the check
            loc.fill(str(value))
            human_delay(self.criteria)
            self._event(f"workday: filled {label}")
            return True
        except Exception:
            return False

    def _select_dropdown(self, page, button, option_text) -> bool:
        """Workday dropdowns are buttons opening a listbox of options."""
        try:
            button.click()
            human_delay(self.criteria)
            options = page.locator(self.selectors["dropdown_option"])
            wanted = option_text.lower()
            if wanted == PREFER_NOT:
                needles = ("prefer not", "do not wish", "decline", "not wish to answer")
                match = lambda t: any(n in t for n in needles)
            else:
                match = lambda t: t == wanted or wanted in t
            for i in range(options.count()):
                opt = options.nth(i)
                if opt.is_visible() and match(opt.inner_text().strip().lower()):
                    opt.click()
                    human_delay(self.criteria)
                    return True
            page.keyboard.press("Escape")
        except Exception:
            pass
        return False

    def _fill_known_fields(self, page, job: Job):
        p = self.profile
        first, _, last = str(p.get("name", "")).partition(" ")
        city = str(p.get("location", "")).split(",")[0].strip()
        self._fill_if_empty(page, "first_name", first, "first name")
        self._fill_if_empty(page, "last_name", last, "last name")
        self._fill_if_empty(page, "email", p.get("email"), "email")
        if p.get("phone"):  # value never logged
            self._fill_if_empty(page, "phone", p["phone"], "phone")
        self._fill_if_empty(page, "city", city, "city")
        country = self._first_visible(page, "country_region")
        if country is not None and "india" not in country.inner_text().lower():
            if self._select_dropdown(page, country, "India"):
                self._event("workday: selected country India")

    _EXTRACT_QUESTIONS_JS = """() => {
      const visible = el => !!(el.offsetWidth || el.offsetHeight ||
                               el.getClientRects().length);
      const labelFor = el => {
        if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
        if (el.id) { const l = document.querySelector(`label[for="${el.id}"]`);
                     if (l) return l.innerText; }
        const wrap = el.closest('fieldset, [data-automation-id], div');
        return wrap ? wrap.innerText.split('\\n')[0] : '';
      };
      const radios = {};
      document.querySelectorAll('input[type=radio]').forEach(r => {
        if (!visible(r)) return;
        const name = r.name || r.id;
        radios[name] = radios[name] || {kind:'radio', name, question:'', options:[]};
        const fs = r.closest('fieldset');
        const legend = fs && fs.querySelector('legend');
        if (legend) radios[name].question = legend.innerText;
        else if (!radios[name].question) {
          const wrap = r.closest('div');
          radios[name].question = wrap ? wrap.innerText.split('\\n')[0] : '';
        }
        radios[name].options.push({label: labelFor(r), checked: r.checked, id: r.id});
      });
      const fields = [];
      document.querySelectorAll('input, textarea, select').forEach(el => {
        if (!visible(el)) return;
        if (['radio','checkbox','file','hidden','password','submit'].includes(el.type)) return;
        if ((el.getAttribute('data-automation-id')||'') === 'beecatcher') return;
        fields.push({kind:'field', id: el.id,
                     automationId: el.getAttribute('data-automation-id') || '',
                     question: labelFor(el), value: el.value || '',
                     required: el.required || el.getAttribute('aria-required') === 'true'});
      });
      const dropdowns = [];
      document.querySelectorAll('button[aria-haspopup="listbox"], button[data-automation-id$="-select"], button[data-automation-id*="dropdown"]').forEach(b => {
        if (!visible(b)) return;
        dropdowns.push({kind:'dropdown', id: b.id,
                        automationId: b.getAttribute('data-automation-id') || '',
                        question: b.getAttribute('aria-label') || labelFor(b),
                        value: b.innerText.trim(),
                        required: b.getAttribute('aria-required') === 'true'});
      });
      return [...Object.values(radios), ...fields, ...dropdowns];
    }"""

    def _answer_questions(self, page, job: Job):
        context = f"{job.company} {job.title} {job.notes} {job.url}"
        try:
            questions = page.evaluate(self._EXTRACT_QUESTIONS_JS)
        except Exception:
            return
        for q in questions:
            label = " ".join(str(q.get("question", "")).split()).strip(" *")
            if not label or len(label) < 3:
                continue
            answer = answer_for_question(label, self.profile, context)
            if answer is None:
                continue  # unknown-required check below will pause if required
            if q["kind"] == "radio":
                if any(o.get("checked") for o in q["options"]):
                    continue
                wanted = answer.lower()
                for opt in q["options"]:
                    text = " ".join(str(opt.get("label", "")).split()).lower()
                    hit = ("prefer not" in text or "do not wish" in text) \
                        if wanted == PREFER_NOT else text == wanted or text.startswith(wanted)
                    if hit and opt.get("id"):
                        page.locator(f"#{opt['id']}").click()
                        human_delay(self.criteria)
                        self._event(f"workday: answered {label[:80]!r}")
                        break
            elif q["kind"] == "field" and not q.get("value") and answer != PREFER_NOT:
                if q.get("automationId") in ("legalNameSection_firstName",
                                             "legalNameSection_lastName",
                                             "email", "phone-number"):
                    continue  # handled in _fill_known_fields
                loc = page.locator(f"#{q['id']}") if q.get("id") else None
                if loc is not None and loc.count() and loc.is_visible():
                    loc.fill(str(answer))
                    human_delay(self.criteria)
                    self._event(f"workday: answered {label[:80]!r}")
            elif q["kind"] == "dropdown":
                current = str(q.get("value", "")).lower()
                if current and "select" not in current:
                    continue
                btn = page.locator(f"#{q['id']}") if q.get("id") else \
                    page.locator(f'[data-automation-id="{q["automationId"]}"]').first
                if btn.count() and btn.is_visible() and \
                        self._select_dropdown(page, btn, str(answer)):
                    self._event(f"workday: answered {label[:80]!r}")

    def _unknown_required(self, page) -> list[str]:
        try:
            items = page.evaluate("""() => {
              const out = [];
              const labelFor = el => {
                if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
                if (el.id) { const l = document.querySelector(`label[for="${el.id}"]`);
                             if (l) return l.innerText; }
                const wrap = el.closest('fieldset, div');
                return wrap ? wrap.innerText.split('\\n')[0] : (el.name || el.id || '?');
              };
              document.querySelectorAll('input, textarea, select').forEach(el => {
                if (el.type === 'hidden' || el.offsetParent === null) return;
                if ((el.getAttribute('data-automation-id')||'') === 'beecatcher') return;
                const required = el.required || el.getAttribute('aria-required') === 'true';
                if (!required) return;
                if (el.type === 'radio') {
                  const group = document.querySelectorAll(`input[type=radio][name="${el.name}"]`);
                  if (![...group].some(r => r.checked) && el === group[0]) {
                    const fs = el.closest('fieldset');
                    const legend = fs && fs.querySelector('legend');
                    out.push(legend ? legend.innerText : labelFor(el));
                  }
                } else if (el.type === 'checkbox') {
                  if (!el.checked) out.push(labelFor(el));
                } else if (el.type === 'file') {
                  if (!el.files || !el.files.length) out.push(labelFor(el) || 'Resume upload');
                } else if (!el.value) out.push(labelFor(el));
              });
              document.querySelectorAll('button[aria-required="true"]').forEach(b => {
                const v = b.innerText.trim().toLowerCase();
                if (!v || v.includes('select')) out.push(b.getAttribute('aria-label') || labelFor(b));
              });
              return out;
            }""")
        except Exception:
            return []
        cleaned = []
        for item in items or []:
            label = " ".join(str(item).split()).strip(" *")
            if label and label.lower() not in ("password", "verify new password") \
                    and label not in cleaned:
                cleaned.append(label)
        return cleaned

    def fill_form(self, page, job: Job):
        """Walk the wizard to Review. Pauses (NeedsUser) on the first step
        with a required field/question that has no approved answer."""
        for step_no in range(1, 9):
            self.detect_blockers(page, job)
            step = self._current_step(page) or f"step {step_no}"
            self._event(f"workday: wizard step {step!r} at {page.url}")
            self._screenshot(page, f"step-{step_no}-{step.replace(' ', '-')}.png")
            if step == "review":
                self._reached_review = True
                return
            self._fill_known_fields(page, job)
            if page.locator('input[type="file"]').count():
                self.upload_resume(page, job)
            self._answer_questions(page, job)
            unknown = self._unknown_required(page)
            if unknown:
                raise NeedsUser(
                    job.id, "info",
                    f"Workday {job.company} - {job.title}, step '{step}': "
                    "required fields/questions with no approved answer in "
                    f"profile.yaml: {unknown[:12]}. What should I put? "
                    "(Nothing was submitted; the run can resume after you answer.)")
            nxt = self._first_visible(page, "next_button")
            if nxt is None:
                raise NeedsUser(job.id, "info",
                                f"Workday {job.company} - {job.title}: no "
                                f"Next/Save-and-Continue button found on step "
                                f"'{step}' ({page.url}). Please check the form.")
            nxt.click()
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            human_delay(self.criteria)
            banner = self._first_visible(page, "error_banner")
            if banner is not None and banner.inner_text().strip():
                raise NeedsUser(
                    job.id, "info",
                    f"Workday {job.company} - {job.title} rejected step "
                    f"'{step}': {banner.inner_text().strip()[:400]}. "
                    "Please advise; nothing was submitted.")
        raise NeedsUser(job.id, "info",
                        f"Workday {job.company} - {job.title}: wizard did not "
                        "reach Review within 8 steps; please check the form.")

    def upload_resume(self, page, job: Job):
        if self._resume_uploaded:
            return
        file_input = page.locator(self.selectors["resume_upload"]).first
        if not file_input.count():
            return  # no upload control on this step; My Experience has it
        resume = resolve_resume(self.profile)
        file_input.set_input_files(str(resume))
        human_delay(self.criteria)
        self._resume_uploaded = True
        self._event("workday: resume uploaded (resume.pdf)")

    # -- submit / confirmation ---------------------------------------------
    def confirmation_text(self, page) -> str:
        loc = self._first_visible(page, "confirmation")
        if loc is not None and loc.inner_text().strip():
            return loc.inner_text().strip()[:1000]
        text = self._body_text(page)
        for needle in ("thank you", "application submitted",
                       "successfully submitted", "application received"):
            idx = text.lower().find(needle)
            if idx >= 0:
                return " ".join(text[max(0, idx - 80):idx + 400].split())[:1000]
        return ""

    def submit(self, page, job: Job, run_dir: Path) -> str:
        assert_can_submit(job, self.profile, self.dry_run)  # gate, always
        if not self._reached_review and self._current_step(page) != "review":
            raise Refused("workday: refusing to submit - not on the Review step")
        btn = self._first_visible(page, "submit_button")
        if btn is None:
            raise Refused("workday: Submit button not found on Review step")
        btn.click()
        human_delay(self.criteria)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=20000)
        except Exception:
            pass
        self._screenshot(page, "confirmation.png")
        self.detect_blockers(page, job)  # post-submit OTP/verify prompt
        confirmation = self.confirmation_text(page)
        if not confirmation:
            raise Refused(
                "workday: clicked Submit but saw no confirmation text; "
                "outcome UNCONFIRMED - check Candidate Home / email before "
                "retrying, do not resubmit blindly")
        return confirmation

    def run_job(self, page, job: Job, run_dir: Path, log) -> str:
        self._run_dir, self._log = run_dir, log
        run_dir.mkdir(parents=True, exist_ok=True)
        try:
            page.set_default_timeout(10000)
        except Exception:
            pass
        try:
            self.open_job(page, job)
            log.event("opened")
            self.detect_blockers(page, job)
            self.fill_form(page, job)
            log.event("filled to Review")
            self.upload_resume(page, job)
            if self.dry_run:
                self._screenshot(page, "dry-run-filled.png")
                log.event("dry-run: reached Review, stopped before submit")
                return "dry_run_ok"
            result = self.submit(page, job, run_dir)
            job.status = "applied"
            log.event(f"submitted: {result[:200]}")
            return "applied"
        except NeedsUser:
            job.status = "needs_user"
            self._screenshot(page, "needs-user.png")
            raise
        except Exception as e:
            from engine.core import capture_failure
            capture_failure(run_dir, page, e, self.name)
            job.status = "failed"
            log.event(f"failed: {e}")
            raise
