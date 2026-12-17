create table if not exists analysis_snapshots (
  id uuid primary key,
  snapshot_key text not null unique,
  since_date date not null,
  cutoff_at timestamptz not null default now(),
  quality_version text not null,
  notes text not null default '',
  total_articles int not null default 0,
  storage_complete_count int not null default 0,
  analysis_ready_count int not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_analysis_snapshots_since_date
  on analysis_snapshots(since_date, cutoff_at desc);

create table if not exists analysis_snapshot_articles (
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  source_id uuid not null references sources(id),
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  created_at timestamptz not null default now(),
  primary key (snapshot_id, raw_document_id)
);

create index if not exists idx_analysis_snapshot_articles_source
  on analysis_snapshot_articles(snapshot_id, source_key, published_at desc);

create table if not exists article_quality_audits (
  id uuid primary key,
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  raw_document_id uuid not null references raw_documents(id),
  source_id uuid not null references sources(id),
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  published_at_raw text not null default '',
  title text not null default '',
  body_char_count int not null default 0,
  word_count int not null default 0,
  has_title boolean not null default false,
  has_site boolean not null default false,
  has_published_at boolean not null default false,
  has_body boolean not null default false,
  has_description boolean not null default false,
  has_keywords boolean not null default false,
  storage_complete boolean not null default false,
  analysis_ready boolean not null default false,
  body_char_threshold_pass boolean not null default false,
  word_count_threshold_pass boolean not null default false,
  url_excluded boolean not null default false,
  suspicious_long boolean not null default false,
  suspicious_short boolean not null default false,
  exclusion_reason text not null default '',
  metadata_json jsonb not null default '{}'::jsonb,
  quality_version text not null,
  audited_at timestamptz not null default now()
);

create unique index if not exists uq_article_quality_audits_snapshot_raw_document
  on article_quality_audits(snapshot_id, raw_document_id, quality_version);

create index if not exists idx_article_quality_audits_snapshot_ready
  on article_quality_audits(snapshot_id, analysis_ready, source_key);

create index if not exists idx_article_quality_audits_snapshot_source
  on article_quality_audits(snapshot_id, source_key, published_at desc);
