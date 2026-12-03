"""Prospeo (https://prospeo.io): company firmographics and person email / title / LinkedIn.

Costs at the time of writing: a company search that returns a result costs 1 credit; a person
enrichment costs 1 credit only when an email is found. Check your plan.
"""
from __future__ import annotations

import time

import requests

from ..common import clean_email, clean_linkedin, env, need, to_int

NAME, PAID, KEY = "prospeo", True, "PROSPEO_API_KEY"
BASE = "https://api.prospeo.io"


def _post(endpoint: str, body: dict) -> dict:
    need(KEY)
    for a in range(4):
        try:
            r = requests.post(f"{BASE}/{endpoint}", json=body, timeout=60,
                              headers={"X-KEY": env(KEY), "Content-Type": "application/json"})
        except requests.RequestException:
            time.sleep(1.5 * (a + 1))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2.0 * (a + 1))
            continue
        return r.json() if r.text else {}
    return {"error": True, "error_code": "UNREACHABLE"}


def company(domain: str, record: dict) -> dict:
    d = _post("search-company", {"page": 1, "filters": {"company": {"websites": {"include": [domain]}}}})
    rows = d.get("results") or []
    if not rows:
        return {}
    c = rows[0].get("company") or rows[0]
    loc = c.get("location") or {}
    return {"name": c.get("name"), "industry": c.get("industry"), "employees": to_int(c.get("employee_count")),
            "hq_city": loc.get("city"), "hq_state": loc.get("state"), "hq_country": loc.get("country"),
            "linkedin_url": clean_linkedin(c.get("linkedin_url"), "company"), "description": c.get("description")}


def person(p: dict) -> dict:
    if p.get("linkedin_url"):
        data = {"linkedin_url": p["linkedin_url"]}
    elif p.get("first_name") and p.get("last_name") and p.get("domain"):
        data = {"first_name": p["first_name"], "last_name": p["last_name"], "company_website": p["domain"]}
    else:
        return {}
    d = _post("enrich-person", {"data": data, "enrich_mobile": False})
    if d.get("error"):
        return {}
    per = d.get("person") or {}
    em = per.get("email") or {}
    return {"email": clean_email(em.get("email")), "title": per.get("current_job_title"),
            "linkedin_url": clean_linkedin(per.get("linkedin_url"))}
