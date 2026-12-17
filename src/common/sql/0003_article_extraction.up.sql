create table if not exists extracted_articles (
  id uuid primary key,
  raw_document_id uuid not null references raw_documents(id),
  source_id uuid not null references sources(id),
  source_key text not null,
  article_guid text null,
  canonical_url text not null,
  site_domain text not null,
  title text not null,
  description text not null,
  keywords_json jsonb not null default '[]'::jsonb,
  body_text text not null,
  other_text text not null,
  author text not null,
  image_url text not null default '',
  language text not null default '',
  site_name text not null default '',
  section text not null default '',
  word_count int not null default 0,
  metadata_json jsonb not null default '{}'::jsonb,
  published_at_raw text not null default '',
  published_at timestamptz null,
  extracted_at timestamptz not null default now(),
  extractor_version text not null
);

create unique index if not exists uq_extracted_articles_raw_document
  on extracted_articles(raw_document_id);

create unique index if not exists uq_extracted_articles_source_guid
  on extracted_articles(source_key, article_guid)
  where article_guid is not null;

create index if not exists idx_extracted_articles_source_published
  on extracted_articles(source_key, published_at desc);

create index if not exists idx_extracted_articles_site_domain
  on extracted_articles(site_domain);
