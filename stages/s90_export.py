"""90 · Export: enriched CSVs with a `<field>_source` column next to every field.

    exports/<name>_companies_<date>.csv
    exports/<name>_people_<date>.csv

`_source` says where each value came from: `input` (your file), a provider name (`website`,
`prospeo`, `apollo`), `llm:<model>`, or empty if nobody found it. `--valid-only` keeps people
whose email_status is `valid`. Free.
"""
from __future__ import annotations

import csv
from datetime import date

from waterfall.common import ROOT, say
from waterfall.config import COMPANY_FIELDS, PERSON_FIELDS
from waterfall.db import unj

LABEL = ["label", "label_confidence", "label_reason"]


def _write(path, header, rows) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def run(ctx, opts) -> None:
    db, cfg, name = ctx["db"], ctx["cfg"], ctx["name"]
    out_dir = ROOT / "exports"
    out_dir.mkdir(exist_ok=True)
    day = date.today().isoformat()
    cfields = (cfg.get("company") or {}).get("fields") or COMPANY_FIELDS
    if "name" not in cfields:
        cfields = ["name"] + cfields
    pfields = (cfg.get("people") or {}).get("fields") or PERSON_FIELDS

    companies, cnames = [], {}
    for r in db.q("SELECT * FROM companies ORDER BY id"):
        d, s = unj(r["data"], {}), unj(r["sources"], {})
        cnames[r["id"]] = (r["domain"], d.get("name"))
        row = {"company_id": r["id"], "domain": r["domain"], "input_rows": r["input_rows"]}
        for f in cfields + (LABEL if "label" in d else []):
            row[f], row[f"{f}_source"] = d.get(f), s.get(f, "")
        companies.append(row)
    cheader = ["company_id", "domain"] + [x for f in cfields for x in (f, f"{f}_source")] + \
              (["label", "label_confidence", "label_reason", "label_source"] if any("label" in c for c in companies) else []) + \
              ["input_rows"]
    cpath = out_dir / f"{name}_companies_{day}.csv"
    _write(cpath, cheader, companies)

    people = []
    for r in db.q("SELECT * FROM people ORDER BY company_id, id"):
        if opts.get("valid_only") and r["email_status"] != "valid":
            continue
        d, s = unj(r["data"], {}), unj(r["sources"], {})
        dom, cname = cnames.get(r["company_id"], (None, None))
        row = {"person_id": r["id"], "company_id": r["company_id"], "company": cname, "domain": dom,
               "first_name": d.get("first_name"), "last_name": d.get("last_name"), "origin": r["origin"],
               "email_status": r["email_status"], "esp": r["esp"],
               "verification": "; ".join(f"{k}={v}" for k, v in (unj(r["verification"], {}) or {}).items())}
        for f in pfields:
            row[f], row[f"{f}_source"] = d.get(f), s.get(f, "")
        people.append(row)
    pheader = ["person_id", "company_id", "company", "domain", "first_name", "last_name"] + \
              [x for f in pfields for x in (f, f"{f}_source")] + ["email_status", "esp", "verification", "origin"]
    ppath = out_dir / f"{name}_people_{day}.csv"
    _write(ppath, pheader, people)
    say(f"90 export: {len(companies)} companies -> {cpath.relative_to(ROOT)}")
    say(f"           {len(people)} people{' (valid emails only)' if opts.get('valid_only') else ''} -> {ppath.relative_to(ROOT)}")
