"""PCA cut-point benchmarking, IncrementalPCA dimensionality reduction, and L2 normalization."""

from typing import List, Sequence, Tuple

import numpy as np
from sklearn.decomposition import IncrementalPCA, PCA
from sklearn.neighbors import NearestNeighbors

from topic_modeling.models import PcaBenchmarkRow, TopicModelingDefaults


class PcaReducer:
    """
    Benchmark PCA cut points and compute L2-normalized reduced embeddings.

    Arguments
    ---------
    seed: int
        Random seed used by randomized PCA solvers.
    """

    def __init__(self, seed: int = 42) -> None:
        self._seed = seed

    def _neighbor_indices(self, matrix: np.ndarray, knn_k: int) -> np.ndarray:
        effective_k = max(2, min(knn_k + 1, matrix.shape[0]))
        model = NearestNeighbors(n_neighbors=effective_k, metric="cosine")
        model.fit(matrix)
        _, indices = model.kneighbors(matrix)

        return indices[:, 1:]

    def _neighbor_overlap(self, base_neighbors: np.ndarray, reduced: np.ndarray, knn_k: int) -> float:
        reduced_neighbors = self._neighbor_indices(reduced, knn_k)
        overlaps: List[float] = []
        for base_row, red_row in zip(base_neighbors, reduced_neighbors, strict=True):
            base_set = {int(v) for v in base_row.tolist()}
            red_set = {int(v) for v in red_row.tolist()}
            overlaps.append(len(base_set & red_set) / max(1, len(base_set)))

        return float(np.mean(np.asarray(overlaps, dtype=np.float64)))

    def normalize_l2(self, matrix: np.ndarray) -> np.ndarray:
        """
        Apply row-wise L2 normalization so cosine similarity aligns with Euclidean orientation.

        Arguments
        ---------
        matrix: np.ndarray
            2D float array of shape (n_samples, n_features).

        Returns
        -------
            Row-wise unit-norm float32 numpy array.
        """
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        safe_norms = np.where(norms == 0.0, 1.0, norms)

        return (matrix / safe_norms).astype(np.float32)

    def benchmark_dimensions(
        self,
        matrix: np.ndarray,
        dims: Sequence[int] = TopicModelingDefaults.PcaBenchmarkDims,
        knn_k: int = 10,
    ) -> List[PcaBenchmarkRow]:
        """
        Evaluate explained variance, reconstruction error, and k-NN retention across PCA dimensions.

        Arguments
        ---------
        matrix: np.ndarray
            Original high-dimensional embedding matrix.
        dims: Sequence[int]
            Candidate PCA target dimensions.
        knn_k: int
            Number of cosine nearest neighbors compared per article.

        Returns
        -------
            List of PcaBenchmarkRow diagnostics per candidate dimension.
        """
        work = matrix.astype(np.float32)
        base_norm = float(np.linalg.norm(work))
        base_neighbors = self._neighbor_indices(work, knn_k)
        rows: List[PcaBenchmarkRow] = []

        for req_dim in dims:
            safe_dim = max(2, min(int(req_dim), work.shape[0] - 1, work.shape[1]))
            pca = PCA(n_components=safe_dim, svd_solver="randomized", random_state=self._seed)
            reduced = pca.fit_transform(work)
            reconstructed = pca.inverse_transform(reduced)
            rel_err = float(np.linalg.norm(work - reconstructed) / max(base_norm, 1e-12))
            overlap = self._neighbor_overlap(base_neighbors, reduced, knn_k)
            rows.append(
                PcaBenchmarkRow(
                    requested_pca_dim=int(req_dim),
                    effective_pca_dim=safe_dim,
                    explained_variance_ratio=round(float(np.sum(pca.explained_variance_ratio_)), 6),
                    relative_reconstruction_error=round(rel_err, 6),
                    neighbor_overlap=round(overlap, 6),
                )
            )

        return rows

    def reduce_and_normalize(
        self,
        matrix: np.ndarray,
        target_components: int = TopicModelingDefaults.PcaComponents,
        batch_size: int = 2000,
    ) -> Tuple[np.ndarray, int, float]:
        """
        Fit IncrementalPCA (or full PCA on small corpora), project vectors, and L2-normalize.

        Arguments
        ---------
        matrix: np.ndarray
            Input embedding matrix of shape (n_samples, n_features).
        target_components: int
            Requested output PCA dimension.
        batch_size: int
            Batch size used for IncrementalPCA streaming passes.

        Returns
        -------
            Tuple of (reduced_l2_matrix, effective_components, explained_variance_sum).
        """
        work = matrix.astype(np.float32)
        safe_dim = max(2, min(int(target_components), work.shape[0] - 1, work.shape[1]))

        if work.shape[0] <= batch_size and work.shape[0] < safe_dim * 2:
            pca = PCA(n_components=safe_dim, svd_solver="randomized", random_state=self._seed)
            reduced = pca.fit_transform(work).astype(np.float32)
            explained = float(np.sum(pca.explained_variance_ratio_))
        else:
            ipca = IncrementalPCA(n_components=safe_dim)
            for start in range(0, work.shape[0], batch_size):
                batch = work[start : start + batch_size]
                if batch.shape[0] >= safe_dim:
                    ipca.partial_fit(batch)
            if not hasattr(ipca, "components_"):
                ipca.fit(work)
            reduced = ipca.transform(work).astype(np.float32)
            explained = float(np.sum(ipca.explained_variance_ratio_))

        return self.normalize_l2(reduced), safe_dim, explained
