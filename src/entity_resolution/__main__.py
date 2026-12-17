"""CLI demonstration for canonical entity resolution and 5-signal RRF candidate ranking."""

import argparse
from pathlib import Path
from typing import Any, Dict, List

from common.constants import StorageDefaults
from common.models import StageRunSummary
from common.storage import JsonFileStore
from entity_resolution.canonical_resolver import CanonicalEntityResolver
from entity_resolution.ensemble_ranker import EntityResolutionEnsembleRanker


def run_entity_resolution_demo(output_dir: Path) -> StageRunSummary:
    """
    Execute canonical entity resolution (Ch. 5.6) and 5-signal RRF ranking (Ch. 5.7) on sample data.

    Arguments
    ---------
    output_dir: Path
        Directory where canonical resolution and ensemble ranking JSON reports are written.

    Returns
    -------
        StageRunSummary with group counts, alias bridges, RRF pool size, and threshold metrics.
    """
    pkg_dir = Path(__file__).resolve().parent
    sample_dir = pkg_dir / "sample_data"
    store = JsonFileStore()

    articles: List[Dict[str, Any]] = store.read_json(sample_dir / "selected_articles.json")
    graphs_by_doc: Dict[str, Dict[str, Any]] = {
        str(row["raw_document_id"]): store.read_json(
            sample_dir / "original" / str(row["raw_document_id"]) / "kg_parsed.json"
        )
        for row in articles
        if (sample_dir / "original" / str(row["raw_document_id"]) / "kg_parsed.json").exists()
    }

    resolver = CanonicalEntityResolver()
    canonical_report = resolver.resolve_corpus(articles, graphs_by_doc)

    ranker = EntityResolutionEnsembleRanker(resolver=resolver)
    ensemble_report = ranker.rank_candidates(articles, graphs_by_doc, top_n=25)

    canonical_path = store.write_json(
        output_dir / "canonical_resolution_report.json",
        canonical_report.model_dump(),
    )
    ensemble_path = store.write_json(
        output_dir / "ensemble_ranking_report.json",
        ensemble_report.model_dump(),
    )

    return StageRunSummary(
        stage="entity_resolution",
        status="ok",
        metrics={
            "articles": canonical_report.article_count,
            "occurrences": canonical_report.occurrence_count,
            "original_distinct_labels": canonical_report.original_distinct_labels,
            "canonical_groups": canonical_report.canonical_groups,
            "multi_variant_groups": canonical_report.multi_variant_groups,
            "every_occurrence_mapped_once": canonical_report.every_occurrence_mapped_once,
            "rrf_candidate_pool_size": ensemble_report.candidate_pool_size,
            "dynamic_threshold_retained": ensemble_report.thresholds.dynamic_retained_count,
            "fixed_070_retained": ensemble_report.thresholds.fixed_070_retained_count,
        },
        output_paths={
            "canonical_report_json": str(canonical_path),
            "ensemble_report_json": str(ensemble_path),
        },
    )


def main() -> None:
    """Parse CLI arguments and run the entity resolution demonstration."""
    parser = argparse.ArgumentParser(description="Run KozTudat entity resolution stage demo.")
    parser.add_argument("--output-dir", default=f"{StorageDefaults.DefaultOutputRoot}/entity_resolution")
    args = parser.parse_args()

    summary = run_entity_resolution_demo(Path(args.output_dir))
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
