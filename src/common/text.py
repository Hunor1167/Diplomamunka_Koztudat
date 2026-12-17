"""Deterministic text, URL canonicalization, and hashing helpers."""

import hashlib
import re
from typing import List, Tuple
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from common.constants import TextNormalizationDefaults


def clean_whitespace(value: str) -> str:
    """
    Collapse repeated whitespace runs and trim surrounding spaces.

    Arguments
    ---------
    value: str
        Input text value.

    Returns
    -------
        Single-space normalized text.
    """
    return re.sub(r"\s+", " ", value or "").strip()


def sanitize_utf8(value: str) -> str:
    """
    Remove null bytes and normalize text to valid NFC UTF-8.

    Arguments
    ---------
    value: str
        Raw input string.

    Returns
    -------
        Clean NFC-normalized UTF-8 string.
    """
    cleaned = str(value or "").replace("\x00", " ")

    return unicodedata.normalize("NFC", cleaned).encode("utf-8", errors="replace").decode("utf-8")


def fold_diacritics(value: str) -> str:
    """
    Strip Unicode combining marks and fold text to lowercase.

    Arguments
    ---------
    value: str
        Input text with potential accents.

    Returns
    -------
        Lowercase ASCII-folded string.
    """
    normalized = unicodedata.normalize("NFKD", value or "")

    return "".join(char for char in normalized if not unicodedata.combining(char)).casefold()


def normalize_alnum(value: str) -> str:
    """
    Fold diacritics and keep space-separated ASCII alphanumeric tokens.

    Arguments
    ---------
    value: str
        Input name or label.

    Returns
    -------
        Normalized alphanumeric token string.
    """
    folded = fold_diacritics(value)

    return " ".join(re.findall(r"[a-z0-9]+", folded))


def sha256_hex(value: str) -> str:
    """
    Compute the lowercase hexadecimal SHA-256 digest of a UTF-8 string.

    Arguments
    ---------
    value: str
        Input string to hash.

    Returns
    -------
        64-character hexadecimal SHA-256 digest.
    """
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical_domain(value: str) -> str:
    """
    Extract a lowercase domain name without port or leading www prefix.

    Arguments
    ---------
    value: str
        URL or hostname string.

    Returns
    -------
        Normalized domain name.
    """
    raw = clean_whitespace(value).lower()
    if not raw:
        return ""

    parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
    host = (parsed.hostname or "").strip().lower()
    if host.startswith("www."):
        return host[4:]

    return host


def normalize_url(url: str) -> str:
    """
    Canonicalize a URL by lowering scheme/host and stripping fragments and tracking params.

    Arguments
    ---------
    url: str
        Raw URL string.

    Returns
    -------
        Canonicalized URL string, or empty string when invalid.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return ""

    parts = urlsplit(cleaned)
    if not parts.scheme or not parts.netloc:
        return cleaned

    tracking_keys = set(TextNormalizationDefaults.TrackingQueryKeys)
    filtered_params: List[Tuple[str, str]] = [
        (key, val)
        for key, val in parse_qsl(parts.query, keep_blank_values=True)
        if not (key.lower().startswith("utm_") or key.lower() in tracking_keys)
    ]
    path = parts.path.rstrip("/") if parts.path != "/" else "/"

    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            path,
            urlencode(filtered_params, doseq=True),
            "",
        )
    )
