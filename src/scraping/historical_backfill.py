"""Historical backfill target loading, sitemap XML parsing, and archive URL discovery."""

import calendar
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from pathlib import Path
import random
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

import yaml

from common.text import sha256_hex
from scraping.models import (
    DiscoveredCandidate,
    DiscoveryStrategy,
    HistoricalBackfillTarget,
    ScrapingDefaults,
    SitemapDocument,
    SitemapEntry,
    SourceConfig,
)
from scraping.rss_poller import RssFeedPoller


class BackfillLinkExtractor(HTMLParser):
    """Collect href values from HTML anchor and link elements."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        """
        Extract href attributes from anchor and link elements.

        Arguments
        ---------
        tag: str
            HTML tag name.
        attrs: List[Tuple[str, Optional[str]]]
            Tag attribute pairs.
        """
        if tag.lower() not in {"a", "link"}:
            return

        for name, value in attrs:
            if name.lower() == "href" and value:
                self.links.append(value.strip())
                break


class JitteredDomainRateLimiter:
    """Rate limiter adding bounded random jitter around per-domain request intervals."""

    def __init__(self) -> None:
        self._last_request_monotonic: Dict[str, float] = {}

    def wait_for_url(self, url: str, min_interval_sec: float, jitter_sec: float) -> None:
        """
        Wait until the jittered per-domain interval has elapsed.

        Arguments
        ---------
        url: str
            Target HTTP URL.
        min_interval_sec: float
            Base delay between requests in seconds.
        jitter_sec: float
            Maximum symmetric random jitter in seconds.
        """
        hostname = (urlsplit(url).hostname or "").lower().strip()
        if not hostname:
            return

        effective_interval = max(
            0.0,
            float(min_interval_sec) + random.uniform(-float(jitter_sec), float(jitter_sec)),
        )
        now = time.monotonic()
        if (previous := self._last_request_monotonic.get(hostname)) is not None:
            remaining = effective_interval - (now - previous)
            if remaining > 0:
                time.sleep(remaining)

        self._last_request_monotonic[hostname] = time.monotonic()


class HistoricalBackfillDiscoverer:
    """
    Load historical backfill targets and discover dated article candidates from sitemaps and archives.

    Arguments
    ---------
    default_targets_path: Optional[Path]
        Optional path to historical_backfill_targets.yaml.
    """

    def __init__(self, default_targets_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        self._default_targets_path = (
            default_targets_path
            if default_targets_path is not None
            else base_dir / "config" / "historical_backfill_targets.yaml"
        )
        self._url_helper = RssFeedPoller()
        self._xml_loc_re = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.IGNORECASE | re.DOTALL)
        self._article_path_exclude_re = re.compile(
            r"/(?:tag|tags|cimke|category|categories|author|szerzo|page|oldal|rovat|topic|topics)/",
            re.IGNORECASE,
        )
        self._dated_url_re = re.compile(
            r"/20\d{2}/(?:0[1-9]|1[0-2])(?:/(?:0[1-9]|[12]\d|3[01]))?/"
            r"|/20\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?:/|$)"
            r"|/20\d{2}\.(?:0[1-9]|1[0-2])\.(?:0[1-9]|[12]\d|3[01])(?:/|$)",
            re.IGNORECASE,
        )
        self._rel_next_re = re.compile(
            r"""<(?:a|link)\b[^>]*?rel=["']next["'][^>]*?href=["']([^"']+)["']"""
            r"""|<(?:a|link)\b[^>]*?href=["']([^"']+)["'][^>]*?rel=["']next["']""",
            re.IGNORECASE,
        )
        self._non_article_slugs: Set[str] = {
            "archiv",
            "archive",
            "archivum",
            "belfold",
            "cimke",
            "culture",
            "egeszseg",
            "erdekes",
            "frisshirek",
            "gasztro",
            "gazdasag",
            "galeria",
            "hirek",
            "impresszum",
            "kulfold",
            "kultura",
            "news",
            "oldal",
            "osszes-cikk",
            "page",
            "programok",
            "rovat",
            "rovatok",
            "sport",
            "tags",
            "velemeny",
            "video",
            "videok",
        }
        self._non_article_suffixes: Tuple[str, ...] = (
            ".jpg",
            ".jpeg",
            ".png",
            ".gif",
            ".webp",
            ".css",
            ".js",
            ".json",
            ".svg",
            ".ico",
            ".woff",
            ".woff2",
            ".ttf",
            ".map",
            ".txt",
            ".pdf",
            ".mp4",
            ".webm",
            ".xml",
            ".xml.gz",
        )

    def _strip_ns(self, tag: str) -> str:
        return tag.rsplit("}", 1)[1] if "}" in tag else tag

    def _normalize_url_join(self, base_url: str, href: str) -> str:
        absolute = urljoin(base_url, href).split("#", 1)[0]

        return self._url_helper.normalize_feed_url(absolute) or absolute

    def _extract_exact_url_date(self, url: str) -> Optional[date]:
        path = urlsplit(url).path
        patterns = (
            re.compile(r"/(20\d{2})/(0[1-9]|1[0-2])/([0-2]\d|3[01])(?:/|$)"),
            re.compile(r"/(20\d{2})-(0[1-9]|1[0-2])-([0-2]\d|3[01])(?:/|$)"),
            re.compile(r"/(20\d{2})\.(0[1-9]|1[0-2])\.([0-2]\d|3[01])(?:/|$)"),
            re.compile(r"/(20\d{2})(0[1-9]|1[0-2])([0-2]\d|3[01])(?:/|[-_]|$)"),
        )
        for pattern in patterns:
            if (match := pattern.search(path)) is None:
                continue
            try:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                return None

        return None

    def _extract_url_date_range(self, url: str) -> Optional[Tuple[date, date]]:
        if (exact := self._extract_exact_url_date(url)) is not None:
            return exact, exact

        target = urlsplit(url).path or url
        for pattern in (
            re.compile(r"(?<!\d)(20\d{2})[_/-](0[1-9]|1[0-2])(?!\d)"),
            re.compile(r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])(?!\d)"),
        ):
            if (match := pattern.search(target)) is None:
                continue
            year = int(match.group(1))
            month = int(match.group(2))
            _, last_day = calendar.monthrange(year, month)

            return date(year, month, 1), date(year, month, last_day)

        return None

    def _parse_lastmod_datetime(self, raw_value: str) -> Optional[datetime]:
        normalized = raw_value.strip()
        if not normalized:
            return None

        candidate = normalized.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            try:
                parsed = datetime.fromisoformat(candidate.split("T", maxsplit=1)[0])
            except ValueError:
                return None

        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)

        return parsed.astimezone(UTC)

    def _guess_published(self, url: str, lastmod_raw: str) -> Tuple[Optional[datetime], str]:
        if (exact := self._extract_exact_url_date(url)) is not None:
            return datetime(exact.year, exact.month, exact.day, tzinfo=UTC), exact.isoformat()

        if (parsed_lastmod := self._parse_lastmod_datetime(lastmod_raw)) is not None:
            return parsed_lastmod, parsed_lastmod.isoformat()

        return None, ""

    def load_targets(
        self,
        sources: List[SourceConfig],
        targets_path: Optional[Path] = None,
    ) -> List[HistoricalBackfillTarget]:
        """
        Resolve historical backfill targets by merging source defaults with target overrides.

        Arguments
        ---------
        sources: List[SourceConfig]
            Loaded news source configurations.
        targets_path: Optional[Path]
            Optional override path for historical_backfill_targets.yaml.

        Returns
        -------
            List of resolved HistoricalBackfillTarget configurations.
        """
        path = targets_path if targets_path is not None else self._default_targets_path
        doc: Dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        defaults = doc.get("defaults") or {}
        selection = doc.get("selection") or {}
        overrides = doc.get("source_overrides") or {}
        source_by_key = {source.source_key: source for source in sources}

        default_since = date.fromisoformat(str(defaults.get("since_date", ScrapingDefaults.DefaultSinceDate)))
        default_interval = float(defaults.get("request_min_interval_sec", ScrapingDefaults.DefaultIntervalSeconds))
        default_jitter = float(defaults.get("request_jitter_sec", ScrapingDefaults.DefaultJitterSeconds))
        default_max_pages = int(defaults.get("max_archive_pages", ScrapingDefaults.DefaultMaxArchivePages))
        default_max_attempts = int(defaults.get("max_attempts", ScrapingDefaults.DefaultMaxAttempts))
        default_rate_delay = int(
            defaults.get("rate_limit_retry_delay_sec", ScrapingDefaults.DefaultRateLimitDelaySeconds)
        )

        ordered_keys: List[str] = []
        seen_keys: Set[str] = set()
        for raw_key in list(selection.get("include_source_keys") or []) + list(overrides.keys()):
            key = str(raw_key)
            if key in source_by_key and key not in seen_keys:
                seen_keys.add(key)
                ordered_keys.append(key)

        targets: List[HistoricalBackfillTarget] = []
        for source_key in ordered_keys:
            source = source_by_key[source_key]
            override = overrides.get(source_key) or {}
            strategy_raw = str(override.get("historical_strategy", DiscoveryStrategy.ARCHIVE_LISTING.value))
            seed_urls = tuple(
                self._url_helper.normalize_feed_url(str(u)) or str(u)
                for u in (
                    override.get("seed_urls")
                    or (list(source.listing_urls) if source.listing_urls else [source.feed_url])
                )
                if str(u).strip()
            )
            include_patterns = tuple(
                str(p)
                for p in (override.get("article_url_include_patterns") or source.article_url_include_patterns)
                if str(p).strip()
            )
            exclude_patterns = tuple(
                str(p)
                for p in (override.get("article_url_exclude_patterns") or source.article_url_exclude_patterns)
                if str(p).strip()
            )
            since_raw = str(override.get("since_date", default_since.isoformat()))
            targets.append(
                HistoricalBackfillTarget(
                    source_key=source.source_key,
                    display_name=source.display_name,
                    historical_strategy=DiscoveryStrategy(strategy_raw),
                    seed_urls=seed_urls,
                    since_date=date.fromisoformat(since_raw),
                    request_min_interval_sec=float(override.get("request_min_interval_sec", default_interval)),
                    request_jitter_sec=float(override.get("request_jitter_sec", default_jitter)),
                    max_archive_pages=int(override.get("max_archive_pages", default_max_pages)),
                    max_attempts=int(override.get("max_attempts", default_max_attempts)),
                    pagination_template=str(override.get("pagination_template", "")).strip(),
                    article_url_include_patterns=include_patterns,
                    article_url_exclude_patterns=exclude_patterns,
                    rate_limit_retry_delay_sec=int(
                        override.get("rate_limit_retry_delay_sec", default_rate_delay)
                    ),
                    notes=str(override.get("notes", "")).strip(),
                )
            )

        return targets

    def parse_sitemap_document(self, url: str, text: str) -> Optional[SitemapDocument]:
        """
        Parse a sitemapindex or urlset XML document.

        Arguments
        ---------
        url: str
            Sitemap source URL.
        text: str
            Raw XML document string.

        Returns
        -------
            Parsed SitemapDocument, or None when input is not a valid sitemap XML.
        """
        stripped = text.lstrip()
        if not stripped.startswith(("<?xml", "<sitemapindex", "<urlset")):
            return None

        try:
            root = ET.fromstring(stripped)
        except ET.ParseError:
            locs = tuple(
                SitemapEntry(loc=self._normalize_url_join(url, match.group(1)))
                for match in self._xml_loc_re.finditer(stripped)
            )
            if not locs:
                return None

            kind = "sitemapindex" if "<sitemapindex" in stripped.lower() else "urlset"

            return SitemapDocument(
                url=url,
                kind=kind,
                news_only="news" in stripped.lower() and kind == "urlset",
                entries=locs,
            )

        root_kind = self._strip_ns(root.tag)
        if root_kind not in {"sitemapindex", "urlset"}:
            return None

        expected_child = "sitemap" if root_kind == "sitemapindex" else "url"
        entries: List[SitemapEntry] = []
        for child in list(root):
            if self._strip_ns(child.tag) != expected_child:
                continue
            loc = ""
            lastmod = ""
            for sub in list(child):
                sub_tag = self._strip_ns(sub.tag)
                if sub_tag == "loc" and (sub.text or "").strip():
                    loc = self._normalize_url_join(url, sub.text or "")
                elif sub_tag == "lastmod" and (sub.text or "").strip():
                    lastmod = (sub.text or "").strip()
            if loc:
                entries.append(SitemapEntry(loc=loc, lastmod=lastmod))

        return SitemapDocument(
            url=url,
            kind=root_kind,
            news_only="news" in stripped.lower() and root_kind == "urlset",
            entries=tuple(entries),
        )

    def keep_url_for_since_date(self, url: str, since_date: date, lastmod_raw: str = "") -> bool:
        """
        Return whether a candidate URL or shard falls on or after the cutoff date.

        Arguments
        ---------
        url: str
            Candidate URL or sitemap shard URL.
        since_date: date
            Inclusive minimum date threshold.
        lastmod_raw: str
            Optional sitemap lastmod timestamp string.

        Returns
        -------
            True when the inferred date range overlaps or follows since_date, or is undated.
        """
        if (range_hint := self._extract_url_date_range(url)) is not None:
            return range_hint[1] >= since_date

        if (parsed_lastmod := self._parse_lastmod_datetime(lastmod_raw)) is not None:
            return parsed_lastmod.date() >= since_date

        return True

    def looks_like_article_url(self, url: str, target: HistoricalBackfillTarget) -> bool:
        """
        Apply URL path heuristics and source include/exclude regexes for article admission.

        Arguments
        ---------
        url: str
            Normalized candidate URL.
        target: HistoricalBackfillTarget
            Target source rules.

        Returns
        -------
            True when the URL matches article-page rules.
        """
        lowered = url.lower()
        path_lower = urlsplit(lowered).path
        if path_lower.endswith(self._non_article_suffixes) or self._article_path_exclude_re.search(lowered):
            return False
        if any(re.search(pattern, url) for pattern in target.article_url_exclude_patterns):
            return False
        if target.article_url_include_patterns:
            return any(re.search(pattern, url) for pattern in target.article_url_include_patterns)
        if self._dated_url_re.search(url):
            return True

        segments = [segment for segment in urlsplit(url).path.split("/") if segment]
        if not segments:
            return False

        lowered_segments = [segment.lower() for segment in segments]
        last_segment = lowered_segments[-1]
        if last_segment in self._non_article_slugs:
            return False
        if any(segment in self._non_article_slugs for segment in lowered_segments[:-1]) and len(segments) <= 2:
            return False
        if re.fullmatch(r"\d{3,}", last_segment):
            return len(segments) >= 2

        return "-" in last_segment and len(last_segment) >= 8

    def discover_from_sitemap(
        self,
        sitemap_url: str,
        xml_text: str,
        target: HistoricalBackfillTarget,
    ) -> Tuple[List[str], List[DiscoveredCandidate]]:
        """
        Extract relevant child sitemap URLs and date-filtered article candidates from XML.

        Arguments
        ---------
        sitemap_url: str
            Origin URL of the sitemap XML.
        xml_text: str
            Raw sitemap XML text.
        target: HistoricalBackfillTarget
            Target source configuration and since_date cutoff.

        Returns
        -------
            Tuple of child sitemap URLs and accepted DiscoveredCandidate objects.
        """
        doc = self.parse_sitemap_document(sitemap_url, xml_text)
        if doc is None:
            return [], []

        if doc.kind == "sitemapindex":
            child_sitemaps = [
                entry.loc
                for entry in doc.entries
                if self.keep_url_for_since_date(entry.loc, target.since_date, entry.lastmod)
            ]

            return child_sitemaps, []

        candidates: List[DiscoveredCandidate] = []
        for entry in doc.entries:
            if not self.looks_like_article_url(entry.loc, target):
                continue
            if not self.keep_url_for_since_date(entry.loc, target.since_date, entry.lastmod):
                continue
            pub_dt, pub_raw = self._guess_published(entry.loc, entry.lastmod)
            candidates.append(
                DiscoveredCandidate(
                    canonical_url=entry.loc,
                    canonical_url_hash=sha256_hex(entry.loc),
                    published_at=pub_dt,
                    published_at_raw=pub_raw,
                    discovered_via="sitemap_urlset",
                )
            )

        return [], candidates

    def extract_rel_next_urls(self, base_url: str, html_text: str) -> List[str]:
        """
        Extract rel="next" pagination links from an archive HTML page.

        Arguments
        ---------
        base_url: str
            Originating archive page URL.
        html_text: str
            Archive page HTML string.

        Returns
        -------
            Deduplicated list of normalized next-page URLs.
        """
        next_urls: List[str] = []
        seen: Set[str] = set()
        for match in self._rel_next_re.finditer(html_text):
            if not (href := (match.group(1) or match.group(2) or "")):
                continue
            absolute = self._normalize_url_join(base_url, href)
            if absolute not in seen:
                seen.add(absolute)
                next_urls.append(absolute)

        return next_urls
