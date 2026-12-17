"""Aggregation of 10-dimension LLM scores across articles, news sources, and caching costs."""

from collections import Counter, defaultdict
from typing import Dict, List, Optional

from llm_analysis.models import (
    AnalysisDimension,
    ArticleAnalysisSummary,
    DimensionAggregateStats,
    LlmAnalysisReport,
    ScoreLabel,
)
from llm_analysis.scorer import LlmArticleScorer


class LlmAnalysisAggregator:
    """
    Aggregate decoded 10-dimension LLM results into overall and per-source reports.

    Arguments
    ---------
    scorer: Optional[LlmArticleScorer]
        Scorer instance used for prompt-caching cost calculation.
    """

    def __init__(self, scorer: Optional[LlmArticleScorer] = None) -> None:
        self._scorer = scorer if scorer is not None else LlmArticleScorer()

    def _mean_1_to_5(self, counter: Counter[str]) -> Optional[float]:
        total = 0
        count = 0
        for label, freq in counter.items():
            if label in {"1", "2", "3", "4", "5"}:
                total += int(label) * freq
                count += freq

        return round(total / count, 4) if count > 0 else None

    def _build_stats(self, dimension: str, counter: Counter[str]) -> DimensionAggregateStats:
        total = sum(counter.values())
        x_count = counter.get(ScoreLabel.NOT_APPLICABLE.value, 0)

        return DimensionAggregateStats(
            dimension=dimension,
            counts=dict(sorted(counter.items())),
            mean_score_1_to_5=self._mean_1_to_5(counter),
            x_rate=round(x_count / total, 4) if total > 0 else 0.0,
        )

    def aggregate(self, summaries: List[ArticleAnalysisSummary]) -> LlmAnalysisReport:
        """
        Compute overall and per-portal score statistics and prompt caching cost totals.

        Arguments
        ---------
        summaries: List[ArticleAnalysisSummary]
            Completed or partial per-article LLM analysis summaries.

        Returns
        -------
            LlmAnalysisReport summarizing scores, X rates, overrides, and cost savings.
        """
        dims = [d.value for d in AnalysisDimension]
        overall: Dict[str, Counter[str]] = {dim: Counter() for dim in dims}
        by_source: Dict[str, Dict[str, Counter[str]]] = defaultdict(lambda: {dim: Counter() for dim in dims})

        completed_articles = 0
        logprob_overrides = 0
        prompt_tokens = 0
        cached_tokens = 0
        output_tokens = 0

        for summary in summaries:
            if all(dim in summary.analysis_results for dim in dims):
                completed_articles += 1

            for dim in dims:
                if (res := summary.analysis_results.get(dim)) is None:
                    continue
                label = res.selected_label.value
                overall[dim][label] += 1
                by_source[summary.source_key][dim][label] += 1
                if res.selected_from_top_logprobs:
                    logprob_overrides += 1

                usage = res.usage or {}
                prompt_tokens += int(usage.get("prompt_tokens", 0) or 0)
                output_tokens += int(usage.get("completion_tokens", 0) or 0)
                cached_tokens += int(((usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)) or 0)

        cost_summary = self._scorer.estimate_cost_summary(prompt_tokens, cached_tokens, output_tokens)

        return LlmAnalysisReport(
            article_count=len(summaries),
            completed_articles=completed_articles,
            logprob_overrides=logprob_overrides,
            cost_summary=cost_summary,
            overall={dim: self._build_stats(dim, overall[dim]) for dim in dims},
            by_source={
                src: {dim: self._build_stats(dim, src_map[dim]) for dim in dims}
                for src, src_map in sorted(by_source.items())
            },
        )
