"""Data models for the DevOps job matching and daily digest automation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class JobListing:
    """Normalized representation of a job posting from any source."""

    source: str
    title: str
    company: str
    location: str
    apply_url: str
    description: str = ""
    experience_text: str = ""
    recruiter_emails: list[str] = field(default_factory=list)
    posted_at: str = ""
    match_score: int = 0
    matched_skills: list[str] = field(default_factory=list)
    cover_letter_draft: str = ""
    job_key: str = ""


@dataclass
class CandidateProfile:
    """Candidate details, experience filters, and resume metadata."""

    full_name: str
    email: str
    phone: str
    linkedin_url: str
    github_url: str
    current_location: str
    preferred_locations: list[str]
    experience_years: float
    min_target_experience_years: float
    max_target_experience_years: Optional[float]
    current_role: str
    current_ctc: str
    expected_ctc: str
    notice_period: str
    resume_path: str
    target_role_keywords: list[str]
    exclude_title_keywords: list[str]
    skills: list[str]
    resume_highlights: list[str]


@dataclass
class EmailOutcome:
    """Result of attempting to send or preview a recruiter application email."""

    job: JobListing
    recipient_email: str
    status: str  # "sent", "dry_run", "skipped", "failed"
    detail: str = ""
