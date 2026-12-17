"""Models and constants for embeddings, dimensionality reduction, clustering, and c-TF-IDF."""

from dataclasses import dataclass
from typing import Final, List, Tuple

from pydantic import BaseModel, Field


@dataclass
class TopicModelingDefaults:
    """
    Production thesis parameters for embeddings, PCA, UMAP, HDBSCAN, and c-TF-IDF.

    Arguments
    ---------
    EmbeddingModel: str
        OpenAI embedding model identifier.
    EmbeddingDimensions: int
        Output dimensionality of text-embedding-3-small vectors.
    MaxInputTokens: int
        Maximum token window per embedding request.
    BatchPricePer1MTokensUsd: float
        Batch API price per one million tokens for text-embedding-3-small.
    PcaBenchmarkDims: Tuple[int, ...]
        Candidate PCA cut points evaluated in Thesis Table 5.
    PcaComponents: int
        Selected PCA dimension cut point.
    UmapComponents: int
        Target analytical UMAP dimensionality before HDBSCAN.
    UmapNeighbors: int
        UMAP neighborhood size parameter.
    UmapMinDist: float
        UMAP minimum embedding distance.
    UmapMetric: str
        UMAP distance metric applied to L2-normalized vectors.
    HdbscanMinClusterSize: int
        Minimum cluster size for full-corpus HDBSCAN.
    HdbscanMinSamples: int
        Minimum samples parameter for full-corpus HDBSCAN.
    HdbscanSelectionMethod: str
        Cluster selection mode used by HDBSCAN.
    TopTermsPerCluster: int
        Number of c-TF-IDF keywords extracted per cluster.
    PoliticalOverlapMinCount: int
        Minimum overlapping political articles required in Thesis Ch. 3.5.5.
    PoliticalOverlapMinShare: float
        Minimum political share threshold (0.50) from Thesis Ch. 3.5.5.
    """

    EmbeddingModel: Final[str] = "text-embedding-3-small"
    EmbeddingDimensions: Final[int] = 1536
    MaxInputTokens: Final[int] = 8192
    BatchPricePer1MTokensUsd: Final[float] = 0.01
    PcaBenchmarkDims: Final[Tuple[int, ...]] = (512, 758, 1024, 1536)
    PcaComponents: Final[int] = 1024
    UmapComponents: Final[int] = 10
    UmapNeighbors: Final[int] = 15
    UmapMinDist: Final[float] = 0.0
    UmapMetric: Final[str] = "cosine"
    HdbscanMinClusterSize: Final[int] = 150
    HdbscanMinSamples: Final[int] = 30
    HdbscanSelectionMethod: Final[str] = "leaf"
    TopTermsPerCluster: Final[int] = 15
    PoliticalOverlapMinCount: Final[int] = 600
    PoliticalOverlapMinShare: Final[float] = 0.50


class EmbeddingFieldBudget(BaseModel):
    """
    Character and token budget metrics across article fields (Thesis Table 2).

    Arguments
    ---------
    article_count: int
        Number of articles measured.
    title_chars: int
        Total title character count.
    title_tokens: int
        Total title token count.
    description_chars: int
        Total description character count.
    description_tokens: int
        Total description token count.
    cleaned_body_chars: int
        Total cleaned body character count.
    cleaned_body_tokens: int
        Total cleaned body token count.
    estimated_batch_cost_usd: float
        Estimated OpenAI Batch API embedding cost in USD.
    """

    article_count: int
    title_chars: int
    title_tokens: int
    description_chars: int
    description_tokens: int
    cleaned_body_chars: int
    cleaned_body_tokens: int
    estimated_batch_cost_usd: float


