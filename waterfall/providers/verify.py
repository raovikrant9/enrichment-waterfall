"""Email verification: MX lookup (free) and independent verifiers.

The rule stage 50 applies: an address is `valid` only if its domain has MX records and EVERY
verifier listed in `verify.verifiers` passes it. Two independent verifiers disagree more often
than you'd think (catch-all domains especially), and a bounce costs more than a lost lead.

Each verifier returns {"status": <its raw answer>, "pass": bool}. To add one (ZeroBounce,
NeverBounce...), write a function with that shape and add it to VERIFIERS.
"""
from __future__ import annotations

import time

import requests

from ..common import env, need

_MX: dict = {}


def mx_hosts(domain: str, tries: int = 3) -> list[str]:
    """MX hosts for a domain via Google DNS-over-HTTPS (free). Retries so a blip isn't 'no MX'."""
    domain = (domain or "").lower()
    if domain in _MX:
        return _MX[domain]
    for a in range(tries):
        try:
            r = requests.get("https://dns.google/resolve", params={"name": domain, "type": "MX"}, timeout=15)
            if r.status_code == 200:
                hosts = [x["data"].split()[-1].rstrip(".").lower()
                         for x in r.json().get("Answer") or [] if x.get("type") == 15]
                _MX[domain] = hosts
                return hosts
        except requests.RequestException:
            pass
        time.sleep(0.8 * (a + 1))
    return []


def classify_esp(hosts: list[str]) -> str:
    """Who runs the inbox, from MX hosts: google | microsoft | proofpoint | mimecast | other | none.

    Worth storing: many teams send from Google inboxes to Google recipients and Microsoft to
    Microsoft, and security gateways (Proofpoint, Mimecast) filter cold email harder.
    """
    m = " ".join(hosts or []).lower()
    if not m.strip():
        return "none"
    for esp, words in (("google", ("google", "aspmx", "googlemail")),
                       ("microsoft", ("outlook", "office365", "protection.outlook")),
                       ("proofpoint", ("pphosted", "proofpoint")),
                       ("mimecast", ("mimecast",))):
        if any(w in m for w in words):
            return esp
    return "other"


def millionverifier(email: str) -> dict:
    """https://millionverifier.com. Passes only on result == 'ok' (catch_all, unknown, invalid fail)."""
    need("MILLIONVERIFIER_API_KEY")
    d = requests.get("https://api.millionverifier.com/api/v3/", timeout=40,
                     params={"api": env("MILLIONVERIFIER_API_KEY"), "email": email}).json()
    status = d.get("result") or d.get("error") or "error"
    return {"status": status, "pass": status == "ok"}


def kitt(email: str) -> dict:
    """https://trykitt.ai. Passes only on validity == 'valid'."""
    need("KITT_API_KEY")
    d = requests.post("https://api.trykitt.ai/job/verify_email", timeout=90,
                      json={"email": email, "realtime": True},
                      headers={"x-api-key": env("KITT_API_KEY"), "Content-Type": "application/json"}).json()
    status = d.get("validity") or "error"
    return {"status": status, "pass": status == "valid"}


VERIFIERS = {"millionverifier": millionverifier, "kitt": kitt}
KEYS = {"millionverifier": "MILLIONVERIFIER_API_KEY", "kitt": "KITT_API_KEY"}


def verify(email: str, name: str) -> dict:
    return VERIFIERS[name](email)
