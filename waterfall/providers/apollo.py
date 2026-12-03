"""Apollo (https://apollo.io): organisation enrichment and people match.

Endpoints: GET /api/v1/organizations/enrich?domain=... and POST /api/v1/people/match. Both
consume Apollo credits depending on your plan; check your plan's pricing.
"""
from __future__ import annotations

import time

import requests

from ..common import clean_email, clean_linkedin, env, need, to_int

NAME, PAID, KEY = "apollo", True, "APOLLO_API_KEY"
BASE = "https://api.apollo.io/api/v1"


def _call(method: str, path: str, **kw) -> dict:
    need(KEY)
    for a in range(4):
        try:
            r = requests.request(method, f"{BASE}/{path}", timeout=60,
                                 headers={"x-api-key": env(KEY), "Content-Type": "application/json",
                                          "Cache-Control": "no-cache"}, **kw)
        except requests.RequestException:
            time.sleep(1.5 * (a + 1))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2.0 * (a + 1))
            continue
        return r.json() if r.status_code == 200 and r.text else {}
    return {}


def company(domain: str, record: dict) -> dict:
    o = (_call("GET", "organizations/enrich", params={"domain": domain}) or {}).get("organization") or {}
    if not o:
        return {}
    return {"name": o.get("name"), "industry": o.get("industry"), "employees": to_int(o.get("estimated_num_employees")),
            "hq_city": o.get("city"), "hq_state": o.get("state"), "hq_country": o.get("country"),
            "linkedin_url": clean_linkedin(o.get("linkedin_url"), "company"),
            "description": o.get("short_description"), "phone": (o.get("primary_phone") or {}).get("number")}


def person(p: dict) -> dict:
    body = {"reveal_personal_emails": False}
    if p.get("linkedin_url"):
        body["linkedin_url"] = p["linkedin_url"]
    if p.get("first_name") and p.get("last_name"):
        body.update(first_name=p["first_name"], last_name=p["last_name"])
    if p.get("domain"):
        body["domain"] = p["domain"]
    if len(body) < 3:
        return {}
    per = (_call("POST", "people/match", json=body) or {}).get("person") or {}
    return {"email": clean_email(per.get("email")), "title": per.get("title"),
            "linkedin_url": clean_linkedin(per.get("linkedin_url"))}
