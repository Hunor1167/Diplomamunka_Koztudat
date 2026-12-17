"""High-recall political subset filtering over title, keywords, description, and section metadata."""

from pathlib import Path
import re
from typing import Dict, List, Optional, Set, Tuple

import yaml

from common.models import ArticleDocument
from common.text import fold_diacritics
from deterministic.models import PoliticalMatchResult, PoliticalRulesConfig


class PoliticalKeywordFilter:
    """
    Evaluate articles against accent-folded political keyword groups and section rules.

    Arguments
    ---------
    rules_path: Optional[Path]
        Optional path to political_subset_rules.yaml.
    """

    def __init__(self, rules_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        path = rules_path if rules_path is not None else base_dir / "config" / "political_subset_rules.yaml"
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

        self._rules = PoliticalRulesConfig(
            version=str(doc.get("version", "unknown")),
            always_include_source_keys=[str(item) for item in (doc.get("always_include_source_keys") or [])],
            section_include_patterns=[str(p) for p in (doc.get("section_include_patterns") or [])],
            section_exclude_patterns=[str(p) for p in (doc.get("section_exclude_patterns") or [])],
            keyword_groups={
                str(group): [fold_diacritics(str(item)) for item in values]
                for group, values in (doc.get("title_or_body_keywords") or {}).items()
            },
            cluster_political_term_threshold=int(doc.get("cluster_political_term_threshold", 3)),
            keyword_rescue_min_hits=int(doc.get("keyword_rescue_min_hits", 1)),
        )
        self._section_include_re = [re.compile(p) for p in self._rules.section_include_patterns]
        self._section_exclude_re = [re.compile(p) for p in self._rules.section_exclude_patterns]
        self._always_sources: Set[str] = set(self._rules.always_include_source_keys)
        self._matcher_re, self._group_map = self._build_keyword_matcher(self._rules.keyword_groups)

    def _build_keyword_matcher(
        self,
        keyword_groups: Dict[str, List[str]],
    ) -> Tuple[re.Pattern[str], Dict[str, Tuple[str, str]]]:
        specs: List[Tuple[str, str]] = []
        seen: Set[Tuple[str, str]] = set()
        for group, keywords in keyword_groups.items():
            for keyword in keywords:
                spec = (group, fold_diacritics(keyword))
                if spec not in seen:
                    seen.add(spec)
                    specs.append(spec)
        specs.sort(key=lambda item: (-len(item[1]), item[1]))

        group_map: Dict[str, Tuple[str, str]] = {}
        parts: List[str] = []
        for idx, (group, keyword) in enumerate(specs):
            group_name = f"k{idx}"
            escaped = re.escape(keyword).replace(r"\ ", r"\s+")
            parts.append(rf"(?P<{group_name}>(?<!\w){escaped}(?!\w))")
            group_map[group_name] = (group, keyword)

        if not parts:
            return re.compile(r"$^"), {}

        return re.compile("|".join(parts)), group_map

    def _section_matches(self, section: str, patterns: List[re.Pattern[str]]) -> bool:
        folded = fold_diacritics(section)

        return any(pattern.search(folded) for pattern in patterns)

    def _collect_keyword_hits(self, text: str) -> Dict[str, List[str]]:
        folded = fold_diacritics(text)
        hits: Dict[str, Set[str]] = {}
        for match in self._matcher_re.finditer(folded):
            if not (group_name := match.lastgroup):
                continue
            group, keyword = self._group_map[group_name]
            hits.setdefault(group, set()).add(keyword)

        return {group: sorted(terms) for group, terms in hits.items()}

    def get_rules(self) -> PoliticalRulesConfig:
        """Return the loaded PoliticalRulesConfig model."""
        return self._rules

    def evaluate_article(
        self,
        article: ArticleDocument,
        include_body: bool = False,
        cluster_is_political: bool = False,
    ) -> PoliticalMatchResult:
        """
        Classify a single article as political or non-political using metadata and keyword rules.

        Arguments
        ---------
        article: ArticleDocument
            Input article metadata and text.
        include_body: bool
            Whether to scan full analysis_text in addition to title, keywords, and description.
        cluster_is_political: bool
            Optional signal from topic-modeling cluster overlap.

        Returns
        -------
            PoliticalMatchResult containing boolean inclusion decision and matched keywords.
        """
        reasons: List[str] = []
        if article.source_key in self._always_sources:
            reasons.append("source_key")
        if article.section and self._section_matches(article.section, self._section_exclude_re):
            reasons.append("section_exclude")
        elif article.section and self._section_matches(article.section, self._section_include_re):
            reasons.append("section_include")
        if cluster_is_political:
            reasons.append("political_cluster")

        surface_parts = [article.title, article.keywords, article.description]
        if include_body:
            surface_parts.append(article.analysis_text)
        group_hits = self._collect_keyword_hits("\n".join(part for part in surface_parts if part))
        total_hits = sum(len(terms) for terms in group_hits.values())
        if total_hits >= self._rules.keyword_rescue_min_hits:
            reasons.append("keyword_rescue")

        included = "section_exclude" not in reasons and any(
            reason in reasons
            for reason in ("source_key", "section_include", "political_cluster", "keyword_rescue")
        )

        return PoliticalMatchResult(
            raw_document_id=article.raw_document_id,
            source_key=article.source_key,
            canonical_url=article.canonical_url,
            published_at=article.published_at,
            political_subset_label=included,
            selection_reasons=reasons,
            group_hits=group_hits,
            total_keyword_hits=total_hits,
        )

    def filter_corpus(
        self,
        articles: List[ArticleDocument],
        include_body: bool = False,
    ) -> List[PoliticalMatchResult]:
        """
        Evaluate a list of articles against political filtering rules.

        Arguments
        ---------
        articles: List[ArticleDocument]
            Articles to evaluate.
        include_body: bool
            Whether to include article body text during keyword matching.

        Returns
        -------
            Ordered list of PoliticalMatchResult items.
        """
        return [self.evaluate_article(article, include_body=include_body) for article in articles]
