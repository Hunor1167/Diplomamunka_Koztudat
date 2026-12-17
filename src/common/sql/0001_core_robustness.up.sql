create table if not exists sources (
  id uuid primary key,
  source_key text not null unique,
  source_type text not null,
  enabled boolean not null default true,
  poll_interval_sec int not null,
  config_json jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists source_checkpoints (
  source_id uuid primary key references sources(id),
  last_success_cursor text null,
  last_success_published_at timestamptz null,
  last_polled_at timestamptz null,
  lookback_sec int not null default 21600,
  updated_at timestamptz not null default now()
);

create table if not exists worker_instances (
  id uuid primary key,
  worker_type text not null,
  host text not null,
  process_id int null,
  started_at timestamptz not null default now(),
  last_heartbeat_at timestamptz not null default now(),
  status text not null default 'running'
);

create table if not exists source_leases (
  source_id uuid primary key references sources(id),
  lease_owner_worker_id uuid not null references worker_instances(id),
  lease_token uuid not null,
  lease_expires_at timestamptz not null,
  updated_at timestamptz not null default now()
);

create index if not exists idx_source_leases_expires_at
  on source_leases(lease_expires_at);

create table if not exists jobs (
  id uuid primary key,
  job_type text not null,
  source_id uuid null references sources(id),
  parent_job_id uuid null references jobs(id),
  dedupe_key text not null unique,
  payload_json jsonb not null,
  status text not null,
  attempt_count int not null default 0,
  max_attempts int not null default 8,
  not_before_at timestamptz not null default now(),
  lease_owner_worker_id uuid null references worker_instances(id),
  lease_expires_at timestamptz null,
  last_error text null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_jobs_status_not_before
  on jobs(status, not_before_at);

create index if not exists idx_jobs_source_status
  on jobs(source_id, status);

create table if not exists job_attempts (
  id bigserial primary key,
  job_id uuid not null references jobs(id),
  worker_id uuid not null references worker_instances(id),
  attempt_no int not null,
  started_at timestamptz not null default now(),
  finished_at timestamptz null,
  result_status text not null,
  error_message text null
);

create index if not exists idx_job_attempts_job
  on job_attempts(job_id, attempt_no);

create table if not exists raw_documents (
  id uuid primary key,
  source_id uuid not null references sources(id),
  external_item_id text null,
  canonical_url text not null,
  published_at timestamptz null,
  fetched_at timestamptz not null default now(),
  content_hash text not null,
  payload_format text not null,
  payload_storage_path text not null,
  payload_compression text not null default 'gzip',
  payload_size_bytes bigint not null,
  payload_size_original_bytes bigint null,
  collect_job_id uuid not null references jobs(id),
  created_at timestamptz not null default now()
);

create unique index if not exists uq_raw_documents_source_canonical
  on raw_documents(source_id, canonical_url);

create unique index if not exists uq_raw_documents_source_external_id
  on raw_documents(source_id, external_item_id)
  where external_item_id is not null;

create index if not exists idx_raw_documents_source_published
  on raw_documents(source_id, published_at desc);

create index if not exists idx_raw_documents_content_hash
  on raw_documents(content_hash);

create table if not exists processing_commits (
  id uuid primary key,
  raw_document_id uuid not null references raw_documents(id),
  processor_version text not null,
  process_job_id uuid not null references jobs(id),
  committed_at timestamptz not null default now()
);

create unique index if not exists uq_processing_commits_doc_version
  on processing_commits(raw_document_id, processor_version);
