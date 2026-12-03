#!/usr/bin/env python3
"""enrichment-waterfall: one command to drive it. `python run.py -h` for help.

  python run.py demo                          # whole pipeline offline on invented data, no keys
  python run.py init                          # create config/waterfall.yaml from the example
  python run.py ingest my_list.csv            # load + normalise + dedupe a CSV (stage 10)
  python run.py all                           # stages 20 -> 60 with free sources only, then show the cost
  python run.py all --spend                   # ... and the paid providers
  python run.py stage s40_people --spend --limit 10
  python run.py status                        # coverage per field, by source, and spend
  python run.py export [--valid-only]         # enriched CSVs with <field>_source columns

Options: --config <path> (default config/waterfall.yaml or $WATERFALL_CONFIG).
"""
from __future__ import annotations

import argparse
import importlib
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

if len(sys.argv) > 1 and sys.argv[1] == "demo":  # must be set before providers are imported
    os.environ["DEMO_MODE"] = "1"

from waterfall import config as config_mod  # noqa: E402
from waterfall.common import demo_mode, say  # noqa: E402
from waterfall.db import DB, unj  # noqa: E402

PIPELINE = ["s20_company", "s30_website_people", "s40_people", "s50_verify", "s60_classify"]
STAGES = ["s10_ingest"] + PIPELINE + ["s90_export"]
EXAMPLE = ROOT / "config" / "examples" / "default.yaml"
DEMO_INPUT = ROOT / "examples" / "input" / "sample.csv"


def context(cfg_path: str | None, fresh: bool = False) -> dict:
    cfg = config_mod.load(cfg_path)
    name = ("demo-" if demo_mode() else "") + cfg["name"]
    f = ROOT / "data" / f"{name}.db"
    if fresh and f.exists():
        f.unlink()
    return {"cfg": cfg, "db": DB(name), "name": name, "root": ROOT}


def stage(name: str, ctx: dict, opts: dict) -> None:
    importlib.import_module(f"stages.{name}").run(ctx, opts)


def cmd_status(ctx: dict) -> None:
    db, cfg = ctx["db"], ctx["cfg"]
    say(f"config: {Path(cfg['_path']).name}   database: {db.path.relative_to(ROOT)}")
    for table, fields in (("companies", (cfg.get("company") or {}).get("fields") or config_mod.COMPANY_FIELDS),
                          ("people", (cfg.get("people") or {}).get("fields") or config_mod.PERSON_FIELDS)):
        rows = db.q(f"SELECT data, sources FROM {table}")
        say(f"{table}: {len(rows)}")
        for f in fields:
            by = {}
            for r in rows:
                if unj(r["data"], {}).get(f) not in (None, ""):
                    s = unj(r["sources"], {}).get(f, "?")
                    by[s] = by.get(s, 0) + 1
            have = sum(by.values())
            say(f"   {f:14} {have:>5}/{len(rows):<5}" + ("  " + ", ".join(f"{k} {v}" for k, v in by.items()) if by else ""))
    st = db.q("SELECT COALESCE(email_status, 'not verified') AS s, COUNT(*) AS n FROM people "
              "WHERE json_extract(data, '$.email') IS NOT NULL GROUP BY s ORDER BY n DESC")
    if st:
        say("email status: " + ", ".join(f"{r['s']} {r['n']}" for r in st))
    spend = {}
    for r in db.q("SELECT cost FROM stage_runs"):
        for k, v in (unj(r["cost"], {}) or {}).items():
            spend[k] = spend.get(k, 0) + v
    say("paid calls so far: " + (", ".join(f"{k} {v}" for k, v in spend.items()) or "none"))


def cmd_demo() -> None:
    say("DEMO MODE: invented companies and people on .test domains. No keys, no network, nothing spent.\n")
    ctx = context(str(EXAMPLE), fresh=True)
    ctx["cfg"]["website_people"] = {"enabled": True}
    ctx["cfg"]["classify"]["enabled"] = True
    stage("s10_ingest", ctx, {"file": str(DEMO_INPUT)})
    for s in PIPELINE:
        say("")
        stage(s, ctx, {"spend": True})
    say("")
    cmd_status(ctx)
    say("")
    stage("s90_export", ctx, {})
    say("\nDEMO DONE. Open the CSVs in exports/ and look at the *_source columns.\n"
        "Then: python run.py init, add keys to .env, python run.py ingest <your.csv>, python run.py all")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["demo", "init", "ingest", "all", "stage", "status", "export"])
    ap.add_argument("targets", nargs="*", help="csv file (ingest) | stage name (stage)")
    ap.add_argument("--config", help="config file (default config/waterfall.yaml or $WATERFALL_CONFIG)")
    ap.add_argument("--spend", action="store_true", help="run paid providers / verifiers / hosted LLMs")
    ap.add_argument("--force", action="store_true", help="ask providers again even if they already answered")
    ap.add_argument("--limit", type=int, help="only process the first N records")
    ap.add_argument("--valid-only", dest="valid_only", action="store_true", help="export: only valid emails")
    a = ap.parse_args()
    opts = {k: v for k, v in vars(a).items() if k not in ("command", "targets", "config")}

    if a.command == "demo":
        return cmd_demo()
    if a.command == "init":
        dest = config_mod.path_for(a.config)
        if dest.exists():
            say(f"config exists: {dest.relative_to(ROOT)} (kept)")
        else:
            shutil.copy(EXAMPLE, dest)
            say(f"created {dest.relative_to(ROOT)}. Edit it, then: python run.py ingest <your.csv>")
        return
    ctx = context(a.config)
    if a.command == "ingest":
        if len(a.targets) > 1:
            ap.error("usage: run.py ingest <file.csv>")
        stage("s10_ingest", ctx, {**opts, "file": a.targets[0] if a.targets else None})
    elif a.command == "all":
        for s in PIPELINE:
            say("")
            stage(s, ctx, opts)
    elif a.command == "stage":
        if len(a.targets) != 1 or a.targets[0] not in STAGES:
            ap.error(f"usage: run.py stage <name>. Stages: {', '.join(STAGES)}")
        stage(a.targets[0], ctx, opts)
    elif a.command == "status":
        cmd_status(ctx)
    elif a.command == "export":
        stage("s90_export", ctx, opts)


if __name__ == "__main__":
    main()
