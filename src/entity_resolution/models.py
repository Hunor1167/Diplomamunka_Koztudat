"""Models, enumerations, and constants for entity resolution and RRF ensemble ranking."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Dict, Final, List, Optional, Tuple

from pydantic import BaseModel, Field


class ResolutionMethod(StrEnum):
    """Canonical assignment provenance methods defined in Thesis Chapter 5.6."""

    SEED_NAME = "seed_name"
    SEED_ALIAS = "seed_alias"
    ARTICLE_CONTEXT = "article_context"
    UNRESOLVED_ROLE = "unresolved_role"
    NAME_MATCH = "name_match"


@dataclass
class EntityResolutionDefaults:
    """
    Constants for canonical resolution, candidate blocking, BM25, and RRF fusion.

    Arguments
    ---------
    EntityTypes: Tuple[str, ...]
        Node types resolved across articles.
    RrfK: float
        Damping constant k in Reciprocal Rank Fusion (Thesis Ch. 2.10 & 5.7).
    Bm25K1: float
        Okapi BM25 term-frequency saturation parameter.
    Bm25B: float
        Okapi BM25 document-length normalization parameter.
    SequenceBlockingThreshold: float
        Minimum SequenceMatcher ratio admitting an unblocked candidate pair.
    ReviewCandidateSimilarityThreshold: float
        Minimum SequenceMatcher ratio flagging canonical groups for manual review.
    FixedScoreThreshold: float
        Fixed normalized RRF score baseline compared in Thesis Table 15.
    """

    EntityTypes: Final[Tuple[str, ...]] = ("PERSON", "ORGANIZATION")
    RrfK: Final[float] = 60.0
    Bm25K1: Final[float] = 1.5
    Bm25B: Final[float] = 0.75
    SequenceBlockingThreshold: Final[float] = 0.45
    ReviewCandidateSimilarityThreshold: Final[float] = 0.85
    FixedScoreThreshold: Final[float] = 0.70


class AliasGroup(BaseModel):
    """
    Curated entity canonical name and known alias surfaces.

    Arguments
    ---------
    type: str
        Entity type (PERSON or ORGANIZATION).
    name: str
        Canonical target name.
    aliases: List[str]
        Known alias variants mapped to canonical name.
    """

    type: str
    name: str
    aliases: List[str] = Field(default_factory=list)


class AliasConfig(BaseModel):
    """
    Root alias configuration loaded from aliases.json.

    Arguments
    ---------
    version: str
        Alias dictionary version identifier.
    groups: List[AliasGroup]
        Curated alias groups.
    """

    version: str
    groups: List[AliasGroup] = Field(default_factory=list)


class MentionVerification(BaseModel):
    """
    Mention span paired with character-offset verification against article text.

    Arguments
    ---------
    text: str
        Surface mention substring.
    start: Optional[int]
        Start character index.
    end: Optional[int]
        End character index.
    mention_type: str
        Mention category.
    offset_verified: bool
        True when article text[start:end] matches mention text exactly.
    """

    text: str = ""
    start: Optional[int] = None
    end: Optional[int] = None
    mention_type: str = ""
    offset_verified: bool = False


class EntityOccurrence(BaseModel):
    """
    Single article-local entity occurrence mapped to its canonical entity ID.

    Arguments
    ---------
    id: str
        Occurrence identifier (<raw_document_id>::<local_id>).
    article: str
        Source raw_document_id.
    local_id: str
        Article-local node ID.
    entity: str
        Assigned canonical entity ID (e_<sha256[:16]>).
    name: str
        Original canonical_name from the article graph.
    type: str
        Entity type (PERSON or ORGANIZATION).
    method: ResolutionMethod
        Resolution rule applied.
    mentions: List[MentionVerification]
        Verified surface mentions inside the article.
    """

    id: str
    article: str
    local_id: str
    entity: str
    name: str
    type: str
    method: ResolutionMethod
    mentions: List[MentionVerification] = Field(default_factory=list)


class CanonicalEntity(BaseModel):
    """
    Cross-article canonical entity grouping multiple surface names and occurrences.

    Arguments
    ---------
    id: str
        Deterministic canonical entity ID.
    name: str
        Canonical display name.
    type: str
        Entity type (PERSON or ORGANIZATION).
    occurrences: List[str]
        Occurrence IDs assigned to this entity.
    articles: List[str]
        Distinct article document IDs mentioning this entity.
    names: Dict[str, int]
        Frequency map of original surface names joined into this group.
    methods: Dict[str, int]
        Frequency map of resolution methods used.
    """

    id: str
    name: str
    type: str
    occurrences: List[str] = Field(default_factory=list)
    articles: List[str] = Field(default_factory=list)
    names: Dict[str, int] = Field(default_factory=dict)
    methods: Dict[str, int] = Field(default_factory=dict)


class ReviewPair(BaseModel):
    """
    Uncertain canonical entity pair flagged for human verification (Thesis Ch. 5.6).

    Arguments
    ---------
    id: str
        Pair identifier (<left_id>:<right_id>).
    left: str
        First canonical entity ID.
    right: str
        Second canonical entity ID.
    left_name: str
        Display name of the first entity.
    right_name: str
        Display name of the second entity.
    score: float
        SequenceMatcher similarity ratio.
    reason: str
        Human-readable flagging rationale.
    """

    id: str
    left: str
    right: str
    left_name: str
    right_name: str
    score: float
    reason: str


class CanonicalResolutionReport(BaseModel):
    """
    Complete canonical entity resolution report and invariant audit (Thesis Table 13).

    Arguments
    ---------
    rules_version: str
        Version of aliases.json applied.
    article_count: int
        Number of articles processed.
    occurrence_count: int
        Total PERSON and ORGANIZATION occurrences resolved.
    mention_count: int
        Total surface mentions verified.
    original_distinct_labels: int
        Distinct (type, original_name) pairs before resolution.
    canonical_groups: int
        Total canonical groups created.
    multi_variant_groups: int
        Groups uniting more than one original surface spelling.
    review_candidates: int
        Flagged pairs for manual inspection.
    every_occurrence_mapped_once: bool
        Audit invariant confirming 1-to-1 occurrence assignment.
    span_checks: Dict[str, int]
        Counts of verified vs unverified mention spans.
    method_counts: Dict[str, int]
        Occurrence counts per ResolutionMethod.
    entities: List[CanonicalEntity]
        Resolved canonical entity groups.
    flagged_pairs: List[ReviewPair]
        Manual review candidate pairs.
    """

    rules_version: str
    article_count: int
    occurrence_count: int
    mention_count: int
    original_distinct_labels: int
    canonical_groups: int
    multi_variant_groups: int
    review_candidates: int
    every_occurrence_mapped_once: bool
    span_checks: Dict[str, int] = Field(default_factory=dict)
    method_counts: Dict[str, int] = Field(default_factory=dict)
    entities: List[CanonicalEntity] = Field(default_factory=list)
    flagged_pairs: List[ReviewPair] = Field(default_factory=list)


class SignalScores(BaseModel):
    """
    Five normalized similarity signals for a blocked candidate label pair.

    Arguments
    ---------
    fuzzy_seq: float
        SequenceMatcher character similarity ratio.
    char_tfidf: float
        Character 2-4 gram TF-IDF cosine similarity over label and mentions.
    bm25_token: float
        Saturated symmetric Okapi BM25 similarity over label and mentions.
    context_cooc: float
        Neighbor co-occurrence and source-portal TF-IDF cosine similarity.
    rule_signal: float
        Seed alias and article-context rule match score.
    """

    fuzzy_seq: float
    char_tfidf: float
    bm25_token: float
    context_cooc: float
    rule_signal: float


class RankedPair(BaseModel):
    """
    Candidate label pair scored and ranked via Reciprocal Rank Fusion (Thesis Ch. 5.7).

    Arguments
    ---------
    overall_rank: int
        1-indexed combined rank across the candidate pool.
    entity_type: str
        Shared entity type.
    label_a: str
        First label string.
    label_b: str
        Second label string.
    rrf_raw: float
        Sum of 1 / (k + rank_m) across the 5 signals.
    rrf_norm: float
        Min-max rescaled RRF score in [0, 1].
    blocking_reasons: List[str]
        Blocking rules that admitted this pair.
    rule_reason: str
        Rule signal category applied.
    signals: SignalScores
        Individual normalized signal scores.
    benchmark_category: str
        Optional benchmark label (known_true_alias or known_distinct).
    """

    overall_rank: int
    entity_type: str
    label_a: str
    label_b: str
    rrf_raw: float
    rrf_norm: float
    blocking_reasons: List[str] = Field(default_factory=list)
    rule_reason: str = ""
    signals: SignalScores
    benchmark_category: str = ""


class ThresholdSummary(BaseModel):
    """
    Comparison between dynamic two-stage thresholding and fixed 0.70 threshold (Thesis Table 15).

    Arguments
    ---------
    p50_median: float
        Pool median rrf_norm threshold.
    p05_above_median: float
        5th percentile of pairs strictly above p50_median.
    dynamic_retained_count: int
        Candidate pairs retained by the two-stage dynamic threshold.
    fixed_070_retained_count: int
        Candidate pairs retained by the fixed 0.70 threshold.
    dynamic_true_aliases_retained: int
        Present known_true_alias benchmark pairs retained dynamically.
    dynamic_distinct_retained: int
        Present known_distinct benchmark pairs retained dynamically.
    fixed_true_aliases_retained: int
        Present known_true_alias benchmark pairs retained at 0.70.
    fixed_distinct_retained: int
        Present known_distinct benchmark pairs retained at 0.70.
    """

    p50_median: float
    p05_above_median: float
    dynamic_retained_count: int
    fixed_070_retained_count: int
    dynamic_true_aliases_retained: int
    dynamic_distinct_retained: int
    fixed_true_aliases_retained: int
    fixed_distinct_retained: int


class EnsembleRankingReport(BaseModel):
    """
    Complete output of the 5-signal RRF entity matching ranking pipeline.

    Arguments
    ---------
    distinct_labels: int
        Total distinct (type, label) entries in inventory.
    total_same_type_active_pairs: int
        All unordered same-type non-scoped pairs before blocking.
    candidate_pool_size: int
        Blocked candidate pair count ranked by RRF.
    blocking_reason_counts: Dict[str, int]
        Frequency of each blocking heuristic.
    thresholds: ThresholdSummary
        Dynamic vs fixed threshold evaluation metrics.
    top_ranked_pairs: List[RankedPair]
        Top-ranked candidate pairs.
    benchmark_rankings: List[RankedPair]
        Rankings for benchmark pairs present in the corpus.
    """

    distinct_labels: int
    total_same_type_active_pairs: int
    candidate_pool_size: int
    blocking_reason_counts: Dict[str, int] = Field(default_factory=dict)
    thresholds: ThresholdSummary
    top_ranked_pairs: List[RankedPair] = Field(default_factory=list)
    benchmark_rankings: List[RankedPair] = Field(default_factory=list)
