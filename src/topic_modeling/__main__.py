"""CLI demonstration for PCA benchmarking, UMAP projection, HDBSCAN clustering, and c-TF-IDF."""

import argparse
from collections import Counter
from pathlib import Path
from typing import Dict, List

import numpy as np

from common.constants import StorageDefaults
from common.models import ArticleDocument, StageRunSummary
from common.storage import JsonFileStore
from deterministic.political_filter import PoliticalKeywordFilter
from topic_modeling.clustering import TopicClusterer
from topic_modeling.ctfidf import ClusterTermExtractor
from topic_modeling.embeddings import EmbeddingPipeline
from topic_modeling.models import TopicModelingDefaults, TopicModelingReport
from topic_modeling.pca_reduction import PcaReducer


def run_topic_modeling_demo(
    output_dir: Path,
    pca_components: int = 32,
    min_cluster_size: int = 5,
    min_samples: int = 2,
    min_political_count: int = 4,
    live_embeddings: bool = False,
) -> StageRunSummary:
    """
    Execute embedding budgeting, PCA benchmark & reduction, UMAP, HDBSCAN, and c-TF-IDF on sample data.

    Arguments
    ---------
    output_dir: Path
        Directory where topic modeling outputs are written.
    pca_components: int
        Target PCA dimension (clamped safely for small corpora; thesis full-corpus default is 1024).
    min_cluster_size: int
        HDBSCAN minimum cluster size (thesis full-corpus default is 150).
    min_samples: int
        HDBSCAN minimum samples parameter (thesis full-corpus default is 30).
    min_political_count: int
        Minimum political articles required to mark a cluster as political.
    live_embeddings: bool
        Whether to re-embed sample articles live via OpenAI instead of reading embeddings.npy.

    Returns
    -------
        StageRunSummary containing cluster, outlier, PCA, and political overlap metrics.
    """
    pkg_dir = Path(__file__).resolve().parent
    sample_dir = pkg_dir / "sample_data"
    store = JsonFileStore()

    raw_articles = store.read_json(sample_dir / "articles.json")
    articles = [ArticleDocument.model_validate(row) for row in raw_articles]

    emb_pipeline = EmbeddingPipeline()
    field_budget = emb_pipeline.compute_field_budget(articles)
    batch_path = emb_pipeline.write_batch_jsonl(articles[:5], output_dir / "sample_embedding_batch.jsonl")

    embeddings = (
        emb_pipeline.embed_live(articles)
        if live_embeddings
        else np.load(sample_dir / "embeddings.npy").astype(np.float32)
    )

    reducer = PcaReducer()
    pca_benchmark = reducer.benchmark_dimensions(embeddings, dims=(8, 16, 32, 64), knn_k=5)
    reduced_l2, eff_pca_dim, pca_explained = reducer.reduce_and_normalize(
        embeddings, target_components=pca_components
    )

    clusterer = TopicClusterer(
        n_components=TopicModelingDefaults.UmapComponents,
        n_neighbors=10,
        min_dist=TopicModelingDefaults.UmapMinDist,
        metric=TopicModelingDefaults.UmapMetric,
        min_cluster_size=min_cluster_size,
        min_samples=min_samples,
        cluster_selection_method=TopicModelingDefaults.HdbscanSelectionMethod,
    )
    _, assignments = clusterer.fit_predict(reduced_l2, articles)

    political_filter = PoliticalKeywordFilter()
    political_flags: Dict[str, bool] = {
        article.raw_document_id: political_filter.evaluate_article(article, include_body=True).political_subset_label
        for article in articles
    }

    term_extractor = ClusterTermExtractor()
    clusters = term_extractor.extract_cluster_summaries(
        articles,
        assignments,
        political_flags,
        min_political_count=min_political_count,
        min_political_share=TopicModelingDefaults.PoliticalOverlapMinShare,
    )

    cluster_counts = Counter(a.cluster_id for a in assignments if a.cluster_id >= 0)
    outlier_count = sum(1 for a in assignments if a.is_outlier)
    largest_size = max(cluster_counts.values()) if cluster_counts else 0
    political_clusters = [c for c in clusters if c.is_political_cluster]

    report = TopicModelingReport(
        article_count=len(articles),
        effective_pca_dim=eff_pca_dim,
        pca_explained_variance=round(pca_explained, 6),
        cluster_count=len(cluster_counts),
        outlier_count=outlier_count,
        outlier_rate=round(outlier_count / max(1, len(articles)), 4),
        largest_cluster_size=largest_size,
        largest_cluster_share=round(largest_size / max(1, len(articles)), 4),
        political_cluster_count=len(political_clusters),
        field_budget=field_budget,
        pca_benchmark=pca_benchmark,
        clusters=clusters,
    )

    report_path = store.write_json(output_dir / "topic_modeling_report.json", report.model_dump())
    assignments_path = store.write_json(
        output_dir / "cluster_assignments.json",
        [a.model_dump() for a in assignments],
    )

    return StageRunSummary(
        stage="topic_modeling",
        status="ok",
        metrics={
            "article_count": report.article_count,
            "effective_pca_dim": report.effective_pca_dim,
            "pca_explained_variance": report.pca_explained_variance,
            "cluster_count": report.cluster_count,
            "outlier_rate": report.outlier_rate,
            "political_cluster_count": report.political_cluster_count,
        },
        output_paths={
            "report_json": str(report_path),
            "assignments_json": str(assignments_path),
            "batch_jsonl": str(batch_path),
        },
    )


def main() -> None:
    """Parse CLI arguments and run the topic modeling stage demonstration."""
    parser = argparse.ArgumentParser(description="Run KozTudat topic modeling stage demo.")
    parser.add_argument("--output-dir", default=f"{StorageDefaults.DefaultOutputRoot}/topic_modeling")
    parser.add_argument("--pca-components", type=int, default=32)
    parser.add_argument("--min-cluster-size", type=int, default=5)
    parser.add_argument("--min-samples", type=int, default=2)
    parser.add_argument("--live", action="store_true", help="Generate live OpenAI embeddings.")
    args = parser.parse_args()

    summary = run_topic_modeling_demo(
        Path(args.output_dir),
        pca_components=args.pca_components,
        min_cluster_size=args.min_cluster_size,
        min_samples=args.min_samples,
        live_embeddings=args.live,
    )
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
