"""RSS and Atom feed polling, malformed XML recovery, and deduplication."""

from collections import deque
from datetime import UTC
from email.utils import parsedate_to_datetime
import html
from html import entities as html_entities
import io
import re
from typing import Dict, List, Optional, Set, Tuple
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

from common.constants import HttpClientDefaults, TextNormalizationDefaults
from common.text import sha256_hex
from scraping.models import FeedItem, FeedPollResult, ScrapingDefaults


class DedupeState:
    """
    Bounded in-memory deduplication cache across per-source UIDs and global URL hashes.

    Arguments
    ---------
    per_source_limit: int
        Maximum entry UIDs retained per source.
    global_url_limit: int
        Maximum canonical URL hashes retained across all sources.
    """

    def __init__(
        self,
        per_source_limit: int = ScrapingDefaults.PerSourceDedupeLimit,
        global_url_limit: int = ScrapingDefaults.GlobalUrlDedupeLimit,
    ) -> None:
        self._per_source_limit = per_source_limit
        self._global_url_limit = global_url_limit
        self._source_seen: Dict[str, Set[str]] = {}
        self._source_order: Dict[str, deque[str]] = {}
        self._global_seen: Set[str] = set()
        self._global_order: deque[str] = deque()

    def is_new(self, source_key: str, entry_uid: str, canonical_url_hash: str) -> bool:
        """
        Record an entry if unseen and return whether it is new.

        Arguments
        ---------
        source_key: str
            Originating source identifier.
        entry_uid: str
            Source-scoped entry identifier.
        canonical_url_hash: str
            SHA-256 hash of the canonical article URL.

        Returns
        -------
            True when neither the entry UID nor URL hash has been seen recently.
        """
        source_set = self._source_seen.setdefault(source_key, set())
        source_order = self._source_order.setdefault(source_key, deque())
        if entry_uid in source_set or canonical_url_hash in self._global_seen:
            return False

        source_set.add(entry_uid)
        source_order.append(entry_uid)
        if len(source_order) > self._per_source_limit:
            source_set.discard(source_order.popleft())

        self._global_seen.add(canonical_url_hash)
        self._global_order.append(canonical_url_hash)
        if len(self._global_order) > self._global_url_limit:
            self._global_seen.discard(self._global_order.popleft())

        return True


