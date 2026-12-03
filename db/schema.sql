-- enrichment-waterfall schema (SQLite). One database per list: data/<config name>.db

CREATE TABLE IF NOT EXISTS companies (
    id          TEXT PRIMARY KEY,           -- C000001, permanent
    domain      TEXT UNIQUE,                -- root domain; NULL when the input had no usable website
    name_key    TEXT,                       -- normalised name, the fallback dedupe key
    data        TEXT NOT NULL DEFAULT '{}', -- JSON {field: value}
    sources     TEXT NOT NULL DEFAULT '{}', -- JSON {field: where the value came from}
    input_rows  INTEGER NOT NULL DEFAULT 0, -- how many input rows merged into this company
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS people (
    id           TEXT PRIMARY KEY,          -- P000001, permanent
    company_id   TEXT REFERENCES companies(id),
    name_key     TEXT,
    origin       TEXT NOT NULL,             -- input | website
    data         TEXT NOT NULL DEFAULT '{}',
    sources      TEXT NOT NULL DEFAULT '{}',
    email_status TEXT,                      -- valid | risky | invalid | no_mx (NULL = not verified)
    verification TEXT,                      -- JSON {verifier: raw answer}
    esp          TEXT,                      -- inbox provider from MX
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS people_company ON people (company_id);

-- Every provider call, stored once. This is the cache: a provider is never asked the same
-- question about the same record twice (unless --force), so re-running never pays twice.
CREATE TABLE IF NOT EXISTS attempts (
    entity_id  TEXT NOT NULL,
    provider   TEXT NOT NULL,
    step       TEXT NOT NULL,
    result     TEXT,                        -- JSON of what the provider returned (normalised)
    at         TEXT NOT NULL,
    PRIMARY KEY (entity_id, provider, step)
);

CREATE TABLE IF NOT EXISTS stage_runs (
    id       TEXT PRIMARY KEY,
    stage    TEXT NOT NULL,
    at       TEXT NOT NULL,
    counts   TEXT,
    cost     TEXT
);
