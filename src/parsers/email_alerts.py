"""Parse LinkedIn and Naukri.com job alert emails via Gmail IMAP."""

from __future__ import annotations

import email
import imaplib
import re
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.message import Message
from html.parser import HTMLParser
from typing import Iterable
from urllib.parse import unquote

from src.models import JobListing

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
EXP_SNIPPET_RE = re.compile(
    r"(\d+\s*(?:\+|to|-|–)?\s*\d*\s*(?:yrs?|years?))",
    re.IGNORECASE,
)

SKIP_LINK_TEXT = {
    "unsubscribe",
    "manage alerts",
    "manage job alerts",
    "view all jobs",
    "see all jobs",
    "view more jobs",
    "see more jobs on linkedin",
    "help",
    "privacy",
    "learn why we included this",
    "update your preferences",
    "turn off",
    "settings",
    "apply now",
    "easy apply",
    "view job",
}


def _decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts: list[str] = []
    for chunk, encoding in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(encoding or "utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return "".join(parts).strip()


class _JobEmailHTMLParser(HTMLParser):
    """Extracts anchors along with lightweight surrounding text context."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[dict[str, str]] = []
        self.text_tokens: list[str] = []
        self._in_anchor = False
        self._in_ignored = False
        self._current_href = ""
        self._current_text: list[str] = []
        self._anchor_token_index = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in ("script", "style"):
            self._in_ignored = True
            return
        if tag == "a":
            attr_map = dict(attrs)
            href = (attr_map.get("href") or "").strip()
            if href:
                self._in_anchor = True
                self._current_href = href
                self._current_text = []
                self._anchor_token_index = len(self.text_tokens)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style"):
            self._in_ignored = False
            return
        if tag == "a" and self._in_anchor:
            title = " ".join("".join(self._current_text).split())
            self.anchors.append(
                {
                    "href": self._current_href,
                    "text": title,
                    "token_index": str(self._anchor_token_index),
                }
            )
            self._in_anchor = False
            self._current_href = ""
            self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._in_ignored:
            return
        cleaned = " ".join(data.split())
        if not cleaned:
            return
        self.text_tokens.append(cleaned)
        if self._in_anchor:
            self._current_text.append(cleaned + " ")


def _detect_source(sender: str) -> str:
    lower = sender.lower()
    if "linkedin.com" in lower:
        return "LinkedIn"
    if "naukri.com" in lower:
        return "Naukri"
    return "EmailAlert"


def _is_job_url(url: str, source: str) -> bool:
    lower = url.lower()
    if not lower.startswith(("http://", "https://")):
        return False
    if source == "LinkedIn":
        return "/jobs/view/" in lower or "/comm/jobs/view/" in lower or "linkedin.com/jobs" in lower
    if source == "Naukri":
        return (
            "naukri.com/job-listings" in lower
            or "naukri.com/jd/" in lower
            or "job-listings-" in lower
            or "naukri.com/jobs" in lower
        )
    return True


def _clean_alert_url(url: str) -> str:
    """Unwrap common redirect query parameters if present."""
    if "url=" in url and ("naukri.com" in url or "linkedin.com" in url):
        match = re.search(r"[?&](?:url|u)=([^&]+)", url)
        if match:
            candidate = unquote(match.group(1))
            if candidate.startswith(("http://", "https://")):
                return candidate
    return url


def _extract_company_and_location(context_tokens: list[str], title: str) -> tuple[str, str]:
    """Best-effort heuristic to read company and location right after a job title."""
    filtered = [t for t in context_tokens if t and t.lower() != title.lower()]
    company = filtered[0][:80] if len(filtered) >= 1 else "See Job Link"
    location = filtered[1][:80] if len(filtered) >= 2 else "India / Remote"
    return company, location


def parse_alert_html(html_body: str, sender: str, subject: str = "", posted_at: str = "") -> list[JobListing]:
    """Parse job cards from a LinkedIn or Naukri alert email HTML payload."""
    source = _detect_source(sender)
    parser = _JobEmailHTMLParser()
    parser.feed(html_body)

    jobs: list[JobListing] = []
    seen_urls: set[str] = set()

    for anchor in parser.anchors:
        title = anchor["text"].strip()
        href = _clean_alert_url(anchor["href"])
        if not title or len(title) < 4:
            continue
        if title.lower() in SKIP_LINK_TEXT or any(skip in title.lower() for skip in ("unsubscribe", "manage alert")):
            continue
        if not _is_job_url(href, source):
            continue
        if href in seen_urls:
            continue
        seen_urls.add(href)

        idx = int(anchor["token_index"])
        # Grab a small window after the link for company, location, experience, and HR email.
        window_tokens = parser.text_tokens[idx + 1 : idx + 14]
        context_text = " | ".join(window_tokens)
        company, location = _extract_company_and_location(window_tokens, title)
        exp_match = EXP_SNIPPET_RE.search(context_text)
        exp_text = exp_match.group(1) if exp_match else ""
        emails = sorted(set(EMAIL_RE.findall(context_text)))

        jobs.append(
            JobListing(
                source=source,
                title=title,
                company=company,
                location=location,
                apply_url=href,
                description=f"{subject} — {context_text}".strip(" —"),
                experience_text=exp_text,
                recruiter_emails=emails,
                posted_at=posted_at,
            )
        )
    return jobs


def parse_alert_plaintext(text_body: str, sender: str, subject: str = "", posted_at: str = "") -> list[JobListing]:
    """Fallback parser for plain-text job alert emails."""
    source = _detect_source(sender)
    urls = re.findall(r"https?://[^\s<>\"')]+", text_body)
    emails = sorted(set(EMAIL_RE.findall(text_body)))
    jobs: list[JobListing] = []
    seen_urls: set[str] = set()

    for raw_url in urls:
        url = _clean_alert_url(raw_url)
        if not _is_job_url(url, source) or url in seen_urls:
            continue
        seen_urls.add(url)
        pos = text_body.find(raw_url)
        snippet = text_body[max(0, pos - 180) : min(len(text_body), pos + 180)]
        lines = [line.strip() for line in snippet.splitlines() if line.strip() and raw_url not in line]
        title = lines[0][:100] if lines else (subject or f"{source} DevOps Job")
        exp_match = EXP_SNIPPET_RE.search(snippet)
        jobs.append(
            JobListing(
                source=source,
                title=title,
                company="See Job Link",
                location="India / Remote",
                apply_url=url,
                description=" ".join(lines),
                experience_text=exp_match.group(1) if exp_match else "",
                recruiter_emails=emails,
                posted_at=posted_at,
            )
        )
    return jobs


def _extract_bodies(msg: Message) -> tuple[str, str]:
    html_parts: list[str] = []
    text_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_disposition() == "attachment":
                continue
            ctype = part.get_content_type()
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if ctype == "text/html":
                html_parts.append(decoded)
            elif ctype == "text/plain":
                text_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload is not None:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                text_parts.append(decoded)
    return "\n".join(html_parts), "\n".join(text_parts)


def fetch_jobs_from_imap(
    gmail_user: str,
    gmail_app_password: str,
    host: str = "imap.gmail.com",
    port: int = 993,
    mailbox: str = "INBOX",
    lookback_hours: int = 30,
    allowed_sender_domains: Iterable[str] = ("linkedin.com", "naukri.com"),
) -> list[JobListing]:
    """Fetch and parse LinkedIn & Naukri job alert emails from Gmail IMAP."""
    if not gmail_user or not gmail_app_password:
        return []

    allowed = [d.lower() for d in allowed_sender_domains]
    since_date = (datetime.now(timezone.utc) - timedelta(hours=lookback_hours)).strftime("%d-%b-%Y")
    collected: list[JobListing] = []

    with imaplib.IMAP4_SSL(host, port) as client:
        client.login(gmail_user, gmail_app_password)
        status, _ = client.select(mailbox, readonly=True)
        if status != "OK":
            return []

        status, message_ids = client.search(None, "SINCE", since_date)
        if status != "OK" or not message_ids or not message_ids[0]:
            return []

        for msg_id in message_ids[0].split():
            fetch_status, msg_data = client.fetch(msg_id, "(RFC822)")
            if fetch_status != "OK" or not msg_data:
                continue
            raw_bytes = None
            for item in msg_data:
                if isinstance(item, tuple) and len(item) >= 2:
                    raw_bytes = item[1]
                    break
            if not raw_bytes:
                continue

            msg = email.message_from_bytes(raw_bytes)
            sender = _decode_mime_header(msg.get("From"))
            if allowed and not any(domain in sender.lower() for domain in allowed):
                continue

            subject = _decode_mime_header(msg.get("Subject"))
            posted_at = _decode_mime_header(msg.get("Date"))
            html_body, text_body = _extract_bodies(msg)

            if html_body:
                collected.extend(parse_alert_html(html_body, sender=sender, subject=subject, posted_at=posted_at))
            elif text_body:
                collected.extend(parse_alert_plaintext(text_body, sender=sender, subject=subject, posted_at=posted_at))

    return collected
