# KozTudat

Automated Hungarian news media collection, cleaning, stylometric and LLM rhetorical analysis, topic modeling, claim-centric knowledge graph construction, and cross-article entity resolution.

This repository provides a clean, modular, `uv`-managed reimplementation of the complete processing pipeline described in the MSc thesis *"Strukturálatlan adatokra épülő tudásgráf kialakítása magyar hírmédia cikkeiből"* (Kovács Hunor György). Each package is runnable standalone out of the box using bundled authentic Hungarian sample data, and also supports `--live` execution against real RSS feeds and OpenAI APIs.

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
