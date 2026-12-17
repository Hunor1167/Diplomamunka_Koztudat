"""Shared Pydantic models used across pipeline stages."""

from typing import Any, Dict

from pydantic import BaseModel, Field


class ArticleDocument(BaseModel):
    """
    Canonical representation of an article flowing through downstream analysis stages.

    Arguments
    ---------
    raw_document_id: str
        Stable document identifier.
    source_key: str
        Configured source identifier.
    canonical_url: str
        Canonical article URL.
    published_at: str
        ISO-8601 publication timestamp.
    title: str
        Extracted or cleaned article title.
    description: str
        Extracted or cleaned lead description.
    keywords: str
        Comma-joined keyword string.
    section: str
        Article section label.
    analysis_text: str
        Cleaned article body text ready for analysis.
    metadata: Dict[str, Any]
        Optional structured metadata dictionary.
    """

    raw_document_id: str
    source_key: str
    canonical_url: str
    published_at: str = ""
    title: str = ""
    description: str = ""
    keywords: str = ""
    section: str = ""
    analysis_text: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)


class StageRunSummary(BaseModel):
    """
    Structured summary record emitted by a pipeline stage CLI run.

    Arguments
    ---------
    stage: str
        Name of the executed pipeline stage.
    status: str
        Execution outcome status.
    metrics: Dict[str, Any]
        Stage-specific numeric and summary counters.
    output_paths: Dict[str, str]
        Mapping of artifact labels to output file paths.
    """

    stage: str
    status: str
    metrics: Dict[str, Any] = Field(default_factory=dict)
    output_paths: Dict[str, str] = Field(default_factory=dict)
