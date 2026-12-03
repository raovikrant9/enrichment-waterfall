"""10 · Ingest: load a CSV of companies and/or people, normalise, dedupe.

Column names are matched loosely (case and spaces ignored), so most CRM, Clay, Apollo and
spreadsheet exports load as they are:

| field        | accepted column names                                              |
|--------------|--------------------------------------------------------------------|
| domain       | domain, website, company_website, company_domain, url, site        |
| company name | company, company_name, account, account_name, organization          |
| first / last | first_name, first, firstname / last_name, last, lastname           |
| full name    | full_name, person_name, contact_name (or `name` when a company column exists) |
| title        | title, job_title, position                                         |
| LinkedIn     | linkedin_url, linkedin, person_linkedin, profile_url               |
| email        | email, work_email, email_address                                   |
| location     | city, state, country                                               |

A row with a person's name (or LinkedIn URL) becomes a person at that row's company; a row with
only company columns becomes a company. Dedupe:

- **Companies** merge on root domain (`https://www.shop.acme.com` -> `acme.com`). Rows with no
  usable website (none, or a Facebook / Yelp page) fall back to normalised name + state, so
  "The Acme Co." and "ACME" in the same state become one company.
- **People** merge on LinkedIn URL, then email, then name within the same company.

Values from your file are kept as they are (source = `input`) and never overwritten by a provider.
Re-running with the same or an updated file is safe: records are matched, not duplicated. Free.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from waterfall.common import clean_email, clean_linkedin, name_key, now, root_domain, say, to_int
from waterfall.db import j, unj

ALIASES = {
    "domain": ["domain", "website", "company_website", "company_domain", "url", "site", "web"],
    "company": ["company", "company_name", "account", "account_name", "organization", "organisation"],
    "first_name": ["first_name", "first", "firstname", "given_name"],
    "last_name": ["last_name", "last", "lastname", "surname", "family_name"],
    "full_name": ["full_name", "person_name", "contact_name", "contact"],
    "title": ["title", "job_title", "position", "role"],
    "linkedin_url": ["linkedin_url", "linkedin", "person_linkedin", "profile_url", "linkedin_profile"],
    "email": ["email", "work_email", "email_address", "business_email"],
    "industry": ["industry"], "employees": ["employees", "employee_count", "headcount"],
    "hq_city": ["city", "hq_city"], "hq_state": ["state", "hq_state", "region"],
    "hq_country": ["country", "hq_country"], "phone": ["phone", "company_phone"],
}


def _key(col: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (col or "").strip().lower()).strip("_")


def mapping(header: list[str]) -> dict:
    """field -> column name, from the file's header."""
    keys = {_key(c): c for c in header}
    out = {f: next((keys[a] for a in names if a in keys), None) for f, names in ALIASES.items()}
    if "name" in keys:  # `name` is the person if there is also a company column, else the company
        target = "full_name" if out["company"] else "company"
        out[target] = out[target] or keys["name"]
    return {f: c for f, c in out.items() if c}


def parse_row(row: dict, m: dict) -> tuple[dict, dict | None]:
    """-> (company fields, person fields or None)."""
    v = {f: (row.get(c) or "").strip() for f, c in m.items()}
    company = {"domain": root_domain(v.get("domain")) or (root_domain(v["email"].split("@")[-1])
                                                          if clean_email(v.get("email")) else None),
               "name": v.get("company") or None, "industry": v.get("industry") or None,
               "employees": to_int(v.get("employees")), "hq_city": v.get("hq_city") or None,
               "hq_state": v.get("hq_state") or None, "hq_country": v.get("hq_country") or None,
               "phone": v.get("phone") or None}
    first, last, full = v.get("first_name"), v.get("last_name"), v.get("full_name")
    if full and not (first or last):
        parts = full.split()
        first, last = parts[0], " ".join(parts[1:]) or None
    li = clean_linkedin(v.get("linkedin_url"))
    if not (first or li):
        return company, None
    person = {"first_name": first or None, "last_name": last or None,
              "name": " ".join(x for x in (first, last) if x) or None,
              "title": v.get("title") or None, "linkedin_url": li, "email": clean_email(v.get("email"))}
    return company, person


def _merge(db, table: str, row_id: str, fields: dict) -> None:
    rec = db.one(f"SELECT data, sources FROM {table} WHERE id = ?", (row_id,))
    data, src = unj(rec["data"], {}), unj(rec["sources"], {})
    for k, val in fields.items():
        if val not in (None, "") and data.get(k) in (None, ""):
            data[k], src[k] = val, "input"
    db.x(f"UPDATE {table} SET data = ?, sources = ?, updated_at = ? WHERE id = ?", (j(data), j(src), now(), row_id))


