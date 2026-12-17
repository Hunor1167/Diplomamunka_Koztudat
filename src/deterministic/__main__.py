"""CLI demonstration for political subset filtering, balanced sampling, and deterministic text metrics."""

import argparse
from pathlib import Path
from typing import Dict, List, Tuple

from common.constants import StorageDefaults
from common.models import ArticleDocument, StageRunSummary
from common.storage import JsonFileStore
from deterministic.balanced_sampler import BalancedPoliticalSampler
from deterministic.models import ArticleTextMetrics
from deterministic.political_filter import PoliticalKeywordFilter
from deterministic.text_metrics import DeterministicTextMetricsEngine


def run_deterministic_demo(output_dir: Path, target_sample_size: int = 15) -> StageRunSummary:
    """
    Run political keyword filtering, balanced sampling, and stylometric metrics on bundled articles.

    Arguments
    ---------
    output_dir: Path
        Directory where deterministic stage artifacts are saved.
    target_sample_size: int
        Balanced sample target size applied to positive political matches.

    Returns
    -------
        StageRunSummary with filter, balanced sampling, and stylometric metrics counts.
    """
    pkg_dir = Path(__file__).resolve().parent
    store = JsonFileStore()
    raw_rows = store.read_json(pkg_dir / "sample_data" / "articles_sample.json")
    articles = [ArticleDocument.model_validate(row) for row in raw_rows]
    article_map: Dict[str, ArticleDocument] = {a.raw_document_id: a for a in articles}

    political_filter = PoliticalKeywordFilter()
    match_results = political_filter.filter_corpus(articles, include_body=False)
    political_matches = [m for m in match_results if m.political_subset_label]

    sampler = BalancedPoliticalSampler(target_size=target_sample_size, keyword_floor=2)
    candidates = sampler.build_candidates(match_results)
    sample_report = sampler.sample(candidates, target_size=target_sample_size, keyword_floor=2)

    metrics_engine = DeterministicTextMetricsEngine()
    metrics_rows: List[Dict[str, object]] = []
    portal_inputs: List[Tuple[str, ArticleTextMetrics]] = []
    for doc_id in sample_report.selected_document_ids:
        article = article_map[doc_id]
        metrics = metrics_engine.compute_metrics(article.analysis_text)
        portal_inputs.append((article.source_key, metrics))
        metrics_rows.append(
            {
                "raw_document_id": doc_id,
                "source_key": article.source_key,
                "title": article.title,
                "metrics": metrics.model_dump(),
            }
        )

    portal_summaries = metrics_engine.summarize_by_portal(portal_inputs)

    filter_path = store.write_json(
        output_dir / "political_filter_results.json",
        [m.model_dump() for m in match_results],
    )
    sample_path = store.write_json(output_dir / "balanced_sample_report.json", sample_report.model_dump())
    metrics_path = store.write_json(
        output_dir / "text_metrics_report.json",
        {
            "portal_summaries": [p.model_dump() for p in portal_summaries],
            "articles": metrics_rows,
        },
    )

    return StageRunSummary(
        stage="deterministic",
        status="ok",
        metrics={
            "total_input_articles": len(articles),
            "political_matched_count": len(political_matches),
            "balanced_sample_selected": sample_report.selected_size,
            "active_political_keywords": sample_report.active_keyword_count,
            "portals_summarized": len(portal_summaries),
            "tokenizer_backend": metrics_rows[0]["metrics"]["tokenizer_backend"] if metrics_rows else "none",
        },
        output_paths={
            "political_filter_json": str(filter_path),
            "balanced_sample_json": str(sample_path),
            "text_metrics_json": str(metrics_path),
        },
    )


def main() -> None:
    """Parse CLI arguments and run the deterministic stage demonstration."""
    parser = argparse.ArgumentParser(description="Run KozTudat deterministic filtering and metrics demo.")
    parser.add_argument("--output-dir", default=f"{StorageDefaults.DefaultOutputRoot}/deterministic")
    parser.add_argument("--target-sample-size", type=int, default=15)
    args = parser.parse_args()

    summary = run_deterministic_demo(Path(args.output_dir), target_sample_size=args.target_sample_size)
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
