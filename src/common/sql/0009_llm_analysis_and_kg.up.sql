create table if not exists article_llm_analysis_results (
  id uuid primary key,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  normalized_article_id uuid null references normalized_articles(id) on delete set null,
  source_id uuid not null references sources(id),
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  analysis_key text not null check (
    analysis_key in (
      'subjectivity',
      'headline_sensationalism',
      'body_sensationalism',
      'arousal',
      'abstraction_level',
      'personalization',
      'anti_elitism',
      'enemy_construction',
      'positive_tone',
      'negative_tone'
    )
  ),
  label_code text not null check (label_code in ('1', '2', '3', '4', '5', 'X')),
  ordinal_value smallint null check (ordinal_value between 1 and 5),
  emitted_label_code text not null default '' check (
    emitted_label_code = '' or emitted_label_code in ('1', '2', '3', '4', '5', 'X')
  ),
  selected_from_top_logprobs boolean not null default false,
  selected_logprob double precision null,
  input_text_sha256 text not null default '',
  provider text not null default '',
  model text not null default '',
  analysis_version text not null,
  prompt_version text not null,
  top_candidates_json jsonb not null default '[]'::jsonb,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  check (
    (label_code = 'X' and ordinal_value is null)
    or (
      label_code in ('1', '2', '3', '4', '5')
      and ordinal_value is not null
      and label_code = ordinal_value::text
    )
  )
);

create unique index if not exists uq_article_llm_analysis_results_doc_key_version
  on article_llm_analysis_results(raw_document_id, analysis_key, analysis_version);

create index if not exists idx_article_llm_analysis_results_source_key
  on article_llm_analysis_results(source_key, analysis_key, published_at desc);

create index if not exists idx_article_llm_analysis_results_label
  on article_llm_analysis_results(analysis_key, label_code, published_at desc);

create table if not exists kg_extraction_runs (
  id uuid primary key,
  raw_document_id uuid not null references raw_documents(id) on delete cascade,
  normalized_article_id uuid null references normalized_articles(id) on delete set null,
  source_id uuid not null references sources(id),
  source_key text not null,
  canonical_url text not null,
  published_at timestamptz null,
  input_language text not null default 'hu',
  input_text_sha256 text not null default '',
  extractor_version text not null,
  prompt_version text not null,
  provider text not null default '',
  model text not null default '',
  max_nodes int not null default 30,
  max_claims int not null default 10,
  max_relations int not null default 15,
  warnings_json jsonb not null default '[]'::jsonb,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (raw_document_id, extractor_version)
);

create index if not exists idx_kg_extraction_runs_source
  on kg_extraction_runs(source_key, published_at desc);

create table if not exists extracted_nodes (
  id uuid primary key,
  kg_extraction_run_id uuid not null references kg_extraction_runs(id) on delete cascade,
  node_local_id text not null,
  node_type text not null check (
    node_type in ('PERSON', 'ORGANIZATION', 'LOCATION', 'EVENT', 'ARTIFACT')
  ),
  node_subtype text not null default '',
  canonical_name text not null,
  normalized_name text not null default '',
  accent_folded_name text not null default '',
  aliases_json jsonb not null default '[]'::jsonb,
  resolution_method text not null default '',
  resolution_confidence double precision null,
  confidence_llm double precision null,
  confidence_verify double precision null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (kg_extraction_run_id, node_local_id),
  unique (id, kg_extraction_run_id),
  check (canonical_name <> ''),
  check (
    resolution_confidence is null
    or (resolution_confidence >= 0.0 and resolution_confidence <= 1.0)
  ),
  check (
    confidence_llm is null
    or (confidence_llm >= 0.0 and confidence_llm <= 1.0)
  ),
  check (
    confidence_verify is null
    or (confidence_verify >= 0.0 and confidence_verify <= 1.0)
  )
);

create index if not exists idx_extracted_nodes_run_type_name
  on extracted_nodes(kg_extraction_run_id, node_type, node_subtype, canonical_name);

create index if not exists idx_extracted_nodes_name
  on extracted_nodes(normalized_name, accent_folded_name);

create table if not exists extracted_node_mentions (
  id uuid primary key,
  kg_extraction_run_id uuid not null references kg_extraction_runs(id) on delete cascade,
  extracted_node_id uuid not null,
  mention_index int not null default 0,
  surface_text text not null,
  start_char int not null,
  end_char int not null,
  mention_type text not null default '',
  sentence_index int null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (kg_extraction_run_id, extracted_node_id, mention_index),
  foreign key (extracted_node_id, kg_extraction_run_id)
    references extracted_nodes(id, kg_extraction_run_id)
    on delete cascade,
  check (surface_text <> ''),
  check (start_char >= 0),
  check (end_char > start_char)
);

create index if not exists idx_extracted_node_mentions_offsets
  on extracted_node_mentions(kg_extraction_run_id, start_char, end_char);

