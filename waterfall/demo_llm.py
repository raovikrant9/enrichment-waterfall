"""Fake LLM for DEMO_MODE: answers the two prompts in prompts.py by keyword, offline.

The people-extraction answer deliberately includes one name that is NOT on the page, so the
demo shows the deterministic check in prompts.verify_extraction() throwing it away.
"""
from __future__ import annotations

import re


def answer(prompt: str) -> dict:
    if "WEBSITE PAGES:" in prompt:
        pages = prompt.split("WEBSITE PAGES:", 1)[1]
        people = [{"name": f"{m.group(1)} {m.group(2)}", "title": m.group(3).strip(), "email": None}
                  for m in re.finditer(r"^([A-Z][a-z]+) ([A-Z][a-z]+) - (.+)$", pages, re.M)]
        if people:
            people.append({"name": "Pat Invented", "title": "Chief Executive Officer", "email": "pat@invented.test"})
        return {"people": people}
    text = prompt.split("COMPANY:", 1)[-1].lower()
    labels = re.search(r"LABELS: (.+)", prompt)
    allowed = [x.strip() for x in labels.group(1).split(",")] if labels else ["fit", "not"]
    if any(w in text for w in ("industrial", "building materials", "pumps", "surgical", "freight")):
        return {"label": allowed[0], "confidence": 0.85, "reason": "Makes or moves physical B2B products."}
    if any(w in text for w in ("home cleaning", "families", "consumer", "software")):
        return {"label": allowed[-1], "confidence": 0.9, "reason": "Consumer service or software only, no physical B2B product."}
    return {"label": allowed[min(1, len(allowed) - 1)], "confidence": 0.5, "reason": "Too little information to be sure."}
