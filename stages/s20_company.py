"""20 · Company waterfall: fill company fields from providers in your order.

For every company with a domain, asks `company.providers` in order (default: website, then
Prospeo, then Apollo) for whatever in `company.fields` is still empty, keeping the first valid
answer per field and recording which provider supplied it. See waterfall/engine.py.

The free `website` provider always runs. Paid providers run only with `--spend`; without it the
stage reports how many paid calls finishing would take. `--limit N` processes N companies,
`--force` asks providers again even if they already answered.
"""
from __future__ import annotations

from waterfall.common import now, say
from waterfall.config import COMPANY_FIELDS
from waterfall.db import j, unj
from waterfall.engine import fill
from waterfall.providers import COMPANY
from waterfall.runner import add, pending_summary


def run(ctx, opts) -> None:
    db, cfg = ctx["db"], ctx["cfg"].get("company") or {}
    fields = cfg.get("fields") or COMPANY_FIELDS
    providers = [COMPANY[p] for p in cfg.get("providers") or ["website", "prospeo", "apollo"]]
    rows = db.q("SELECT id, domain, data, sources FROM companies WHERE domain IS NOT NULL ORDER BY id")
    if opts.get("limit"):
        rows = rows[: opts["limit"]]
    no_domain = db.one("SELECT COUNT(*) AS n FROM companies WHERE domain IS NULL")["n"]
    called, pending, filled = {}, {}, {}
    complete = 0
    for r in rows:
        data, src = unj(r["data"], {}), unj(r["sources"], {})
        before = {f for f in fields if data.get(f) not in (None, "")}
        out = fill(db, r["id"], data, src, fields, providers,
                   lambda prov, d=r["domain"], rec=data: prov.company(d, rec), "company",
                   spend=bool(opts.get("spend")), force=bool(opts.get("force")))
        add(called, out["called"])
        add(pending, {p: 1 for p in out["pending"]})
        for f in fields:
            if f not in before and data.get(f) not in (None, ""):
                add(filled, {src[f]: 1})
        complete += not out["missing"]
        db.x("UPDATE companies SET data = ?, sources = ?, updated_at = ? WHERE id = ?", (j(data), j(src), now(), r["id"]))
        db.commit()
    say(f"20 company: {len(rows)} companies, {complete} now have every field"
        + (f" | fields filled by: {', '.join(f'{k} {v}' for k, v in filled.items())}" if filled else "")
        + (f" | calls: {', '.join(f'{k} {v}' for k, v in called.items())}" if called else ""))
    if no_domain:
        say(f"   {no_domain} companies have no website, so providers can't look them up (add a domain to enrich them)")
    pending_summary("s20_company", pending, "companies")
    db.log_run("s20_company", {"companies": len(rows), "complete": complete},
               {k: v for k, v in called.items() if k != "website"})
