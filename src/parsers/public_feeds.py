"""Optional public JSON job feed parsers (Remotive & Arbeitnow)."""

from __future__ import annotations

import json
import re
from html import unescape
from urllib.error import URLError
from urllib.request import Request, urlopen

from src.models import JobListing

TAG_RE = re.compile(r"<[^>]+>")
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")


def _strip_html(raw: str) -> str:
    return " ".join(TAG_RE.sub(" ", unescape(raw or "")).split())


def _get_json(url: str, timeout: int = 15) -> dict:
    req = Request(url, headers={"User-Agent": "DevOps-Job-Digest/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def fetch_remotive_devops_jobs(limit: int = 25) -> list[JobListing]:
    """Fetch remote DevOps / SysAdmin jobs from Remotive public API."""
    url = "https://remotive.com/api/remote-jobs?category=devops&limit=" + str(limit)
    try:
        payload = _get_json(url)
    except (URLError, TimeoutError, json.JSONDecodeError, OSError):
        return []

    jobs: list[JobListing] = []
    for item in payload.get("jobs", [])[:limit]:
        desc = _strip_html(item.get("description", ""))
        emails = sorted(set(EMAIL_RE.findall(desc)))
        jobs.append(
            JobListing(
                source="Remotive",
                title=str(item.get("title", "")).strip(),
                company=str(item.get("company_name", "")).strip() or "Unknown",
                location=str(item.get("candidate_required_location", "Remote")).strip() or "Remote",
                apply_url=str(item.get("url", "")).strip(),
                description=desc[:1500],
                recruiter_emails=emails,
                posted_at=str(item.get("publication_date", "")).strip(),
            )
        )
    return jobs


def fetch_arbeitnow_devops_jobs(limit: int = 25) -> list[JobListing]:
    """Fetch DevOps-related jobs from Arbeitnow public job board API."""
    url = "https://www.arbeitnow.com/api/job-board-api"
    try:
        payload = _get_json(url)
    except (URLError, TimeoutError, json.JSONDecodeError, OSError):
        return []

    jobs: list[JobListing] = []
    for item in payload.get("data", []):
        title = str(item.get("title", "")).strip()
        tags = " ".join(str(t) for t in item.get("tags", []))
        if not any(k in f"{title} {tags}".lower() for k in ("devops", "sre", "platform", "kubernetes", "cloud")):
            continue
        desc = _strip_html(item.get("description", ""))
        emails = sorted(set(EMAIL_RE.findall(desc)))
        location = "Remote" if item.get("remote") else str(item.get("location", "Remote")).strip()
        jobs.append(
            JobListing(
                source="Arbeitnow",
                title=title,
                company=str(item.get("company_name", "")).strip() or "Unknown",
                location=location or "Remote",
                apply_url=str(item.get("url", "")).strip(),
                description=desc[:1500],
                recruiter_emails=emails,
                posted_at=str(item.get("created_at", "")).strip(),
            )
        )
        if len(jobs) >= limit:
            break
    return jobs
