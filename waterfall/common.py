"""Shared helpers: settings (.env), time, normalisation.

Keys are read from ONE place: the `.env` file in the repo root (copy `.env.example`).
Real environment variables win over `.env`, so cron / Docker / CI can inject them.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

if sys.version_info < (3, 9):
    raise SystemExit("Python 3.9+ required.")


def _load_dotenv() -> None:
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


_load_dotenv()


def env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name, "").strip()
    return v or default


def demo_mode() -> bool:
    return (env("DEMO_MODE") or "").lower() in ("1", "true", "yes")


def need(*names: str) -> None:
    """Exit with a clear message if a required key is missing (never in demo mode)."""
    if demo_mode():
        return
    missing = [n for n in names if n and not env(n)]
    if missing:
        raise SystemExit(f"Missing keys: {', '.join(missing)}\n"
                         f"Add them to {ROOT / '.env'} (see .env.example and the README 'API keys').")


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def say(msg: str = "") -> None:
    print(msg, flush=True)


# Second-level suffixes where the "root" domain is three labels (acme.co.uk), not two.
_SLD = {"co.uk", "org.uk", "ac.uk", "com.au", "net.au", "co.nz", "co.in", "co.jp", "com.br", "com.mx",
        "co.za", "com.sg", "com.cn", "co.kr"}
# Hosts that are never a company's own website (a Facebook page is not a domain to merge on).
NOT_COMPANY_SITES = {"facebook.com", "linkedin.com", "instagram.com", "twitter.com", "x.com", "yelp.com",
                     "google.com", "goo.gl", "youtube.com", "yellowpages.com", "wix.com", "godaddysites.com"}


def root_domain(value: str | None) -> str | None:
    """'https://www.shop.acme.com/about' -> 'acme.com'. None for empty, non-domains and social sites."""
    if not value:
        return None
    host = re.sub(r"^[a-z]+://", "", value.strip().lower()).split("/")[0].split("?")[0].split(":")[0]
    host = host.split("@")[-1].strip(".")
    if "." not in host or " " in host:
        return None
    labels = host.split(".")
    dom = ".".join(labels[-3:]) if len(labels) >= 3 and ".".join(labels[-2:]) in _SLD else ".".join(labels[-2:])
    return None if dom in NOT_COMPANY_SITES else dom


_SUFFIXES = {"inc", "llc", "llp", "ltd", "co", "corp", "company", "incorporated", "the", "group",
             "holdings", "gmbh", "plc", "limited", "intl", "international"}


def name_key(name: str | None) -> str:
    """Lower-case, punctuation-free, legal-suffix-free name for fuzzy matching ('The Acme Co.' -> 'acme')."""
    n = re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower())
    return " ".join(t for t in n.split() if t not in _SUFFIXES)


EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,}$")


def clean_email(value: str | None) -> str | None:
    v = (value or "").strip().lower()
    return v if EMAIL_RE.match(v) else None


def clean_linkedin(value: str | None, kind: str = "in") -> str | None:
    """Canonical LinkedIn URL for a person (kind='in') or company (kind='company'), else None."""
    m = re.search(rf"linkedin\.(?:com|test)/{kind}/([^/?#\s]+)", value or "", re.I)
    if not m:
        return None
    host = "linkedin.test" if "linkedin.test" in (value or "").lower() else "www.linkedin.com"
    return f"https://{host}/{kind}/{m.group(1).lower()}"


def to_int(value) -> int | None:
    try:
        return int(float(str(value).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None
