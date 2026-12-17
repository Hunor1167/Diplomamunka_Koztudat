"""Listing-page HTML and JSON link extraction with per-domain rate limiting."""

import html
from html.parser import HTMLParser
import json
import re
import time
from typing import Dict, List, Optional, Set, Tuple
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit, urlunsplit

from common.constants import HttpClientDefaults
from common.text import sha256_hex
from scraping.models import FeedItem, FeedPollResult, ListingScrapeResult, ScrapedArticleHtml, SourceConfig
from scraping.rss_poller import DedupeState, RssFeedPoller


class DomainRateLimiter:
    """Enforce minimum per-domain elapsed intervals between consecutive HTTP requests."""

    def __init__(self) -> None:
        self._last_request_monotonic: Dict[str, float] = {}

    def wait_for_url(self, url: str, min_interval_sec: float) -> None:
        """
        Sleep if necessary so consecutive requests to the URL's host obey min_interval_sec.

        Arguments
        ---------
        url: str
            Target URL about to be requested.
        min_interval_sec: float
            Minimum interval in seconds for the target hostname.
        """
        host = (urlsplit(url).hostname or "").lower().strip()
        if not host or min_interval_sec <= 0:
            return

        now = time.monotonic()
        if (previous := self._last_request_monotonic.get(host)) is not None:
            remaining = min_interval_sec - (now - previous)
            if remaining > 0:
                time.sleep(remaining)

        self._last_request_monotonic[host] = time.monotonic()


