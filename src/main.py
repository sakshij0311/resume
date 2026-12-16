"""Main entry point for the daily DevOps (4+ years) job matcher and 10 AM IST digest."""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.config_loader import load_candidate_profile, load_config
from src.emailer import (
    render_digest_html,
    send_daily_digest,
    send_recruiter_applications,
)
from src.matcher import (
    filter_recruiter_emails,
    matches_experience_requirement,
    matches_role_title,
    score_and_enrich_job,
)
from src.models import JobListing
from src.parsers.email_alerts import fetch_jobs_from_imap
from src.parsers.public_feeds import fetch_arbeitnow_devops_jobs, fetch_remotive_devops_jobs
from src.state import JobStateStore, compute_job_key

IST = timezone(timedelta(hours=5, minutes=30))


def run_pipeline(
    root_dir: Path,
    force_dry_run: bool = False,
    skip_imap: bool = False,
    skip_email_send: bool = False,
    preview_path: Path | None = None,
    test_email: str = "",
) -> dict[str, int]:
    """Execute one full collection, matching, recruiter email, and digest run."""
    config = load_config(root_dir / "config.json")
    profile = load_candidate_profile(root_dir / "profile" / "candidate_profile.json")
    resume_path = root_dir / profile.resume_path

    state_cfg = config.get("state", {})
    state_store = JobStateStore(
        file_path=root_dir / state_cfg.get("file_path", "data/processed_jobs.json"),
        retention_days=int(state_cfg.get("retention_days", 60)),
    )

    test_recipient = test_email.strip()
    gmail_user = os.getenv("GMAIL_USER", "").strip() or profile.email
    gmail_app_password = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    digest_recipient = (
        test_recipient
        or os.getenv("DIGEST_RECIPIENT_EMAIL", "").strip()
        or config.get("digest_email", {}).get("recipient_email", "").strip()
        or profile.email
        or gmail_user
    )

    warnings: list[str] = []
    if not resume_path.exists():
        warnings.append(f"Resume PDF not found at '{profile.resume_path}'. Add your PDF resume there to attach it to recruiter emails.")
    if profile.full_name == "Your Name":
        warnings.append("Update profile/candidate_profile.json with your real name, CTC, notice period, and skills.")

    raw_jobs: list[JobListing] = []

    imap_cfg = config.get("imap", {})
    if imap_cfg.get("enabled", True) and not skip_imap:
        if gmail_user and gmail_app_password:
            try:
                raw_jobs.extend(
                    fetch_jobs_from_imap(
                        gmail_user=gmail_user,
                        gmail_app_password=gmail_app_password,
                        host=imap_cfg.get("host", "imap.gmail.com"),
                        port=int(imap_cfg.get("port", 993)),
                        mailbox=imap_cfg.get("mailbox", "INBOX"),
                        lookback_hours=int(imap_cfg.get("lookback_hours", 30)),
                        allowed_sender_domains=imap_cfg.get("allowed_sender_domains", ["linkedin.com", "naukri.com"]),
                    )
                )
            except Exception as exc:  # pragma: no cover - network failure path
                warnings.append(f"Gmail IMAP fetch warning: {exc}")
        else:
            warnings.append("GMAIL_USER / GMAIL_APP_PASSWORD not set; skipped LinkedIn & Naukri email alert parsing.")

    feeds_cfg = config.get("public_feeds", {})
    feed_limit = int(feeds_cfg.get("max_jobs_per_feed", 25))
    if feeds_cfg.get("remotive_enabled", True):
        raw_jobs.extend(fetch_remotive_devops_jobs(limit=feed_limit))
    if feeds_cfg.get("arbeitnow_enabled", True):
        raw_jobs.extend(fetch_arbeitnow_devops_jobs(limit=feed_limit))

    recruiter_cfg = config.get("recruiter_emailer", {})
    blocked_domains = recruiter_cfg.get("blocked_email_domains", [])
    blocked_prefixes = recruiter_cfg.get("blocked_email_prefixes", [])

    matched_jobs: list[JobListing] = []
    seen_in_run: set[str] = set()

    for job in raw_jobs:
        if not matches_role_title(job, profile):
            continue
        if not matches_experience_requirement(job, profile):
            continue

        job_key = compute_job_key(job)
        if job_key in seen_in_run or state_store.is_processed(job_key):
            continue
        seen_in_run.add(job_key)
        job.job_key = job_key

        job.recruiter_emails = filter_recruiter_emails(
            job.recruiter_emails,
            candidate_email=profile.email,
            blocked_domains=blocked_domains,
            blocked_prefixes=blocked_prefixes,
        )
        matched_jobs.append(score_and_enrich_job(job, profile))

    matched_jobs.sort(key=lambda j: j.match_score, reverse=True)

    recruiter_dry_run = force_dry_run or bool(recruiter_cfg.get("dry_run", True))
    outcomes = []
    if test_recipient:
        sample_job = (
            matched_jobs[0]
            if matched_jobs
            else score_and_enrich_job(
                JobListing(
                    source="TestPreview",
                    title="Senior Azure DevOps Engineer (4+ Years)",
                    company="Sample Tech Pvt. Ltd.",
                    location="India / Remote",
                    apply_url="https://www.linkedin.com/jobs/",
                    description="Azure DevOps Terraform Kubernetes Docker GitLab CI/CD 4-7 years",
                    experience_text="4-7 Yrs",
                ),
                profile,
            )
        )
        test_job = JobListing(
            source=sample_job.source,
            title=sample_job.title,
            company=sample_job.company,
            location=sample_job.location,
            apply_url=sample_job.apply_url,
            description=sample_job.description,
            experience_text=sample_job.experience_text,
            recruiter_emails=[test_recipient],
            matched_skills=sample_job.matched_skills,
            match_score=sample_job.match_score,
            cover_letter_draft=sample_job.cover_letter_draft,
        )
        outcomes = send_recruiter_applications(
            jobs=[test_job],
            profile=profile,
            resume_path=resume_path,
            smtp_user=gmail_user,
            smtp_password=gmail_app_password,
            smtp_host=config.get("digest_email", {}).get("smtp_host", "smtp.gmail.com"),
            smtp_port=int(config.get("digest_email", {}).get("smtp_port", 465)),
            max_emails=1,
            dry_run=False,
        )
    elif recruiter_cfg.get("enabled", True):
        outcomes = send_recruiter_applications(
            jobs=matched_jobs,
            profile=profile,
            resume_path=resume_path,
            smtp_user=gmail_user,
            smtp_password=gmail_app_password,
            smtp_host=config.get("digest_email", {}).get("smtp_host", "smtp.gmail.com"),
            smtp_port=int(config.get("digest_email", {}).get("smtp_port", 465)),
            max_emails=int(recruiter_cfg.get("max_emails_per_run", 10)),
            dry_run=recruiter_dry_run,
        )

    now_ist = datetime.now(IST)
    date_label_ist = now_ist.strftime("%d %b %Y, %I:%M %p IST")

    if preview_path is not None:
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        preview_path.write_text(
            render_digest_html(date_label_ist, matched_jobs, outcomes, profile, warnings),
            encoding="utf-8",
        )

    digest_cfg = config.get("digest_email", {})
    if digest_cfg.get("enabled", True) and not skip_email_send:
        ok, status_msg = send_daily_digest(
            recipient_email=digest_recipient,
            subject_prefix=digest_cfg.get("subject_prefix", "[Daily DevOps 4+ Yrs]"),
            date_label_ist=date_label_ist,
            jobs=matched_jobs,
            outcomes=outcomes,
            profile=profile,
            warnings=warnings,
            smtp_user=gmail_user,
            smtp_password=gmail_app_password,
            smtp_host=digest_cfg.get("smtp_host", "smtp.gmail.com"),
            smtp_port=int(digest_cfg.get("smtp_port", 465)),
        )
        print(status_msg)
        if not ok:
            print("Digest skipped; check secrets/configuration.")

    if not force_dry_run and not skip_email_send and not test_recipient:
        emailed_map: dict[str, list[str]] = {}
        for out in outcomes:
            if out.status == "sent":
                emailed_map.setdefault(out.job.job_key, []).append(out.recipient_email)
        for job in matched_jobs:
            state_store.mark_processed(job, emailed_to=emailed_map.get(job.job_key, []))
        state_store.save()

    return {
        "raw_jobs": len(raw_jobs),
        "matched_jobs": len(matched_jobs),
        "recruiter_outcomes": len(outcomes),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily DevOps (4+ years) job alert matcher & 10 AM IST digest")
    parser.add_argument("--dry-run", action="store_true", help="Do not send live recruiter emails or mutate processed state")
    parser.add_argument("--skip-imap", action="store_true", help="Skip Gmail IMAP fetch (useful for local smoke testing)")
    parser.add_argument("--skip-email-send", action="store_true", help="Skip sending the digest email via SMTP")
    parser.add_argument("--output-preview", default="data/latest_digest_preview.html", help="Path to write HTML digest preview")
    parser.add_argument("--test-email", default="", help="Send one sample application + digest email to this test address only")
    args = parser.parse_args()

    root_dir = Path(__file__).resolve().parent.parent
    preview_path = root_dir / args.output_preview if args.output_preview else None

    stats = run_pipeline(
        root_dir=root_dir,
        force_dry_run=args.dry_run,
        skip_imap=args.skip_imap,
        skip_email_send=args.skip_email_send,
        preview_path=preview_path,
        test_email=args.test_email,
    )
    print(f"Run complete: {stats}")


if __name__ == "__main__":
    main()