class RssFeedPoller:
    """
    Fetch and parse RSS 2.0 and Atom feeds with resilient XML sanitization.

    Arguments
    ---------
    timeout_sec: int
        HTTP socket timeout in seconds.
    """

    def __init__(self, timeout_sec: int = HttpClientDefaults.TimeoutSeconds) -> None:
        self._timeout_sec = timeout_sec
        self._xml_named_entity_re = re.compile(r"&([A-Za-z][A-Za-z0-9]+);")
        self._builtin_xml_entities: Set[str] = {"amp", "lt", "gt", "quot", "apos"}

    def _strip_ns(self, tag: str) -> str:
        return tag.rsplit("}", 1)[1] if "}" in tag else tag

    def _norm_text(self, value: Optional[str]) -> str:
        return value.strip() if value is not None else ""

    def _is_valid_xml_char(self, ch: str) -> bool:
        code = ord(ch)

        return (
            code in {0x9, 0xA, 0xD}
            or 0x20 <= code <= 0xD7FF
            or 0xE000 <= code <= 0xFFFD
            or 0x10000 <= code <= 0x10FFFF
        )

    def _replace_named_html_entity(self, match: re.Match[str]) -> str:
        name = match.group(1)
        if name in self._builtin_xml_entities:
            return match.group(0)
        if (codepoint := html_entities.name2codepoint.get(name)) is None:
            return match.group(0)

        return chr(codepoint)

    def _sanitize_xml_for_retry(self, xml_text: str) -> str:
        sanitized = xml_text.lstrip("\ufeff")
        head_lower = sanitized[:5000].lower()
        if "<rss" not in head_lower and "<feed" not in head_lower:
            return xml_text

        root_starts = [
            idx
            for idx in (head_lower.find("<?xml"), head_lower.find("<rss"), head_lower.find("<feed"))
            if idx >= 0
        ]
        if root_starts:
            sanitized = sanitized[min(root_starts) :]

        lower = sanitized.lower()
        closing_candidates = [
            index + len(closing_tag)
            for closing_tag in ("</rss>", "</feed>")
            if (index := lower.rfind(closing_tag)) >= 0
        ]
        if closing_candidates:
            sanitized = sanitized[: max(closing_candidates)]

        sanitized = self._xml_named_entity_re.sub(self._replace_named_html_entity, sanitized)

        return "".join(ch for ch in sanitized if self._is_valid_xml_char(ch))

    def _parse_xml_root(self, xml_text: str) -> ET.Element:
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=False))
        try:
            return ET.parse(io.StringIO(xml_text), parser=parser).getroot()
        except ET.ParseError:
            sanitized = self._sanitize_xml_for_retry(xml_text)
            if sanitized == xml_text:
                raise
            retry_parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=False))

            return ET.parse(io.StringIO(sanitized), parser=retry_parser).getroot()

    def _find_child_text(self, item_elem: ET.Element, tag_names: Tuple[str, ...]) -> str:
        names = set(tag_names)
        for child in list(item_elem):
            if self._strip_ns(child.tag) not in names:
                continue
            if value := self._norm_text(child.text):
                return value

        return ""

    def _extract_item_link(self, item_elem: ET.Element) -> str:
        if direct := self._find_child_text(item_elem, ("link",)):
            return direct
        for child in list(item_elem):
            if self._strip_ns(child.tag) != "link":
                continue
            if href := child.attrib.get("href"):
                return self._norm_text(href)

        return ""

    def _extract_content_encoded(self, item_elem: ET.Element) -> str:
        for child in list(item_elem):
            if self._strip_ns(child.tag) == "encoded":
                return self._norm_text(child.text)

        return ""

    def normalize_feed_url(self, value: str) -> str:
        """
        Normalize a feed item URL by removing fragments and tracking query parameters.

        Arguments
        ---------
        value: str
            Raw item URL string.

        Returns
        -------
            Normalized HTTP/HTTPS URL, or empty string when invalid.
        """
        if not value:
            return ""

        decoded = html.unescape(value).strip()
        parts = urlsplit(decoded)
        hostname = parts.hostname.lower() if parts.hostname else ""
        if not parts.scheme or not parts.netloc or not hostname:
            return ""

        tracking_keys = set(TextNormalizationDefaults.TrackingQueryKeys)
        kept_pairs = [
            (key, item_value)
            for key, item_value in parse_qsl(parts.query, keep_blank_values=True)
            if not (key.lower().startswith("utm_") or key.lower() in tracking_keys)
        ]

        return urlunsplit(
            (parts.scheme.lower(), hostname, parts.path or "/", urlencode(kept_pairs, doseq=True), "")
        )

    def normalize_pub_date(self, value: str) -> str:
        """
        Convert an RFC-2822 publication date string to UTC ISO-8601 format.

        Arguments
        ---------
        value: str
            Raw feed publication date string.

        Returns
        -------
            UTC ISO-8601 timestamp string ending in Z, or the original string on fallback.
        """
        if not value:
            return ""

        try:
            dt = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return value

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)

        return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")

    def build_entry_uid(
        self,
        guid: str,
        canonical_url: str,
        title: str,
        published_at: str,
    ) -> str:
        """
        Build a deterministic entry UID preferring feed GUIDs over composite hashes.

        Arguments
        ---------
        guid: str
            Feed-provided GUID or entry ID.
        canonical_url: str
            Canonical item URL.
        title: str
            Item headline.
        published_at: str
            Normalized publication timestamp.

        Returns
        -------
            Prefixed deterministic entry UID string.
        """
        if guid:
            return f"guid:{guid}"

        return f"hash:{sha256_hex('|'.join((canonical_url, title, published_at)))}"

    def parse_xml_items(self, source_key: str, xml_text: str) -> List[FeedItem]:
        """
        Parse RSS <item> or Atom <entry> elements from raw XML text.

        Arguments
        ---------
        source_key: str
            Originating source identifier.
        xml_text: str
            Raw XML feed document.

        Returns
        -------
            List of parsed FeedItem models.
        """
        root = self._parse_xml_root(xml_text)
        entries = [elem for elem in root.iter() if self._strip_ns(elem.tag) == "item"]
        if not entries:
            entries = [elem for elem in root.iter() if self._strip_ns(elem.tag) == "entry"]

        parsed: List[FeedItem] = []
        for item_elem in entries:
            is_atom = self._strip_ns(item_elem.tag) == "entry"
            canonical_url = self.normalize_feed_url(self._extract_item_link(item_elem))
            if not canonical_url:
                continue

            title = self._find_child_text(item_elem, ("title",))
            guid = self._find_child_text(item_elem, ("id",) if is_atom else ("guid",))
            pub_raw = (
                self._find_child_text(item_elem, ("updated",))
                or self._find_child_text(item_elem, ("published",))
                if is_atom
                else self._find_child_text(item_elem, ("pubDate",))
            )
            published_at = self.normalize_pub_date(pub_raw)
            description = (
                self._find_child_text(item_elem, ("summary",))
                or self._find_child_text(item_elem, ("content",))
                if is_atom
                else self._find_child_text(item_elem, ("description",))
            )
            content_html = (
                self._find_child_text(item_elem, ("content",))
                if is_atom
                else self._extract_content_encoded(item_elem)
            )
            canonical_hash = sha256_hex(canonical_url)
            entry_uid = self.build_entry_uid(guid, canonical_url, title, published_at)
            parsed.append(
                FeedItem(
                    source_key=source_key,
                    title=title,
                    canonical_url=canonical_url,
                    canonical_url_hash=canonical_hash,
                    guid=guid,
                    published_at=published_at,
                    description=description,
                    content_html=content_html,
                    entry_uid=entry_uid,
                )
            )

        return parsed

    def poll_xml_text(
        self,
        source_key: str,
        feed_url: str,
        xml_text: str,
        dedupe_state: DedupeState,
        http_status: int = 200,
    ) -> FeedPollResult:
        """
        Parse pre-fetched XML feed text and filter entries against DedupeState.

        Arguments
        ---------
        source_key: str
            Originating source identifier.
        feed_url: str
            Feed URL metadata for reporting.
        xml_text: str
            Raw XML document string.
        dedupe_state: DedupeState
            Deduplication state cache.
        http_status: int
            HTTP status code associated with the payload.

        Returns
        -------
            FeedPollResult with newly discovered items and duplicate counts.
        """
        try:
            items = self.parse_xml_items(source_key, xml_text)
        except ET.ParseError as exc:
            return FeedPollResult(
                source_key=source_key,
                feed_url=feed_url,
                http_status=http_status,
                item_count=0,
                new_item_count=0,
                duplicate_item_count=0,
                error=f"parse_error:{exc}",
            )

        new_items: List[FeedItem] = []
        duplicate_count = 0
        for item in items:
            if dedupe_state.is_new(item.source_key, item.entry_uid, item.canonical_url_hash):
                new_items.append(item)
            else:
                duplicate_count += 1

        return FeedPollResult(
            source_key=source_key,
            feed_url=feed_url,
            http_status=http_status,
            item_count=len(items),
            new_item_count=len(new_items),
            duplicate_item_count=duplicate_count,
            items=new_items,
            latest_entry_uid=items[0].entry_uid if items else "",
            latest_published_at=items[0].published_at if items else "",
        )

    def fetch_feed_xml(self, feed_url: str, timeout_sec: Optional[int] = None) -> Tuple[int, str]:
        """
        Download raw XML content from a live RSS or Atom endpoint.

        Arguments
        ---------
        feed_url: str
            HTTP/HTTPS feed URL.
        timeout_sec: Optional[int]
            Optional socket timeout override.

        Returns
        -------
            Tuple of HTTP status code and decoded XML text.
        """
        effective_timeout = timeout_sec if timeout_sec is not None else self._timeout_sec
        req = urllib.request.Request(
            feed_url,
            headers={
                "User-Agent": HttpClientDefaults.UserAgent,
                "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            },
        )

        with urllib.request.urlopen(req, timeout=effective_timeout) as response:
            raw = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                xml_text = raw.decode(charset, errors="replace")
            except LookupError:
                xml_text = raw.decode("utf-8", errors="replace")

            return int(response.status), xml_text

    def poll_source_once(
        self,
        source_key: str,
        feed_url: str,
        dedupe_state: DedupeState,
        timeout_sec: Optional[int] = None,
    ) -> FeedPollResult:
        """
        Fetch a live RSS or Atom URL, parse entries, and deduplicate results.

        Arguments
        ---------
        source_key: str
            Originating source identifier.
        feed_url: str
            Live feed endpoint URL.
        dedupe_state: DedupeState
            Deduplication cache.
        timeout_sec: Optional[int]
            Optional timeout override.

        Returns
        -------
            FeedPollResult describing newly seen entries or error state.
        """
        try:
            status, xml_text = self.fetch_feed_xml(feed_url, timeout_sec)
        except urllib.error.HTTPError as exc:
            return FeedPollResult(
                source_key=source_key,
                feed_url=feed_url,
                http_status=exc.code,
                item_count=0,
                new_item_count=0,
                duplicate_item_count=0,
                error=f"http_error:{exc.code}",
            )
        except urllib.error.URLError as exc:
            return FeedPollResult(
                source_key=source_key,
                feed_url=feed_url,
                http_status=0,
                item_count=0,
                new_item_count=0,
                duplicate_item_count=0,
                error=f"url_error:{exc.reason}",
            )
        except TimeoutError as exc:
            return FeedPollResult(
                source_key=source_key,
                feed_url=feed_url,
                http_status=0,
                item_count=0,
                new_item_count=0,
                duplicate_item_count=0,
                error=f"timeout_error:{exc}",
            )

        return self.poll_xml_text(source_key, feed_url, xml_text, dedupe_state, status)