class AnchorLinkParser(HTMLParser):
    """Collect href attribute values from HTML anchor elements."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        """
        Record href values from parsed HTML start tags.

        Arguments
        ---------
        tag: str
            Lowercase or mixed-case HTML tag name.
        attrs: List[Tuple[str, Optional[str]]]
            Tag attribute key-value pairs.
        """
        if tag.lower() != "a":
            return

        for name, value in attrs:
            if name.lower() == "href" and value:
                self.links.append(value.strip())


class ListingPageScraper:
    """
    Extract candidate article URLs from HTML or JSON listing pages and scrape articles.

    Arguments
    ---------
    rate_limiter: Optional[DomainRateLimiter]
        Shared domain rate limiter instance.
    """

    def __init__(self, rate_limiter: Optional[DomainRateLimiter] = None) -> None:
        self._rate_limiter = rate_limiter if rate_limiter is not None else DomainRateLimiter()
        self._url_helper = RssFeedPoller()
        self._json_href_re = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)
        self._published_meta_patterns = (
            re.compile(
                r'<meta[^>]+(?:property|name|itemprop)=["\']article:published_time["\'][^>]+content=["\']([^"\']+)["\']',
                re.IGNORECASE,
            ),
            re.compile(
                r'<meta[^>]+(?:property|name|itemprop)=["\']publish_date["\'][^>]+content=["\']([^"\']+)["\']',
                re.IGNORECASE,
            ),
            re.compile(
                r'<meta[^>]+(?:property|name|itemprop)=["\']datePublished["\'][^>]+content=["\']([^"\']+)["\']',
                re.IGNORECASE,
            ),
        )

    def _looks_like_link_candidate(self, value: str) -> bool:
        token = value.strip().lower()

        return bool(token) and token.startswith(("http://", "https://", "/", "./", "../", "?", "index.php"))

    def _extract_json_link_candidates(self, text: str) -> List[str]:
        payload_text = text.lstrip()
        if not payload_text or payload_text[0] not in "[{":
            return []

        try:
            payload = json.loads(payload_text)
        except json.JSONDecodeError:
            return []

        extracted: List[str] = []
        stack: List[object] = [payload]
        while stack:
            current = stack.pop()
            if isinstance(current, dict):
                stack.extend(current.values())
                continue
            if isinstance(current, list):
                stack.extend(current)
                continue
            if not isinstance(current, str):
                continue

            value = current.strip()
            if not value:
                continue
            if self._looks_like_link_candidate(value):
                extracted.append(value)
            for match in self._json_href_re.finditer(value):
                if href := match.group(1).strip():
                    extracted.append(href)

        return extracted

    def _host_allowed(self, hostname: str, allowed_domains: Tuple[str, ...]) -> bool:
        if not allowed_domains:
            return True

        host = hostname.lower()

        return any(host == dom.lower() or host.endswith(f".{dom.lower()}") for dom in allowed_domains)

    def _extract_title_from_html(self, html_text: str) -> str:
        if (match := re.search(r"<title[^>]*>(.*?)</title>", html_text, flags=re.IGNORECASE | re.DOTALL)) is None:
            return ""

        return re.sub(r"\s+", " ", html.unescape(match.group(1))).strip()

    def _extract_published_at_from_html(self, html_text: str) -> str:
        for pattern in self._published_meta_patterns:
            if match := pattern.search(html_text):
                return html.unescape(match.group(1).strip())

        return ""

    def _fetch_html_page(self, url: str, timeout_sec: int, min_interval_sec: float) -> Tuple[int, str]:
        self._rate_limiter.wait_for_url(url, min_interval_sec)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": HttpClientDefaults.UserAgent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )

        with urllib.request.urlopen(req, timeout=timeout_sec) as response:
            raw = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                html_text = raw.decode(charset, errors="replace")
            except LookupError:
                html_text = raw.decode("utf-8", errors="replace")

            return int(response.status), html_text

    def extract_candidate_article_urls(
        self,
        source: SourceConfig,
        listing_url: str,
        html_text: str,
    ) -> List[str]:
        """
        Extract filtered, canonicalized candidate article URLs from HTML or JSON listing content.

        Arguments
        ---------
        source: SourceConfig
            Source configuration containing domain and regex filters.
        listing_url: str
            Base URL used to resolve relative links.
        html_text: str
            Raw listing page HTML or JSON payload.

        Returns
        -------
            Deduplicated list of accepted article URLs up to max_listing_links.
        """
        parser = AnchorLinkParser()
        parser.feed(html_text)
        candidates = list(parser.links)
        candidates.extend(self._extract_json_link_candidates(html_text))

        include_patterns = [re.compile(pattern) for pattern in source.article_url_include_patterns]
        exclude_patterns = [re.compile(pattern) for pattern in source.article_url_exclude_patterns]

        seen: Set[str] = set()
        selected: List[str] = []
        for href in candidates:
            absolute = urljoin(listing_url, href).split("#", 1)[0]
            normalized = self._url_helper.normalize_feed_url(absolute)
            if not normalized:
                continue

            parts = urlsplit(normalized)
            if not self._host_allowed(parts.hostname or "", source.allowed_domains):
                continue

            normalized_url = urlunsplit(parts)
            if include_patterns and not any(pattern.search(normalized_url) for pattern in include_patterns):
                continue
            if any(pattern.search(normalized_url) for pattern in exclude_patterns):
                continue
            if normalized_url in seen:
                continue

            seen.add(normalized_url)
            selected.append(normalized_url)
            if len(selected) >= source.max_listing_links:
                break

        return selected

    def scrape_source_once(self, source: SourceConfig, dedupe_state: DedupeState) -> ListingScrapeResult:
        """
        Scrape listing pages for a configured source and download unseen article HTML pages.

        Arguments
        ---------
        source: SourceConfig
            Configured listing-scrape source.
        dedupe_state: DedupeState
            Deduplication cache.

        Returns
        -------
            ListingScrapeResult containing poll summary and downloaded HTML documents.
        """
        listing_urls = list(source.listing_urls)
        if not listing_urls and source.feed_url:
            listing_urls = [source.feed_url]
        if not listing_urls:
            return ListingScrapeResult(
                poll_result=FeedPollResult(
                    source_key=source.source_key,
                    feed_url="",
                    http_status=0,
                    item_count=0,
                    new_item_count=0,
                    duplicate_item_count=0,
                    error="listing_config_error:no_listing_urls",
                )
            )

        candidate_urls: List[str] = []
        seen_candidates: Set[str] = set()
        listing_page_count = 0
        last_status = 0
        first_error = ""

        for listing_url in listing_urls:
            try:
                status, listing_html = self._fetch_html_page(
                    listing_url, source.http_timeout_sec, source.request_min_interval_sec
                )
                last_status = status
                listing_page_count += 1
                for url in self.extract_candidate_article_urls(source, listing_url, listing_html):
                    if url not in seen_candidates:
                        seen_candidates.add(url)
                        candidate_urls.append(url)
            except urllib.error.HTTPError as exc:
                last_status = exc.code
                first_error = first_error or f"http_error:{exc.code}"
            except urllib.error.URLError as exc:
                first_error = first_error or f"url_error:{exc.reason}"
            except TimeoutError as exc:
                first_error = first_error or f"timeout_error:{exc}"

        if listing_page_count == 0:
            return ListingScrapeResult(
                poll_result=FeedPollResult(
                    source_key=source.source_key,
                    feed_url=listing_urls[0],
                    http_status=last_status,
                    item_count=0,
                    new_item_count=0,
                    duplicate_item_count=0,
                    error=first_error or "listing_fetch_error",
                )
            )

        parsed_items: List[FeedItem] = []
        new_items: List[FeedItem] = []
        scraped_articles: List[ScrapedArticleHtml] = []
        duplicate_count = 0

        for article_url in candidate_urls[: source.max_articles_per_poll]:
            try:
                status, article_html = self._fetch_html_page(
                    article_url, source.http_timeout_sec, source.request_min_interval_sec
                )
                last_status = status
            except urllib.error.HTTPError as exc:
                last_status = exc.code
                first_error = first_error or f"http_error:{exc.code}"
                continue
            except (urllib.error.URLError, TimeoutError) as exc:
                first_error = first_error or f"fetch_error:{exc}"
                continue

            if not (canonical_url := self._url_helper.normalize_feed_url(article_url)):
                continue

            canonical_hash = sha256_hex(canonical_url)
            title = self._extract_title_from_html(article_html)
            published_at = self._extract_published_at_from_html(article_html)
            entry_uid = self._url_helper.build_entry_uid("", canonical_url, title, published_at)
            item = FeedItem(
                source_key=source.source_key,
                title=title,
                canonical_url=canonical_url,
                canonical_url_hash=canonical_hash,
                published_at=published_at,
                entry_uid=entry_uid,
            )
            parsed_items.append(item)

            if dedupe_state.is_new(source.source_key, entry_uid, canonical_hash):
                new_items.append(item)
                scraped_articles.append(
                    ScrapedArticleHtml(
                        source_key=source.source_key,
                        canonical_url=canonical_url,
                        canonical_url_hash=canonical_hash,
                        entry_uid=entry_uid,
                        title=title,
                        published_at=published_at,
                        html_content=article_html,
                    )
                )
            else:
                duplicate_count += 1

        poll_result = FeedPollResult(
            source_key=source.source_key,
            feed_url=listing_urls[0],
            http_status=last_status,
            item_count=len(parsed_items),
            new_item_count=len(new_items),
            duplicate_item_count=duplicate_count,
            items=new_items,
            error=(first_error or "article_fetch_error") if (candidate_urls and not parsed_items) else "",
            latest_entry_uid=parsed_items[0].entry_uid if parsed_items else "",
            latest_published_at=parsed_items[0].published_at if parsed_items else "",
        )

        return ListingScrapeResult(
            poll_result=poll_result,
            scraped_articles=scraped_articles,
            listing_page_count=listing_page_count,
            candidate_url_count=len(candidate_urls),
        )
