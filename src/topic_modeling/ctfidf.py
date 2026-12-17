"""Class-based TF-IDF (c-TF-IDF) keyword extraction and political cluster overlap scoring."""

from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
from typing import Dict, List, Optional, Set, Tuple

from common.models import ArticleDocument
from topic_modeling.models import ClusterAssignment, ClusterTerm, TopicClusterSummary, TopicModelingDefaults


class ClusterTermExtractor:
    """
    Compute c-TF-IDF cluster keywords and evaluate overlap with political article labels.

    Arguments
    ---------
    stopwords_path: Optional[Path]
        Optional path to Hungarian stopword JSON list.
    top_terms: int
        Maximum keywords retained per cluster.
    """

    def __init__(
        self,
        stopwords_path: Optional[Path] = None,
        top_terms: int = TopicModelingDefaults.TopTermsPerCluster,
    ) -> None:
        base_dir = Path(__file__).resolve().parent
        path = stopwords_path if stopwords_path is not None else base_dir / "config" / "hu_stopwords.json"
        self._stopwords: Set[str] = {str(w).lower() for w in json.loads(path.read_text(encoding="utf-8"))}
        self._top_terms = top_terms
        self._token_re = re.compile(r"\b[\w-]+\b", re.UNICODE)

    def _tokenize(self, text: str) -> List[str]:
        tokens = [token.lower() for token in self._token_re.findall(text or "")]

        return [tok for tok in tokens if len(tok) >= 3 and tok not in self._stopwords and not tok.isdigit()]

    def extract_cluster_summaries(
        self,
        articles: List[ArticleDocument],
        assignments: List[ClusterAssignment],
        political_flags: Dict[str, bool],
        min_political_count: int = TopicModelingDefaults.PoliticalOverlapMinCount,
        min_political_share: float = TopicModelingDefaults.PoliticalOverlapMinShare,
    ) -> List[TopicClusterSummary]:
        """
        Compute c-TF-IDF terms and political overlap statistics per discovered cluster.

        Arguments
        ---------
        articles: List[ArticleDocument]
            Articles matching the assignment list.
        assignments: List[ClusterAssignment]
            HDBSCAN cluster assignments per article.
        political_flags: Dict[str, bool]
            Mapping of raw_document_id to political subset boolean label.
        min_political_count: int
            Minimum political articles required to mark a cluster as political.
        min_political_share: float
            Minimum political article fraction required to mark a cluster as political.

        Returns
        -------
            List of TopicClusterSummary objects ordered by descending document count.
        """
        article_by_id = {article.raw_document_id: article for article in articles}
        members_by_cluster: Dict[int, List[ClusterAssignment]] = defaultdict(list)
        for assignment in assignments:
            if assignment.cluster_id >= 0:
                members_by_cluster[assignment.cluster_id].append(assignment)

        cluster_tf: Dict[int, Counter[str]] = {}
        cluster_doc_freq: Counter[str] = Counter()

        for cluster_id, members in members_by_cluster.items():
            token_counter: Counter[str] = Counter()
            seen_terms: Set[str] = set()
            for member in members:
                article = article_by_id.get(member.raw_document_id)
                if article is None:
                    continue
                tokens = self._tokenize(f"{article.title}\n{article.analysis_text}")
                if not tokens:
                    continue
                token_counter.update(tokens)
                seen_terms.update(tokens)
            cluster_tf[cluster_id] = token_counter
            cluster_doc_freq.update(seen_terms)

        total_clusters = max(1, len(cluster_tf))
        summaries: List[TopicClusterSummary] = []
        for cluster_id, members in sorted(
            members_by_cluster.items(), key=lambda item: (-len(item[1]), item[0])
        ):
            counter = cluster_tf.get(cluster_id, Counter())
            total_tokens = max(1, sum(counter.values()))
            scored: List[Tuple[str, float]] = [
                (
                    term,
                    (tf / total_tokens) * math.log((total_clusters + 1) / max(1, cluster_doc_freq[term])),
                )
                for term, tf in counter.items()
            ]
            scored.sort(key=lambda item: item[1], reverse=True)

            sorted_members = sorted(members, key=lambda m: m.cluster_probability, reverse=True)
            pol_count = sum(1 for m in members if political_flags.get(m.raw_document_id, False))
            doc_count = len(members)
            pol_share = pol_count / max(1, doc_count)
            rep_urls = [
                article_by_id[m.raw_document_id].canonical_url
                for m in sorted_members[:5]
                if m.raw_document_id in article_by_id
            ]

            summaries.append(
                TopicClusterSummary(
                    cluster_id=cluster_id,
                    document_count=doc_count,
                    political_count=pol_count,
                    political_share=round(pol_share, 4),
                    is_political_cluster=(pol_count >= min_political_count and pol_share >= min_political_share),
                    top_terms=[
                        ClusterTerm(term=term, score=round(score, 6))
                        for term, score in scored[: self._top_terms]
                    ],
                    representative_urls=rep_urls,
                )
            )

        return summaries
