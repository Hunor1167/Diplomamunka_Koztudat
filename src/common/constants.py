"""Shared constants-namespace dataclasses and enumerations."""

from dataclasses import dataclass
from typing import Final, Tuple


@dataclass
class HttpClientDefaults:
    """
    Default HTTP request settings for feed and article retrieval.

    Arguments
    ---------
    UserAgent: str
        Browser-compatible User-Agent header string.
    TimeoutSeconds: int
        Default network request timeout in seconds.
    """

    UserAgent: Final[str] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/141.0.0.0 Safari/537.36"
    )
    TimeoutSeconds: Final[int] = 20


@dataclass
class TextNormalizationDefaults:
    """
    Constants used across URL canonicalization and text normalization.

    Arguments
    ---------
    TrackingQueryKeys: Tuple[str, ...]
        URL query parameter keys stripped during canonicalization.
    """

    TrackingQueryKeys: Final[Tuple[str, ...]] = (
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
    )


@dataclass
class StorageDefaults:
    """
    Default output directory and file encoding constants.

    Arguments
    ---------
    DefaultOutputRoot: str
        Relative path for generated pipeline output artifacts.
    Encoding: str
        Default character encoding for text files.
    """

    DefaultOutputRoot: Final[str] = "outputs"
    Encoding: Final[str] = "utf-8"
