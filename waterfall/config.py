"""Load and check the waterfall config (config/waterfall.yaml by default, or $WATERFALL_CONFIG).

Every section is explained in the README ("Config reference"); config/examples/ has worked examples.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from .common import ROOT, env

DEFAULT = ROOT / "config" / "waterfall.yaml"
COMPANY_FIELDS = ["name", "industry", "employees", "hq_city", "hq_state", "hq_country", "linkedin_url",
                  "description", "phone"]
PERSON_FIELDS = ["email", "title", "linkedin_url"]
KNOWN_COMPANY = ["website", "prospeo", "apollo"]
KNOWN_PERSON = ["prospeo", "apollo"]
KNOWN_VERIFIERS = ["millionverifier", "kitt"]


def path_for(arg: str | None = None) -> Path:
    p = Path(arg or env("WATERFALL_CONFIG") or DEFAULT)
    return p if p.is_absolute() else ROOT / p


def load(arg: str | None = None) -> dict:
    p = path_for(arg)
    if not p.exists():
        raise SystemExit(f"No config at {p}.\nStart from the example: python run.py init")
    cfg = yaml.safe_load(p.read_text()) or {}
    errs = check(cfg)
    if errs:
        raise SystemExit(f"{p} has problems:\n  - " + "\n  - ".join(errs))
    cfg["_path"] = str(p)
    return cfg


def check(cfg: dict) -> list[str]:
    errs = []
    if not cfg.get("name"):
        errs.append("`name` is required (it names the database file data/<name>.db and the exports)")
    co, pe = cfg.get("company") or {}, cfg.get("people") or {}
    for f in co.get("fields") or []:
        if f not in COMPANY_FIELDS:
            errs.append(f"company.fields: unknown field {f!r} (known: {', '.join(COMPANY_FIELDS)})")
    for f in pe.get("fields") or []:
        if f not in PERSON_FIELDS:
            errs.append(f"people.fields: unknown field {f!r} (known: {', '.join(PERSON_FIELDS)})")
    for prov in co.get("providers") or []:
        if prov not in KNOWN_COMPANY:
            errs.append(f"company.providers: unknown provider {prov!r} (known: {', '.join(KNOWN_COMPANY)})")
    for prov in pe.get("providers") or []:
        if prov not in KNOWN_PERSON:
            errs.append(f"people.providers: unknown provider {prov!r} (known: {', '.join(KNOWN_PERSON)})")
    for v in (cfg.get("verify") or {}).get("verifiers") or []:
        if v not in KNOWN_VERIFIERS:
            errs.append(f"verify.verifiers: unknown verifier {v!r} (known: {', '.join(KNOWN_VERIFIERS)})")
    cl = cfg.get("classify") or {}
    if cl.get("enabled"):
        if not cl.get("labels") or len(cl["labels"]) < 2:
            errs.append("classify.labels needs at least two labels")
        if not cl.get("instructions"):
            errs.append("classify.instructions is required: describe what each label means for you")
    backend = (cfg.get("llm") or {}).get("backend")
    if backend and backend not in ("ollama", "openai", "anthropic"):
        errs.append(f"llm.backend {backend!r} unknown (use ollama, openai or anthropic)")
    return errs
