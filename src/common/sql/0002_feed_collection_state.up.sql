alter table source_checkpoints
  add column if not exists last_success_at timestamptz null;

alter table source_checkpoints
  add column if not exists last_seen_entry_uid text null;

create table if not exists collected_feed_items (
  id uuid primary key,
  source_id uuid not null references sources(id),
  source_key text not null,
  entry_uid text not null,
  canonical_url text not null,
  canonical_url_hash text not null,
  guid text not null,
  title text not null,
  published_at timestamptz null,
  description text not null,
  content_html text not null,
  first_seen_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now()
);

create unique index if not exists uq_collected_feed_items_source_key_entry_uid
  on collected_feed_items(source_key, entry_uid);

create unique index if not exists uq_collected_feed_items_canonical_url_hash
  on collected_feed_items(canonical_url_hash);

create index if not exists idx_collected_feed_items_source_published
  on collected_feed_items(source_key, published_at desc);

create table if not exists source_feed_health (
  source_id uuid primary key references sources(id),
  source_key text not null,
  last_poll_at timestamptz null,
  last_success_at timestamptz null,
  last_http_status int null,
  consecutive_failures int not null default 0,
  last_error text null,
  last_item_count int not null default 0,
  last_new_item_count int not null default 0,
  last_duplicate_item_count int not null default 0,
  updated_at timestamptz not null default now()
);

create index if not exists idx_source_feed_health_consecutive_failures
  on source_feed_health(consecutive_failures desc);

create index if not exists idx_source_feed_health_last_poll
  on source_feed_health(last_poll_at desc);

create table if not exists source_poll_history (
  id bigserial primary key,
  source_id uuid not null references sources(id),
  source_key text not null,
  polled_at timestamptz not null default now(),
  http_status int not null,
  success boolean not null,
  error text null,
  item_count int not null,
  new_item_count int not null,
  duplicate_item_count int not null
);

create index if not exists idx_source_poll_history_source_polled
  on source_poll_history(source_id, polled_at desc);

create index if not exists idx_source_poll_history_success
  on source_poll_history(success, polled_at desc);
