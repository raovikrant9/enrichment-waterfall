# enrichment-waterfall: notes for Claude Code

CSV in → normalise + dedupe → provider waterfall per field → verify → optional LLM label → CSV out
with `<field>_source` columns. Read README.md first. `python run.py demo` shows the whole flow offline.

## How to operate

- Everything goes through `python run.py ...` (`python run.py -h`). Don't edit the database by hand.
- Config lives in `config/waterfall.yaml` (`python run.py init`). Any command validates it first.
- **Spending:** paid providers, verifiers and hosted LLMs only run with `--spend`. Run without it
  first (free pass + cost estimate), ask the user before adding `--spend`, and suggest `--limit 10`
  for a first paid test. Local LLMs (Ollama) are free.
- Answers are cached in the `attempts` table; `--force` re-asks and costs money again. Ask first.
- After a run, `python run.py status` shows coverage per field and which source filled it.

## Conventions

- Keys only from `.env` (see `.env.example`); never print or commit them.
- One stage = one file in `stages/`, `run(ctx, opts)`, documented at the top.
- Stages get providers only from `waterfall/providers/__init__.py`; every provider has a fake
  twin in `providers/demo.py` so the demo and tests keep working.
- LLM output is always checked by code (`prompts.verify_extraction`, `prompts.check_label`). Keep it that way.
- `data/`, `exports/` and `config/waterfall.yaml` hold real data and are git-ignored.
- Tests: `python -m unittest discover tests`.
