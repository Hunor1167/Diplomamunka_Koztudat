"""Article text normalization removing inline artifacts, photo credits, and portal boilerplate."""

import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from common.text import clean_whitespace, fold_diacritics
from ingestion.extractor import ArticleHtmlExtractor
from ingestion.models import ExtractedArticle, NormalizedArticle


class ArticleTextNormalizer:
    """
    Clean extracted article text by removing duplicate leads, photo credits, and trailing boilerplate.

    Arguments
    ---------
    rules_path: Optional[Path]
        Optional path to extractor_rules.json configuration.
    extractor: Optional[ArticleHtmlExtractor]
        Optional extractor instance used when raw HTML is supplied directly.
    """

    def __init__(
        self,
        rules_path: Optional[Path] = None,
        extractor: Optional[ArticleHtmlExtractor] = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent
        path = rules_path if rules_path is not None else base_dir / "config" / "extractor_rules.json"
        self._rules: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        self._extractor = extractor if extractor is not None else ArticleHtmlExtractor(path)
        self._word_re = re.compile(r"\b[\w'-]+\b", flags=re.UNICODE)
        self._leading_bullet_re = re.compile(r"^[\W_]+", flags=re.UNICODE)
        self._inline_patterns: List[re.Pattern[str]] = [
            re.compile(pattern, re.IGNORECASE) for pattern in self._rules.get("inline_noise_regexes", [])
        ]
        self._leading_patterns: List[re.Pattern[str]] = [
            re.compile(pattern, re.IGNORECASE | re.UNICODE)
            for pattern in self._rules.get("leading_strip_regexes", [])
        ]
        self._boilerplate_markers: List[str] = [
            str(marker) for marker in self._rules.get("boilerplate_markers", [])
        ]

    def _strip_prefix_token(self, text: str, prefix: str) -> str:
        stripped = self._leading_bullet_re.sub("", text).strip()
        if not stripped or not prefix:
            return stripped or text

        if stripped.startswith(prefix):
            if remainder := stripped[len(prefix) :].lstrip(" :-|,.;"):
                return remainder

        return stripped

    def _strip_inline_noise(self, text: str) -> Tuple[str, int]:
        cleaned = text
        removed = 0
        for pattern in self._inline_patterns:
            cleaned, count = pattern.subn(" ", cleaned)
            removed += count

        return clean_whitespace(cleaned), removed

    def _strip_leading_noise(self, text: str) -> str:
        cleaned = text
        for pattern in self._leading_patterns:
            cleaned = clean_whitespace(pattern.sub("", cleaned, count=1))

        return cleaned

    def _truncate_at_boilerplate(self, text: str) -> Tuple[str, str]:
        canonical = fold_diacritics(clean_whitespace(text))
        marker_hit = ""
        cut_index = len(text)
        min_prefix_len = min(max(24, len(text) // 4), max(0, len(text) - 1))
        for marker in self._boilerplate_markers:
            index = canonical.find(fold_diacritics(marker))
            if index >= min_prefix_len and index < cut_index:
                cut_index = index
                marker_hit = marker

        if marker_hit:
            return text[:cut_index].rstrip(" :-|,.;"), marker_hit

        return text, ""

    def normalize(
        self,
        source_key: str,
        canonical_url: str,
        html_content: str = "",
        extracted_article: Optional[ExtractedArticle] = None,
    ) -> NormalizedArticle:
        """
        Produce a cleaned NormalizedArticle from extracted fields or raw HTML.

        Arguments
        ---------
        source_key: str
            Configured source identifier.
        canonical_url: str
            Canonical article URL.
        html_content: str
            Raw HTML string used when extracted_article is not supplied.
        extracted_article: Optional[ExtractedArticle]
            Pre-extracted article fields.

        Returns
        -------
            NormalizedArticle containing cleaned text and diagnostic counters.
        """
        extracted = (
            extracted_article
            if extracted_article is not None
            else self._extractor.extract(source_key, canonical_url, html_content)
        )
        cleaned_title = clean_whitespace(extracted.title)
        cleaned_description = clean_whitespace(extracted.description)
        body_raw = clean_whitespace(extracted.body_text)

        stripped_raw, noise_count = self._strip_inline_noise(body_raw)
        stripped_raw = self._strip_leading_noise(stripped_raw)

        if not stripped_raw:
            cleaned_text, marker_hit = clean_whitespace(cleaned_description), ""
        else:
            cleaned = self._strip_prefix_token(stripped_raw, cleaned_title)
            cleaned = self._strip_prefix_token(cleaned, cleaned_description)
            cleaned, _ = self._strip_inline_noise(cleaned)
            cleaned = self._strip_leading_noise(cleaned)
            cleaned, marker_hit = self._truncate_at_boilerplate(cleaned)
            cleaned_text = clean_whitespace(cleaned)

        metadata = dict(extracted.metadata)
        metadata["body_text_raw_length"] = len(body_raw)
        metadata["cleaned_text_length"] = len(cleaned_text)
        metadata["inline_noise_fragments_removed"] = noise_count
        if marker_hit:
            metadata["boilerplate_marker"] = marker_hit

        return NormalizedArticle(
            source_key=source_key,
            canonical_url=extracted.canonical_url,
            site_domain=extracted.site_domain,
            cleaned_title=cleaned_title,
            cleaned_description=cleaned_description,
            body_text_raw=body_raw,
            cleaned_text=cleaned_text,
            author=extracted.author,
            published_at=extracted.published_at,
            published_at_raw=extracted.published_at_raw,
            language=extracted.language,
            site_name=extracted.site_name,
            section=extracted.section,
            keywords=list(extracted.keywords),
            word_count=len(self._word_re.findall(cleaned_text)),
            metadata=metadata,
        )