create table if not exists extracted_claims (
  id uuid primary key,
  kg_extraction_run_id uuid not null references kg_extraction_runs(id) on delete cascade,
  claim_local_id text not null,
  claim_text text not null,
  attribution_text text not null default '',
  speaker_node_id uuid null,
  confidence_llm double precision null,
  confidence_verify double precision null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (kg_extraction_run_id, claim_local_id),
  unique (id, kg_extraction_run_id),
  foreign key (speaker_node_id, kg_extraction_run_id)
    references extracted_nodes(id, kg_extraction_run_id),
  check (claim_text <> ''),
  check (
    confidence_llm is null
    or (confidence_llm >= 0.0 and confidence_llm <= 1.0)
  ),
  check (
    confidence_verify is null
    or (confidence_verify >= 0.0 and confidence_verify <= 1.0)
  )
);

create index if not exists idx_extracted_claims_run
  on extracted_claims(kg_extraction_run_id, created_at);

create table if not exists extracted_claim_evidence (
  id uuid primary key,
  kg_extraction_run_id uuid not null references kg_extraction_runs(id) on delete cascade,
  extracted_claim_id uuid not null,
  evidence_index int not null default 0,
  start_char int not null,
  end_char int not null,
  evidence_text text not null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (kg_extraction_run_id, extracted_claim_id, evidence_index),
  foreign key (extracted_claim_id, kg_extraction_run_id)
    references extracted_claims(id, kg_extraction_run_id)
    on delete cascade,
  check (evidence_text <> ''),
  check (start_char >= 0),
  check (end_char > start_char)
);

create index if not exists idx_extracted_claim_evidence_offsets
  on extracted_claim_evidence(kg_extraction_run_id, start_char, end_char);

create table if not exists extracted_relations (
  id uuid primary key,
  kg_extraction_run_id uuid not null references kg_extraction_runs(id) on delete cascade,
  relation_local_id text not null,
  claim_id uuid null,
  subject_node_id uuid not null,
  predicate_code text not null check (
    predicate_code in (
      'ANNOUNCES',
      'PROPOSES',
      'APPROVES',
      'REJECTS',
      'SUPPORTS',
      'OPPOSES',
      'CRITICIZES',
      'ACCUSES',
      'CALLS_FOR',
      'INVESTIGATES',
      'APPOINTS',
      'RESIGNS_FROM',
      'LEADS',
      'MEMBER_OF',
      'WORKS_FOR',
      'OWNS',
      'FUNDS',
      'COOPERATES_WITH',
      'MEETS_WITH',
      'VOTES_FOR',
      'VOTES_AGAINST',
      'PARTICIPATES_IN',
      'OCCURS_AT',
      'OCCURS_ON',
      'OTHER'
    )
  ),
  predicate_text text not null default '',
  object_node_id uuid null,
  object_literal text not null default '',
  object_literal_type text not null default '',
  relation_note text not null default '',
  confidence_llm double precision null,
  confidence_verify double precision null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (kg_extraction_run_id, relation_local_id),
  unique (id, kg_extraction_run_id),
  foreign key (claim_id, kg_extraction_run_id)
    references extracted_claims(id, kg_extraction_run_id),
  foreign key (subject_node_id, kg_extraction_run_id)
    references extracted_nodes(id, kg_extraction_run_id),
  foreign key (object_node_id, kg_extraction_run_id)
    references extracted_nodes(id, kg_extraction_run_id),
  check (
    (predicate_code = 'OTHER' and predicate_text <> '')
    or (predicate_code <> 'OTHER' and predicate_text = '')
  ),
  check (
    (object_node_id is not null and object_literal = '')
    or (object_node_id is null and object_literal <> '')
  ),
  check (
    claim_id is not null or relation_note <> ''
  ),
  check (
    confidence_llm is null
    or (confidence_llm >= 0.0 and confidence_llm <= 1.0)
  ),
  check (
    confidence_verify is null
    or (confidence_verify >= 0.0 and confidence_verify <= 1.0)
  )
);

create index if not exists idx_extracted_relations_run_predicate
  on extracted_relations(kg_extraction_run_id, predicate_code, created_at);

create index if not exists idx_extracted_relations_run_subject
  on extracted_relations(kg_extraction_run_id, subject_node_id, created_at);

create index if not exists idx_extracted_relations_run_object
  on extracted_relations(kg_extraction_run_id, object_node_id, created_at);

create table if not exists extracted_relation_evidence (
  id uuid primary key,
  kg_extraction_run_id uuid not null references kg_extraction_runs(id) on delete cascade,
  extracted_relation_id uuid not null,
  evidence_index int not null default 0,
  start_char int not null,
  end_char int not null,
  evidence_text text not null,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (kg_extraction_run_id, extracted_relation_id, evidence_index),
  foreign key (extracted_relation_id, kg_extraction_run_id)
    references extracted_relations(id, kg_extraction_run_id)
    on delete cascade,
  check (evidence_text <> ''),
  check (start_char >= 0),
  check (end_char > start_char)
);

create index if not exists idx_extracted_relation_evidence_offsets
  on extracted_relation_evidence(kg_extraction_run_id, start_char, end_char);
