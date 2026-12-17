"""Compressed and plain raw HTML persistence under date-partitioned paths."""

from datetime import UTC, datetime
import gzip
import hashlib
from pathlib import Path
from typing import Optional

from scraping.models import RawCompression, RawStoredFile


class RawHtmlStore:
    """
    Write and read date-partitioned raw HTML payloads with optional gzip compression.

    Arguments
    ---------
    storage_root: Path
        Base directory for persisted raw HTML files.
    """

    def __init__(self, storage_root: Path) -> None:
        self._storage_root = storage_root
        self._gzip_magic = b"\x1f\x8b"

    def _normalize_compression(self, value: Optional[str]) -> RawCompression:
        normalized = (value or "").strip().lower()
        match normalized:
            case "" | "gzip" | "gz":
                return RawCompression.GZIP
            case "none":
                return RawCompression.NONE
            case _:
                raise ValueError(f"Unsupported raw payload compression: {value}")

    def build_relative_path(
        self,
        source_key: str,
        canonical_url_hash: str,
        timestamp: Optional[datetime] = None,
        compression: RawCompression = RawCompression.GZIP,
    ) -> str:
        """
        Construct the deterministic storage-relative path for a raw HTML document.

        Arguments
        ---------
        source_key: str
            Originating source identifier.
        canonical_url_hash: str
            SHA-256 hex digest of the canonical article URL.
        timestamp: Optional[datetime]
            UTC timestamp used for YYYY/MM/DD partitioning.
        compression: RawCompression
            Compression suffix policy.

        Returns
        -------
            Forward-slash relative file path string.
        """
        ts = timestamp if timestamp is not None else datetime.now(UTC)
        stamp = ts.strftime("%Y%m%dT%H%M%S")
        base_path = f"{source_key}/{ts.strftime('%Y')}/{ts.strftime('%m')}/{ts.strftime('%d')}/{stamp}_{canonical_url_hash[:16]}.html"

        return f"{base_path}.gz" if compression == RawCompression.GZIP else base_path

    def write_html(
        self,
        source_key: str,
        canonical_url_hash: str,
        html_content: str,
        timestamp: Optional[datetime] = None,
        compression: str = "gzip",
    ) -> RawStoredFile:
        """
        Persist raw HTML content to disk using gzip or uncompressed UTF-8 bytes.

        Arguments
        ---------
        source_key: str
            Originating source identifier.
        canonical_url_hash: str
            SHA-256 hex digest of the canonical article URL.
        html_content: str
            Raw HTML string to store.
        timestamp: Optional[datetime]
            Optional UTC partition timestamp.
        compression: str
            Compression mode ("gzip" or "none").

        Returns
        -------
            RawStoredFile metadata describing the persisted file.
        """
        mode = self._normalize_compression(compression)
        relative_path = self.build_relative_path(source_key, canonical_url_hash, timestamp, mode)
        full_path = self._storage_root / relative_path
        full_path.parent.mkdir(parents=True, exist_ok=True)

        payload = html_content.encode("utf-8")
        stored_payload = gzip.compress(payload) if mode == RawCompression.GZIP else payload
        full_path.write_bytes(stored_payload)

        return RawStoredFile(
            relative_path=relative_path,
            payload_size_bytes=len(stored_payload),
            payload_size_original_bytes=len(payload),
            content_hash=hashlib.sha256(payload).hexdigest(),
            compression=mode,
        )

    def read_html(self, relative_path: str, compression: Optional[str] = None) -> str:
        """
        Read and decode raw HTML from either gzip-compressed or plain files.

        Arguments
        ---------
        relative_path: str
            Path relative to storage_root.
        compression: Optional[str]
            Optional explicit compression override.

        Returns
        -------
            Decoded UTF-8 HTML string.
        """
        full_path = self._storage_root / relative_path
        payload = full_path.read_bytes()
        mode = self._normalize_compression(compression) if compression is not None else None
        if mode == RawCompression.GZIP or full_path.suffix.lower() == ".gz" or payload.startswith(self._gzip_magic):
            payload = gzip.decompress(payload)

        return payload.decode("utf-8", errors="replace")
