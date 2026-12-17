create table if not exists article_text_metrics (
  id uuid primary key,
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  metric_version text not null,
  char_count int not null default 0,
  word_count int not null default 0,
  sentence_count int not null default 0,
  paragraph_count int not null default 0,
  avg_sentence_length_words double precision not null default 0.0,
  avg_sentence_length_chars double precision not null default 0.0,
  sentence_length_variance_words double precision not null default 0.0,
  sentence_length_variance_chars double precision not null default 0.0,
  avg_word_length double precision not null default 0.0,
  unique_word_count int not null default 0,
  ttr double precision not null default 0.0,
  root_ttr double precision not null default 0.0,
  hapax_ratio double precision not null default 0.0,
  mtld double precision not null default 0.0,
  repeated_unigram_ratio double precision not null default 0.0,
  repeated_bigram_ratio double precision not null default 0.0,
  repeated_trigram_ratio double precision not null default 0.0,
  top_token_share double precision not null default 0.0,
  top_bigram_share double precision not null default 0.0,
  top_trigram_share double precision not null default 0.0,
  quoted_text_ratio double precision not null default 0.0,
  long_word_ratio double precision not null default 0.0,
  comma_density_per_1k_words double precision not null default 0.0,
  semicolon_density_per_1k_words double precision not null default 0.0,
  colon_density_per_1k_words double precision not null default 0.0,
  quote_density_per_1k_words double precision not null default 0.0,
  exclamation_density_per_1k_words double precision not null default 0.0,
  question_density_per_1k_words double precision not null default 0.0,
  metrics_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create unique index if not exists uq_article_text_metrics_snapshot_raw_document
  on article_text_metrics(snapshot_id, raw_document_id, metric_version);

create index if not exists idx_article_text_metrics_snapshot_source
  on article_text_metrics(snapshot_id, source_key, published_at desc);

create table if not exists article_embeddings (
  id uuid primary key,
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  embedding_version text not null,
  provider text not null default '',
  model text not null default '',
  embedding_dimensions int not null default 0,
  token_count int not null default 0,
  chunk_count int not null default 1,
  was_chunked boolean not null default false,
  content_sha256 text not null default '',
  embedding real[] null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create unique index if not exists uq_article_embeddings_snapshot_doc_version
  on article_embeddings(snapshot_id, raw_document_id, embedding_version);

create index if not exists idx_article_embeddings_snapshot_source
  on article_embeddings(snapshot_id, source_key, published_at desc);

create table if not exists article_embedding_chunks (
  id uuid primary key,
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  embedding_version text not null,
  chunk_index int not null,
  token_count int not null default 0,
  char_count int not null default 0,
  paragraph_start int not null default 0,
  paragraph_end int not null default 0,
  was_paragraph_split boolean not null default false,
  content_sha256 text not null default '',
  chunk_text_path text not null default '',
  embedding real[] null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create unique index if not exists uq_article_embedding_chunks_snapshot_doc_chunk
  on article_embedding_chunks(snapshot_id, raw_document_id, embedding_version, chunk_index);

create table if not exists topic_runs (
  id uuid primary key,
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  snapshot_key text not null,
  embedding_version text not null,
  topic_version text not null,
  config_json jsonb not null default '{}'::jsonb,
  sample_size int not null default 0,
  created_at timestamptz not null default now(),
  completed_at timestamptz null
);

create unique index if not exists uq_topic_runs_snapshot_version
  on topic_runs(snapshot_id, embedding_version, topic_version);

create table if not exists topic_clusters (
  id uuid primary key,
  topic_run_id uuid not null references topic_runs(id) on delete cascade,
  cluster_id int not null,
  document_count int not null default 0,
  label text not null default '',
  terms_json jsonb not null default '[]'::jsonb,
  representative_urls_json jsonb not null default '[]'::jsonb,
  is_political boolean null,
  notes text not null default '',
  created_at timestamptz not null default now()
);

create unique index if not exists uq_topic_clusters_run_cluster
  on topic_clusters(topic_run_id, cluster_id);

create table if not exists article_topics (
  id uuid primary key,
  topic_run_id uuid not null references topic_runs(id) on delete cascade,
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  cluster_id int null,
  cluster_probability double precision not null default 0.0,
  is_outlier boolean not null default false,
  assigned_at timestamptz not null default now()
);

create unique index if not exists uq_article_topics_run_doc
  on article_topics(topic_run_id, raw_document_id);

create index if not exists idx_article_topics_snapshot_cluster
  on article_topics(snapshot_id, cluster_id, source_key, published_at desc);

create table if not exists article_subset_labels (
  id uuid primary key,
  snapshot_id uuid not null references analysis_snapshots(id) on delete cascade,
  snapshot_key text not null,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  selection_version text not null,
  political_subset_label boolean not null default false,
  selection_reason text not null default '',
  cluster_id int null,
  cluster_probability double precision null,
  rescue_rule_hits_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create unique index if not exists uq_article_subset_labels_snapshot_doc_version
  on article_subset_labels(snapshot_id, raw_document_id, selection_version);

create index if not exists idx_article_subset_labels_snapshot_label
  on article_subset_labels(snapshot_id, political_subset_label, source_key, published_at desc);
