"""40 · People waterfall: email, title and LinkedIn for every person, provider by provider.

For each person with a company domain, asks `people.providers` in order (default: Prospeo, then
Apollo) for whatever in `people.fields` is still empty. An email only counts as a good answer if:

- it is a well-formed address;
- with `require_company_domain: true` (default), it is at the company's own domain (a personal
  Gmail or a previous employer's address is not what you want);
- with `verify_before_accept: true`, it passes verification right away (stage 50's rules). If
  it doesn't, the waterfall moves on to the next provider instead of stopping at a bad email.

Paid providers run only with `--spend`. `--limit N` processes N people, `--force` asks again.
"""
from __future__ import annotations

from waterfall.common import now, root_domain, say
from waterfall.config import PERSON_FIELDS
from waterfall.db import j, unj
from waterfall.engine import default_valid, fill
from waterfall.providers import PERSON, VERIFIER_KEYS
from waterfall.common import need
from waterfall.runner import add, pending_summary
from waterfall.verification import check_email


def run(ctx, opts) -> None:
    db, cfg = ctx["db"], ctx["cfg"]
    pc = cfg.get("people") or {}
    fields = pc.get("fields") or PERSON_FIELDS
    providers = [PERSON[p] for p in pc.get("providers") or ["prospeo", "apollo"]]
    same_domain = pc.get("require_company_domain", True)
    pre_verify = pc.get("verify_before_accept", False)
    verifiers = (cfg.get("verify") or {}).get("verifiers") or []
    rows = db.q("SELECT p.id, p.data, p.sources, p.email_status, c.domain FROM people p "
                "LEFT JOIN companies c ON c.id = p.company_id ORDER BY p.id")
    if opts.get("limit"):
        rows = rows[: opts["limit"]]
    if pre_verify and opts.get("spend"):
        need(*[VERIFIER_KEYS[v] for v in verifiers])
    called, pending, filled, verify_calls = {}, {}, {}, {}
    rejected = {"other_domain": 0, "failed_verification": 0}
    no_domain = complete = 0
    for r in rows:
        if not r["domain"]:
            no_domain += 1
            continue
        data, src = unj(r["data"], {}), unj(r["sources"], {})
        checked = {}

        def valid(field, value, domain=r["domain"]):
            if not default_valid(field, value):
                return False
            if field != "email":
                return True
            value = value.lower()
            if same_domain and root_domain(value.split("@")[-1]) != domain:
                rejected["other_domain"] += 1
                return False
            if pre_verify:
                status, details, esp, calls = check_email(db, value, verifiers)
                add(verify_calls, calls)
                if status != "valid":
                    rejected["failed_verification"] += 1
                    return False
                checked.update(status=status, details=details, esp=esp)
            return True

        ask = {"first_name": data.get("first_name"), "last_name": data.get("last_name"), "name": data.get("name"),
               "domain": r["domain"], "linkedin_url": data.get("linkedin_url")}
        before = {f for f in fields if data.get(f) not in (None, "")}
        out = fill(db, r["id"], data, src, fields, providers, lambda prov, a=ask: prov.person(a), "person",
                   spend=bool(opts.get("spend")), valid=valid, force=bool(opts.get("force")))
        add(called, out["called"])
        add(pending, {p: 1 for p in out["pending"]})
        for f in fields:
            if f not in before and data.get(f) not in (None, ""):
                add(filled, {f"{f} from {src[f]}": 1})
        complete += not out["missing"]
        if checked:
            db.x("UPDATE people SET email_status = ?, verification = ?, esp = ? WHERE id = ?",
                 (checked["status"], j(checked["details"]), checked["esp"], r["id"]))
        db.x("UPDATE people SET data = ?, sources = ?, updated_at = ? WHERE id = ?", (j(data), j(src), now(), r["id"]))
        db.commit()
    say(f"40 people: {len(rows)} people, {complete} now have every field"
        + (f" | calls: {', '.join(f'{k} {v}' for k, v in called.items())}" if called else ""))
    if filled:
        say("   filled: " + ", ".join(f"{k} {v}" for k, v in sorted(filled.items())))
    if any(rejected.values()):
        say(f"   emails rejected and the waterfall moved on: {rejected['other_domain']} at another domain, "
            f"{rejected['failed_verification']} failed verification")
    if no_domain:
        say(f"   {no_domain} people have no company domain, so they were skipped")
    pending_summary("s40_people", pending, "people")
    db.log_run("s40_people", {"people": len(rows), "complete": complete, **rejected}, {**called, **verify_calls})