def upsert_company(db, c: dict) -> str | None:
    if not c.get("domain") and not c.get("name"):
        return None
    nk = name_key(c.get("name"))
    if c.get("domain"):
        hit = db.one("SELECT id FROM companies WHERE domain = ?", (c["domain"],))
    else:
        hit = next((r for r in db.q("SELECT id, data FROM companies WHERE domain IS NULL AND name_key = ?", (nk,))
                    if (unj(r["data"], {}).get("hq_state") or "").lower() == (c.get("hq_state") or "").lower()), None)
    if hit:
        cid = hit["id"]
    else:
        cid = f"C{db.next_id('companies', 'C'):06d}"
        db.x("INSERT INTO companies (id, domain, name_key, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
             (cid, c.get("domain"), nk, now(), now()))
    db.x("UPDATE companies SET input_rows = input_rows + 1 WHERE id = ?", (cid,))
    _merge(db, "companies", cid, {k: v for k, v in c.items() if k != "domain"})
    return cid


def upsert_person(db, cid: str | None, p: dict, origin: str = "input") -> tuple[str, bool]:
    """-> (person id, created?)."""
    nk = name_key(p.get("name"))
    hit = None
    for r in db.q("SELECT id, data, company_id, name_key FROM people WHERE company_id IS ? OR ? IS NULL", (cid, cid)):
        d = unj(r["data"], {})
        if (p.get("linkedin_url") and d.get("linkedin_url") == p["linkedin_url"]) or \
           (p.get("email") and d.get("email") == p["email"]) or \
           (nk and r["name_key"] == nk and r["company_id"] == cid):
            hit = r
            break
    if hit:
        pid, created = hit["id"], False
    else:
        pid, created = f"P{db.next_id('people', 'P'):06d}", True
        db.x("INSERT INTO people (id, company_id, name_key, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
             (pid, cid, nk, origin, now(), now()))
    fields = dict(p)
    if origin != "input":  # people found on a website: mark where each field came from
        rec = db.one("SELECT data, sources FROM people WHERE id = ?", (pid,))
        data, src = unj(rec["data"], {}), unj(rec["sources"], {})
        for k, v in fields.items():
            if v not in (None, "") and data.get(k) in (None, ""):
                data[k], src[k] = v, origin
        db.x("UPDATE people SET data = ?, sources = ?, updated_at = ? WHERE id = ?", (j(data), j(src), now(), pid))
    else:
        _merge(db, "people", pid, fields)
    return pid, created


def run(ctx, opts) -> None:
    db = ctx["db"]
    path = Path(opts.get("file") or (ctx["cfg"].get("input") or {}).get("file") or "")
    if not path.is_absolute():
        path = Path.cwd() / path if (Path.cwd() / path).exists() else ctx["root"] / path
    if not path.is_file():
        raise SystemExit(f"Input file not found: {path}\nUsage: python run.py ingest <file.csv>")
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        m = mapping(reader.fieldnames or [])
        rows = list(reader)
    if "domain" not in m and "company" not in m and "email" not in m:
        raise SystemExit(f"{path.name}: needs a website/domain, company name or email column. Found: {reader.fieldnames}")
    before_c = db.one("SELECT COUNT(*) AS n FROM companies")["n"]
    before_p = db.one("SELECT COUNT(*) AS n FROM people")["n"]
    skipped = 0
    for row in rows:
        company, person = parse_row(row, m)
        cid = upsert_company(db, company)
        if person:
            upsert_person(db, cid, person)
        elif not cid:
            skipped += 1
    db.commit()
    nc = db.one("SELECT COUNT(*) AS n FROM companies")["n"] - before_c
    np_ = db.one("SELECT COUNT(*) AS n FROM people")["n"] - before_p
    say(f"10 ingest: {len(rows)} rows from {path.name} -> {nc} new companies, {np_} new people"
        + (f", {skipped} rows skipped (no website, company or name)" if skipped else ""))
    say(f"   columns used: {', '.join(f'{k}<-{v}' for k, v in m.items())}")
    merged = db.q("SELECT id, domain, input_rows FROM companies WHERE input_rows > 1")
    if merged:
        say(f"   {len(merged)} companies appeared more than once and were merged "
            f"(e.g. {merged[0]['domain'] or merged[0]['id']} x{merged[0]['input_rows']})")
    db.log_run("s10_ingest", {"rows": len(rows), "new_companies": nc, "new_people": np_}, {})
