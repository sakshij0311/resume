"""Evening 6:00 PM IST report of all HR/recruiter emails sent with Sakshi's resume."""

from __future__ import annotations

import argparse
import html
import os
import smtplib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from src.config_loader import load_candidate_profile, load_config
from src.state import JobStateStore

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass
class HROutreachRecord:
    """Single HR email outreach entry extracted from processed job state."""

    hr_email: str
    company: str
    title: str
    location: str
    source: str
    apply_url: str
    sent_at_ist: datetime


def _parse_ist_timestamp(ts_str: str) -> datetime | None:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


def collect_hr_records(
    state_store: JobStateStore,
    target_date_ist: datetime | None = None,
) -> tuple[list[HROutreachRecord], list[HROutreachRecord], int]:
    """Return (today_ist_records, all_recent_records, total_jobs_checked_today)."""
    now_ist = target_date_ist or datetime.now(IST)
    today_date = now_ist.date()

    today_records: list[HROutreachRecord] = []
    all_records: list[HROutreachRecord] = []
    total_jobs_today = 0

    for record in state_store.data.values():
        sent_dt_ist = _parse_ist_timestamp(str(record.get("processed_at", "")))
        if sent_dt_ist is None:
            continue
        if sent_dt_ist.date() == today_date:
            total_jobs_today += 1

        emailed_list = record.get("emailed_to") or []
        for hr_email in emailed_list:
            entry = HROutreachRecord(
                hr_email=str(hr_email),
                company=str(record.get("company", "Unknown")),
                title=str(record.get("title", "DevOps Engineer")),
                location=str(record.get("location", "India / Remote")),
                source=str(record.get("source", "")),
                apply_url=str(record.get("apply_url", "")),
                sent_at_ist=sent_dt_ist,
            )
            all_records.append(entry)
            if sent_dt_ist.date() == today_date:
                today_records.append(entry)

    today_records.sort(key=lambda r: r.sent_at_ist, reverse=True)
    all_records.sort(key=lambda r: r.sent_at_ist, reverse=True)
    return today_records, all_records, total_jobs_today


def _render_rows_html(records: list[HROutreachRecord]) -> str:
    rows = []
    for idx, rec in enumerate(records, start=1):
        time_label = rec.sent_at_ist.strftime("%d %b %Y, %I:%M %p IST")
        link_cell = (
            f"<a href='{html.escape(rec.apply_url)}'>View Job</a>"
            if rec.apply_url
            else "-"
        )
        rows.append(
            "<tr>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'>{idx}</td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(rec.hr_email)}</td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(rec.company)}</td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(rec.title)}</td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(rec.source)}</td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'>{html.escape(time_label)}</td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'>{link_cell}</td>"
            "</tr>"
        )
    return (
        "<table style='border-collapse:collapse;width:100%;font-size:13px;'>"
        "<thead><tr style='background:#f3f4f6;'>"
        "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>#</th>"
        "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>HR Email</th>"
        "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Company</th>"
        "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Role</th>"
        "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Source</th>"
        "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Sent At (IST)</th>"
        "<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Job Link</th>"
        "</tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody>"
        "</table>"
    )


def render_hr_list_html(
    date_label_ist: str,
    today_records: list[HROutreachRecord],
    all_records: list[HROutreachRecord],
    total_jobs_today: int,
    candidate_name: str,
) -> str:
    """Render the 6:00 PM IST HTML report of HRs emailed."""
    today_section = (
        _render_rows_html(today_records)
        if today_records
        else "<p style='color:#6b7280;'>Aaj koi direct HR email address job alerts mein nahi mila (0 HR emails sent today). "
        "Subah ke digest mein sabhi direct apply links bhej diye gaye the.</p>"
    )
    history_section = (
        _render_rows_html(all_records[:50])
        if all_records
        else "<p style='color:#6b7280;'>Abhi tak koi HR email send history recorded nahi hai.</p>"
    )

    return (
        "<!DOCTYPE html><html><body style='font-family:Arial,sans-serif;max-width:820px;margin:0 auto;padding:16px;color:#111827;'>"
        f"<h2 style='margin-bottom:4px;'>6:00 PM Daily HR Outreach List &mdash; {html.escape(date_label_ist)}</h2>"
        f"<p style='color:#4b5563;margin-top:0;'>Candidate: <strong>{html.escape(candidate_name)}</strong></p>"
        f"<div style='display:flex;gap:16px;flex-wrap:wrap;background:#eff6ff;padding:12px;border-radius:8px;margin-bottom:18px;'>"
        f"<div><strong>HRs Emailed Today:</strong> {len(today_records)}</div>"
        f"<div><strong>Total Jobs Processed Today:</strong> {total_jobs_today}</div>"
        f"<div><strong>Total HRs Emailed (Last 60 Days):</strong> {len(all_records)}</div>"
        f"</div>"
        f"<h3>Aaj Jinko Resume Share Kiya Gaya ({len(today_records)})</h3>"
        f"{today_section}"
        f"<h3 style='margin-top:24px;'>Recent HR Outreach History (Latest {min(len(all_records), 50)})</h3>"
        f"{history_section}"
        "</body></html>"
    )


