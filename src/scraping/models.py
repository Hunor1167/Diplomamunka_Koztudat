"""Models, enumerations, and constants for source configuration and scraping."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Final, List, Optional, Tuple

from pydantic import BaseModel, Field


class SourceType(StrEnum):
    """Supported ingestion source types."""

    RSS = "rss"
    LISTING_SCRAPE = "listing_scrape"


class DiscoveryStrategy(StrEnum):
    """Historical URL discovery strategies."""

    SITEMAP_INDEX = "sitemap_index"
    NEWS_SITEMAP_ONLY = "news_sitemap_only"
    ARCHIVE_LISTING = "archive_listing"
    RSS_ONLY_NO_HISTORY = "rss_only_no_history"
    BLOCKED_OR_UNCLEAR = "blocked_or_unclear"


class RawCompression(StrEnum):
    """Supported raw HTML payload compression formats."""

    GZIP = "gzip"
    NONE = "none"


@dataclass
class ScrapingDefaults:
    """
    Constants governing feed polling, backfill pacing, and storage limits.

    Arguments
    ---------
    PerSourceDedupeLimit: int
        Maximum recent entry UIDs cached per source.
    GlobalUrlDedupeLimit: int
        Maximum canonical URL hashes cached globally.
    MaxBackfillResponseBytes: int
        Maximum HTTP payload byte length read during backfill.
    DefaultSinceDate: str
        Default historical backfill start date (ISO-8601).
    DefaultIntervalSeconds: float
        Default minimum interval between requests per domain.
    DefaultJitterSeconds: float
        Random jitter applied around request intervals.
    DefaultMaxArchivePages: int
        Maximum archive pagination pages visited per seed.
    DefaultMaxAttempts: int
        Maximum retry attempts for failed historical fetches.
    DefaultRateLimitDelaySeconds: int
        Cooldown delay after HTTP 429 responses.
    """

    PerSourceDedupeLimit: Final[int] = 5000
    GlobalUrlDedupeLimit: Final[int] = 20000
    MaxBackfillResponseBytes: Final[int] = 2500000
    DefaultSinceDate: Final[str] = "2024-02-10"
    DefaultIntervalSeconds: Final[float] = 2.0
    DefaultJitterSeconds: Final[float] = 0.1
    DefaultMaxArchivePages: Final[int] = 5000
    DefaultMaxAttempts: Final[int] = 8
    DefaultRateLimitDelaySeconds: Final[int] = 900


class SourceConfig(BaseModel):
    """
    Configuration entry for a single news portal feed or listing scraper.

    Arguments
    ---------
    source_key: str
        Unique stable identifier for the source.
    display_name: str
        Human-readable outlet title.
    source_type: SourceType
        Feed or listing scrape mode.
    parser_profile: str
        Parser family profile name.
    feed_url: str
        RSS or Atom feed endpoint URL.
    listing_urls: Tuple[str, ...]
        Listing page URLs for non-RSS sources.
    allowed_domains: Tuple[str, ...]
        Permitted destination hostnames for discovered links.
    article_url_include_patterns: Tuple[str, ...]
        Regex patterns required for article URL admission.
    article_url_exclude_patterns: Tuple[str, ...]
        Regex patterns excluding non-article URLs.
    max_listing_links: int
        Maximum candidate links extracted per listing page.
    max_articles_per_poll: int
        Maximum articles fetched per polling cycle.
    request_min_interval_sec: float
        Minimum delay between HTTP requests to the same domain.
    store_raw_html: bool
        Whether raw article HTML is persisted on disk.
    enabled: bool
        Whether the source is active.
    poll_interval_sec: int
        Seconds between scheduled feed polls.
    http_timeout_sec: int
        HTTP socket timeout in seconds.
    dedupe_strategy: str
        Identifier deduplication policy.
    notes: str
        Optional operational notes.
    """

    source_key: str
    display_name: str
    source_type: SourceType
    parser_profile: str
    feed_url: str = ""
    listing_urls: Tuple[str, ...] = ()
    allowed_domains: Tuple[str, ...] = ()
    article_url_include_patterns: Tuple[str, ...] = ()
    article_url_exclude_patterns: Tuple[str, ...] = ()
    max_listing_links: int = 60
    max_articles_per_poll: int = 10
    request_min_interval_sec: float = 5.0
    store_raw_html: bool = False
    enabled: bool = True
    poll_interval_sec: int = 600
    http_timeout_sec: int = 20
    dedupe_strategy: str = "guid_preferred"
    notes: str = ""


class FeedItem(BaseModel):
    """
    Single normalized entry parsed from an RSS or Atom feed.

    Arguments
    ---------
    source_key: str
        Originating source identifier.
    title: str
        Item headline text.
    canonical_url: str
        Canonicalized article URL.
    canonical_url_hash: str
        SHA-256 hash of canonical_url.
    guid: str
        Feed-provided GUID or Atom entry ID.
    published_at: str
        Normalized UTC timestamp string.
    description: str
        Item summary or lead text.
    content_html: str
        Embedded HTML snippet if provided by the feed.
    entry_uid: str
        Stable entry identifier derived from GUID or composite hash.
    """

    source_key: str
    title: str
    canonical_url: str
    canonical_url_hash: str
    guid: str = ""
    published_at: str = ""
    description: str = ""
    content_html: str = ""
    entry_uid: str


class FeedPollResult(BaseModel):
    """
    Outcome of polling a single RSS or listing source once.

    Arguments
    ---------
    source_key: str
        Polled source identifier.
    feed_url: str
        Target feed or listing URL.
    http_status: int
        HTTP response status code, or 0 on transport error.
    item_count: int
        Total entries parsed.
    new_item_count: int
        Unseen entries retained after deduplication.
    duplicate_item_count: int
        Entries skipped as duplicates.
    items: List[FeedItem]
        Newly discovered feed items.
    error: str
        Error diagnostic when polling failed.
    latest_entry_uid: str
        UID of the newest parsed item.
    latest_published_at: str
        Timestamp of the newest parsed item.
    """

    source_key: str
    feed_url: str
    http_status: int
    item_count: int
    new_item_count: int
    duplicate_item_count: int
    items: List[FeedItem] = Field(default_factory=list)
    error: str = ""
    latest_entry_uid: str = ""
    latest_published_at: str = ""


class ScrapedArticleHtml(BaseModel):
    """
    Fetched raw HTML payload paired with canonical URL metadata.

    Arguments
    ---------
    source_key: str
        Originating source identifier.
    canonical_url: str
        Canonical article URL.
    canonical_url_hash: str
        SHA-256 hash of canonical_url.
    entry_uid: str
        Stable entry identifier.
    title: str
        HTML title tag value if present.
    published_at: str
        Meta publication timestamp if present.
    html_content: str
        Raw HTML document string.
    """

    source_key: str
    canonical_url: str
    canonical_url_hash: str
    entry_uid: str
    title: str = ""
    published_at: str = ""
    html_content: str


class ListingScrapeResult(BaseModel):
    """
    Outcome of scraping one listing-based source.

    Arguments
    ---------
    poll_result: FeedPollResult
        Summary poll result compatible with RSS polls.
    scraped_articles: List[ScrapedArticleHtml]
        Newly downloaded article HTML documents.
    listing_page_count: int
        Number of listing pages fetched.
    candidate_url_count: int
        Total candidate URLs discovered before per-poll capping.
    """

    poll_result: FeedPollResult
    scraped_articles: List[ScrapedArticleHtml] = Field(default_factory=list)
    listing_page_count: int = 0
    candidate_url_count: int = 0


class SitemapEntry(BaseModel):
    """
    Single entry parsed from an XML sitemap index or urlset.

    Arguments
    ---------
    loc: str
        Entry URL.
    lastmod: str
        Optional last modification timestamp string.
    """

    loc: str
    lastmod: str = ""


class SitemapDocument(BaseModel):
    """
    Parsed XML sitemap index or urlset document.

    Arguments
    ---------
    url: str
        Source URL of the sitemap XML.
    kind: str
        Document root type (sitemapindex or urlset).
    news_only: bool
        Whether the sitemap uses Google News tags.
    entries: Tuple[SitemapEntry, ...]
        Extracted sitemap entries.
    """

    url: str
    kind: str
    news_only: bool = False
    entries: Tuple[SitemapEntry, ...] = ()


class HistoricalBackfillTarget(BaseModel):
    """
    Resolved historical collection configuration for one news source.

    Arguments
    ---------
    source_key: str
        Configured source identifier.
    display_name: str
        Outlet display name.
    historical_strategy: DiscoveryStrategy
        Discovery strategy (sitemap_index or archive_listing).
    seed_urls: Tuple[str, ...]
        Starting sitemap or archive URLs.
    since_date: date
        Earliest publication date included in backfill.
    request_min_interval_sec: float
        Minimum delay between requests to the host.
    request_jitter_sec: float
        Random jitter added around request pacing.
    max_archive_pages: int
        Maximum archive pagination depth.
    max_attempts: int
        Retry cap for failed requests.
    pagination_template: str
        Optional pagination URL format string.
    article_url_include_patterns: Tuple[str, ...]
        Regex patterns required for candidate URL admission.
    article_url_exclude_patterns: Tuple[str, ...]
        Regex patterns excluding candidate URLs.
    rate_limit_retry_delay_sec: int
        Cooldown duration after HTTP 429 responses.
    notes: str
        Operational notes or override rationale.
    """

    source_key: str
    display_name: str
    historical_strategy: DiscoveryStrategy
    seed_urls: Tuple[str, ...] = ()
    since_date: date
    request_min_interval_sec: float = 2.0
    request_jitter_sec: float = 0.1
    max_archive_pages: int = 5000
    max_attempts: int = 8
    pagination_template: str = ""
    article_url_include_patterns: Tuple[str, ...] = ()
    article_url_exclude_patterns: Tuple[str, ...] = ()
    rate_limit_retry_delay_sec: int = 900
    notes: str = ""


class DiscoveredCandidate(BaseModel):
    """
    Historical article URL candidate discovered from a sitemap or archive page.

    Arguments
    ---------
    canonical_url: str
        Canonicalized article URL.
    canonical_url_hash: str
        SHA-256 hash of canonical_url.
    published_at: Optional[datetime]
        Inferred UTC publication timestamp if available.
    published_at_raw: str
        Raw date string from URL or sitemap metadata.
    discovered_via: str
        Discovery origin tag.
    """

    canonical_url: str
    canonical_url_hash: str
    published_at: Optional[datetime] = None
    published_at_raw: str = ""
    discovered_via: str = ""


class RawStoredFile(BaseModel):
    """
    Metadata describing a raw HTML file persisted to disk.

    Arguments
    ---------
    relative_path: str
        Storage-relative file path.
    payload_size_bytes: int
        Stored byte count after optional compression.
    payload_size_original_bytes: int
        Uncompressed UTF-8 payload byte count.
    content_hash: str
        SHA-256 hash of original UTF-8 bytes.
    compression: RawCompression
        Compression format applied.
    """

    relative_path: str
    payload_size_bytes: int
    payload_size_original_bytes: int
    content_hash: str
    compression: RawCompression
