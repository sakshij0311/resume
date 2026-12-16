"""Unit tests covering email alert parsing, DevOps 4+ yrs filtering, HR email filtering, and digest rendering."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.emailer import render_digest_html, send_recruiter_applications
from src.hr_report import IST, collect_hr_records, render_hr_list_html, render_hr_list_plaintext
from src.matcher import (
    filter_recruiter_emails,
    matches_experience_requirement,
    matches_role_title,
    score_and_enrich_job,
)
from src.models import CandidateProfile, JobListing
from src.parsers.email_alerts import parse_alert_html
from src.state import JobStateStore, canonicalize_url, compute_job_key


def _sample_profile() -> CandidateProfile:
    return CandidateProfile(
        full_name="Sakshi Sharma",
        email="sakshi@example.com",
        phone="+91-9999999999",
        linkedin_url="https://www.linkedin.com/in/sakshi",
        github_url="https://github.com/sakshi",
        current_location="Bengaluru",
        preferred_locations=["Bengaluru", "Pune", "Remote"],
        experience_years=4.5,
        min_target_experience_years=4.0,
        max_target_experience_years=9.0,
        current_role="DevOps Engineer",
        current_ctc="14 LPA",
        expected_ctc="20 LPA",
        notice_period="30 Days",
        resume_path="profile/resume.pdf",
        target_role_keywords=["devops", "sre", "site reliability", "platform engineer", "cloud engineer", "kubernetes"],
        exclude_title_keywords=["intern", "fresher", "director"],
        skills=["AWS", "Kubernetes", "Docker", "Terraform", "CI/CD", "Jenkins", "Linux"],
        resume_highlights=["Scaled EKS clusters and Terraform IaC across multi-account AWS."],
    )


class TestEmailAlertParser(unittest.TestCase):
    def test_parse_linkedin_and_naukri_html(self) -> None:
        linkedin_html = """
        <html><body>
          <a href="https://www.linkedin.com/comm/jobs/view/123456789/?trackingId=abc">Senior DevOps Engineer</a>
          <span>Acme Cloud</span><span>Bengaluru, India</span><span>4+ years experience. Send CV to hr@acmecloud.io</span>
          <a href="https://www.linkedin.com/jobs/settings">Unsubscribe</a>
        </body></html>
        """
        jobs = parse_alert_html(linkedin_html, sender="jobs-noreply@linkedin.com", subject="DevOps jobs")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].source, "LinkedIn")
        self.assertEqual(jobs[0].title, "Senior DevOps Engineer")
        self.assertEqual(jobs[0].company, "Acme Cloud")
        self.assertIn("hr@acmecloud.io", jobs[0].recruiter_emails)

        naukri_html = """
        <html><body>
          <a href="https://www.naukri.com/job-listings-devops-engineer-xyz-4-to-7-years?src=alert">DevOps Engineer</a>
          <span>XYZ FinTech</span><span>Pune</span><span>4-7 Yrs</span>
        </body></html>
        """
        n_jobs = parse_alert_html(naukri_html, sender="jobalerts@naukri.com", subject="Naukri DevOps Alert")
        self.assertEqual(len(n_jobs), 1)
        self.assertEqual(n_jobs[0].source, "Naukri")
        self.assertEqual(n_jobs[0].experience_text, "4-7 Yrs")


class TestMatcherAndFilters(unittest.TestCase):
    def test_experience_filtering_for_4_plus_years(self) -> None:
        profile = _sample_profile()
        good_range = JobListing("Naukri", "DevOps Engineer", "A", "Pune", "https://example.com/1", "Looking for 4-7 yrs AWS")
        good_plus = JobListing("LinkedIn", "SRE", "B", "Bengaluru", "https://example.com/2", "Minimum 5+ years in Kubernetes")
        junior_range = JobListing("Naukri", "DevOps Engineer", "C", "Pune", "https://example.com/3", "Experience: 1-3 yrs")
        too_senior = JobListing("LinkedIn", "DevOps Engineer", "D", "Remote", "https://example.com/4", "10+ years required")

        self.assertTrue(matches_experience_requirement(good_range, profile))
        self.assertTrue(matches_experience_requirement(good_plus, profile))
        self.assertFalse(matches_experience_requirement(junior_range, profile))
        self.assertFalse(matches_experience_requirement(too_senior, profile))

    def test_role_title_and_recruiter_email_filtering(self) -> None:
        profile = _sample_profile()
        intern_job = JobListing("LinkedIn", "DevOps Intern", "X", "Remote", "https://example.com/i")
        devops_job = JobListing("LinkedIn", "Platform DevOps Engineer", "Y", "Bengaluru", "https://example.com/d", "AWS Kubernetes Terraform")
        self.assertFalse(matches_role_title(intern_job, profile))
        self.assertTrue(matches_role_title(devops_job, profile))

        filtered = filter_recruiter_emails(
            ["noreply@linkedin.com", "alerts@naukri.com", "sakshi@example.com", "talent@company.com"],
            candidate_email=profile.email,
            blocked_domains=["linkedin.com", "naukri.com"],
            blocked_prefixes=["noreply", "alerts"],
        )
        self.assertEqual(filtered, ["talent@company.com"])

        enriched = score_and_enrich_job(devops_job, profile)
        self.assertGreaterEqual(enriched.match_score, 70)
        self.assertIn("AWS", enriched.matched_skills)
        self.assertIn("updated resume attached", enriched.cover_letter_draft)


class TestStateAndEmailer(unittest.TestCase):
    def test_canonical_url_and_state_dedup(self) -> None:
        u1 = "https://www.linkedin.com/comm/jobs/view/999/?trackingId=one"
        u2 = "https://www.linkedin.com/comm/jobs/view/999/?trackingId=two"
        self.assertEqual(canonicalize_url(u1), canonicalize_url(u2))

        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "processed.json"
            state_path.write_text(json.dumps({"processed_jobs": {}}), encoding="utf-8")
            store = JobStateStore(state_path)
            job = JobListing("LinkedIn", "DevOps Engineer", "Acme", "Bengaluru", u1)
            job.job_key = compute_job_key(job)
            self.assertFalse(store.is_processed(job.job_key))
            store.mark_processed(job, emailed_to=["hr@acme.io"])
            store.save()

            reloaded = JobStateStore(state_path)
            self.assertTrue(reloaded.is_processed(job.job_key))

    def test_dry_run_recruiter_and_html_digest(self) -> None:
        profile = _sample_profile()
        job = score_and_enrich_job(
            JobListing(
                source="LinkedIn",
                title="Senior DevOps Engineer",
                company="CloudScale",
                location="Bengaluru",
                apply_url="https://www.linkedin.com/jobs/view/42",
                description="AWS Kubernetes Terraform 4-6 yrs",
                recruiter_emails=["hiring@cloudscale.io"],
            ),
            profile,
        )
        outcomes = send_recruiter_applications(
            jobs=[job],
            profile=profile,
            resume_path=Path("nonexistent.pdf"),
            smtp_user="",
            smtp_password="",
            dry_run=True,
        )
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0].status, "dry_run")

        html_out = render_digest_html("16 Dec 2026, 08:45 AM IST", [job], outcomes, profile, warnings=[])
        self.assertIn("Senior DevOps Engineer", html_out)
        self.assertIn("hiring@cloudscale.io", html_out)
        self.assertIn("Apply Now", html_out)


class TestHRReport(unittest.TestCase):
    def test_collect_and_render_evening_hr_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "processed.json"
            now_utc = datetime.now(timezone.utc)
            yesterday_utc = now_utc - timedelta(days=2)
            payload = {
                "processed_jobs": {
                    "k1": {
                        "source": "Naukri",
                        "title": "Azure DevOps Engineer",
                        "company": "CloudNine",
                        "location": "Pune",
                        "apply_url": "https://www.naukri.com/job-1",
                        "emailed_to": ["hr@cloudnine.io"],
                        "processed_at": now_utc.isoformat(),
                    },
                    "k2": {
                        "source": "LinkedIn",
                        "title": "SRE",
                        "company": "OldTech",
                        "location": "Remote",
                        "apply_url": "https://www.linkedin.com/jobs/view/2",
                        "emailed_to": ["talent@oldtech.io"],
                        "processed_at": yesterday_utc.isoformat(),
                    },
                }
            }
            state_path.write_text(json.dumps(payload), encoding="utf-8")
            store = JobStateStore(state_path)
            today_rows, all_rows, total_today = collect_hr_records(store, target_date_ist=now_utc.astimezone(IST))

            self.assertEqual(len(today_rows), 1)
            self.assertEqual(today_rows[0].hr_email, "hr@cloudnine.io")
            self.assertEqual(len(all_rows), 2)
            self.assertEqual(total_today, 1)

            html_body = render_hr_list_html("16 Dec 2026, 05:45 PM IST", today_rows, all_rows, total_today, "Sakshi Jamne")
            self.assertIn("hr@cloudnine.io", html_body)
            self.assertIn("CloudNine", html_body)
            self.assertIn("talent@oldtech.io", html_body)

            text_body = render_hr_list_plaintext("16 Dec 2026, 05:45 PM IST", today_rows, all_rows, total_today, "Sakshi Jamne")
            self.assertIn("hr@cloudnine.io", text_body)


if __name__ == "__main__":
    unittest.main()
