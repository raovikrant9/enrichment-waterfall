"""Offline fake providers with the same functions as the real ones (DEMO_MODE=1 / `run.py demo`).

Every answer is invented and deterministic (hashed from the input), on the reserved `.test` TLD,
so the demo and the tests are repeatable and can never touch a real business or person. Each
fake provider only knows part of the answer, so the waterfall has real work to do.
"""
from __future__ import annotations

import hashlib

from ..common import clean_linkedin

INDUSTRIES = ["Industrial Machinery Manufacturing", "Software Development", "Wholesale Building Materials",
              "Medical Equipment Manufacturing", "Logistics and Supply Chain", "Food and Beverage Services"]
CITIES = [("Austin", "Texas"), ("Denver", "Colorado"), ("Columbus", "Ohio"), ("Raleigh", "North Carolina"),
          ("Boise", "Idaho"), ("Madison", "Wisconsin")]
TITLES = ["VP of Sales", "Head of Operations", "Director of Procurement", "Founder and CEO", "Sales Manager"]
TEAM = [("Morgan", "Hale", "President"), ("Casey", "Novak", "Vice President of Sales"),
        ("Jamie", "Ramos", "Operations Manager"), ("Riley", "Iyer", "Regional Sales Director")]


def _h(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest(), 16)


WHAT = [("valve", "makes industrial valves and pumps for plants and OEMs."),
        ("pump", "makes industrial pumps for water utilities and OEMs."),
        ("supply", "distributes building materials to contractors."),
        ("freight", "runs refrigerated freight services for grocers and food producers."),
        ("surgical", "makes surgical instruments for hospitals."),
        ("tidy", "is a home cleaning service for busy families."),
        ("ledger", "is workflow software for small finance teams.")]


def _what(domain: str, n: int) -> str:
    return next((w for k, w in WHAT if k in domain), WHAT[n % len(WHAT)][1])


def _title_case(domain: str) -> str:
    return domain.split(".")[0].replace("-", " ").title()


class Website:
    NAME, PAID, KEY = "website", False, None

    @staticmethod
    def company(domain: str, record: dict) -> dict:
        n = _h("web", domain)
        if n % 5 == 0:
            return {}  # site down / JavaScript-only: the paid providers have to cover it
        return {"name": _title_case(domain), "description": f"{record.get('name') or _title_case(domain)} {_what(domain, n)}",
                "linkedin_url": f"https://linkedin.test/company/{domain.split('.')[0]}" if n % 3 else None,
                "phone": None}

    @staticmethod
    def pages(domain: str, max_chars: int = 8000) -> dict:
        if _h("pages", domain) % 2:
            return {"homepage": f"{_title_case(domain)}. Welcome. Request a quote."}
        team = "\n".join(f"{f} {l} - {t}" for f, l, t in TEAM[: 2 + _h("team", domain) % 3])
        return {"homepage": f"{_title_case(domain)}. Welcome.", "team": f"Our leadership\n{team}"}


class Prospeo:
    NAME, PAID, KEY = "prospeo", True, "PROSPEO_API_KEY"

    @staticmethod
    def company(domain: str, record: dict) -> dict:
        n = _h("prospeo-co", domain)
        if n % 4 == 0:
            return {}
        city, state = CITIES[n % 6]
        return {"name": _title_case(domain), "industry": INDUSTRIES[n % 6],
                "employees": [35, 80, 150, 420, 900][n % 5],
                "hq_city": city if n % 3 else None, "hq_state": state if n % 3 else None, "hq_country": "United States"}

    @staticmethod
    def person(p: dict) -> dict:
        n = _h("prospeo-p", p.get("first_name"), p.get("last_name"), p.get("domain"))
        if n % 5 < 2 or not p.get("domain"):
            return {}
        first, last = (p.get("first_name") or "x").lower(), (p.get("last_name") or "y").lower()
        return {"email": f"{first}.{last}@{p['domain']}", "title": TITLES[n % 5] if n % 2 else None}


class Apollo:
    NAME, PAID, KEY = "apollo", True, "APOLLO_API_KEY"

    @staticmethod
    def company(domain: str, record: dict) -> dict:
        n = _h("apollo-co", domain)
        if n % 3 == 0:
            return {}
        city, state = CITIES[(n // 7) % 6]
        return {"industry": INDUSTRIES[(n // 3) % 6], "employees": [40, 120, 260, 700][n % 4],
                "hq_city": city, "hq_state": state, "hq_country": "United States",
                "linkedin_url": f"https://linkedin.test/company/{domain.split('.')[0]}"}

    @staticmethod
    def person(p: dict) -> dict:
        n = _h("apollo-p", p.get("first_name"), p.get("last_name"), p.get("domain"))
        if n % 2 or not p.get("domain"):
            return {}
        first, last = (p.get("first_name") or "x").lower(), (p.get("last_name") or "y").lower()
        return {"email": f"{first[0]}{last}@{p['domain']}", "title": TITLES[(n // 3) % 5],
                "linkedin_url": clean_linkedin(f"https://linkedin.test/in/{first}-{last}-{n % 1000}")}


def mx_hosts(domain: str) -> list[str]:
    return [["aspmx.l.google.test"], ["acme.mail.protection.outlook.test"], ["mx.mailhost.test"], []][_h("mx", domain) % 4]


def verify(email: str, name: str) -> dict:
    status = ["ok", "ok", "ok", "ok", "catch_all", "invalid"][_h("verify", name, email) % 6]
    if name == "kitt":
        status = {"ok": "valid", "catch_all": "catch_all", "invalid": "invalid"}[status]
        return {"status": status, "pass": status == "valid"}
    return {"status": status, "pass": status == "ok"}
