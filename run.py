#!/usr/bin/env python3
"""CLI: queue candidate jobs, approve them, dry-run (default) or apply.
Usage:
  run.py add --portal greenhouse --company Acme --title "Senior Backend Engineer" --url <apply-url>
  run.py list
  run.py approve <job-id>
  run.py run <job-id> [--live]     # --live still needs status=approved + complete profile
Muse pings the user on needs_user.json (OTP/login/CAPTCHA/unknown question)
and on every successful submission, with confirmation text + screenshot path.
"""
import argparse, importlib, os, sys, uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse
from engine.core import (ROOT, Job, Queue, RunLog, NeedsUser, Refused,
                         load_profile, load_criteria, passes_criteria, write_needs_user)

def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); [a.add_argument(f"--{x}", required=True) for x in ("portal","company","title","url")]
    sub.add_parser("list")
    for c in ("approve", "run"):
        p = sub.add_parser(c); p.add_argument("job_id")
        if c == "run": p.add_argument("--live", action="store_true", help="actually submit (default dry-run)")
    args = ap.parse_args()
    q, profile, criteria = Queue(), load_profile(), load_criteria()
    if args.cmd == "add":
        job = Job(id=uuid.uuid4().hex[:8], portal=args.portal, company=args.company,
                  title=args.title, url=args.url)
        ok, why = passes_criteria(job, criteria)
        if not ok: sys.exit(f"rejected by criteria: {why}")
        q.jobs.append(job); q.save(); print(f"queued candidate {job.id} (needs approval)")
    elif args.cmd == "list":
        for j in q.jobs: print(j.id, j.status, j.portal, j.company, "-", j.title)
    elif args.cmd == "approve":
        q.get(args.job_id).status = "approved"; q.save(); print("approved", args.job_id)
    elif args.cmd == "run":
        job = q.get(args.job_id)
        adapter = importlib.import_module(f"adapters.{job.portal}.adapter").Adapter(
            profile, criteria, dry_run=not args.live)
        run_dir = ROOT / "runs" / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{job.id}"
        log = RunLog(job.id, job.portal, dry_run=not args.live)
        from playwright.sync_api import sync_playwright
        try:
            # Visible by default (the user can watch/OTP); AUTO_APPLY_HEADLESS=1
            # for unattended dry-runs. Honour https_proxy if the host needs it
            # (parsed in-memory, never logged).
            proxy = None
            raw_proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
            if raw_proxy:
                u = urlparse(raw_proxy)
                proxy = {"server": f"{u.scheme}://{u.hostname}:{u.port}"}
                if u.username: proxy["username"] = unquote(u.username)
                if u.password: proxy["password"] = unquote(u.password)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    headless=os.environ.get("AUTO_APPLY_HEADLESS") == "1",
                    proxy=proxy)
                page = browser.new_page()
                result = adapter.run_job(page, job, run_dir, log)
                browser.close()
            print(result, "->", run_dir)
        except NeedsUser as e:
            print("NEEDS_USER:", write_needs_user(e)["question"])
        except Refused as e:
            print("REFUSED:", e)
        except Exception as e:
            # Navigation/selector failures: failure capture already written by
            # the adapter; report cleanly instead of crashing with a traceback.
            print(f"FAILED: {type(e).__name__}: {str(e).splitlines()[0]} -> {run_dir}")
        finally:
            q.save(); log.save(run_dir)

if __name__ == "__main__":
    main()
