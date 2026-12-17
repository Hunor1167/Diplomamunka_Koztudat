"""Research quality gate filtering out non-article pages and truncated extractions."""

import json
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Optional

from common.text import clean_whitespace
from ingestion.models import IngestionDefaults, NormalizedArticle, QualityExclusionReason, QualityGateResult


class ArticleQualityGate:
    """
    Evaluate URL patterns, JSON-LD schema types, and body length thresholds.

    Arguments
    ---------
    min_body_chars: int
        Minimum cleaned character count for an analysis-ready article.
    min_word_count: int
        Minimum cleaned word count for an analysis-ready article.
    rules_path: Optional[Path]
        Optional path to extractor_rules.json for localized gallery/liveblog regexes.
    """

    def __init__(
        self,
        min_body_chars: int = IngestionDefaults.AnalysisReadyMinBodyChars,
        min_word_count: int = IngestionDefaults.AnalysisReadyMinWordCount,
        rules_path: Optional[Path] = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent
        path = rules_path if rules_path is not None else base_dir / "config" / "extractor_rules.json"
        rules: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))

        self._min_body_chars = min_body_chars
        self._min_word_count = min_word_count
        self._word_re = re.compile(r"\b[\w'-]+\b", flags=re.UNICODE)
        self._asset_re = re.compile(
            r"(?:\.(?:jpg|jpeg|png|gif|webp|css|js|json|svg|ico|woff2?|ttf|map|txt|pdf|mp4|webm)(?:[?#]|$)"
            r"|/_nuxt/|/api/|/wp-json/|/dokumentumok/)",
            re.IGNORECASE,
        )
        self._legal_re = re.compile(
            r"(?:impressz|adatkez|adatved|privacy|cookie|suti|felhasznalasi-feltetelek|"
            r"aszf|terms|szabalyzat|jogi|jogi-dokumentumok|gdpr)",
            re.IGNORECASE,
        )
        self._special_re = re.compile(
            r"(?:/dokumentum(?:/|$)|/keresztrejtveny(?:/|$)|/sudoku(?:/|$)|/jatek(?:/|$)|"
            r"/napirajz(?:/|$)|^https?://(?:www\.)?novekedes\.hu/s/|"
            r"^https?://(?:www\.)?index\.hu/(?:szolgalati-kozlemeny|kozossegi-moderacios-elvek|index-klub-tags)/?$|"
            r"^https?://(?:www\.)?index\.hu/mividekunk/[^/?#]+/?$)",
            re.IGNORECASE,
        )
        self._gallery_re = re.compile(
            r"(?:/galeria(?:/|$)|/fotogaleria(?:/|$)|/kepgaleria(?:/|$)|"
            r"[_-](?:foto)?galeria(?:[_/-]|$)|[_-]kepgaleria(?:[_/-]|$)|/gallery(?:/|$))",
            re.IGNORECASE,
        )
        self._liveblog_re = re.compile(
            r"(?:/elo(?:/|$)|/percrol-percre(?:/|$)|/percrl-percre(?:/|$))",
            re.IGNORECASE,
        )
        self._archive_re = re.compile(
            r"(?:/archiv|/archivum|/archive|/oldal/|/page/|/frisshirek/|[?&](?:page|paged|oldal|after)=)",
            re.IGNORECASE,
        )
        self._section_re = re.compile(
            r"(?:/tag/|/tags/|/cimke/|/cimkek/|/category/|/categories/|/author/|/authors/|"
            r"/szerzo/|/szerzok/|/rovat/|/topic/|/topics/)",
            re.IGNORECASE,
        )
        self._gallery_title_re = re.compile(str(rules.get("gallery_title_regex", "")), re.IGNORECASE)
        self._liveblog_title_re = re.compile(str(rules.get("liveblog_title_regex", "")), re.IGNORECASE)
        self._article_like_types = set(IngestionDefaults.ArticleLikeJsonLdTypes)

    def non_article_reason(
        self,
        canonical_url: str,
        title: str = "",
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> Optional[str]:
        """
        Check URL, title, and JSON-LD schema exclusions before text-length evaluation.

        Arguments
        ---------
        canonical_url: str
            Canonical URL of the page.
        title: str
            Extracted page title.
        metadata: Optional[Mapping[str, Any]]
            Extraction metadata possibly containing jsonld_types.

        Returns
        -------
            Exclusion reason code string, or None when the page passes non-article filters.
        """
        url_l = clean_whitespace(canonical_url).lower()
        title_norm = clean_whitespace(title)

        if self._asset_re.search(url_l):
            return QualityExclusionReason.NON_ARTICLE_ASSET_URL.value
        if self._legal_re.search(url_l):
            return QualityExclusionReason.LEGAL_OR_POLICY_URL.value
        if self._special_re.search(url_l):
            return QualityExclusionReason.NON_ARTICLE_SPECIAL_URL.value
        if self._gallery_re.search(url_l) or (title_norm and self._gallery_title_re.search(title_norm)):
            return QualityExclusionReason.GALLERY_URL_OR_TITLE.value
        if self._liveblog_re.search(url_l) or (title_norm and self._liveblog_title_re.search(title_norm)):
            return QualityExclusionReason.LIVEBLOG_URL_OR_TITLE.value
        if self._archive_re.search(url_l):
            return QualityExclusionReason.ARCHIVE_OR_PAGINATION_URL.value
        if self._section_re.search(url_l):
            return QualityExclusionReason.SECTION_OR_INDEX_URL.value

        if metadata and isinstance((raw_types := metadata.get("jsonld_types")), list):
            normalized_types = {clean_whitespace(str(item)).lower() for item in raw_types if clean_whitespace(str(item))}
            if normalized_types and not (normalized_types & self._article_like_types):
                return QualityExclusionReason.NON_ARTICLE_SCHEMA_TYPE.value

        return None

    def evaluate(self, article: NormalizedArticle) -> QualityGateResult:
        """
        Evaluate whether a normalized article passes the research quality gate.

        Arguments
        ---------
        article: NormalizedArticle
            Normalized article document.

        Returns
        -------
            QualityGateResult specifying acceptance and any exclusion reasons.
        """
        reasons: List[str] = []
        if url_reason := self.non_article_reason(
            article.canonical_url,
            article.cleaned_title,
            article.metadata,
        ):
            reasons.append(url_reason)

        if not clean_whitespace(article.cleaned_title):
            reasons.append(QualityExclusionReason.MISSING_TITLE.value)

        cleaned_body = clean_whitespace(article.cleaned_text)
        char_count = len(cleaned_body)
        word_count = len(self._word_re.findall(cleaned_body))

        if not url_reason:
            if char_count < self._min_body_chars:
                reasons.append(QualityExclusionReason.SHORT_BODY.value)
            if word_count < self._min_word_count:
                reasons.append(QualityExclusionReason.SHORT_WORD_COUNT.value)

        return QualityGateResult(
            canonical_url=article.canonical_url,
            source_key=article.source_key,
            analysis_ready=not reasons,
            exclusion_reasons=reasons,
            char_count=char_count,
            word_count=word_count,
        )
