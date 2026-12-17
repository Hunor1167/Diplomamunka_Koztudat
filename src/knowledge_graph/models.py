"""Models, enumerations, and constants for claim-centric knowledge graph construction."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Dict, Final, List, Optional

from pydantic import BaseModel, Field


class EntityType(StrEnum):
    """Ontology node types defined in Thesis Table 11."""

    PERSON = "PERSON"
    ORGANIZATION = "ORGANIZATION"
    LOCATION = "LOCATION"
    EVENT = "EVENT"
    ARTIFACT = "ARTIFACT"
    CLAIM = "CLAIM"
    DOCUMENT = "DOCUMENT"
    LITERAL = "LITERAL"


class PredicateCode(StrEnum):
    """Closed relation predicate codes defined in Thesis Table 12."""

    ANNOUNCES = "ANNOUNCES"
    PROPOSES = "PROPOSES"
    CRITICIZES = "CRITICIZES"
    ACCUSES = "ACCUSES"
    CALLS_FOR = "CALLS_FOR"
    SUPPORTS = "SUPPORTS"
    OPPOSES = "OPPOSES"
    VOTES_FOR = "VOTES_FOR"
    VOTES_AGAINST = "VOTES_AGAINST"
    REJECTS = "REJECTS"
    APPROVES = "APPROVES"
    LEADS = "LEADS"
    MEMBER_OF = "MEMBER_OF"
    WORKS_FOR = "WORKS_FOR"
    APPOINTS = "APPOINTS"
    RESIGNS_FROM = "RESIGNS_FROM"
    COOPERATES_WITH = "COOPERATES_WITH"
    MEETS_WITH = "MEETS_WITH"
    PARTICIPATES_IN = "PARTICIPATES_IN"
    FUNDS = "FUNDS"
    OWNS = "OWNS"
    OCCURS_AT = "OCCURS_AT"
    OCCURS_ON = "OCCURS_ON"
    OTHER = "OTHER"


@dataclass
class KnowledgeGraphDefaults:
    """
    Model, selection quota, and pricing defaults for KG extraction.

    Arguments
    ---------
    ModelName: str
        OpenAI Responses API model selected in Thesis Ch. 5.2.
    ReasoningEffort: str
        Reasoning effort parameter passed to OpenAI Responses API.
    MaxOutputTokens: int
        Output token ceiling per article graph extraction.
    DefaultSelectionLimit: int
        Default targeted KG sample size from Thesis Ch. 5.1.
    DefaultMinPerTarget: int
        Minimum quota per key politician or party target.
    InputPricePerMillionUsd: float
        Uncached input price per million tokens.
    CachedInputPricePerMillionUsd: float
        Cached input price per million tokens.
    OutputPricePerMillionUsd: float
        Output token price per million tokens.
    """

    ModelName: Final[str] = "gpt-5.4-mini"
    ReasoningEffort: Final[str] = "none"
    MaxOutputTokens: Final[int] = 5000
    DefaultSelectionLimit: Final[int] = 500
    DefaultMinPerTarget: Final[int] = 18
    InputPricePerMillionUsd: Final[float] = 0.75
    CachedInputPricePerMillionUsd: Final[float] = 0.075
    OutputPricePerMillionUsd: Final[float] = 4.50


class TargetEntitySpec(BaseModel):
    """
    Key politician or political party specification used for KG subset selection.

    Arguments
    ---------
    key: str
        Stable target key.
    kind: str
        Entity category (person or party).
    variants: List[str]
        Surface name variants matched against titles and article bodies.
    """

    key: str
    kind: str
    variants: List[str] = Field(default_factory=list)


class ScoredArticleSelection(BaseModel):
    """
    Selected article annotated with key-figure match scores.

    Arguments
    ---------
    raw_document_id: str
        Article identifier.
    source_key: str
        News source identifier.
    canonical_url: str
        Canonical article URL.
    published_at: str
        Publication timestamp.
    title: str
        Article headline.
    analysis_text: str
        Cleaned article body text.
    selection_score: int
        Weighted key-figure co-occurrence score.
    matched_targets: List[str]
        Matched target keys.
    """

    raw_document_id: str
    source_key: str
    canonical_url: str
    published_at: str = ""
    title: str = ""
    analysis_text: str = ""
    selection_score: int = 0
    matched_targets: List[str] = Field(default_factory=list)


class MentionSpan(BaseModel):
    """
    Exact text mention span anchoring an extracted entity inside an article.

    Arguments
    ---------
    text: str
        Surface mention substring.
    start: Optional[int]
        Zero-based character start index in article text.
    end: Optional[int]
        Zero-based exclusive character end index in article text.
    mention_type: str
        Mention category (canonical, surface, pronoun, role).
    """

    text: str = ""
    start: Optional[int] = None
    end: Optional[int] = None
    mention_type: str = ""


class KgNode(BaseModel):
    """
    Article-local knowledge graph entity node.

    Arguments
    ---------
    id: str
        Article-local node identifier.
    node_type: str
        Ontology type name.
    node_subtype: str
        Optional finer subtype label.
    canonical_name: str
        Extracted entity name.
    confidence_llm: float
        Model confidence score.
    mentions: List[MentionSpan]
        Supporting surface mentions.
    """

    id: str
    node_type: str
    node_subtype: str = ""
    canonical_name: str
    confidence_llm: float = 0.0
    mentions: List[MentionSpan] = Field(default_factory=list)
    extra: Dict[str, Any] = Field(default_factory=dict)


class KgClaim(BaseModel):
    """
    Claim extracted from an article with supporting quote provenance.

    Arguments
    ---------
    id: str
        Article-local claim identifier.
    text: str
        Concise claim statement.
    speaker_node_id: str
        Optional speaker node identifier.
    evidence_quote: str
        Verbatim supporting quote from the article.
    """

    id: str
    text: str
    speaker_node_id: str = ""
    evidence_quote: str = ""


class KgRelation(BaseModel):
    """
    Directed predicate edge linked to a supporting claim.

    Arguments
    ---------
    id: str
        Article-local relation identifier.
    subject_node_id: str
        Subject entity node ID.
    predicate_code: str
        Closed predicate code from PredicateCode.
    predicate_text: str
        Free-text predicate description when OTHER applies.
    object_node_id: str
        Target entity node ID when connecting two nodes.
    object_literal: str
        Target literal string when pointing to a date or numeric value.
    claim_id: str
        Supporting claim identifier.
    relation_note: str
        Optional human-readable edge note.
    """

    id: str
    subject_node_id: str
    predicate_code: str = PredicateCode.OTHER.value
    predicate_text: str = ""
    object_node_id: str = ""
    object_literal: str = ""
    claim_id: str = ""
    relation_note: str = ""


class ArticleKgGraph(BaseModel):
    """
    Complete parsed knowledge graph for a single news article.

    Arguments
    ---------
    nodes: List[Dict[str, Any]]
        Article-local node objects.
    claims: List[Dict[str, Any]]
        Extracted claims with evidence quotes.
    relations: List[Dict[str, Any]]
        Directed predicate relations linking nodes and claims.
    """

    nodes: List[Dict[str, Any]] = Field(default_factory=list)
    claims: List[Dict[str, Any]] = Field(default_factory=list)
    relations: List[Dict[str, Any]] = Field(default_factory=list)


class UnifiedGraphNode(BaseModel):
    """
    Merged multi-article graph node formatted for visualization and Neo4j export.

    Arguments
    ---------
    id: str
        Global node identifier.
    label: str
        Display label.
    title: str
        Detailed tooltip or title.
    node_type: str
        Ontology type.
    node_subtype: str
        Optional subtype.
    raw_document_id: str
        Source document ID for DOCUMENT and CLAIM nodes.
    source_key: str
        Source key for DOCUMENT nodes.
    canonical_url: str
        Canonical URL for DOCUMENT nodes.
    claim_text: str
        Claim text for CLAIM nodes.
    article_count: int
        Distinct articles referencing this entity.
    mention_examples: List[str]
        Representative surface mention strings.
    """

    id: str
    label: str
    title: str = ""
    node_type: str
    node_subtype: str = ""
    raw_document_id: str = ""
    source_key: str = ""
    canonical_url: str = ""
    claim_text: str = ""
    article_count: int = 0
    mention_examples: List[str] = Field(default_factory=list)


class UnifiedGraphEdge(BaseModel):
    """
    Merged multi-article graph edge linking entities, claims, and source documents.

    Arguments
    ---------
    id: str
        Unique edge identifier.
    source: str
        Source global node ID.
    target: str
        Target global node ID.
    label: str
        Display relationship label.
    title: str
        Optional edge annotation.
    edge_type: str
        Edge category (HAS_CLAIM, SPOKEN_BY, RELATION, SUPPORTS_REL).
    raw_document_id: str
        Originating document identifier.
    predicate_code: str
        Closed predicate code for RELATION edges.
    predicate_text: str
        Predicate text label for RELATION edges.
    claim_id: str
        Supporting claim global ID.
    """

    id: str
    source: str
    target: str
    label: str
    title: str = ""
    edge_type: str
    raw_document_id: str = ""
    predicate_code: str = ""
    predicate_text: str = ""
    claim_id: str = ""


class UnifiedGraph(BaseModel):
    """
    Combined multi-article knowledge graph ready for Neo4j Cypher export.

    Arguments
    ---------
    meta: Dict[str, Any]
        Aggregate node and edge counts.
    nodes: List[UnifiedGraphNode]
        Global graph nodes.
    edges: List[UnifiedGraphEdge]
        Global graph edges.
    """

    meta: Dict[str, Any] = Field(default_factory=dict)
    nodes: List[UnifiedGraphNode] = Field(default_factory=list)
    edges: List[UnifiedGraphEdge] = Field(default_factory=list)


class KgAggregateReport(BaseModel):
    """
    Structural summary metrics computed over aggregated multi-article graphs (Thesis Ch. 5.5).

    Arguments
    ---------
    article_count: int
        Number of valid article graphs aggregated.
    total_nodes: int
        Sum of article-local nodes across articles.
    total_claims: int
        Total claims extracted.
    total_relations: int
        Total relations extracted.
    connected_entity_count: int
        Distinct entity nodes attached to at least one relation edge.
    largest_connected_component_size: int
        Node count of the largest undirected connected component.
    top_weighted_degree: List[Dict[str, Any]]
        Top entities ranked by total in+out weighted edge degree.
    top_predicates: List[Dict[str, Any]]
        Predicate frequencies across all relations.
    top_relation_triples: List[Dict[str, Any]]
        Most frequent (subject, predicate, object) triples.
    """

    article_count: int
    total_nodes: int
    total_claims: int
    total_relations: int
    connected_entity_count: int
    largest_connected_component_size: int
    top_weighted_degree: List[Dict[str, Any]] = Field(default_factory=list)
    top_predicates: List[Dict[str, Any]] = Field(default_factory=list)
    top_relation_triples: List[Dict[str, Any]] = Field(default_factory=list)