def render_hr_list_plaintext(
    date_label_ist: str,
    today_records: list[HROutreachRecord],
    all_records: list[HROutreachRecord],
    total_jobs_today: int,
    candidate_name: str,
) -> str:
    """Plain-text fallback for the 6:00 PM IST HR list email."""
    lines = [
        f"6:00 PM Daily HR Outreach List - {date_label_ist}",
        f"Candidate: {candidate_name}",
        f"HRs Emailed Today: {len(today_records)} | Jobs Processed Today: {total_jobs_today} | Total History: {len(all_records)}",
        "",
        "Today's Emailed HRs:",
    ]
    if not today_records:
        lines.append("- None today (0 direct HR emails found in today's alerts).")
    else:
        for idx, rec in enumerate(today_records, start=1):
            lines.append(
                f"{idx}. {rec.hr_email} | {rec.company} | {rec.title} ({rec.source}) | {rec.sent_at_ist.strftime('%I:%M %p IST')}"
            )
    if all_records:
        lines.append("")
        lines.append(f"Recent History (up to 20 of {len(all_records)}):")
        for idx, rec in enumerate(all_records[:20], start=1):
            lines.append(
                f"{idx}. {rec.sent_at_ist.strftime('%d %b %Y')} | {rec.hr_email} | {rec.company} | {rec.title}"
            )
    return "\n".join(lines)


def run_hr_report(
    root_dir: Path,
    skip_email_send: bool = False,
    preview_path: Path | None = None,
) -> dict[str, int]:
    """Generate and email the 6:00 PM IST HR outreach list report."""
    config = load_config(root_dir / "config.json")
    profile = load_candidate_profile(root_dir / "profile" / "candidate_profile.json")

    state_cfg = config.get("state", {})
    state_store = JobStateStore(
        file_path=root_dir / state_cfg.get("file_path", "data/processed_jobs.json"),
        retention_days=int(state_cfg.get("retention_days", 60)),
    )

    now_ist = datetime.now(IST)
    date_label_ist = now_ist.strftime("%d %b %Y, %I:%M %p IST")
    today_records, all_records, total_jobs_today = collect_hr_records(state_store, target_date_ist=now_ist)

    html_body = render_hr_list_html(
        date_label_ist=date_label_ist,
        today_records=today_records,
        all_records=all_records,
        total_jobs_today=total_jobs_today,
        candidate_name=profile.full_name,
    )
    text_body = render_hr_list_plaintext(
        date_label_ist=date_label_ist,
        today_records=today_records,
        all_records=all_records,
        total_jobs_today=total_jobs_today,
        candidate_name=profile.full_name,
    )

    if preview_path is not None:
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        preview_path.write_text(html_body, encoding="utf-8")

    if not skip_email_send:
        gmail_user = os.getenv("GMAIL_USER", "").strip() or profile.email
        gmail_app_password = os.getenv("GMAIL_APP_PASSWORD", "").strip()
        recipient = (
            os.getenv("DIGEST_RECIPIENT_EMAIL", "").strip()
            or config.get("digest_email", {}).get("recipient_email", "").strip()
            or profile.email
            or gmail_user
        )
        if not recipient or not gmail_user or not gmail_app_password:
            print("HR report skipped; missing SMTP credentials or recipient email.")
        else:
            digest_cfg = config.get("digest_email", {})
            msg = EmailMessage()
            msg["Subject"] = f"[6 PM HR List] {len(today_records)} HRs Emailed Today | {now_ist.strftime('%d %b %Y')}"
            msg["From"] = f"DevOps Job Assistant <{gmail_user}>"
            msg["To"] = recipient
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")

            with smtplib.SMTP_SSL(
                digest_cfg.get("smtp_host", "smtp.gmail.com"),
                int(digest_cfg.get("smtp_port", 465)),
                timeout=30,
            ) as server:
                server.login(gmail_user, gmail_app_password)
                server.send_message(msg)
            print(f"6 PM HR report sent to {recipient}")

    return {
        "today_hrs": len(today_records),
        "total_jobs_today": total_jobs_today,
        "history_hrs": len(all_records),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Send daily 6:00 PM IST list of HRs emailed with resume")
    parser.add_argument("--skip-email-send", action="store_true", help="Skip SMTP email send (preview only)")
    parser.add_argument(
        "--output-preview",
        default="data/latest_hr_list_preview.html",
        help="Path to write HTML HR list preview",
    )
    args = parser.parse_args()

    root_dir = Path(__file__).resolve().parent.parent
    preview_path = root_dir / args.output_preview if args.output_preview else None
    stats = run_hr_report(root_dir=root_dir, skip_email_send=args.skip_email_send, preview_path=preview_path)
    print(f"HR report complete: {stats}")


if __name__ == "__main__":
    main()
