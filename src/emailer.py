"""Send recruiter application emails (with PDF resume) and daily 10 AM IST digest reports."""

from __future__ import annotations

import html
import smtplib
from email.message import EmailMessage
from pathlib import Path

from src.models import CandidateProfile, EmailOutcome, JobListing


def _attach_pdf(msg: EmailMessage, resume_path: Path) -> bool:
    if not resume_path.exists() or not resume_path.is_file():
        return False
    data = resume_path.read_bytes()
    msg.add_attachment(
        data,
        maintype="application",
        subtype="pdf",
        filename=resume_path.name,
    )
    return True


def send_recruiter_applications(
    jobs: list[JobListing],
    profile: CandidateProfile,
    resume_path: Path,
    smtp_user: str,
    smtp_password: str,
    smtp_host: str = "smtp.gmail.com",
    smtp_port: int = 465,
    max_emails: int = 10,
    dry_run: bool = True,
) -> list[EmailOutcome]:
    """Send direct application emails where HR/recruiter emails were discovered."""
    outcomes: list[EmailOutcome] = []
    sent_count = 0

    for job in jobs:
        if not job.recruiter_emails:
            continue
        for recipient in job.recruiter_emails:
            if sent_count >= max_emails:
                outcomes.append(
                    EmailOutcome(
                        job=job,
                        recipient_email=recipient,
                        status="skipped",
                        detail=f"Reached daily cap ({max_emails})",
                    )
                )
                continue

            if dry_run:
                sent_count += 1
                outcomes.append(
                    EmailOutcome(
                        job=job,
                        recipient_email=recipient,
                        status="dry_run",
                        detail="Preview only (set recruiter_emailer.dry_run=false in config.json to send live)",
                    )
                )
                continue

            if not smtp_user or not smtp_password:
                outcomes.append(
                    EmailOutcome(
                        job=job,
                        recipient_email=recipient,
                        status="failed",
                        detail="Missing GMAIL_USER or GMAIL_APP_PASSWORD",
                    )
                )
                continue

            msg = EmailMessage()
            msg["Subject"] = (
                f"Application for {job.title} | {profile.experience_years:g}+ Yrs DevOps | {profile.full_name}"
            )
            msg["From"] = f"{profile.full_name} <{smtp_user}>"
            msg["To"] = recipient
            msg["Reply-To"] = profile.email or smtp_user
            msg.set_content(job.cover_letter_draft)
            attached = _attach_pdf(msg, resume_path)

            try:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as server:
                    server.login(smtp_user, smtp_password)
                    server.send_message(msg)
                sent_count += 1
                note = "Sent with resume" if attached else "Sent (resume.pdf not found)"
                outcomes.append(EmailOutcome(job=job, recipient_email=recipient, status="sent", detail=note))
            except Exception as exc:  # pragma: no cover - network failure path
                outcomes.append(EmailOutcome(job=job, recipient_email=recipient, status="failed", detail=str(exc)))

    return outcomes


