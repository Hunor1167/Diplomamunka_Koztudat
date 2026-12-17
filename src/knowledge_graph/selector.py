"""Targeted key-figure and party scoring selector for knowledge graph extraction."""

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from common.models import ArticleDocument
from common.text import clean_whitespace, fold_diacritics
from knowledge_graph.models import KnowledgeGraphDefaults, ScoredArticleSelection, TargetEntitySpec


class KgArticleSelector:
    """
    Score and select political articles rich in key politicians and political parties.

    Arguments
    ---------
    targets_path: Optional[Path]
        Optional path to kg_targets.json specification.
    """

    def __init__(self, targets_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        path = targets_path if targets_path is not None else base_dir / "config" / "kg_targets.json"
        raw_targets = json.loads(path.read_text(encoding="utf-8"))
        self._targets: List[TargetEntitySpec] = [TargetEntitySpec.model_validate(item) for item in raw_targets]

    def _normalize(self, value: str) -> str:
        return clean_whitespace(fold_diacritics(value))

    def _keyword_hits(self, text: str, variants: List[str]) -> int:
        haystack = f" {text} "
        hits = 0
        for variant in variants:
            if not (needle := self._normalize(variant)):
                continue
            if f" {needle} " in haystack or (needle in haystack and len(needle) >= 6):
                hits += 1

        return hits

    def score_articles(self, articles: List[ArticleDocument]) -> List[ScoredArticleSelection]:
        """
        Score articles by title hits (*8), body hits (*3), entity kind, and target overlap (*6).

        Arguments
        ---------
        articles: List[ArticleDocument]
            Candidate political articles.

        Returns
        -------
            Sorted list of ScoredArticleSelection rows containing at least one target hit.
        """
        scored: List[ScoredArticleSelection] = []
        for article in articles:
            title_norm = self._normalize(article.title)
            body_norm = self._normalize(article.analysis_text)
            matched: List[str] = []
            score = 0
            for target in self._targets:
                th = self._keyword_hits(title_norm, target.variants)
                bh = self._keyword_hits(body_norm, target.variants)
                if th or bh:
                    matched.append(target.key)
                    score += th * 8 + bh * 3 + (5 if target.kind == "person" else 3)

            if not matched:
                continue

            score += len(matched) * 6
            scored.append(
                ScoredArticleSelection(
                    raw_document_id=article.raw_document_id,
                    source_key=article.source_key,
                    canonical_url=article.canonical_url,
                    published_at=article.published_at,
                    title=article.title,
                    analysis_text=article.analysis_text,
                    selection_score=score,
                    matched_targets=matched,
                )
            )

        scored.sort(
            key=lambda row: (
                -row.selection_score,
                -len(row.matched_targets),
                row.published_at,
                row.canonical_url,
            )
        )

        return scored

    def select_subset(
        self,
        articles: List[ArticleDocument],
        limit: int = KnowledgeGraphDefaults.DefaultSelectionLimit,
        min_per_target: int = KnowledgeGraphDefaults.DefaultMinPerTarget,
    ) -> Tuple[List[ScoredArticleSelection], Dict[str, int]]:
        """
        Select up to limit articles while enforcing minimum representation per target entity.

        Arguments
        ---------
        articles: List[ArticleDocument]
            Candidate political articles.
        limit: int
            Maximum number of articles to select.
        min_per_target: int
            Minimum quota per target politician or party when available.

        Returns
        -------
            Tuple of selected ScoredArticleSelection rows and per-target count dictionary.
        """
        scored = self.score_articles(articles)
        selected: List[ScoredArticleSelection] = []
        selected_ids = set()
        per_target_counts: Dict[str, int] = {target.key: 0 for target in self._targets}

        by_target: Dict[str, List[ScoredArticleSelection]] = {target.key: [] for target in self._targets}
        for row in scored:
            for key in row.matched_targets:
                by_target[key].append(row)

        for target in self._targets:
            for row in by_target[target.key]:
                if row.raw_document_id in selected_ids:
                    continue
                if per_target_counts[target.key] >= min_per_target or len(selected) >= limit:
                    break
                selected.append(row)
                selected_ids.add(row.raw_document_id)
                for matched in row.matched_targets:
                    per_target_counts[matched] += 1
            if len(selected) >= limit:
                break

        if len(selected) < limit:
            remaining = [row for row in scored if row.raw_document_id not in selected_ids]
            remaining.sort(key=lambda r: (-r.selection_score - len(r.matched_targets) * 4, -len(r.matched_targets)))
            for row in remaining:
                if len(selected) >= limit:
                    break
                selected.append(row)
                selected_ids.add(row.raw_document_id)
                for matched in row.matched_targets:
                    per_target_counts[matched] += 1

        return selected[:limit], per_target_counts
