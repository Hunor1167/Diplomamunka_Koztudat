"""Models, enumerations, and constants for HTML extraction, normalization, and quality gating."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Dict, Final, List, Tuple

from pydantic import BaseModel, Field


class QualityExclusionReason(StrEnum):
    """Deterministic exclusion reasons emitted by the article quality gate."""

    NON_ARTICLE_ASSET_URL = "non_article_asset_url"
    LEGAL_OR_POLICY_URL = "legal_or_policy_url"
    NON_ARTICLE_SPECIAL_URL = "non_article_special_url"
    GALLERY_URL_OR_TITLE = "gallery_url_or_title"
    LIVEBLOG_URL_OR_TITLE = "liveblog_url_or_title"
    ARCHIVE_OR_PAGINATION_URL = "archive_or_pagination_url"
    SECTION_OR_INDEX_URL = "section_or_index_url"
    NON_ARTICLE_SCHEMA_TYPE = "non_article_schema_type"
    MISSING_TITLE = "missing_title"
    SHORT_BODY = "short_body"
    SHORT_WORD_COUNT = "short_word_count"


@dataclass
class IngestionDefaults:
    """
    Version identifiers and quality thresholds for HTML extraction and filtering.

    Arguments
    ---------
    ExtractorVersion: str
        Identifier recorded on standard HTML extraction outputs.
    NormalizerVersion: str
        Identifier recorded on cleaned text outputs.
    QualityVersion: str
        Identifier recorded on quality gate verdicts.
    AnalysisReadyMinBodyChars: int
        Minimum cleaned body character count required for analysis readiness.
    AnalysisReadyMinWordCount: int
        Minimum cleaned word count required for analysis readiness.
    ArticleLikeJsonLdTypes: Tuple[str, ...]
        Lowercase JSON-LD schema types accepted as news articles.
    """

    ExtractorVersion: Final[str] = "generic_html_v4"
    NormalizerVersion: Final[str] = "normalize_article_v2"
    QualityVersion: Final[str] = "quality_gate_v2"
    AnalysisReadyMinBodyChars: Final[int] = 150
    AnalysisReadyMinWordCount: Final[int] = 25
    ArticleLikeJsonLdTypes: Final[Tuple[str, ...]] = (
        "article",
        "newsarticle",
        "reportage",
        "blogposting",
        "analysisnewsarticle",
    )


class ExtractedArticle(BaseModel):
    """
    Structured article fields extracted directly from a raw HTML document.

    Arguments
    ---------
    source_key: str
        Originating news source key.
    canonical_url: str
        Canonical article URL.
    site_domain: str
        Stripped canonical domain name.
    title: str
        Extracted article headline.
    description: str
        Extracted lead summary or fallback opening sentences.
    keywords: List[str]
        Extracted article keywords or tags.
    body_text: str
        Selected article body text prior to boilerplate truncation.
    other_text: str
        Non-body page text captured outside explicit body containers.
    author: str
        Extracted author name string.
    published_at: str
        Normalized ISO-8601 UTC publication timestamp when resolved.
    published_at_raw: str
        Raw publication timestamp string before normalization.
    image_url: str
        Lead image URL from metadata.
    language: str
        BCP-47 lowercase language tag.
    site_name: str
        Canonical domain-based site identifier.
    section: str
        Article section label or URL path fallback.
    word_count: int
        Word count computed over body_text.
    metadata: Dict[str, Any]
        Diagnostic extraction metadata.
    extractor_version: str
        Extractor version identifier.
    """

    source_key: str
    canonical_url: str
    site_domain: str
    title: str = ""
    description: str = ""
    keywords: List[str] = Field(default_factory=list)
    body_text: str = ""
    other_text: str = ""
    author: str = ""
    published_at: str = ""
    published_at_raw: str = ""
    image_url: str = ""
    language: str = ""
    site_name: str = ""
    section: str = ""
    word_count: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)
    extractor_version: str = IngestionDefaults.ExtractorVersion


class NormalizedArticle(BaseModel):
    """
    Cleaned, boilerplate-stripped article record derived from ExtractedArticle.

    Arguments
    ---------
    source_key: str
        Originating news source key.
    canonical_url: str
        Canonical article URL.
    site_domain: str
        Stripped canonical domain name.
    cleaned_title: str
        Normalized article headline.
    cleaned_description: str
        Normalized article lead description.
    body_text_raw: str
        Whitespace-collapsed extracted body text.
    cleaned_text: str
        Body text after prefix, inline-noise, and boilerplate stripping.
    author: str
        Extracted author name.
    published_at: str
        Resolved ISO-8601 UTC publication timestamp.
    published_at_raw: str
        Raw publication timestamp string.
    language: str
        Lowercase language code.
    site_name: str
        Canonical site identifier.
    section: str
        Article section label.
    keywords: List[str]
        Cleaned article keyword list.
    word_count: int
        Word count of cleaned_text.
    metadata: Dict[str, Any]
        Combined extraction and normalization diagnostics.
    processor_version: str
        Normalizer version identifier.
    """

    source_key: str
    canonical_url: str
    site_domain: str
    cleaned_title: str = ""
    cleaned_description: str = ""
    body_text_raw: str = ""
    cleaned_text: str = ""
    author: str = ""
    published_at: str = ""
    published_at_raw: str = ""
    language: str = ""
    site_name: str = ""
    section: str = ""
    keywords: List[str] = Field(default_factory=list)
    word_count: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)
    processor_version: str = IngestionDefaults.NormalizerVersion


class QualityGateResult(BaseModel):
    """
    Quality gate verdict determining whether an ingested page is analysis-ready.

    Arguments
    ---------
    canonical_url: str
        Evaluated article URL.
    source_key: str
        Originating news source key.
    analysis_ready: bool
        True when the document passes all exclusion and length gates.
    exclusion_reasons: List[str]
        List of exclusion reason codes when rejected.
    char_count: int
        Character length of cleaned article body text.
    word_count: int
        Word count of cleaned article body text.
    quality_version: str
        Quality gate version identifier.
    """

    canonical_url: str
    source_key: str
    analysis_ready: bool
    exclusion_reasons: List[str] = Field(default_factory=list)
    char_count: int = 0
    word_count: int = 0
    quality_version: str = IngestionDefaults.QualityVersion
