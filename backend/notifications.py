import logging
import os
import re
import ipaddress
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).parent / ".env")
logger = logging.getLogger(__name__)

EMAIL_BASE_URL = "https://integrations.emergentagent.com"
EMAIL_KEY = os.environ.get("EMERGENT_EMAIL_KEY")
EMAIL_FROM_NAME = os.environ["EMAIL_FROM_NAME"]
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO")
APP_PUBLIC_URL = os.environ["APP_PUBLIC_URL"].rstrip("/")

_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "goo.gl", "rebrand.ly")
_CRED_ASK = ("reply with your password", "reply with the code", "send your password", "cvv",
             "send us your password", "enter your password below", "confirm your card number",
             "your full card number", "seed phrase", "recovery phrase", "verify your card",
             "social security number", "confirm your bank details")
_HOSTISH = re.compile(r"\b(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)


class EmailUnavailable(Exception):
    pass


def _host_ok(host: str) -> bool:
    if not host or "xn--" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not any(host == s or host.endswith("." + s) for s in _SHORTENERS)


def _same_site(shown: str, real: str) -> bool:
    return shown == real or real.endswith("." + shown) or shown.endswith("." + real)


class _EmailScan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.urls, self.anchors = set(), [], []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag.lower())
        self.urls += [v for k, v in attrs if k.lower() in ("href", "src") and v]
        if tag.lower() == "a":
            self._href = dict((k.lower(), v) for k, v in attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._href is not None:
            self.anchors.append((self._href, "".join(self._text)))
            self._href, self._text = None, []


def _assert_safe_email(subject: str, html: str) -> None:
    scan = _EmailScan(); scan.feed(html)
    if scan.tags & {"form", "input", "textarea", "select"}:
        raise ValueError("No forms or input fields in email (G2)")
    body = f"{subject}\n{html}".lower()
    for p in _CRED_ASK:
        if p in body:
            raise ValueError(f"Email asks the recipient for credentials: {p!r} (G2)")
    for url in scan.urls:
        low = url.strip().lower()
        if low.startswith(("mailto:", "tel:", "cid:", "#")):
            continue
        if not low.startswith("https://"):
            raise ValueError(f"Email links/assets must be absolute https: {url!r} (G3)")
        host = urlparse(low).hostname or ""
        if not _host_ok(host) or urlparse(low).username is not None:
            raise ValueError(f"Shortened, numeric-host or credential-bearing URL: {url!r} (G3)")
    for href, text in scan.anchors:
        real = urlparse(href.strip().lower()).hostname or ""
        if not real:
            continue
        for m in _HOSTISH.finditer(text):
            if not _same_site(m.group(1).lower(), real):
                raise ValueError(f"Anchor text {m.group(1)!r} ≠ real link host {real!r} (G3)")


async def send_email(*, to: str, subject: str, html: str) -> str | None:
    if not EMAIL_KEY:
        raise EmailUnavailable("Email provider is not configured")
    _assert_safe_email(subject, html)
    payload = {"to": [to], "subject": subject, "html": html, "from_name": EMAIL_FROM_NAME}
    if EMAIL_REPLY_TO:
        payload["contact_email"] = EMAIL_REPLY_TO
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(f"{EMAIL_BASE_URL}/api/v1/email/send", headers={"X-Email-Key": EMAIL_KEY}, json=payload)
        resp.raise_for_status()
        try:
            return resp.json().get("id")
        except ValueError:
            return None
    except httpx.HTTPStatusError as e:
        try:
            body = e.response.json()
        except ValueError:
            body = {}
        if body.get("code") in ("insufficient_credits", "integration_disabled", "daily_limit_reached"):
            logger.warning("Email paused: %s (%s): %s", body.get("code"), e.response.status_code, body.get("message", ""))
            raise EmailUnavailable(f"Email temporarily unavailable ({body.get('code')})")
        logger.error("Email send failed: %s %s", e.response.status_code, e.response.text)
        if e.response.status_code == 429:
            raise EmailUnavailable("Email sending limit reached for now")
        raise EmailUnavailable(f"Email provider returned {e.response.status_code}")
    except httpx.HTTPError as e:
        logger.error("Email send error: %s", e)
        raise EmailUnavailable("Could not reach the email provider")


def group_complete_email(user: dict, group: dict, counts: dict) -> tuple[str, str]:
    link = f"{APP_PUBLIC_URL}/?group={group['id']}"
    rows = "".join(f'<tr><td style="padding:6px 0;color:#475569">{label} <span style="color:#94a3b8;font-size:11px">{code}</span></td><td style="padding:6px 0;text-align:right;font-weight:bold">{counts[key]}</td></tr>'
                   for label, code, key in (("Total documents", "", "total"), ("Successful", "SUCCESS", "success"), ("Partial", "PARTIAL_SUCCESS", "partial"), ("Failed", "FAILED", "failed")))
    subject = f"Upload group finished: {group['name']}"[:150]
    html = (f'<table role="presentation" width="100%" style="background:#f4f6fa"><tr><td style="padding:24px;font-family:Arial,sans-serif;color:#0f172a">'
            f'<table role="presentation" width="100%" style="max-width:520px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:8px"><tr><td style="padding:24px">'
            f'<p style="margin:0 0 4px;font-size:11px;letter-spacing:2px;color:#3b5bdb">{escape(EMAIL_FROM_NAME).upper()}</p>'
            f'<h2 style="margin:0 0 12px;font-size:20px">Your upload group has finished processing</h2>'
            f'<p style="margin:0 0 16px;color:#475569">Hi {escape(user["name"])}, <strong>{escape(group["name"])}</strong> is ready to review and export.</p>'
            f'<table role="presentation" width="100%" style="border-top:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;margin-bottom:20px">{rows}</table>'
            f'<a href="{escape(link)}" style="display:inline-block;background:#3b5bdb;color:#ffffff;text-decoration:none;padding:10px 18px;border-radius:6px;font-weight:bold">Open results</a>'
            f'<p style="margin:16px 0 0;font-size:12px;color:#64748b">You will need to sign in to your workspace to view documents and exports. Files are never attached to or linked from this email.</p>'
            f'</td></tr></table>'
            f'<p style="text-align:center;font-size:11px;color:#94a3b8;margin-top:16px">Sent by {escape(EMAIL_FROM_NAME)}. You can turn these emails off in Workspace settings. We never ask for your password by email.</p>'
            f'</td></tr></table>')
    return subject, html