def render_digest_html(
    date_label_ist: str,
    jobs: list[JobListing],
    outcomes: list[EmailOutcome],
    profile: CandidateProfile,
    warnings: list[str],
) -> str:
    """Render a clean, mobile-friendly HTML digest for the daily 10 AM IST email."""
    sent_count = sum(1 for o in outcomes if o.status == "sent")
    dry_count = sum(1 for o in outcomes if o.status == "dry_run")

    warnings_html = ""
    if warnings:
        items = "".join(f"<li>{html.escape(w)}</li>" for w in warnings)
        warnings_html = (
            f"<div style='background:#fff8e1;border-left:4px solid #f59e0b;padding:12px;margin:16px 0;'>"
            f"<strong>Setup Notes:</strong><ul style='margin:6px 0 0 18px;'>{items}</ul></div>"
        )

    outcomes_rows = ""
    if outcomes:
        rows = []
        for out in outcomes:
            rows.append(
                f"<tr>"
                f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(out.job.company)}</td>"
                f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(out.job.title)}</td>"
                f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(out.recipient_email)}</td>"
                f"<td style='padding:8px;border:1px solid #e5e7eb;'><strong>{html.escape(out.status.upper())}</strong><br>"
                f"<small>{html.escape(out.detail)}</small></td>"
                f"</tr>"
            )
        outcomes_rows = (
            "<h3>Direct Recruiter Emails</h3>"
            "<table style='border-collapse:collapse;width:100%;font-size:14px;'>"
            "<thead><tr style='background:#f3f4f6;'>"
            "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Company</th>"
            "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Role</th>"
            "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>HR Email</th>"
            "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Status</th>"
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
        )

    job_cards = []
    for idx, job in enumerate(jobs, start=1):
        skills = ", ".join(job.matched_skills) if job.matched_skills else "DevOps / Cloud"
        draft_escaped = html.escape(job.cover_letter_draft).replace("\n", "<br>")
        job_cards.append(
            f"<div style='border:1px solid #e5e7eb;border-radius:8px;padding:14px;margin:12px 0;'>"
            f"<div style='font-size:16px;font-weight:700;'>{idx}. {html.escape(job.title)} "
            f"<span style='color:#2563eb;font-size:13px;'>({job.match_score}% match)</span></div>"
            f"<div style='color:#374151;margin:4px 0 8px 0;'>"
            f"<strong>{html.escape(job.company)}</strong> &bull; {html.escape(job.location)} &bull; "
            f"Source: <strong>{html.escape(job.source)}</strong>"
            + (f" &bull; Exp: {html.escape(job.experience_text)}" if job.experience_text else "")
            + f"</div>"
            f"<div style='font-size:13px;color:#4b5563;margin-bottom:10px;'>Matched Skills: {html.escape(skills)}</div>"
            f"<a href='{html.escape(job.apply_url)}' "
            f"style='display:inline-block;background:#2563eb;color:#ffffff;text-decoration:none;"
            f"padding:8px 14px;border-radius:6px;font-size:14px;font-weight:600;'>Apply Now &rarr;</a>"
            f"<details style='margin-top:10px;'>"
            f"<summary style='cursor:pointer;color:#1f2937;font-weight:600;'>Tailored Cover Letter / HR Message</summary>"
            f"<div style='background:#f9fafb;padding:10px;border-radius:6px;margin-top:6px;font-size:13px;'>{draft_escaped}</div>"
            f"</details>"
            f"</div>"
        )

    jobs_section = (
        "".join(job_cards)
        if job_cards
        else "<p style='color:#6b7280;'>No new matching DevOps (4+ years) jobs were found in today's window.</p>"
    )

    return (
        "<!DOCTYPE html><html><body style='font-family:Arial,sans-serif;max-width:760px;margin:0 auto;padding:16px;color:#111827;'>"
        f"<h2 style='margin-bottom:4px;'>Daily DevOps (4+ Yrs) Job Digest &mdash; {html.escape(date_label_ist)}</h2>"
        f"<p style='color:#4b5563;margin-top:0;'>Candidate: <strong>{html.escape(profile.full_name)}</strong> | "
        f"Exp: {profile.experience_years:g}+ yrs | CTC: {html.escape(profile.current_ctc)} &rarr; {html.escape(profile.expected_ctc)} | "
        f"Notice: {html.escape(profile.notice_period)}</p>"
        f"<div style='display:flex;gap:12px;flex-wrap:wrap;background:#eff6ff;padding:12px;border-radius:8px;'>"
        f"<div><strong>Matched Jobs:</strong> {len(jobs)}</div>"
        f"<div><strong>Recruiter Emails Sent:</strong> {sent_count}</div>"
        f"<div><strong>Email Previews (Dry Run):</strong> {dry_count}</div>"
        f"</div>"
        f"{warnings_html}"
        f"{outcomes_rows}"
        f"<h3 style='margin-top:20px;'>Matched Jobs (1-Click Apply Links + Tailored Drafts)</h3>"
        f"{jobs_section}"
        "</body></html>"
    )


def render_digest_plaintext(
    date_label_ist: str,
    jobs: list[JobListing],
    outcomes: list[EmailOutcome],
    profile: CandidateProfile,
    warnings: list[str],
) -> str:
    """Plain-text fallback for the daily 10 AM IST digest email."""
    lines = [
        f"Daily DevOps (4+ Yrs) Job Digest - {date_label_ist}",
        f"Candidate: {profile.full_name} ({profile.experience_years:g}+ yrs)",
        f"Matched Jobs: {len(jobs)} | Recruiter Emails: {len(outcomes)}",
        "",
    ]
    if warnings:
        lines.append("Setup Notes:")
        lines.extend(f"- {w}" for w in warnings)
        lines.append("")
    if outcomes:
        lines.append("Direct Recruiter Emails:")
        for out in outcomes:
            lines.append(f"- {out.job.company} | {out.job.title} -> {out.recipient_email} [{out.status}: {out.detail}]")
        lines.append("")
    lines.append("Matched Jobs:")
    for idx, job in enumerate(jobs, start=1):
        lines.append(f"{idx}. {job.title} ({job.match_score}% match) - {job.company} | {job.location} [{job.source}]")
        lines.append(f"   Apply: {job.apply_url}")
    return "\n".join(lines)


def send_daily_digest(
    recipient_email: str,
    subject_prefix: str,
    date_label_ist: str,
    jobs: list[JobListing],
    outcomes: list[EmailOutcome],
    profile: CandidateProfile,
    warnings: list[str],
    smtp_user: str,
    smtp_password: str,
    smtp_host: str = "smtp.gmail.com",
    smtp_port: int = 465,
) -> tuple[bool, str]:
    """Send the daily HTML + plain-text digest email via Gmail SMTP."""
    target = recipient_email.strip() or profile.email.strip() or smtp_user.strip()
    if not target or not smtp_user or not smtp_password:
        return False, "Missing SMTP credentials or recipient email."

    html_body = render_digest_html(date_label_ist, jobs, outcomes, profile, warnings)
    text_body = render_digest_plaintext(date_label_ist, jobs, outcomes, profile, warnings)

    msg = EmailMessage()
    msg["Subject"] = f"{subject_prefix} {len(jobs)} Matches | {date_label_ist}"
    msg["From"] = f"DevOps Job Assistant <{smtp_user}>"
    msg["To"] = target
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as server:
        server.login(smtp_user, smtp_password)
        server.send_message(msg)
    return True, f"Digest sent to {target}"
