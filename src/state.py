"""Persistent state for deduplicating processed job listings and emailed recruiters."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

from src.models import JobListing


def canonicalize_url(url: str) -> str:
    """Strip noisy tracking query params from job URLs for reliable deduplication."""
    if not url:
        return ""
    parsed = urlparse(url.strip())
    # Keep path for LinkedIn/Naukri job links so tracking params don't create duplicates.
    if any(host in parsed.netloc.lower() for host in ("linkedin.com", "naukri.com")):
        return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", "", ""))
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", parsed.query, ""))


def compute_job_key(job: JobListing) -> str:
    """Compute a stable hash key for a job posting."""
    clean_url = canonicalize_url(job.apply_url)
    base = clean_url if clean_url else f"{job.source.lower()}|{job.title.lower()}|{job.company.lower()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:20]


class JobStateStore:
    """Tracks previously processed jobs so daily runs do not repeat alerts or emails."""

    def __init__(self, file_path: Path, retention_days: int = 60) -> None:
        self.file_path = file_path
        self.retention_days = retention_days
        self.data: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        if not self.file_path.exists():
            self.data = {}
            return
        with self.file_path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        self.data = dict(raw.get("processed_jobs", {}))
        self._prune_expired()

    def _prune_expired(self) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.retention_days)
        kept: dict[str, dict[str, Any]] = {}
        for key, record in self.data.items():
            ts_str = record.get("processed_at")
            if not ts_str:
                kept[key] = record
                continue
            try:
                ts = datetime.fromisoformat(ts_str)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= cutoff:
                    kept[key] = record
            except ValueError:
                kept[key] = record
        self.data = kept

    def is_processed(self, job_key: str) -> bool:
        return job_key in self.data

    def mark_processed(self, job: JobListing, emailed_to: list[str] | None = None) -> None:
        key = job.job_key or compute_job_key(job)
        self.data[key] = {
            "source": job.source,
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "apply_url": job.apply_url,
            "emailed_to": emailed_to or [],
            "processed_at": datetime.now(timezone.utc).isoformat(),
        }

    def save(self) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"processed_jobs": self.data}
        with self.file_path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
