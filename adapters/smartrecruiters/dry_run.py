#!/usr/bin/env python3
"""Scripted SmartRecruiters dry-run / verification harness.

Opens one job, clicks "I'm interested", fills known profile fields,
uploads the resume, screenshots, and stops before Next/submit.
Writes runs/<timestamp>-smartrecruiters-dryrun/{run.json,inventory.json,
dry-run-filled.png}. Exit 0 = reached stop point cleanly,
2 = paused for the user (NeedsUser, e.g. missing phone/dates),
1 = failure (see failure.* in the run dir). Never submits.

Usage:
  .venv/bin/python adapters/smartrecruiters/dry_run.py \
      --company Freshworks --title "Lead Software Engineer - Full Stack" \
      --url https://jobs.smartrecruiters.com/Freshworks/<id>-<slug>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engine.core import Job, NeedsUser, RunLog, load_criteria, load_profile  # noqa: E402
from adapters.smartrecruiters.adapter import Adapter  # noqa: E402


def inventory(page) -> dict:
    """Field/button inventory of the form page. No phone/resume path."""
    return page.evaluate("""() => {
      const labels = [...document.querySelectorAll('label')]
        .map(l => l.innerText.trim()).filter(Boolean);
      const headings = [...document.querySelectorAll('h1,h2,h3')]
        .map(h => h.innerText.trim()).filter(Boolean);
      const buttons = [...document.querySelectorAll('button')]
        .map(b => b.innerText.trim()).filter(Boolean);
      const valueOf = (re) => {
        for (const l of document.querySelectorAll('label')) {
          if (re.test(l.innerText) && l.htmlFor) {
            const el = document.getElementById(l.htmlFor);
            if (el) return (el.value || '').slice(0, 80);
          }
        }
        return null;
      };
      return {
        url: location.href, title: document.title,
        headings, labels, buttons,
        file_inputs: document.querySelectorAll('input[type=file]').length,
        filled: {
          first_name: valueOf(/^First name/),
          last_name: valueOf(/^Last name/),
          city: valueOf(/^City/),
          email_present: !!valueOf(/^Email/),
          resume_chosen: document.body.innerText.includes('resume.pdf'),
        },
      };
    }""")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--company", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--headed", action="store_true",
                    help="show browser (default headless)")
    args = ap.parse_args()

    profile, criteria = load_profile(), load_criteria()
    job = Job(id="smartrecruiters-dryrun", portal="smartrecruiters",
              company=args.company, title=args.title, url=args.url)
    run_dir = ROOT / "runs" / (
        f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-smartrecruiters-dryrun")
    run_dir.mkdir(parents=True, exist_ok=True)
    log = RunLog(job.id, job.portal, dry_run=True)
    adapter = Adapter(profile, criteria, dry_run=True)

    from playwright.sync_api import sync_playwright
    outcome, code = "unknown", 1
    # Playwright/Chromium ignore proxy env vars; pass them explicitly
    # (value is used locally only, never logged).
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    launch_kw = {"headless": not args.headed}
    if proxy:
        launch_kw["proxy"] = {"server": proxy}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch_kw)
        page = browser.new_page()
        try:
            result = adapter.run_job(page, job, run_dir, log)
            outcome, code = result, 0
        except NeedsUser as e:
            outcome, code = f"needs_user[{e.kind}]: {e.question}", 2
            log.event(outcome)
        except Exception as e:  # failure.* already captured by adapter
            outcome, code = f"failed: {type(e).__name__}: {e}", 1
            log.event(outcome)
        finally:
            try:
                (run_dir / "inventory.json").write_text(
                    json.dumps(inventory(page), indent=2))
            except Exception:
                pass
            browser.close()
    log.save(run_dir)
    print(outcome)
    print("run_dir:", run_dir)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
