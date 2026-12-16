"""Filter DevOps 4+ year roles, score against candidate skills, and draft tailored applications."""

from __future__ import annotations

import re
from typing import Iterable

from src.models import CandidateProfile, JobListing

RANGE_EXP_RE = re.compile(
    r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*(?:\+?\s*)?(?:yrs?|years?)\b",
    re.IGNORECASE,
)
PLUS_EXP_RE = re.compile(
    r"\b(\d{1,2})\s*\+\s*(?:yrs?|years?)\b",
    re.IGNORECASE,
)
SINGLE_EXP_RE = re.compile(
    r"\b(?:minimum|min|at\s+least|experience\s*(?:of|:)?)\s*(\d{1,2})\s*(?:\+?\s*)?(?:yrs?|years?)\b",
    re.IGNORECASE,
)


def matches_role_title(job: JobListing, profile: CandidateProfile) -> bool:
    """Return True if job title matches DevOps/SRE/Cloud targets and is not excluded."""
    title_lower = job.title.lower()
    if any(bad in title_lower for bad in profile.exclude_title_keywords):
        return False
    combined = f"{job.title} {job.description}".lower()
    return any(kw in combined for kw in profile.target_role_keywords)


def matches_experience_requirement(job: JobListing, profile: CandidateProfile) -> bool:
    """Ensure job aligns with 4+ years experience (rejects junior-only or overly senior)."""
    text = f"{job.title} {job.experience_text} {job.description}"
    min_target = profile.min_target_experience_years
    max_target = profile.max_target_experience_years

    range_matches = RANGE_EXP_RE.findall(text)
    if range_matches:
        for low_s, high_s in range_matches:
            low, high = int(low_s), int(high_s)
            if high < min_target:
                return False
            if max_target is not None and low > max_target:
                return False
        return True

    plus_matches = PLUS_EXP_RE.findall(text)
    if plus_matches:
        vals = [int(v) for v in plus_matches]
        if max_target is not None and any(v > max_target for v in vals):
            return False
        # Reject explicit 0+/1+ junior ads if min_target >= 4, keep 2+/3+/4+/5+.
        if all(v < 2 for v in vals) and min_target >= 4:
            return False
        return True

    single_matches = SINGLE_EXP_RE.findall(text)
    if single_matches:
        vals = [int(v) for v in single_matches]
        if max_target is not None and any(v > max_target for v in vals):
            return False
        return True

    # Alert cards without explicit experience text are kept if title passes role filter.
    return True


def filter_recruiter_emails(
    emails: Iterable[str],
    candidate_email: str,
    blocked_domains: Iterable[str],
    blocked_prefixes: Iterable[str],
) -> list[str]:
    """Keep only realistic HR/recruiter emails and drop platform/noreply addresses."""
    b_domains = [d.lower() for d in blocked_domains]
    b_prefixes = [p.lower() for p in blocked_prefixes]
    candidate_lower = candidate_email.strip().lower()

    valid: list[str] = []
    for raw in emails:
        addr = raw.strip().lower()
        if "@" not in addr or addr == candidate_lower:
            continue
        local, domain = addr.split("@", 1)
        if any(domain == d or domain.endswith("." + d) for d in b_domains):
            continue
        if any(
            local == p
            or local.startswith(p + "+")
            or local.startswith(p + ".")
            or local.startswith(p + "-")
            or local.startswith(p + "_")
            for p in b_prefixes
        ):
            continue
        valid.append(addr)
    return sorted(set(valid))


def score_and_enrich_job(job: JobListing, profile: CandidateProfile) -> JobListing:
    """Compute skill/location match score and generate a tailored cover letter draft."""
    haystack = f"{job.title} {job.description}".lower()
    matched = [skill for skill in profile.skills if re.search(rf"(?<!\w){re.escape(skill.lower())}(?!\w)", haystack)]

    score = 35  # Base score for passing DevOps + 4+ yrs filter
    if any(kw in job.title.lower() for kw in ("devops", "azure", "sre", "site reliability", "platform", "cloud")):
        score += 20
    score += min(30, len(matched) * 5)
    loc_lower = job.location.lower()
    if any(pref.lower().startswith("all") or pref.lower() in loc_lower for pref in profile.preferred_locations):
        score += 10
    if job.recruiter_emails:
        score += 5

    job.matched_skills = matched
    job.match_score = min(100, score)
    job.cover_letter_draft = build_cover_letter(job, profile)
    return job


def build_cover_letter(job: JobListing, profile: CandidateProfile) -> str:
    """Create a concise, recruiter-ready application email/cover note."""
    top_skills = ", ".join(job.matched_skills[:6]) if job.matched_skills else ", ".join(profile.skills[:6])
    highlights_block = "\n".join(f"- {item}" for item in profile.resume_highlights)
    exp_str = f"{profile.experience_years:g}+"

    return (
        f"Hi Hiring Team,\n\n"
        f"I am writing to express my interest in the {job.title} role at {job.company}. "
        f"I bring {exp_str} years of hands-on experience as a {profile.current_role}, with strong expertise in {top_skills}.\n\n"
        f"Key Highlights:\n{highlights_block}\n\n"
        f"Quick Details:\n"
        f"- Total Experience: {exp_str} Years\n"
        f"- Current / Expected CTC: {profile.current_ctc} / {profile.expected_ctc}\n"
        f"- Notice Period: {profile.notice_period}\n"
        f"- Preferred Locations: {', '.join(profile.preferred_locations[:5])}\n"
        f"- LinkedIn: {profile.linkedin_url}\n\n"
        f"Please find my resume attached for your review. I would welcome the opportunity to discuss how I can contribute to {job.company}.\n\n"
        f"Best regards,\n"
        f"{profile.full_name}\n"
        f"{profile.phone} | {profile.email}"
    )
