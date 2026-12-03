"""50 · Verify: an email status for every address that doesn't have one yet.

Covers emails from your input file, from websites, and from providers when
`verify_before_accept` is off. MX (free DNS lookup) runs for everyone; the verifiers in
`verify.verifiers` run only with `--spend`, in order, stopping at the first failure:

    valid    MX found and every verifier passed       -> safe to send
    risky    a verifier said catch-all / unknown      -> may exist; may bounce
    invalid  a verifier rejected it
    no_mx    the domain can't receive mail
    mx_only  MX found, no verifiers configured

The inbox provider behind the MX (google, microsoft, proofpoint, mimecast, other) is saved as `esp`.
`--force` re-checks addresses that already have a status (answers are cached, so it only pays
for verifiers that never saw that address).
"""
from __future__ import annotations

from waterfall.common import need, say
from waterfall.db import j, unj
from waterfall.providers import VERIFIER_KEYS
from waterfall.runner import add
from waterfall.verification import check_email


def run(ctx, opts) -> None:
    db = ctx["db"]
    verifiers = (ctx["cfg"].get("verify") or {}).get("verifiers") or []
    sql = "SELECT id, data FROM people" + ("" if opts.get("force") else " WHERE email_status IS NULL")
    rows = [r for r in db.q(sql + " ORDER BY id") if unj(r["data"], {}).get("email")]
    if opts.get("limit"):
        rows = rows[: opts["limit"]]
    if not rows:
        say("50 verify: nothing to verify.")
        return
    paid = verifiers and opts.get("spend")
    if paid:
        need(*[VERIFIER_KEYS[v] for v in verifiers])
    statuses, calls = {}, {}
    for r in rows:
        email = unj(r["data"], {})["email"]
        status, details, esp, used = check_email(db, email, verifiers if paid else [])
        if status == "mx_only" and verifiers and not paid:
            db.x("UPDATE people SET esp = ? WHERE id = ?", (esp, r["id"]))  # verify later with --spend
            add(statuses, {"waiting for --spend": 1})
            continue
        add(calls, used)
        add(statuses, {status: 1})
        db.x("UPDATE people SET email_status = ?, verification = ?, esp = ? WHERE id = ?",
             (status, j(details), esp, r["id"]))
    db.commit()
    say(f"50 verify: {len(rows)} emails -> " + ", ".join(f"{k} {v}" for k, v in statuses.items())
        + (f" | verifier calls: {', '.join(f'{k} {v}' for k, v in calls.items())}" if calls else ""))
    waiting = statuses.get("waiting for --spend")
    if waiting:
        say(f"   STOPPED before spending: {waiting} addresses have MX and need {' + '.join(verifiers)}. "
            "Continue with: python run.py stage s50_verify --spend")
    db.log_run("s50_verify", statuses, calls)
