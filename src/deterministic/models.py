"""Models and constants for political subset filtering, balanced sampling, and text metrics."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Final, List, Optional, Set, Tuple

from pydantic import BaseModel, Field


@dataclass
class DeterministicDefaults:
    """
    Constants governing political subset selection, sampling, and stylometric computations.

    Arguments
    ---------
    MetricsVersion: str
        Version identifier for deterministic stylometric metrics.
    LongWordMinLength: int
        Minimum token character length counted as a long word.
    MtldThreshold: float
        Type-token ratio threshold used in bidirectional MTLD computation.
    DefaultTargetSampleSize: int
        Default balanced political sample target size from the thesis pipeline.
    DefaultKeywordFloor: int
        Minimum target sample quota per active political keyword.
    QuoteChars: Tuple[str, ...]
        Unicode quote characters counted in quote-density metrics.
    """

    MetricsVersion: Final[str] = "research_text_metrics_v2"
    LongWordMinLength: Final[int] = 12
    MtldThreshold: Final[float] = 0.72
    DefaultTargetSampleSize: Final[int] = 20000
    DefaultKeywordFloor: Final[int] = 40
    QuoteChars: Final[Tuple[str, ...]] = (
        '"',
        "\u201e",
        "\u201d",
        "\u00ab",
        "\u00bb",
        "\u201c",
        "\u201f",
    )


@dataclass
class SamplingState:
    """
    Mutable accumulator tracking counts during stratified political subset sampling.

    Arguments
    ---------
    selected_ids: set
        Document IDs already admitted into the sample.
    source_counts: Dict[str, int]
        Per-source selection counts.
    month_counts: Dict[str, int]
        Per-month selection counts.
    group_counts: Dict[str, int]
        Per-keyword-group selection counts.
    keyword_counts: Dict[str, int]
        Per-keyword selection counts.
    selected: List[Any]
        Ordered list of selected CandidateRecord entries.
    """

    selected_ids: Set[str] = field(default_factory=set)
    source_counts: Dict[str, int] = field(default_factory=dict)
    month_counts: Dict[str, int] = field(default_factory=dict)
    group_counts: Dict[str, int] = field(default_factory=dict)
    keyword_counts: Dict[str, int] = field(default_factory=dict)
    selected: List["SamplingCandidate"] = field(default_factory=list)


class PoliticalRulesConfig(BaseModel):
    """
    Parsed YAML rules governing high-recall political article filtering.

    Arguments
    ---------
    version: str
        Ruleset version string.
    always_include_source_keys: List[str]
        Source keys always admitted unless explicitly excluded by section.
    section_include_patterns: List[str]
        Regex patterns identifying political sections.
    section_exclude_patterns: List[str]
        Regex patterns excluding non-political sections.
    keyword_groups: Dict[str, List[str]]
        Mapping of thematic group names to political keyword lists.
    cluster_political_term_threshold: int
        Minimum matching political terms required to flag a topic cluster.
    keyword_rescue_min_hits: int
        Minimum keyword matches required for keyword rescue inclusion.
    """

    version: str = "unknown"
    always_include_source_keys: List[str] = Field(default_factory=list)
    section_include_patterns: List[str] = Field(default_factory=list)
    section_exclude_patterns: List[str] = Field(default_factory=list)
    keyword_groups: Dict[str, List[str]] = Field(default_factory=dict)
    cluster_political_term_threshold: int = 3
    keyword_rescue_min_hits: int = 1


class PoliticalMatchResult(BaseModel):
    """
    Result of evaluating one article against political section and keyword rules.

    Arguments
    ---------
    raw_document_id: str
        Article document identifier.
    source_key: str
        Originating source key.
    canonical_url: str
        Canonical article URL.
    published_at: str
        ISO-8601 publication timestamp.
    political_subset_label: bool
        True when the article is admitted to the political subset.
    selection_reasons: List[str]
        Triggered inclusion or exclusion reasons.
    group_hits: Dict[str, List[str]]
        Matched folded keywords grouped by thematic category.
    total_keyword_hits: int
        Total unique matched keywords across all groups.
    """

    raw_document_id: str
    source_key: str
    canonical_url: str
    published_at: str = ""
    political_subset_label: bool
    selection_reasons: List[str] = Field(default_factory=list)
    group_hits: Dict[str, List[str]] = Field(default_factory=dict)
    total_keyword_hits: int = 0


class SamplingCandidate(BaseModel):
    """
    Scored political candidate article used by BalancedPoliticalSampler.

    Arguments
    ---------
    raw_document_id: str
        Article document identifier.
    source_key: str
        Originating source key.
    canonical_url: str
        Canonical article URL.
    published_at: Optional[datetime]
        Parsed UTC publication timestamp.
    month_key: str
        YYYY-MM publication bucket or unknown.
    hits: Dict[str, List[str]]
        Matched keyword groups and terms.
    keyword_keys: List[str]
        Qualified group:keyword keys.
    group_keys: List[str]
        Matched thematic group keys.
    overlap_count: int
        Number of distinct matched keywords.
    stable_tie_break: float
        Deterministic SHA-1 fraction in [0, 1] for reproducible ordering.
    """

    raw_document_id: str
    source_key: str
    canonical_url: str
    published_at: Optional[datetime] = None
    month_key: str = "unknown"
    hits: Dict[str, List[str]] = Field(default_factory=dict)
    keyword_keys: List[str] = Field(default_factory=list)
    group_keys: List[str] = Field(default_factory=list)
    overlap_count: int = 0
    stable_tie_break: float = 0.0


class BalancedSampleReport(BaseModel):
    """
    Summary and selected document IDs produced by stratified political sampling.

    Arguments
    ---------
    target_size: int
        Requested maximum sample count.
    selected_size: int
        Actual number of articles selected.
    active_keyword_count: int
        Distinct keywords present in the candidate pool.
    keyword_floor: int
        Minimum quota requested per keyword.
    source_counts: Dict[str, int]
        Final article counts per source_key.
    month_counts: Dict[str, int]
        Final article counts per YYYY-MM bucket.
    group_counts: Dict[str, int]
        Final hit counts per keyword group.
    selected_document_ids: List[str]
        Ordered list of selected raw_document_id strings.
    """

    target_size: int
    selected_size: int
    active_keyword_count: int
    keyword_floor: int
    source_counts: Dict[str, int] = Field(default_factory=dict)
    month_counts: Dict[str, int] = Field(default_factory=dict)
    group_counts: Dict[str, int] = Field(default_factory=dict)
    selected_document_ids: List[str] = Field(default_factory=list)


class ArticleTextMetrics(BaseModel):
    """
    28 deterministic stylometric and lexical-diversity metrics for one article.

    Arguments
    ---------
    metric_version: str
        Stylometric metric specification version.
    tokenizer_backend: str
        Tokenizer backend used (huspacy or regex_fallback).
    char_count: int
        Trimmed character count.
    word_count: int
        Total word token count.
    sentence_count: int
        Sentence count.
    paragraph_count: int
        Paragraph count.
    avg_sentence_length_words: float
        Mean words per sentence.
    avg_sentence_length_chars: float
        Mean characters per sentence.
    sentence_length_variance_words: float
        Population variance of sentence lengths in words.
    sentence_length_variance_chars: float
        Population variance of sentence lengths in characters.
    avg_word_length: float
        Mean character length per word token.
    unique_word_count: int
        Vocabulary size in lowercase word types.
    ttr: float
        Raw type-token ratio.
    root_ttr: float
        Length-corrected Guiraud root type-token ratio.
    hapax_ratio: float
        Proportion of words occurring exactly once.
    mtld: float
        Bidirectional Measure of Textual Lexical Diversity.
    repeated_unigram_ratio: float
        Proportion of repeated unigram occurrences.
    repeated_bigram_ratio: float
        Proportion of repeated consecutive 2-word sequences.
    repeated_trigram_ratio: float
        Proportion of repeated consecutive 3-word sequences.
    top_token_share: float
        Relative frequency of the most common token.
    top_bigram_share: float
        Relative frequency of the most common bigram.
    top_trigram_share: float
        Relative frequency of the most common trigram.
    quoted_text_ratio: float
        Ratio of quote characters to total characters.
    long_word_ratio: float
        Proportion of words with at least 12 characters.
    comma_density_per_1k_words: float
        Commas per 1,000 words.
    semicolon_density_per_1k_words: float
        Semicolons per 1,000 words.
    colon_density_per_1k_words: float
        Colons per 1,000 words.
    quote_density_per_1k_words: float
        Quote characters per 1,000 words.
    exclamation_density_per_1k_words: float
        Exclamation marks per 1,000 words.
    question_density_per_1k_words: float
        Question marks per 1,000 words.
    """

    metric_version: str = DeterministicDefaults.MetricsVersion
    tokenizer_backend: str = "regex_fallback"
    char_count: int = 0
    word_count: int = 0
    sentence_count: int = 0
    paragraph_count: int = 0
    avg_sentence_length_words: float = 0.0
    avg_sentence_length_chars: float = 0.0
    sentence_length_variance_words: float = 0.0
    sentence_length_variance_chars: float = 0.0
    avg_word_length: float = 0.0
    unique_word_count: int = 0
    ttr: float = 0.0
    root_ttr: float = 0.0
    hapax_ratio: float = 0.0
    mtld: float = 0.0
    repeated_unigram_ratio: float = 0.0
    repeated_bigram_ratio: float = 0.0
    repeated_trigram_ratio: float = 0.0
    top_token_share: float = 0.0
    top_bigram_share: float = 0.0
    top_trigram_share: float = 0.0
    quoted_text_ratio: float = 0.0
    long_word_ratio: float = 0.0
    comma_density_per_1k_words: float = 0.0
    semicolon_density_per_1k_words: float = 0.0
    colon_density_per_1k_words: float = 0.0
    quote_density_per_1k_words: float = 0.0
    exclamation_density_per_1k_words: float = 0.0
    question_density_per_1k_words: float = 0.0


class PortalMetricsSummary(BaseModel):
    """
    Per-portal median stylometric comparison matching Thesis Table 8.

    Arguments
    ---------
    source_key: str
        Portal identifier.
    article_count: int
        Number of articles evaluated for the portal.
    median_word_count: float
        Median article word count.
    median_ttr: float
        Median raw TTR.
    median_root_ttr: float
        Median root TTR.
    median_mtld: float
        Median bidirectional MTLD.
    median_repeated_bigram_ratio: float
        Median repeated bigram ratio.
    median_repeated_trigram_ratio: float
        Median repeated trigram ratio.
    """

    source_key: str
    article_count: int
    median_word_count: float
    median_ttr: float
    median_root_ttr: float
    median_mtld: float
    median_repeated_bigram_ratio: float
    median_repeated_trigram_ratio: float
