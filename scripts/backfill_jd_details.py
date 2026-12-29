#!/usr/bin/env python3
"""
scripts/backfill_jd_details.py

Backfill: for every application of EMAIL that has a linked Drive folder with a
job_description.md (or job_posting.txt), run JD detail extraction and fill blank
job_source / location / salary_range / recruiter_* fields. Existing values are
never overwritten. Apps with nothing to fill are left untouched (no jd_details,
no audit entry); apps with every field already filled are skipped without a Claude call.

  python3 -m scripts.backfill_jd_details --dry-run
  python3 -m scripts.backfill_jd_details [--force]   # --force re-runs apps that already have jd_details

Run on the Fly machine (has AWS/Drive/Anthropic creds):
  fly ssh console -C "python3 -m scripts.backfill_jd_details"
"""
from __future__ import annotations
import argparse, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts import storage, applications as app_store

EMAIL = "cdl825@gmail.com"
FIELDS = ("job_source", "location", "salary_range", "recruiter_name", "recruiter_email")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    from apply import WorkflowConfig, extract_job_details, get_gdrive_job_posting
    from routers.applications import _audit_entry

    user_id = storage.get_user_by_email(EMAIL)["user_id"]
    config = WorkflowConfig(progress=lambda _: None, user_label=EMAIL)

    apps = app_store.list_applications(user_id).get("items", [])
    print(f"{len(apps)} applications")
    updated = skipped = failed = 0

    for a in apps:
        rec = app_store.get_application(user_id, a["id"])
        label = f"{rec.get('company')} / {rec.get('role_title')}"
        if rec.get("jd_details") and not args.force:
            skipped += 1
            continue
        if all((rec.get(k) or "").strip() for k in FIELDS):
            skipped += 1
            continue
        folders = [r["gdrive_folder_id"] for r in reversed(rec.get("linked_runs", []))
                   if r.get("gdrive_folder_id")]
        jd = next((t for t in (get_gdrive_job_posting(f, config) for f in folders) if t), None)
        if not jd:
            print(f"- {label}: no job description in Drive, skipped")
            skipped += 1
            continue

        details = extract_job_details(jd, config, url=rec.get("url") or "")
        if not details:
            print(f"! {label}: extraction failed")
            failed += 1
            continue

        would = {k: details[k] for k in FIELDS
                 if details.get(k) and not (rec.get(k) or "").strip()}
        if not would:
            skipped += 1
            continue
        if args.dry_run:
            print(f"? {label}: would fill {would or 'nothing'}")
            continue

        filled = app_store.save_extracted_details(user_id, rec["id"], details) or {}
        if filled:
            rec = app_store.get_application(user_id, rec["id"])
            rec.setdefault("audit_log", []).append(_audit_entry("jd_details_extracted", "system", filled))
            app_store.save_application(user_id, rec)
        print(f"+ {label}: filled {filled or 'nothing'}")
        updated += 1
        time.sleep(1)

    print(f"Done. updated={updated} skipped={skipped} failed={failed}")


if __name__ == "__main__":
    main()