class PcaBenchmarkRow(BaseModel):
    """
    Reconstruction and neighborhood retention metrics for one PCA target dimension.

    Arguments
    ---------
    requested_pca_dim: int
        Requested target PCA dimensionality.
    effective_pca_dim: int
        Clamped effective PCA dimensionality given sample matrix shape.
    explained_variance_ratio: float
        Cumulative explained variance ratio.
    relative_reconstruction_error: float
        Relative L2 reconstruction error.
    neighbor_overlap: float
        Mean k-nearest-neighbor overlap against the original space.
    """

    requested_pca_dim: int
    effective_pca_dim: int
    explained_variance_ratio: float
    relative_reconstruction_error: float
    neighbor_overlap: float


class ClusterAssignment(BaseModel):
    """
    Cluster assignment and membership probability for a single embedded article.

    Arguments
    ---------
    row_index: int
        Zero-based row position in the embedding matrix.
    raw_document_id: str
        Article document identifier.
    cluster_id: int
        Assigned HDBSCAN cluster label (-1 indicates noise/outlier).
    cluster_probability: float
        HDBSCAN cluster membership probability.
    is_outlier: bool
        True when cluster_id < 0.
    umap_2d: Tuple[float, float]
        Two-dimensional UMAP projection coordinates.
    """

    row_index: int
    raw_document_id: str
    cluster_id: int
    cluster_probability: float
    is_outlier: bool
    umap_2d: Tuple[float, float]


class ClusterTerm(BaseModel):
    """
    Ranked c-TF-IDF keyword inside a topic cluster.

    Arguments
    ---------
    term: str
        Extracted cluster keyword token.
    score: float
        Class-based TF-IDF weight.
    """

    term: str
    score: float


class TopicClusterSummary(BaseModel):
    """
    Interpreted HDBSCAN topic cluster with c-TF-IDF keywords and political overlap stats.

    Arguments
    ---------
    cluster_id: int
        HDBSCAN cluster identifier.
    document_count: int
        Total articles assigned to this cluster.
    political_count: int
        Articles within the cluster flagged as political.
    political_share: float
        Fraction of cluster articles flagged as political.
    is_political_cluster: bool
        True when political overlap thresholds are satisfied.
    top_terms: List[ClusterTerm]
        Highest-scoring c-TF-IDF terms characterizing the cluster.
    representative_urls: List[str]
        Sample URLs of highest-probability cluster members.
    """

    cluster_id: int
    document_count: int
    political_count: int
    political_share: float
    is_political_cluster: bool
    top_terms: List[ClusterTerm] = Field(default_factory=list)
    representative_urls: List[str] = Field(default_factory=list)


class TopicModelingReport(BaseModel):
    """
    End-to-end topic modeling summary matching Thesis Ch. 3.5 outputs.

    Arguments
    ---------
    article_count: int
        Total embedded articles processed.
    effective_pca_dim: int
        PCA dimension applied before L2 normalization.
    pca_explained_variance: float
        Cumulative explained variance retained by PCA.
    cluster_count: int
        Number of discovered non-noise HDBSCAN clusters.
    outlier_count: int
        Number of articles labeled as noise (-1).
    outlier_rate: float
        Proportion of articles labeled as noise.
    largest_cluster_size: int
        Member count of the largest non-noise cluster.
    largest_cluster_share: float
        Proportion of corpus in the largest cluster.
    political_cluster_count: int
        Count of clusters meeting political overlap criteria.
    field_budget: EmbeddingFieldBudget
        Token and character budget stats.
    pca_benchmark: List[PcaBenchmarkRow]
        PCA cut-point comparison rows.
    clusters: List[TopicClusterSummary]
        Detailed cluster summaries ordered by size.
    """

    article_count: int
    effective_pca_dim: int
    pca_explained_variance: float
    cluster_count: int
    outlier_count: int
    outlier_rate: float
    largest_cluster_size: int
    largest_cluster_share: float
    political_cluster_count: int
    field_budget: EmbeddingFieldBudget
    pca_benchmark: List[PcaBenchmarkRow] = Field(default_factory=list)
    clusters: List[TopicClusterSummary] = Field(default_factory=list)
