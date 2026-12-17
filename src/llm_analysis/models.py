"""Models, enumerations, and pricing constants for 10-dimension LLM media analysis."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Dict, Final, List, Optional

from pydantic import BaseModel, Field


class AnalysisDimension(StrEnum):
    """Ten rhetorical and stylistic media analysis dimensions from Thesis Chapter 4.2."""

    SUBJECTIVITY = "subjectivity"
    HEADLINE_SENSATIONALISM = "headline_sensationalism"
    BODY_SENSATIONALISM = "body_sensationalism"
    AROUSAL = "arousal"
    ABSTRACTION_LEVEL = "abstraction_level"
    PERSONALIZATION = "personalization"
    ANTI_ELITISM = "anti_elitism"
    ENEMY_CONSTRUCTION = "enemy_construction"
    POSITIVE_TONE = "positive_tone"
    NEGATIVE_TONE = "negative_tone"


class ScoreLabel(StrEnum):
    """Allowed discrete output labels for each analysis call."""

    ONE = "1"
    TWO = "2"
    THREE = "3"
    FOUR = "4"
    FIVE = "5"
    NOT_APPLICABLE = "X"


@dataclass
class LlmAnalysisDefaults:
    """
    Model, sampling, and pricing constants for LLM article scoring.

    Arguments
    ---------
    ModelName: str
        Default OpenAI model used for production scoring.
    MaxCompletionTokens: int
        Token cap for single-label scoring calls.
    TopLogprobs: int
        Number of top candidate token logprobs inspected per call.
    InputPricePerMillionUsd: float
        Uncached input token price per million tokens.
    CachedInputPricePerMillionUsd: float
        Cached prompt prefix token price per million tokens.
    OutputPricePerMillionUsd: float
        Completion token price per million tokens.
    """

    ModelName: Final[str] = "gpt-5.4-mini"
    MaxCompletionTokens: Final[int] = 16
    TopLogprobs: Final[int] = 5
    InputPricePerMillionUsd: Final[float] = 0.75
    CachedInputPricePerMillionUsd: Final[float] = 0.075
    OutputPricePerMillionUsd: Final[float] = 4.50


class LogprobCandidate(BaseModel):
    """
    Valid discrete label candidate extracted from OpenAI top_logprobs.

    Arguments
    ---------
    token: str
        Raw emitted token text.
    normalized: ScoreLabel
        Validated score label in {1, 2, 3, 4, 5, X}.
    logprob: float
        Natural logarithm probability assigned by the model.
    """

    token: str
    normalized: ScoreLabel
    logprob: float


class DimensionScoreResult(BaseModel):
    """
    Decoded score and token usage record for one dimension on one article.

    Arguments
    ---------
    analysis_key: AnalysisDimension
        Evaluated rhetorical dimension.
    selected_label: ScoreLabel
        Highest-probability valid label selected from top_logprobs.
    emitted_label: str
        Raw label emitted by chat completion.
    selected_from_top_logprobs: bool
        True when logprob argmax differed from the raw emitted token.
    selected_logprob: Optional[float]
        Logprob of the selected label when available.
    top_candidates: List[LogprobCandidate]
        Candidate distribution over valid labels.
    model: str
        Responding model identifier.
    usage: Dict[str, Any]
        Raw token usage dictionary including cached prompt tokens.
    """

    analysis_key: AnalysisDimension
    selected_label: ScoreLabel
    emitted_label: str
    selected_from_top_logprobs: bool
    selected_logprob: Optional[float] = None
    top_candidates: List[LogprobCandidate] = Field(default_factory=list)
    model: str = ""
    usage: Dict[str, Any] = Field(default_factory=dict)


class ArticleAnalysisSummary(BaseModel):
    """
    Complete 10-dimension scoring summary for a single article.

    Arguments
    ---------
    raw_document_id: str
        Article identifier.
    source_key: str
        Originating news portal identifier.
    canonical_url: str
        Canonical article URL.
    redacted_title: str
        Portal-anonymized article headline.
    analysis_results: Dict[str, DimensionScoreResult]
        Decoded results keyed by AnalysisDimension string.
    """

    raw_document_id: str
    source_key: str
    canonical_url: str = ""
    redacted_title: str = ""
    analysis_results: Dict[str, DimensionScoreResult] = Field(default_factory=dict)


class DimensionAggregateStats(BaseModel):
    """
    Aggregate distribution and mean 1-5 score for a single dimension.

    Arguments
    ---------
    dimension: str
        Dimension identifier.
    counts: Dict[str, int]
        Label frequency counts across {1..5, X}.
    mean_score_1_to_5: Optional[float]
        Mean numeric score excluding X responses.
    x_rate: float
        Proportion of responses labeled X (not applicable).
    """

    dimension: str
    counts: Dict[str, int] = Field(default_factory=dict)
    mean_score_1_to_5: Optional[float] = None
    x_rate: float = 0.0


class CostSummary(BaseModel):
    """
    Token accounting and prompt caching cost savings summary.

    Arguments
    ---------
    prompt_tokens: int
        Total input prompt tokens sent.
    cached_prompt_tokens: int
        Input tokens served from prompt cache at 90% discount.
    output_tokens: int
        Total completion tokens generated.
    estimated_cost_usd: float
        Actual estimated USD cost with prompt caching.
    uncached_cost_usd: float
        Counterfactual USD cost without prompt caching.
    cache_savings_usd: float
        Absolute USD cost saved via prompt caching.
    cache_savings_pct: float
        Percentage cost reduction achieved via prompt caching.
    """

    prompt_tokens: int
    cached_prompt_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    uncached_cost_usd: float
    cache_savings_usd: float
    cache_savings_pct: float


class LlmAnalysisReport(BaseModel):
    """
    Full aggregated LLM media analysis report across articles and portals.

    Arguments
    ---------
    article_count: int
        Total articles evaluated.
    completed_articles: int
        Articles with all 10 dimensions scored.
    logprob_overrides: int
        Count of dimension calls where top_logprobs argmax overrode emitted text.
    cost_summary: CostSummary
        Prompt caching cost and token accounting summary.
    overall: Dict[str, DimensionAggregateStats]
        Overall dimension statistics across the evaluated set.
    by_source: Dict[str, Dict[str, DimensionAggregateStats]]
        Per-portal dimension statistics.
    """

    article_count: int
    completed_articles: int
    logprob_overrides: int
    cost_summary: CostSummary
    overall: Dict[str, DimensionAggregateStats] = Field(default_factory=dict)
    by_source: Dict[str, Dict[str, DimensionAggregateStats]] = Field(default_factory=dict)
