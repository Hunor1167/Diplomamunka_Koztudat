create table if not exists historical_backfill_sources (
  source_id uuid primary key references sources(id),
  source_key text not null unique,
  display_name text not null,
  enabled boolean not null default true,
  target_since_date date not null,
  historical_strategy text not null,
  phase2_wave text not null default '',
  seed_urls_json jsonb not null default '[]'::jsonb,
  request_min_interval_sec double precision not null default 2.0,
  request_jitter_sec double precision not null default 0.1,
  max_archive_pages int not null default 2500,
  max_attempts int not null default 8,
  pagination_template text not null default '',
  notes text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_historical_backfill_sources_enabled
  on historical_backfill_sources(enabled, phase2_wave, source_key);

create table if not exists historical_backfill_candidates (
  id uuid primary key,
  source_id uuid not null references sources(id),
  source_key text not null,
  canonical_url text not null,
  canonical_url_hash text not null,
  published_at timestamptz null,
  published_at_raw text not null default '',
  discovered_from_url text not null default '',
  discovered_via text not null default '',
  fetch_status text not null default 'queued',
  raw_document_id uuid null references raw_documents(id),
  last_error text null,
  first_discovered_at timestamptz not null default now(),
  last_discovered_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create unique index if not exists uq_historical_backfill_candidates_source_url
  on historical_backfill_candidates(source_id, canonical_url);

create index if not exists idx_historical_backfill_candidates_status
  on historical_backfill_candidates(fetch_status, source_key, last_discovered_at desc);

create index if not exists idx_historical_backfill_candidates_source_published
  on historical_backfill_candidates(source_key, published_at desc);
