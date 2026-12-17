"""CLI demonstration for KG article selection, V2 cleaning, multi-article aggregation, and Neo4j export."""

import argparse
from pathlib import Path
from typing import Any, Dict, List, Tuple

from common.constants import StorageDefaults
from common.models import ArticleDocument, StageRunSummary
from common.storage import JsonFileStore
from knowledge_graph.aggregator import KnowledgeGraphAggregator
from knowledge_graph.cleaner_v2 import ConservativeGraphCleaner
from knowledge_graph.extractor import KgLlmExtractor
from knowledge_graph.neo4j_exporter import Neo4jCypherExporter
from knowledge_graph.selector import KgArticleSelector


def run_knowledge_graph_demo(
    output_dir: Path,
    selection_limit: int = 12,
    live: bool = False,
) -> StageRunSummary:
    """
    Execute KG target selection, V2 normalization, multi-article aggregation, and Neo4j Cypher export.

    Arguments
    ---------
    output_dir: Path
        Directory where cleaned graphs, unified JSON, aggregate report, and Cypher are written.
    selection_limit: int
        Maximum subset size selected by KgArticleSelector.
    live: bool
        When True, re-extract graphs live via OpenAI Responses API using OPENAI_API_KEY.

    Returns
    -------
        StageRunSummary with selection, cleaning, component, and Neo4j export counts.
    """
    pkg_dir = Path(__file__).resolve().parent
    sample_dir = pkg_dir / "sample_data"
    store = JsonFileStore()

    raw_articles: List[Dict[str, Any]] = store.read_json(sample_dir / "selected_articles.json")
    article_docs = [
        ArticleDocument(
            raw_document_id=str(row["raw_document_id"]),
            source_key=str(row.get("source_key", "")),
            canonical_url=str(row.get("canonical_url", "")),
            published_at=str(row.get("published_at", "")),
            title=str(row.get("title", "")),
            analysis_text=str(row.get("analysis_text", "")),
        )
        for row in raw_articles
    ]
    meta_by_id: Dict[str, Dict[str, Any]] = {str(r["raw_document_id"]): r for r in raw_articles}

    selector = KgArticleSelector()
    selected_rows, per_target_counts = selector.select_subset(
        article_docs, limit=min(selection_limit, len(article_docs)), min_per_target=2
    )

    extractor = KgLlmExtractor()
    cleaner = ConservativeGraphCleaner()
    cleaned_pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    nodes_renamed = 0
    nodes_collapsed = 0
    relations_deduped = 0

    for row in selected_rows:
        doc_id = row.raw_document_id
        if live:
            parsed_model, _ = extractor.extract_live(row.title, row.analysis_text)
            if parsed_model is None:
                continue
            original_graph = parsed_model.model_dump()
        else:
            original_graph = store.read_json(sample_dir / "original" / doc_id / "kg_parsed.json")

        cleaned_graph, stats = cleaner.clean_article_graph(original_graph)
        nodes_renamed += stats["nodes_renamed"]
        nodes_collapsed += stats["nodes_collapsed"]
        relations_deduped += stats["relations_deduped"]
        store.write_json(output_dir / "v2_cleaned" / doc_id / "kg_parsed.json", cleaned_graph)
        cleaned_pairs.append((meta_by_id[doc_id], cleaned_graph))

    aggregator = KnowledgeGraphAggregator()
    unified_graph, agg_report = aggregator.build_unified_graph(cleaned_pairs)

    exporter = Neo4jCypherExporter()
    cypher_script = exporter.export_cypher(unified_graph)

    unified_path = store.write_json(output_dir / "graph_data.json", unified_graph.model_dump())
    report_path = store.write_json(
        output_dir / "kg_aggregate_report.json",
        {
            "per_target_selection_counts": per_target_counts,
            "v2_cleaning": {
                "nodes_renamed": nodes_renamed,
                "nodes_collapsed": nodes_collapsed,
                "relations_deduped": relations_deduped,
            },
            "aggregate": agg_report.model_dump(),
        },
    )
    cypher_path = output_dir / "neo4j_import.cypher"
    cypher_path.parent.mkdir(parents=True, exist_ok=True)
    cypher_path.write_text(cypher_script, encoding="utf-8")

    return StageRunSummary(
        stage="knowledge_graph",
        status="ok",
        metrics={
            "selected_articles": len(selected_rows),
            "v2_nodes_renamed": nodes_renamed,
            "v2_nodes_collapsed": nodes_collapsed,
            "v2_relations_deduped": relations_deduped,
            "total_claims": agg_report.total_claims,
            "total_relations": agg_report.total_relations,
            "connected_entities": agg_report.connected_entity_count,
            "largest_connected_component": agg_report.largest_connected_component_size,
            "unified_graph_edges": len(unified_graph.edges),
        },
        output_paths={
            "unified_graph_json": str(unified_path),
            "aggregate_report_json": str(report_path),
            "neo4j_cypher": str(cypher_path),
        },
    )


def main() -> None:
    """Parse CLI arguments and run the knowledge graph stage demonstration."""
    parser = argparse.ArgumentParser(description="Run KozTudat knowledge graph stage demo.")
    parser.add_argument("--output-dir", default=f"{StorageDefaults.DefaultOutputRoot}/knowledge_graph")
    parser.add_argument("--selection-limit", type=int, default=12)
    parser.add_argument("--live", action="store_true", help="Run live OpenAI Responses KG extraction.")
    args = parser.parse_args()

    summary = run_knowledge_graph_demo(
        Path(args.output_dir),
        selection_limit=args.selection_limit,
        live=args.live,
    )
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
