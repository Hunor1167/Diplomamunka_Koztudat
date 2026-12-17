"""UMAP manifold projection and HDBSCAN density-based clustering."""

from typing import List, Tuple

import hdbscan
import numpy as np
import umap

from common.models import ArticleDocument
from topic_modeling.models import ClusterAssignment, TopicModelingDefaults


class TopicClusterer:
    """
    Project L2-normalized PCA embeddings with UMAP and cluster with HDBSCAN.

    Arguments
    ---------
    n_components: int
        UMAP embedding dimensionality for HDBSCAN clustering.
    n_neighbors: int
        UMAP local neighborhood size.
    min_dist: float
        UMAP minimum inter-point distance.
    metric: str
        Distance metric used by UMAP.
    min_cluster_size: int
        HDBSCAN minimum cluster size threshold.
    min_samples: int
        HDBSCAN core density minimum samples parameter.
    cluster_selection_method: str
        HDBSCAN cluster extraction method (leaf or eom).
    seed: int
        Random seed for UMAP reproducibility.
    """

    def __init__(
        self,
        n_components: int = TopicModelingDefaults.UmapComponents,
        n_neighbors: int = TopicModelingDefaults.UmapNeighbors,
        min_dist: float = TopicModelingDefaults.UmapMinDist,
        metric: str = TopicModelingDefaults.UmapMetric,
        min_cluster_size: int = TopicModelingDefaults.HdbscanMinClusterSize,
        min_samples: int = TopicModelingDefaults.HdbscanMinSamples,
        cluster_selection_method: str = TopicModelingDefaults.HdbscanSelectionMethod,
        seed: int = 42,
    ) -> None:
        self._n_components = n_components
        self._n_neighbors = n_neighbors
        self._min_dist = min_dist
        self._metric = metric
        self._min_cluster_size = min_cluster_size
        self._min_samples = min_samples
        self._selection_method = cluster_selection_method
        self._seed = seed

    def fit_predict(
        self,
        reduced_embeddings: np.ndarray,
        articles: List[ArticleDocument],
    ) -> Tuple[np.ndarray, List[ClusterAssignment]]:
        """
        Run UMAP projection followed by HDBSCAN clustering over reduced embeddings.

        Arguments
        ---------
        reduced_embeddings: np.ndarray
            L2-normalized PCA embedding matrix.
        articles: List[ArticleDocument]
            Articles aligned row-for-row with reduced_embeddings.

        Returns
        -------
            Tuple of analytical UMAP matrix and ClusterAssignment records.
        """
        n_rows = reduced_embeddings.shape[0]
        if n_rows != len(articles):
            raise ValueError(
                f"Embedding rows ({n_rows}) must match article count ({len(articles)})."
            )

        safe_components = max(2, min(self._n_components, n_rows - 2))
        safe_neighbors = max(2, min(self._n_neighbors, n_rows - 1))

        reducer = umap.UMAP(
            n_components=safe_components,
            n_neighbors=safe_neighbors,
            min_dist=max(0.0, self._min_dist),
            metric=self._metric,
            random_state=self._seed,
            low_memory=True,
        )
        coordinates = reducer.fit_transform(reduced_embeddings).astype(np.float32)

        clusterer = hdbscan.HDBSCAN(
            min_cluster_size=max(2, self._min_cluster_size),
            min_samples=max(1, self._min_samples),
            metric="euclidean",
            cluster_selection_method=self._selection_method,
            prediction_data=False,
        )
        labels = clusterer.fit_predict(coordinates).astype(np.int32)
        probs_raw = getattr(clusterer, "probabilities_", None)
        probs = (
            np.asarray(probs_raw, dtype=np.float32)
            if probs_raw is not None
            else np.ones(shape=(n_rows,), dtype=np.float32)
        )

        assignments = [
            ClusterAssignment(
                row_index=idx,
                raw_document_id=articles[idx].raw_document_id,
                cluster_id=int(label),
                cluster_probability=round(float(prob), 6),
                is_outlier=int(label) < 0,
                umap_2d=(round(float(coordinates[idx, 0]), 6), round(float(coordinates[idx, 1]), 6)),
            )
            for idx, (label, prob) in enumerate(zip(labels, probs, strict=True))
        ]

        return coordinates, assignments
