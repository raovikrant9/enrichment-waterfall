"""Email verification with caching: MX first (free), then each configured verifier in order.

    status, details, esp, calls = check_email(db, email, verifiers)

status is one of:
  valid    MX found and every verifier passed
  risky    a verifier answered catch-all / unknown (the address may exist; sending may bounce)
  invalid  a verifier rejected it
  no_mx    the domain can't receive mail (no verifier is paid for)
  mx_only  MX found, no verifiers configured

Verifiers stop at the first failure, and each (email, verifier) answer is stored in the attempts
table, so an address is never paid for twice.
"""
from __future__ import annotations

from .providers import classify_esp, mx_hosts, verify

RISKY = {"catch_all", "catch-all", "accept_all", "unknown", "risky", "role", "disposable"}


def check_email(db, email: str, verifiers: list[str]) -> tuple[str, dict, str, dict]:
    domain = email.split("@")[-1]
    mx = db.attempt(domain, "dns", "mx")
    if mx is None:
        mx = {"hosts": mx_hosts(domain)}
        db.save_attempt(domain, "dns", "mx", mx)
    esp = classify_esp(mx.get("hosts") or [])
    if not mx.get("hosts"):
        return "no_mx", {}, esp, {}
    details, calls = {}, {}
    for name in verifiers:
        res = db.attempt(email, name, "verify")
        if res is None:
            res = verify(email, name)
            db.save_attempt(email, name, "verify", res)
            calls[name] = calls.get(name, 0) + 1
        details[name] = res.get("status")
        if not res.get("pass"):
            return ("risky" if str(res.get("status")).lower() in RISKY else "invalid"), details, esp, calls
    return ("valid" if verifiers else "mx_only"), details, esp, calls
