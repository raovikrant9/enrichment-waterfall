"""60 · Classify (optional): an LLM label for each company, from your own instructions.

Turn on with `classify.enabled: true`, list your `labels` (e.g. fit / maybe / not) and write
`instructions` saying what each label means for you. Each company's profile (name, domain,
industry, employees, location, description) goes to the LLM in `llm:`; the answer must be one
of your labels (anything else becomes `unclear`) with a confidence and a one-line reason.

Companies with nothing but a name and domain are marked `unclear` without calling the model.
Answers are cached per prompt: change the instructions, labels or model and the next run
re-classifies; otherwise re-runs are free. Hosted models need `--spend`; local ones don't.
"""
from __future__ import annotations

import hashlib

from waterfall import llm
from waterfall.common import now, say
from waterfall.db import j, unj
from waterfall.prompts import CLASSIFY_PROMPT, check_label

PROFILE = ["name", "industry", "employees", "hq_city", "hq_state", "hq_country", "description"]


def run(ctx, opts) -> None:
    db, cfg = ctx["db"], ctx["cfg"]
    cl, lcfg = cfg.get("classify") or {}, cfg.get("llm") or {}
    if not cl.get("enabled"):
        say("60 classify: off (set classify.enabled: true and describe your labels)")
        return
    labels, model = cl["labels"], llm.model_of(lcfg)
    step = "classify:" + hashlib.sha1(f"{cl['instructions']}|{labels}|{model}".encode()).hexdigest()[:12]
    rows = db.q("SELECT id, domain, data, sources FROM companies ORDER BY id")
    if opts.get("limit"):
        rows = rows[: opts["limit"]]
    todo = [r for r in rows if opts.get("force") or db.attempt(r["id"], "llm", step) is None]
    if todo and llm.is_paid(lcfg) and not opts.get("spend"):
        say(f"60 classify: {len(todo)} companies -> up to {len(todo)} {lcfg.get('backend')} calls ({model}).\n"
            "   STOPPED before spending. Continue with: python run.py stage s60_classify --spend")
        return
    counts: dict = {}
    for r in rows:
        data, src = unj(r["data"], {}), unj(r["sources"], {})
        prof = {k: data.get(k) for k in PROFILE if data.get(k) not in (None, "")}
        out = None if opts.get("force") else db.attempt(r["id"], "llm", step)
        if out is None:
            if not ({"industry", "description"} & prof.keys()):
                out = {"label": "unclear", "confidence": None, "reason": "no industry or description to judge from"}
            else:
                profile = "\n".join([f"domain: {r['domain']}"] + [f"{k}: {v}" for k, v in prof.items()])
                prompt = (CLASSIFY_PROMPT.replace("<<INSTRUCTIONS>>", cl["instructions"].strip())
                          .replace("<<LABELS>>", ", ".join(labels)).replace("<<PROFILE>>", profile))
                try:
                    out = check_label(llm.complete_json(prompt, lcfg, max_tokens=300), labels)
                except Exception as e:
                    say(f"   [llm error] {r['domain'] or r['id']}: {str(e)[:100]}")
                    continue
            db.save_attempt(r["id"], "llm", step, out)
        data.update(label=out["label"], label_confidence=out.get("confidence"), label_reason=out.get("reason"))
        for k in ("label", "label_confidence", "label_reason"):
            src[k] = f"llm:{model}" if out.get("confidence") is not None else "rule"
        counts[out["label"]] = counts.get(out["label"], 0) + 1
        db.x("UPDATE companies SET data = ?, sources = ?, updated_at = ? WHERE id = ?", (j(data), j(src), now(), r["id"]))
    db.commit()
    say(f"60 classify: {len(rows)} companies -> " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    db.log_run("s60_classify", counts, {})
