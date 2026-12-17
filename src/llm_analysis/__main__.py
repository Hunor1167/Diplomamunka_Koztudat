"""CLI demonstration for portal redaction, logprob decoding, and 10-dimension LLM score aggregation."""

import argparse
from pathlib import Path
from typing import Any, Dict, List

from common.constants import StorageDefaults
from common.models import StageRunSummary
from common.storage import JsonFileStore
from llm_analysis.aggregator import LlmAnalysisAggregator
from llm_analysis.models import AnalysisDimension, ArticleAnalysisSummary, DimensionScoreResult
from llm_analysis.redactor import PortalNameRedactor
from llm_analysis.scorer import LlmArticleScorer


def run_llm_analysis_demo(output_dir: Path, live: bool = False) -> StageRunSummary:
    """
    Demonstrate portal anonymization, logprob label decoding, and caching aggregation on sample data.

    Arguments
    ---------
    output_dir: Path
        Directory where LLM analysis output summaries are written.
    live: bool
        When True, score the bundled articles live against OpenAI using OPENAI_API_KEY.

    Returns
    -------
        StageRunSummary with article counts, redactions, logprob overrides, and caching savings.
    """
    pkg_dir = Path(__file__).resolve().parent
    sample_dir = pkg_dir / "sample_data"
    store = JsonFileStore()

    selected_articles: List[Dict[str, Any]] = store.read_json(sample_dir / "selected_articles.json")
    redactor = PortalNameRedactor()
    scorer = LlmArticleScorer()
    aggregator = LlmAnalysisAggregator(scorer=scorer)

    summaries: List[ArticleAnalysisSummary] = []
    total_redactions = 0

    for article in selected_articles:
        doc_id = str(article["raw_document_id"])
        redacted_title, title_hits = redactor.redact(str(article.get("title", "")))
        redacted_body, body_hits = redactor.redact(
            str(article.get("analysis_text") or article.get("body_text") or "")
        )
        total_redactions += title_hits + body_hits

        if live:
            results: Dict[str, DimensionScoreResult] = scorer.score_article_live(redacted_title, redacted_body)
        else:
            results = {}
            for dim in AnalysisDimension:
                raw_path = sample_dir / "responses" / doc_id / f"{dim.value}.raw.json"
                if raw_path.exists():
                    results[dim.value] = scorer.decode_response(dim, store.read_json(raw_path))

        summaries.append(
            ArticleAnalysisSummary(
                raw_document_id=doc_id,
                source_key=str(article.get("source_key", "")),
                canonical_url=str(article.get("canonical_url", "")),
                redacted_title=redacted_title,
                analysis_results=results,
            )
        )

    report = aggregator.aggregate(summaries)
    articles_path = store.write_json(
        output_dir / "article_analysis_summaries.json",
        [s.model_dump() for s in summaries],
    )
    report_path = store.write_json(output_dir / "llm_analysis_report.json", report.model_dump())

    return StageRunSummary(
        stage="llm_analysis",
        status="ok",
        metrics={
            "article_count": report.article_count,
            "completed_articles": report.completed_articles,
            "portal_redactions_applied": total_redactions,
            "logprob_overrides": report.logprob_overrides,
            "prompt_tokens": report.cost_summary.prompt_tokens,
            "cached_prompt_tokens": report.cost_summary.cached_prompt_tokens,
            "cache_savings_pct": report.cost_summary.cache_savings_pct,
        },
        output_paths={
            "articles_json": str(articles_path),
            "report_json": str(report_path),
        },
    )


def main() -> None:
    """Parse CLI arguments and run the LLM media analysis demonstration."""
    parser = argparse.ArgumentParser(description="Run KozTudat 10-dimension LLM analysis demo.")
    parser.add_argument("--output-dir", default=f"{StorageDefaults.DefaultOutputRoot}/llm_analysis")
    parser.add_argument("--live", action="store_true", help="Call live OpenAI API using OPENAI_API_KEY.")
    args = parser.parse_args()

    summary = run_llm_analysis_demo(Path(args.output_dir), live=args.live)
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
