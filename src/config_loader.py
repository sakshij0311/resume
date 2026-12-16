"""Configuration and candidate profile loaders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.models import CandidateProfile


def load_json(path: Path) -> dict[str, Any]:
    """Read and parse a UTF-8 JSON file."""
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_config(config_path: Path) -> dict[str, Any]:
    """Load runtime configuration from config.json."""
    return load_json(config_path)


def load_candidate_profile(profile_path: Path) -> CandidateProfile:
    """Load and validate candidate profile into a CandidateProfile dataclass."""
    raw = load_json(profile_path)
    return CandidateProfile(
        full_name=str(raw.get("full_name", "")).strip(),
        email=str(raw.get("email", "")).strip(),
        phone=str(raw.get("phone", "")).strip(),
        linkedin_url=str(raw.get("linkedin_url", "")).strip(),
        github_url=str(raw.get("github_url", "")).strip(),
        current_location=str(raw.get("current_location", "")).strip(),
        preferred_locations=[str(x).strip() for x in raw.get("preferred_locations", []) if str(x).strip()],
        experience_years=float(raw.get("experience_years", 4.0)),
        min_target_experience_years=float(raw.get("min_target_experience_years", 4.0)),
        max_target_experience_years=(
            float(raw["max_target_experience_years"])
            if raw.get("max_target_experience_years") is not None
            else None
        ),
        current_role=str(raw.get("current_role", "DevOps Engineer")).strip(),
        current_ctc=str(raw.get("current_ctc", "")).strip(),
        expected_ctc=str(raw.get("expected_ctc", "")).strip(),
        notice_period=str(raw.get("notice_period", "")).strip(),
        resume_path=str(raw.get("resume_path", "profile/resume.pdf")).strip(),
        target_role_keywords=[str(x).strip().lower() for x in raw.get("target_role_keywords", []) if str(x).strip()],
        exclude_title_keywords=[str(x).strip().lower() for x in raw.get("exclude_title_keywords", []) if str(x).strip()],
        skills=[str(x).strip() for x in raw.get("skills", []) if str(x).strip()],
        resume_highlights=[str(x).strip() for x in raw.get("resume_highlights", []) if str(x).strip()],
    )
