"""Prompts, plus the deterministic checks that make LLM output safe to use.

Inputs are substituted with `.replace("<<TOKEN>>", value)` rather than str.format, so prompts can
contain literal JSON without brace-escaping. The classification instructions come from your
config; these templates only add the frame and the output format.
"""
from __future__ import annotations

import re

CLASSIFY_PROMPT = """You are classifying one company for a B2B sales team.

INSTRUCTIONS FROM THE TEAM:
<<INSTRUCTIONS>>

Pick exactly one label from: <<LABELS>>
Judge only from the profile below. Do not add facts that aren't in it. If the profile is too thin
to decide, choose the most cautious label and say so in the reason.

Reply with JSON only:
{"label": "<one of the labels>", "confidence": 0.0-1.0, "reason": "one short sentence"}

LABELS: <<LABELS>>
COMPANY:
<<PROFILE>>
"""

EXTRACT_PEOPLE_PROMPT = """You are extracting the people named on ONE company's website.

You get the cleaned text of a few pages, each labelled by page type. Extract EVERY individual who
is explicitly named together with a role or title. Include a named person even if no email is
shown (use null). Never invent or guess names, titles or emails: everything you output must be
written in the text. If nobody is named, return {"people": []}.

Reply with JSON only:
{"people": [{"name": "...", "title": "...", "email": "..." or null}]}

EXAMPLE
Pages:
=== TEAM ===
Jane Doe - President (jane@widgets.example)
Tom Ray - Plant Manager
Output: {"people": [{"name": "Jane Doe", "title": "President", "email": "jane@widgets.example"},
                    {"name": "Tom Ray", "title": "Plant Manager", "email": null}]}

WEBSITE PAGES:
<<PAGES>>
"""


def check_label(out: dict, labels: list[str]) -> dict:
    """Keep the model honest: a label outside the allowed list becomes 'unclear'."""
    label = str(out.get("label") or "").strip().lower()
    allowed = {lab.lower(): lab for lab in labels}
    try:
        conf = max(0.0, min(1.0, float(out.get("confidence"))))
    except (TypeError, ValueError):
        conf = None
    return {"label": allowed.get(label, "unclear"), "confidence": conf, "reason": str(out.get("reason") or "")[:300]}


def verify_extraction(people: list[dict], source_text: str) -> tuple[list[dict], list[str]]:
    """Deterministic anti-hallucination backstop -> (kept people, dropped names).

    Prompts reduce fabrication; this guarantees it for the fields that matter. A person is dropped
    unless every part of their name appears in the page text, and an email is blanked unless it
    appears literally.
    """
    src = (source_text or "").lower()
    kept, dropped = [], []
    for p in people or []:
        name = re.sub(r"\s+", " ", str(p.get("name") or "")).strip()
        if not name or not all(tok in src for tok in name.lower().split()):
            if name:
                dropped.append(name)
            continue
        email = str(p.get("email") or "").strip().lower()
        kept.append({"name": name, "title": (str(p.get("title")).strip() if p.get("title") else None),
                     "email": email if email and email in src else None})
    return kept, dropped
