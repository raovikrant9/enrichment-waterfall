# enrichment-waterfall

An open-source **data enrichment waterfall** you run yourself. Give it a CSV of companies and/or
people. It cleans and dedupes the list, then asks your data providers **in the order you choose**
for every missing field, keeping the first good answer. It verifies the emails, can label each
company with an LLM (local or hosted), and exports a CSV with a **`<field>_source` column next to
every field**, so you always know where a value came from.

```
 your CSV ──▶ 10 ingest ──▶ 20 company ──▶ 30 website ──▶ 40 people ──▶ 50 verify ──▶ 60 classify ──▶ 90 export
              normalise,    waterfall:     people         waterfall:    MX + your     LLM label     CSVs with
              dedupe on     website →      (optional,     Prospeo →     verifiers     from your     <field>_source
              root domain   Prospeo →      LLM + a        Apollo, per   → valid /     own           columns
              / name+state  Apollo ...     hard check)    field         risky / ...   instructions
```

It does the job of a Clay enrichment table or a waterfall tool, as code you own: providers in
any order, free sources before paid ones, nothing paid without `--spend`, and every answer stored
so re-runs never pay twice. Built for **GTM engineers, RevOps teams and agencies** cleaning and
enriching lists for clients.

**Contents:** [Try it without keys](#try-it-in-2-minutes-no-api-keys) · [Setup](#setup) ·
[Run it](#run-it-on-your-list) · [Stages](#what-each-stage-does) · [How the waterfall decides](#how-the-waterfall-decides) ·
[Config reference](#config-reference) · [Add or reorder providers](#add-or-reorder-a-provider) ·
[LLM backends](#llm-backends) · [Outputs](#outputs) · [Design choices](#design-choices) ·
[Troubleshooting](#troubleshooting) · [Repo map](#repo-map)

---

## Try it in 2 minutes (no API keys)

```bash
git clone <this repo> && cd enrichment-waterfall
python3 -m pip install -r requirements.txt
python3 run.py demo
```

The demo runs every stage on [examples/input/sample.csv](examples/input/sample.csv): invented
companies and people on reserved `.test` domains, answered by offline fake providers
([waterfall/providers/demo.py](waterfall/providers/demo.py)). Each fake provider only knows part
of the answer, so you can watch the waterfall work:

```
10 ingest: 14 rows from sample.csv -> 9 new companies, 8 new people, 1 rows skipped
   4 companies appeared more than once and were merged (e.g. northwindvalve.test x2)
20 company: 7 companies, 5 now have every field | fields filled by: website 13, prospeo 20, apollo 1
30 website people: 8 named people on 3 of 7 sites, 8 new
   dropped 3 name(s) the model returned that are not on the page: Pat Invented (...)
40 people: 16 people, 5 now have every field | calls: prospeo 15, apollo 14
   emails rejected and the waterfall moved on: 0 at another domain, 3 failed verification
```

Two things to notice. In stage 30 the fake LLM invents a person on purpose, and the
deterministic check throws that person out. In stage 40, emails that fail verification don't
stop the waterfall: it moves on to the next provider. Then open the two CSVs in `exports/` and
read the `*_source` columns.

---

## Setup

**Needs:** Python 3.9+, two dependencies (`requests`, `PyYAML`).

```bash
python3 -m pip install -r requirements.txt
cp .env.example .env          # add the keys your config uses
python3 run.py init           # creates config/waterfall.yaml from config/examples/default.yaml
```

### API keys

You only need keys for the providers and features your config turns on. With none at all, the
free parts still run: website lookup, MX checks and a local LLM.

| Key | Used for | Rough cost |
|---|---|---|
| `PROSPEO_API_KEY` | company firmographics, person email / title / LinkedIn ([prospeo.io](https://prospeo.io)) | 1 credit per company found; 1 credit per person email, only when one is found |
| `APOLLO_API_KEY` | company firmographics, person match ([apollo.io](https://apollo.io)) | Apollo credits, depending on your plan |
| `MILLIONVERIFIER_API_KEY` | email verification ([millionverifier.com](https://millionverifier.com)) | paid per check (see their pricing) |
| `KITT_API_KEY` | second, independent verifier, optional ([trykitt.ai](https://trykitt.ai)) | paid per check (see their pricing) |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | stages 30 and 60 with a hosted LLM | per token; free with a local model via Ollama |

Every paid call is stored, so nothing is paid for twice. Each paid stage reports what finishing
would cost and stops unless you pass `--spend`.

---

## Run it on your list

1. **Load your list.** Any CSV with a website/domain, company name or email column. Column
   names are matched loosely (see [stage 10](stages/s10_ingest.py)), so most CRM, Clay, Apollo
   and spreadsheet exports work as they are.
   ```bash
   python3 run.py ingest leads.csv
   ```
2. **Free pass.** Fills what the companies' own websites say, checks MX, and shows what the
   paid providers would cost to finish:
   ```bash
   python3 run.py all
   ```
3. **Test the paid providers on a slice, look, then run the rest:**
   ```bash
   python3 run.py stage s20_company --spend --limit 10
   python3 run.py status                    # coverage per field, and which source filled it
   python3 run.py all --spend
   ```
4. **Export:**
   ```bash
   python3 run.py export                    # everything
   python3 run.py export --valid-only       # only people whose email verified as valid
   ```

Ingest again whenever the list grows. Existing records are matched, not duplicated, and only
the new or still-empty fields get looked up.

---

## What each stage does

| Stage | What it does | Cost |
|---|---|---|
| **10 ingest** | Loads the CSV, maps columns, normalises domains (`https://www.shop.acme.com` → `acme.com`), names, LinkedIn URLs and emails. Dedupes companies on root domain, with a fallback to name + state for rows with no usable website. Dedupes people on LinkedIn URL, email, or name within a company. Your values are kept, with source `input`. | free |
| **20 company** | Company waterfall over `company.providers` for each field in `company.fields`. | website free; paid providers per call |
| **30 website people** | *Optional.* Fetches each site's homepage plus its team / about / contact pages (two hops for leadership pages behind About). An LLM lists the named people, then a hard check drops anyone whose name isn't literally on the page and blanks any email that isn't there. | fetching free; LLM free locally |
| **40 people** | Person waterfall over `people.providers` for email, title and LinkedIn. Emails must be at the company's own domain and, if `verify_before_accept` is on, pass verification. Otherwise the next provider is tried. | per call |
| **50 verify** | Every email without a status gets an MX check (free) and then each verifier in `verify.verifiers` (with `--spend`). Each email ends up `valid`, `risky`, `invalid`, `no_mx` or `mx_only`, and the inbox provider is saved too. | per check |
| **60 classify** | *Optional.* An LLM puts each company under one of your labels, following your instructions, with a confidence and a reason. Companies with no profile are marked `unclear` without a call. | free locally; per token hosted |
| **90 export** | `companies` and `people` CSVs with `<field>_source` columns. | free |

Each stage documents itself at the top of its file in [stages/](stages/). Run one with
`python3 run.py stage <name> [--spend] [--limit N] [--force]`.

## How the waterfall decides

[waterfall/engine.py](waterfall/engine.py), in full:

1. Providers are asked **in your order**, and only while a wanted field is still empty. Once
   every field is filled, the remaining providers aren't asked at all.
2. A free provider is always asked. A paid one only with `--spend`; without it, it's counted as
   pending, so the stage can tell you what finishing would cost.
3. If this provider already answered for this record, the stored answer is reused (the
   `attempts` table). Otherwise the provider is called once and the answer saved.
4. Each empty field takes the provider's value **only if it's valid**: employees must be a
   positive number, emails well-formed, LinkedIn URLs real LinkedIn URLs, and for emails, the
   company-domain and verification rules. An invalid answer doesn't fill anything, and the next
   provider gets its chance.
5. A value that's already there, from your file or a provider higher up, is never overwritten.

The result is the waterfall you'd build by hand in Clay, with the source of every value recorded.

## Config reference

`config/waterfall.yaml` (copy of [config/examples/default.yaml](config/examples/default.yaml)):

| Key | Default | Meaning |
|---|---|---|
| `name` | required | names the database (`data/<name>.db`) and the exports. One name per list or client. |
| `input.file` | none | CSV used by `run.py ingest` when no file is given |
| `company.fields` | all | any of `name, industry, employees, hq_city, hq_state, hq_country, linkedin_url, description, phone` |
| `company.providers` | `[website, prospeo, apollo]` | asked in this order. Known: `website` (free), `prospeo`, `apollo` |
| `website_people.enabled` | `false` | run stage 30 (needs `llm:`) |
| `people.fields` | all | any of `email, title, linkedin_url` |
| `people.providers` | `[prospeo, apollo]` | asked in this order |
| `people.require_company_domain` | `true` | only accept an email at the company's own root domain |
| `people.verify_before_accept` | `false` | verify each email as soon as it's found; if it isn't `valid`, ask the next provider |
| `verify.verifiers` | `[]` | each listed verifier must pass for `valid`. Known: `millionverifier`, `kitt`. Empty = MX only |
| `classify.enabled` | `false` | run stage 60 |
| `classify.labels` | | at least two labels; the first is your best |
| `classify.instructions` | | plain words: what each label means for you. Changing them re-classifies on the next run |
| `llm.backend` | `ollama` | `ollama`, `openai` or `anthropic` ([below](#llm-backends)) |
| `llm.model` | per backend | e.g. `qwen2.5:7b`, `claude-haiku-5-5`, `claude-sonnet-5-5` |
| `llm.base_url` | | for any OpenAI-compatible host (vLLM, LM Studio, Together, Groq...) |

Every command checks the config first and lists any problems before running.

## Add or reorder a provider

**Reorder:** change the list. `providers: [apollo, prospeo]` asks Apollo first. Put free and
cheap sources first, and the provider you trust most for a field above the others.

**Add a new one** (Hunter, a Clearbit replacement, your own warehouse):

1. Create `waterfall/providers/<name>.py` with:
   ```python
   NAME, PAID, KEY = "hunter", True, "HUNTER_API_KEY"

   def company(domain: str, record: dict) -> dict:   # optional
       return {"industry": ..., "employees": ...}     # only what you actually got back

   def person(p: dict) -> dict:                       # optional; p has first_name, last_name, name, domain, linkedin_url
       return {"email": ..., "title": ...}
   ```
2. Register it in [waterfall/providers/__init__.py](waterfall/providers/__init__.py)
   (`COMPANY` and/or `PERSON`) and add its name to `KNOWN_COMPANY` / `KNOWN_PERSON` in
   [waterfall/config.py](waterfall/config.py).
3. Add the key to `.env.example`, put the name in your config's `providers:` list, and add a
   fake version in [demo.py](waterfall/providers/demo.py) so the demo and tests cover it.

**Add a verifier:** a function returning `{"status": <raw answer>, "pass": bool}` in
[waterfall/providers/verify.py](waterfall/providers/verify.py), added to `VERIFIERS` and `KEYS`.

## LLM backends

Stages 30 and 60 call one function ([waterfall/llm.py](waterfall/llm.py)). Pick the backend in
`llm:`:

| backend | runs on | needs | cost |
|---|---|---|---|
| `ollama` | your machine (`ollama pull qwen2.5:7b`) | Ollama running | free, so no `--spend` needed |
| `openai` | OpenAI or any OpenAI-compatible server (`base_url`) | `OPENAI_API_KEY` | per token |
| `anthropic` | Claude (`claude-haiku-5-5` for volume, `claude-sonnet-5-5` for harder calls) | `ANTHROPIC_API_KEY` | per token |

All backends are asked for JSON and run at temperature 0. Replies are parsed defensively, because
small local models sometimes wrap JSON in prose. Model output is never trusted on its own:
labels outside your list become `unclear`, and extracted people are checked against the page text.

## Outputs

| Where | What |
|---|---|
| `exports/<name>_companies_<date>.csv` | `company_id, domain`, then each field followed by `<field>_source`, then `label, label_confidence, label_reason, label_source` (if classified), `input_rows` (how many input rows were merged into it) |
| `exports/<name>_people_<date>.csv` | `person_id, company_id, company, domain, first_name, last_name`, then each field followed by `<field>_source`, then `email_status, esp, verification, origin` (`input` or `website`) |
| `data/<name>.db` | SQLite: `companies`, `people`, `attempts` (every provider answer, which doubles as the cache) and `stage_runs` (counts and paid calls per run) |
| `python3 run.py status` | coverage per field, broken down by source, plus email statuses and paid calls so far |

`_source` values: `input`, `website`, `prospeo`, `apollo`, `llm:<model>`, `rule`, or empty
(nobody had it).

## Design choices

- **Order is configuration.** Which provider is best depends on the market and the field, so
  the order is a list in the config, not code.
- **Every value has a source.** When a number looks wrong, you can see who said it, and weigh
  providers by how often their answers hold up.
- **Free first, paid on request.** Websites and MX run on every pass. Paid providers, verifiers
  and hosted LLMs wait for `--spend`, and you see the cost estimate first.
- **Never pay twice.** Every answer, including "nothing found", is stored per record and provider.
  `--force` is the only way to ask again.
- **A bad answer is not an answer.** Invalid values, emails at another domain and emails that
  fail verification don't end the waterfall. The next provider gets its turn.
- **LLMs are checked, not trusted.** Extracted names must literally appear on the page, and labels
  must come from your list. A local model is the default, so extraction and labelling can be free.
- **Your data wins.** Values from your file are never overwritten.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `No config at config/waterfall.yaml` | `python3 run.py init` |
| `needs a website/domain, company name or email column` | rename a column to `website`, `company` or `email` (or one of the aliases in [stage 10](stages/s10_ingest.py)) |
| `Missing keys: ...` | add them to `.env`, or take that provider out of the config |
| `N companies have no website` | providers look companies up by domain. Add a website column, or a domain for those rows |
| stage 40 finds few emails | names missing (`first_name`/`last_name`), wrong company domain, or `require_company_domain` rejecting personal addresses. Check `status` |
| most emails come out `risky` | normal for catch-all domains. Look at the `verification` column |
| `[llm error] ... Connection refused` | Ollama isn't running: `ollama serve`, then `ollama pull <model>` |
| model returns the wrong label | make `classify.instructions` more concrete (examples help). The next run re-classifies automatically |
| a provider changed its answer and you want it fresh | `python3 run.py stage s20_company --spend --force` |

## Repo map

```
run.py                       the one command (python3 run.py -h)
waterfall/
  common.py                  settings (.env), normalisation (domains, names, emails, LinkedIn)
  config.py                  loads + validates the config
  db.py                      SQLite, the attempts cache, run log
  engine.py                  the waterfall rule
  verification.py            MX + verifiers -> valid / risky / invalid / no_mx
  llm.py                     ollama / openai-compatible / anthropic backends
  prompts.py                 prompts + the deterministic checks on LLM output
  demo_llm.py                offline fake LLM for the demo
  providers/                 registry (__init__), website, prospeo, apollo, verify, demo
stages/                      s10_ingest … s90_export, one file per stage
config/examples/default.yaml worked config
examples/input/sample.csv    fictional input used by the demo
db/schema.sql                the schema
tests/                       unit tests + demo end-to-end (python3 -m unittest discover tests)
data/, exports/              your data (git-ignored)
```

## License

MIT. See [LICENSE](LICENSE). Respect each provider's terms and the privacy and anti-spam rules
where you operate (GDPR, CAN-SPAM, CASL...). The database and exports contain personal data,
so treat them accordingly.
