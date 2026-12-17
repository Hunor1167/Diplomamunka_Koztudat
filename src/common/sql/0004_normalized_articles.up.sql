create table if not exists normalized_articles (
  id uuid primary key,
  raw_document_id uuid not null references raw_documents(id),
  source_id uuid not null references sources(id),
  source_key text not null,
  canonical_url text not null,
  site_domain text not null,
  cleaned_title text not null default '',
  cleaned_description text not null default '',
  body_text_raw text not null default '',
  cleaned_text text not null default '',
  author text not null default '',
  published_at_raw text not null default '',
  published_at timestamptz null,
  language text not null default '',
  site_name text not null default '',
  section text not null default '',
  word_count int not null default 0,
  metadata_json jsonb not null default '{}'::jsonb,
  normalized_at timestamptz not null default now(),
  processor_version text not null
);

create unique index if not exists uq_normalized_articles_doc_version
  on normalized_articles(raw_document_id, processor_version);

create index if not exists idx_normalized_articles_source_published
  on normalized_articles(source_key, published_at desc);

create index if not exists idx_normalized_articles_source_normalized
  on normalized_articles(source_key, normalized_at desc);
