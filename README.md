# KozTudat

Automated Hungarian news media collection, cleaning, stylometric and LLM rhetorical analysis, topic modeling, claim-centric knowledge graph construction, and cross-article entity resolution.

This repository provides a clean, modular, `uv`-managed reimplementation of the complete processing pipeline described in the MSc thesis *"Strukturálatlan adatokra épülő tudásgráf kialakítása magyar hírmédia cikkeiből"* (Kovács Hunor György). Each package is runnable standalone out of the box using bundled authentic Hungarian sample data, and also supports `--live` execution against real RSS feeds and OpenAI APIs.

---

## Pipeline Architecture & Thesis Mapping

| Package | Thesis Chapter | Responsibilities |
|---|---|---|
| `src/scraping/` | Ch. 3.1 | Source config loader (`143` configured sources across RSS, Atom, PublicAPI, XML, and listing scrapers), RSS/Atom parsing with malformed XML sanitization, listing-page HTML/JSON link extraction, sitemap/archive historical backfill discovery (`since 2024-02-10`), and gzip raw HTML storage. |
| `src/ingestion/` | Ch. 3.2 | HTML extraction (`ArticleHtmlExtractor`: JSON-LD, OpenGraph/meta tags, portal-specific body selectors, `trafilatura` recovery, Hungarian date parsing, canonical domain `site_name`), text normalization (`ArticleTextNormalizer`), and quality gate (`ArticleQualityGate` excluding galleries, liveblogs, legal/archive/tag pages, and short extractions). |
| `src/deterministic/` | Ch. 3.4 & 4.1 | High-recall political keyword filter (`201` keywords across `9` thematic groups), stratified balanced political sampler (per-keyword floor + sqrt-weighted source/month/group targets), and `28` deterministic stylometric metrics (TTR, root TTR, bidirectional MTLD, n-gram repetition, punctuation densities) with HuSpaCy (`hu_core_news_md`) + regex fallback. |
| `src/topic_modeling/` | Ch. 3.3 & 3.5 | Field token budgeting (`tiktoken`), OpenAI `text-embedding-3-small` (`1536D`) batch/direct client, PCA cut-point benchmarking, `IncrementalPCA` + L2 normalization, analytical UMAP (`10D` cosine), HDBSCAN (`leaf` mode), `c-TF-IDF` keyword extraction, and political cluster overlap detection. |
| `src/llm_analysis/` | Ch. 4.2 | Portal-name anonymization (`<websites_name>`), prompt caching shared-prefix builder for `10` rhetorical dimensions, OpenAI `v1/chat/completions` (`temperature=0`, `top_p=1`, `logprobs=True`, `top_logprobs=5`) discrete `{1..5, X}` logprob argmax decoding, per-source aggregation, and prompt-cache cost savings accounting. |
| `src/knowledge_graph/` | Ch. 5.1 – 5.5 | Key-figure/party article scoring & quota selection (`6` politicians + `6` parties), OpenAI `v1/responses` claim-centric KG extractor (`PERSON`, `ORGANIZATION`, `LOCATION`, `EVENT`, `ARTIFACT`, `CLAIM`, `DOCUMENT`, `LITERAL`, `23` closed predicates + `OTHER`), conservative V2 graph cleaner, multi-article aggregation (weighted degree, largest connected component), and Neo4j Cypher exporter (`neo4j_import.cypher`). |
| `src/entity_resolution/` | Ch. 5.6 – 5.7 | Cross-article canonical entity resolution (NFKD folding, curated alias rules keeping `Fidesz` distinct from `Fidesz-KDNP`, article-local surname/initial expansion, document-scoped roles, character-span verification, `e_<sha256[:16]>` IDs) and 5-signal candidate ranking (`SequenceMatcher`, char n-gram TF-IDF, symmetric Okapi BM25, neighbor/source co-occurrence, alias/context rules) fused with Reciprocal Rank Fusion (`k=60`) and dynamic `P50 -> P05` vs fixed `0.70` thresholding. |
| `src/common/` | Reference & Shared | Shared Pydantic models, URL/text canonicalization, JSON/JSONL file storage, and reference PostgreSQL migrations (`src/common/sql/*.up.sql`). |

---

## Setup (`uv`)

```bash
uv sync
```

Optional environment setup for `--live` API modes:

```bash
cp .env.example .env
# Set OPENAI_API_KEY inside .env
```

Optional HuSpaCy Hungarian NLP model (if not installed, `deterministic` automatically uses its built-in regex tokenizer fallback):

```bash
uv pip install https://huggingface.co/huspacy/hu_core_news_md/resolve/main/hu_core_news_md-any-py3-none-any.whl
```

---

## Running the Pipeline

Run the entire 7-stage pipeline end-to-end on the bundled sample data:

```bash
uv run python -m pipeline
```

Run any individual stage standalone:

```bash
uv run python -m scraping
uv run python -m ingestion
uv run python -m deterministic
uv run python -m topic_modeling
uv run python -m llm_analysis
uv run python -m knowledge_graph
uv run python -m entity_resolution
```

Outputs are written under `outputs/<stage>/` (including `outputs/knowledge_graph/neo4j_import.cypher` and `outputs/pipeline_summary.json`).

To run live network/OpenAI steps where supported (`scraping`, `topic_modeling`, `llm_analysis`, `knowledge_graph`):

```bash
uv run python -m llm_analysis --live
```
