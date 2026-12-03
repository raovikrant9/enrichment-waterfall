"""The waterfall itself: ask providers in order, keep the first good answer per field.

    fill(db, entity_id, record, fields, providers, ask, step, spend, valid)

For each provider in the configured order, and only while some wanted field is still empty:

1. a free provider is always asked; a paid one only with `spend=True` (otherwise it is counted
   as "pending" so the stage can print what finishing would cost);
2. the answer is read from the attempts table if this provider was already asked about this
   record (never pay twice), otherwise the provider is called and the answer stored;
3. every still-empty field that the answer contains, and that passes `valid(field, value)`, is
   filled, and the provider's name is recorded as that field's source.

A field filled earlier (by your input file or a higher provider) is never overwritten.
"""
from __future__ import annotations

from .common import clean_email, clean_linkedin, to_int


def default_valid(field: str, value) -> bool:
    if value in (None, "", [], {}):
        return False
    if field == "employees":
        n = to_int(value)
        return n is not None and n > 0
    if field == "email":
        return clean_email(value) is not None
    if field == "linkedin_url":
        return bool(clean_linkedin(value, "in") or clean_linkedin(value, "company"))
    return isinstance(value, (str, int, float)) and str(value).strip() != ""


def fill(db, entity_id: str, data: dict, sources: dict, fields: list[str], providers: list, ask, step: str,
         spend: bool, valid=default_valid, force: bool = False) -> dict:
    """Mutates data/sources. Returns {"called": {provider: n}, "pending": [provider names], "missing": [...]}."""
    called, pending = {}, []
    for prov in providers:
        missing = [f for f in fields if data.get(f) in (None, "")]
        if not missing:
            break
        result = None if force else db.attempt(entity_id, prov.NAME, step)
        if result is None:
            if prov.PAID and not spend:
                pending.append(prov.NAME)
                continue
            result = ask(prov) or {}
            db.save_attempt(entity_id, prov.NAME, step, result)
            called[prov.NAME] = called.get(prov.NAME, 0) + 1
        for f in missing:
            if valid(f, result.get(f)):
                data[f], sources[f] = result[f], prov.NAME
    return {"called": called, "pending": pending, "missing": [f for f in fields if data.get(f) in (None, "")]}
