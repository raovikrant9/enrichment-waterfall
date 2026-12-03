"""30 · People from websites (optional): the named people on each company's own site.

Turn on with `website_people.enabled: true`. For each company with a domain: fetch the homepage
plus the first team / about / contact page (and a leadership page linked from About), ask the
LLM to list every person named with a role, then apply a deterministic check: anyone whose name
does not literally appear in the page text is dropped, and any email not literally on the page
is blanked (prompts.verify_extraction). Survivors are added as people (origin = website) and go
through stage 40 like everyone else.

Why: small and mid-sized companies often list their owners and leaders on the site but are thin
in the data providers. Fetching is free; the LLM call is free on a local model (Ollama) and
paid on a hosted one, in which case `--spend` is required. Pages and answers are cached.
"""
from __future__ import annotations

from waterfall import llm
from waterfall.common import say
from waterfall.prompts import EXTRACT_PEOPLE_PROMPT, verify_extraction
from waterfall.providers import fetch_pages
from waterfall.runner import add
from stages.s10_ingest import upsert_person

ORDER = ["team", "about", "homepage", "contact"]


def run(ctx, opts) -> None:
    db, cfg = ctx["db"], ctx["cfg"]
    wp = cfg.get("website_people") or {}
    if not wp.get("enabled"):
        say("30 website people: off (set website_people.enabled: true to find named people on company sites)")
        return
    lcfg = cfg.get("llm") or {}
    rows = db.q("SELECT id, domain FROM companies WHERE domain IS NOT NULL ORDER BY id")
    if opts.get("limit"):
        rows = rows[: opts["limit"]]
    step = f"extract_people:{llm.model_of(lcfg)}"
    todo = [r for r in rows if opts.get("force") or db.attempt(r["id"], "llm", step) is None]
    if todo and llm.is_paid(lcfg) and not opts.get("spend"):
        say(f"30 website people: {len(todo)} companies -> up to {len(todo)} {lcfg.get('backend')} calls "
            f"({llm.model_of(lcfg)}).\n   STOPPED before spending. Continue with: python run.py stage "
            "s30_website_people --spend  (or use a local model: llm.backend: ollama)")
        return
    totals = {"companies_with_people": 0, "people": 0, "new_people": 0, "dropped_names": 0}
    dropped_examples = []
    for r in rows:
        pages = db.attempt(r["id"], "website", "pages")
        if pages is None or opts.get("force"):
            pages = fetch_pages(r["domain"])
            db.save_attempt(r["id"], "website", "pages", pages)
        if not pages:
            continue
        text = "\n\n".join(f"=== {k.upper()} ===\n{pages[k]}" for k in ORDER if pages.get(k))[:24000]
        out = None if opts.get("force") else db.attempt(r["id"], "llm", step)
        if out is None:
            try:
                out = llm.complete_json(EXTRACT_PEOPLE_PROMPT.replace("<<PAGES>>", text), lcfg)
            except Exception as e:  # one bad page shouldn't stop the run
                say(f"   [llm error] {r['domain']}: {str(e)[:100]}")
                continue
            db.save_attempt(r["id"], "llm", step, out)
        kept, dropped = verify_extraction(out.get("people") or [], text)
        totals["dropped_names"] += len(dropped)
        dropped_examples += [f"{d} ({r['domain']})" for d in dropped]
        for p in kept:
            parts = p["name"].split()
            _, created = upsert_person(db, r["id"], {"first_name": parts[0], "last_name": " ".join(parts[1:]) or None,
                                                    "name": p["name"], "title": p["title"], "email": p["email"]},
                                       origin="website")
            add(totals, {"people": 1, "new_people": int(created)})
        totals["companies_with_people"] += bool(kept)
        db.commit()
    say(f"30 website people: {totals['people']} named people on {totals['companies_with_people']} of {len(rows)} sites, "
        f"{totals['new_people']} new")
    if dropped_examples:
        say(f"   dropped {len(dropped_examples)} name(s) the model returned that are not on the page: "
            + ", ".join(dropped_examples[:3]))
    db.log_run("s30_website_people", totals, {})
