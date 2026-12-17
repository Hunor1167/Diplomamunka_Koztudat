"""HTML field extractor supporting JSON-LD, OpenGraph, portal body selectors, trafilatura, and Hungarian dates."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import trafilatura

from common.text import canonical_domain, clean_whitespace, fold_diacritics
from ingestion.models import ExtractedArticle, IngestionDefaults


@dataclass
class JsonLdSignals:
    """
    Aggregated structured metadata collected from JSON-LD article blocks.

    Arguments
    ---------
    title: str
        Headline extracted from JSON-LD.
    description: str
        Description extracted from JSON-LD.
    keywords: List[str]
        Keywords list extracted from JSON-LD.
    body_text: str
        Article body extracted from JSON-LD articleBody.
    author: str
        Author name extracted from JSON-LD.
    published_at: str
        Published timestamp string.
    modified_at: str
        Modified timestamp string.
    image_url: str
        Lead image URL.
    language: str
        Content language tag.
    site_name: str
        Source organization name.
    section: str
        Article section name.
    canonical_url: str
        Main entity URL.
    publisher_name: str
        Publisher name.
    types: List[str]
        Observed JSON-LD schema @type values.
    """

    title: str = ""
    description: str = ""
    keywords: List[str] = field(default_factory=list)
    body_text: str = ""
    author: str = ""
    published_at: str = ""
    modified_at: str = ""
    image_url: str = ""
    language: str = ""
    site_name: str = ""
    section: str = ""
    canonical_url: str = ""
    publisher_name: str = ""
    types: List[str] = field(default_factory=list)


class HtmlSignalParser(HTMLParser):
    """
    Streaming HTML parser capturing metadata tags, headings, author/date cues, and body regions.

    Arguments
    ---------
    generic_tokens: Tuple[str, ...]
        Generic CSS class or id substrings denoting article body containers.
    source_tokens: Tuple[str, ...]
        Portal-specific CSS class or id substrings denoting body containers.
    """

    def __init__(
        self,
        generic_tokens: Tuple[str, ...],
        source_tokens: Tuple[str, ...] = (),
    ) -> None:
        super().__init__(convert_charrefs=True)
        self._open_tags: List[str] = []
        self._state_stack: List[Tuple[bool, bool, bool, bool]] = []
        self._skip_depth: int = 0
        self._in_title: bool = False
        self._article_depth: int = 0
        self._main_depth: int = 0
        self._body_region_depth: int = 0
        self._author_depth: int = 0
        self._heading_depth: int = 0
        self._date_depth: int = 0
        self._body_region_tokens: Tuple[str, ...] = tuple(
            token.lower() for token in (generic_tokens + source_tokens)
        )
        self.html_lang: str = ""
        self.meta_map: Dict[str, str] = {}
        self.meta_values_map: Dict[str, List[str]] = {}
        self.canonical_links: List[str] = []
        self.title_chunks: List[str] = []
        self.body_chunks: List[str] = []
        self.fallback_body_chunks: List[str] = []
        self.other_chunks: List[str] = []
        self.heading_chunks: List[str] = []
        self.author_chunks: List[str] = []
        self.time_values: List[str] = []

    def _is_author_region(self, attrs_map: Dict[str, str]) -> bool:
        for key_name in ("class", "id", "rel", "itemprop"):
            value = attrs_map.get(key_name, "").lower()
            if "author" in value or "byline" in value:
                return True

        return False

    def _is_date_region(self, attrs_map: Dict[str, str]) -> bool:
        for key_name in ("class", "id", "itemprop", "property", "name"):
            value = attrs_map.get(key_name, "").lower()
            if "publish" in value or "date" in value or "time" in value:
                return True

        return False

    def _is_body_region(self, attrs_map: Dict[str, str]) -> bool:
        if attrs_map.get("itemprop", "").lower() == "articlebody":
            return True

        for key_name in ("class", "id"):
            value = attrs_map.get(key_name, "").lower()
            if any(token in value for token in self._body_region_tokens):
                return True

        return False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        """Process an opening HTML tag and update extraction state."""
        tag_name = tag.lower()
        attrs_map = {key.lower(): (value or "") for key, value in attrs}
        self._open_tags.append(tag_name)

        is_author = self._is_author_region(attrs_map)
        is_heading = tag_name in {"h1", "h2", "h3"}
        is_date = self._is_date_region(attrs_map)
        is_body = self._is_body_region(attrs_map)
        self._state_stack.append((is_author, is_heading, is_date, is_body))
        if is_author:
            self._author_depth += 1
        if is_heading:
            self._heading_depth += 1
        if is_date:
            self._date_depth += 1
        if is_body:
            self._body_region_depth += 1

        if tag_name in {"script", "style", "noscript"}:
            self._skip_depth += 1
            return

        if tag_name == "html" and not self.html_lang:
            self.html_lang = clean_whitespace(attrs_map.get("lang", ""))
        if tag_name == "title":
            self._in_title = True
            return
        if tag_name == "article":
            self._article_depth += 1
        if tag_name == "main":
            self._main_depth += 1

        if tag_name == "link":
            rel_tokens = {token.strip().lower() for token in attrs_map.get("rel", "").split() if token.strip()}
            href = clean_whitespace(unescape(attrs_map.get("href", "")))
            if href and "canonical" in rel_tokens:
                self.canonical_links.append(href)
            return

        if tag_name == "meta":
            content = clean_whitespace(unescape(attrs_map.get("content", "")))
            if not content:
                return
            for key_name in ("name", "property", "itemprop", "http-equiv"):
                if not (meta_key := clean_whitespace(attrs_map.get(key_name, "")).lower()):
                    continue
                values = self.meta_values_map.setdefault(meta_key, [])
                if content not in values:
                    values.append(content)
                if meta_key not in self.meta_map:
                    self.meta_map[meta_key] = content
            return

        if tag_name == "time":
            if datetime_attr := clean_whitespace(attrs_map.get("datetime", "")):
                self.time_values.append(datetime_attr)

    def handle_endtag(self, tag: str) -> None:
        """Process a closing HTML tag and pop active region depths."""
        if self._open_tags:
            self._open_tags.pop()

        if self._state_stack:
            is_author, is_heading, is_date, is_body = self._state_stack.pop()
            if is_author and self._author_depth > 0:
                self._author_depth -= 1
            if is_heading and self._heading_depth > 0:
                self._heading_depth -= 1
            if is_date and self._date_depth > 0:
                self._date_depth -= 1
            if is_body and self._body_region_depth > 0:
                self._body_region_depth -= 1

        match tag.lower():
            case "title":
                self._in_title = False
            case "article" if self._article_depth > 0:
                self._article_depth -= 1
            case "main" if self._main_depth > 0:
                self._main_depth -= 1
            case "script" | "style" | "noscript" if self._skip_depth > 0:
                self._skip_depth -= 1
            case _:
                return

    def handle_data(self, data: str) -> None:
        """Route text data nodes into title, author, date, body, or fallback buffers."""
        if self._skip_depth > 0:
            return
        if not (text := clean_whitespace(unescape(data))):
            return

        if self._in_title:
            self.title_chunks.append(text)
            return

        if self._author_depth > 0:
            self.author_chunks.append(text)
        if self._heading_depth > 0:
            self.heading_chunks.append(text)
        if self._date_depth > 0 and (self._article_depth > 0 or self._main_depth > 0):
            self.time_values.append(text)

        top_tag = self._open_tags[-1] if self._open_tags else ""
        text_like = top_tag in {"p", "li", "blockquote", "h1", "h2", "h3", "span", "div"}
        if self._body_region_depth > 0:
            self.body_chunks.append(text)
            return

        if self._article_depth > 0 or self._main_depth > 0:
            if text_like:
                self.fallback_body_chunks.append(text)
            else:
                self.other_chunks.append(text)
            return

        if text_like:
            self.other_chunks.append(text)
        if top_tag == "time":
            self.time_values.append(text)


class ArticleHtmlExtractor:
    """
    Extract structured fields and clean article bodies from raw portal HTML.

    Arguments
    ---------
    rules_path: Optional[Path]
        Optional path to extractor_rules.json configuration.
    """

    def __init__(self, rules_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        path = rules_path if rules_path is not None else base_dir / "config" / "extractor_rules.json"
        self._rules: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        self._tag_strip_re = re.compile(r"<[^>]+>")
        self._script_style_re = re.compile(
            r"<(script|style|noscript)\b[^>]*>.*?</\1>", flags=re.IGNORECASE | re.DOTALL
        )
        self._jsonld_script_re = re.compile(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            flags=re.IGNORECASE | re.DOTALL,
        )
        self._word_re = re.compile(r"\b[\w'-]+\b", flags=re.UNICODE)
        self._datetime_hint_re = re.compile(
            r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})"
            r"|(\d{4}\.\s*[A-Za-z\u00C1\u00C9\u00CD\u00D3\u00D6\u0150\u00DA\u00DC\u0170\u00E1\u00E9\u00ED\u00F3\u00F6\u0151\u00FA\u00FC\u0171]{3,16}\.?\s*\d{1,2}\.)"
            r"|(\d{1,2}:\d{2})"
        )
        self._body_strip_patterns: List[re.Pattern[str]] = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in self._rules.get("inline_noise_regexes", [])[:2]
        ]
        self._hu_months: Dict[str, int] = dict(self._rules.get("hungarian_months", {}))

    def _clean_text_list(self, values: List[str]) -> List[str]:
        cleaned: List[str] = []
        seen = set()
        for value in values:
            normalized = clean_whitespace(unescape(value))
            if normalized and normalized not in seen:
                seen.add(normalized)
                cleaned.append(normalized)

        return cleaned

    def _split_keywords(self, value: str) -> List[str]:
        return self._clean_text_list(re.split(r"[,;|]", value))

    def _meta_lookup(self, meta_map: Dict[str, str], keys: List[str]) -> str:
        for key in keys:
            if val := meta_map.get(key, ""):
                return val

        return ""

    def _meta_values(self, meta_values_map: Dict[str, List[str]], keys: List[str]) -> List[str]:
        values: List[str] = []
        for key in keys:
            values.extend(meta_values_map.get(key, []))

        return values

    def _extract_author_name(self, value: object) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            name = value.get("name")
            return name if isinstance(name, str) else ""
        if isinstance(value, list):
            names = [item_name for item in value if (item_name := self._extract_author_name(item))]
            return ", ".join(self._clean_text_list(names))

        return ""

    def _extract_image_url(self, value: object) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            image_url = value.get("url")
            return image_url if isinstance(image_url, str) else ""
        if isinstance(value, list):
            for item in value:
                if extracted := self._extract_image_url(item):
                    return extracted

        return ""

    def _extract_main_entity_url(self, value: object) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            entity_id = value.get("@id")
            if isinstance(entity_id, str):
                return entity_id
            entity_url = value.get("url")
            if isinstance(entity_url, str):
                return entity_url

        return ""

    def _extract_publisher_name(self, value: object) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            name = value.get("name")
            return name if isinstance(name, str) else ""

        return ""

    def _iter_jsonld_nodes(self, payload: object) -> List[Dict[str, object]]:
        nodes: List[Dict[str, object]] = []
        stack: List[object] = [payload]
        while stack:
            current = stack.pop()
            if isinstance(current, dict):
                nodes.append(current)
                stack.extend(val for val in current.values() if isinstance(val, (dict, list)))
            elif isinstance(current, list):
                stack.extend(item for item in current if isinstance(item, (dict, list)))

        return nodes

    def _extract_jsonld_signals(self, html_text: str) -> JsonLdSignals:
        signals = JsonLdSignals()
        article_types = set(IngestionDefaults.ArticleLikeJsonLdTypes)
        for raw_json in self._jsonld_script_re.findall(html_text):
            if not (candidate := clean_whitespace(unescape(raw_json))):
                continue
            try:
                payload = json.loads(candidate)
            except json.JSONDecodeError:
                continue

            for node in self._iter_jsonld_nodes(payload):
                raw_type = node.get("@type")
                node_types = (
                    [raw_type]
                    if isinstance(raw_type, str)
                    else [item for item in raw_type if isinstance(item, str)]
                    if isinstance(raw_type, list)
                    else []
                )
                if not ({value.lower() for value in node_types} & article_types):
                    continue

                for node_type in node_types:
                    if node_type not in signals.types:
                        signals.types.append(node_type)

                if not signals.title and isinstance(node.get("headline"), str):
                    signals.title = str(node["headline"])
                if not signals.description and isinstance(node.get("description"), str):
                    signals.description = str(node["description"])

                keywords = node.get("keywords")
                if isinstance(keywords, str):
                    signals.keywords.extend(self._split_keywords(keywords))
                elif isinstance(keywords, list):
                    signals.keywords.extend(
                        self._clean_text_list([value for value in keywords if isinstance(value, str)])
                    )

                if not signals.body_text and isinstance(node.get("articleBody"), str):
                    signals.body_text = str(node["articleBody"])
                if not signals.author:
                    signals.author = self._extract_author_name(node.get("author"))
                if not signals.published_at and isinstance(node.get("datePublished"), str):
                    signals.published_at = str(node["datePublished"])
                if not signals.modified_at and isinstance(node.get("dateModified"), str):
                    signals.modified_at = str(node["dateModified"])
                if not signals.image_url:
                    signals.image_url = self._extract_image_url(node.get("image"))
                if not signals.language and isinstance(node.get("inLanguage"), str):
                    signals.language = str(node["inLanguage"])
                if not signals.site_name:
                    signals.site_name = self._extract_publisher_name(node.get("sourceOrganization"))
                if not signals.section and isinstance(node.get("articleSection"), str):
                    signals.section = str(node["articleSection"])
                if not signals.canonical_url:
                    signals.canonical_url = self._extract_main_entity_url(node.get("mainEntityOfPage"))
                    if not signals.canonical_url and isinstance(node.get("url"), str):
                        signals.canonical_url = str(node["url"])
                if not signals.publisher_name:
                    signals.publisher_name = self._extract_publisher_name(node.get("publisher"))

        signals.keywords = self._clean_text_list(signals.keywords)

        return signals

    def _normalize_body_candidate(self, value: str) -> str:
        cleaned = clean_whitespace(value)
        if not cleaned:
            return ""

        for pattern in self._body_strip_patterns:
            cleaned = clean_whitespace(pattern.sub(" ", cleaned))

        return cleaned

    def _body_noise_hits(self, value: str) -> int:
        lowered = value.lower()

        return sum(lowered.count(str(marker).lower()) for marker in self._rules.get("body_noise_markers", []))

    def _extract_trafilatura_body(self, canonical_url: str, html_text: str) -> str:
        extracted = trafilatura.extract(
            html_text,
            output_format="txt",
            favor_recall=True,
            deduplicate=True,
            target_language="hu",
            url=canonical_url,
        )
        if not isinstance(extracted, str):
            return ""

        return self._normalize_body_candidate(extracted)

    def _candidate_is_material_upgrade(self, current_text: str, challenger_text: str) -> bool:
        current_chars = len(current_text)
        challenger_chars = len(challenger_text)
        current_words = len(self._word_re.findall(current_text))
        challenger_words = len(self._word_re.findall(challenger_text))
        current_noise = self._body_noise_hits(current_text)
        challenger_noise = self._body_noise_hits(challenger_text)
        if challenger_chars < 200 or challenger_words < 30:
            return False
        if challenger_noise > max(current_noise + 1, 2):
            return False
        if current_chars < 200:
            return challenger_chars >= current_chars + 200 or challenger_words >= current_words + 40
        if challenger_chars >= int(current_chars * 1.6) and challenger_words >= current_words + 40:
            return True

        return challenger_chars >= current_chars + 500 and challenger_noise <= current_noise

    def _select_body_text(
        self,
        source_key: str,
        canonical_url: str,
        jsonld_body_text: str,
        explicit_body_text: str,
        fallback_body_text: str,
        html_text: str,
    ) -> Tuple[str, str, Dict[str, int]]:
        jsonld_body = self._normalize_body_candidate(jsonld_body_text)
        explicit_body = self._normalize_body_candidate(explicit_body_text)
        fallback_body = self._normalize_body_candidate(fallback_body_text)
        trafilatura_body = self._extract_trafilatura_body(canonical_url, html_text)
        lengths = {
            "jsonld": len(jsonld_body),
            "explicit": len(explicit_body),
            "fallback": len(fallback_body),
            "trafilatura": len(trafilatura_body),
        }

        if source_key in set(self._rules.get("trafilatura_preferred_sources", [])) and trafilatura_body:
            return clean_whitespace(trafilatura_body), "trafilatura_preferred", lengths

        primary_name = ""
        primary_text = ""
        if explicit_body:
            primary_name, primary_text = "explicit_body_region", explicit_body
        elif fallback_body:
            primary_name, primary_text = "article_main_fallback", fallback_body
        elif jsonld_body:
            primary_name, primary_text = "jsonld_article_body", jsonld_body

        if primary_text and trafilatura_body and self._candidate_is_material_upgrade(
            primary_text, trafilatura_body
        ):
            return trafilatura_body, "trafilatura_upgrade", lengths
        if primary_text:
            return primary_text, primary_name, lengths
        if trafilatura_body and self._body_noise_hits(trafilatura_body) <= 2:
            return trafilatura_body, "trafilatura_only", lengths
        if jsonld_body:
            return jsonld_body, "jsonld_article_body", lengths

        stripped = self._script_style_re.sub(" ", html_text)
        fallback_html = self._normalize_body_candidate(unescape(self._tag_strip_re.sub(" ", stripped)))
        lengths["html_fallback"] = len(fallback_html)

        return fallback_html, "full_html_fallback", lengths

    def _build_fallback_description(self, body_text: str, other_text: str) -> str:
        source = clean_whitespace(body_text) or clean_whitespace(other_text)
        if not source:
            return ""

        sentences = re.split(r"(?<=[.!?])\s+", source)
        candidate = sentences[0]
        if len(candidate) < 80 and len(sentences) > 1:
            candidate = f"{candidate} {sentences[1]}"
        if len(candidate) <= 280:
            return candidate

        return f"{candidate[:280].rsplit(' ', 1)[0].strip()}..."

    def _section_from_url(self, canonical_url: str) -> str:
        segments = [segment.strip() for segment in urlsplit(canonical_url).path.split("/") if segment]
        if not segments:
            return ""

        first = segments[0].lower()

        return "" if re.fullmatch(r"\d{1,4}", first) else first

    def _pick_published_candidate(self, candidates: List[str]) -> str:
        if not candidates:
            return ""

        for candidate in candidates:
            if self._datetime_hint_re.search(candidate):
                return candidate

        return candidates[0]

    def parse_published_timestamp(self, raw_value: str, canonical_url: str = "") -> str:
        """
        Normalize ISO-8601, dotted Hungarian numeric, or named-month timestamps to UTC ISO-8601.

        Arguments
        ---------
        raw_value: str
            Raw timestamp string extracted from HTML metadata.
        canonical_url: str
            Article URL used for date-in-path fallback.

        Returns
        -------
            UTC ISO-8601 timestamp ending in Z, or empty string if unparseable.
        """
        cleaned = clean_whitespace(raw_value)
        if cleaned:
            iso_candidate = cleaned.replace("Z", "+00:00")
            try:
                dt = datetime.fromisoformat(iso_candidate)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone(timedelta(hours=1)))
                return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
            except ValueError:
                pass

            if dotted := re.match(
                r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?",
                cleaned,
            ):
                year, month, day = int(dotted.group(1)), int(dotted.group(2)), int(dotted.group(3))
                hour = int(dotted.group(4) or 0)
                minute = int(dotted.group(5) or 0)
                second = int(dotted.group(6) or 0)
                dt = datetime(year, month, day, hour, minute, second, tzinfo=timezone(timedelta(hours=1)))
                return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")

            folded = fold_diacritics(cleaned)
            if hu_match := re.match(
                r"(\d{4})\.\s*([a-z]+)\.?\s*(\d{1,2})\.?(?:\s+(\d{1,2}):(\d{2}))?",
                folded,
            ):
                if (month := self._hu_months.get(hu_match.group(2))) is not None:
                    dt = datetime(
                        int(hu_match.group(1)),
                        month,
                        int(hu_match.group(3)),
                        int(hu_match.group(4) or 0),
                        int(hu_match.group(5) or 0),
                        tzinfo=timezone(timedelta(hours=1)),
                    )
                    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")

        if canonical_url and (
            url_match := re.search(r"/(20\d{2})/(0[1-9]|1[0-2])/([0-2]\d|3[01])(?:/|$)", canonical_url)
        ):
            dt = datetime(
                int(url_match.group(1)),
                int(url_match.group(2)),
                int(url_match.group(3)),
                tzinfo=UTC,
            )
            return dt.isoformat().replace("+00:00", "Z")

        return ""

    def extract(self, source_key: str, canonical_url: str, html_content: str) -> ExtractedArticle:
        """
        Extract structured fields and body text from a raw portal HTML page.

        Arguments
        ---------
        source_key: str
            Configured source identifier.
        canonical_url: str
            Canonical URL of the HTML page.
        html_content: str
            Raw HTML content string.

        Returns
        -------
            ExtractedArticle model with structured metadata and body text.
        """
        generic_tokens = tuple(self._rules.get("generic_body_region_tokens", []))
        source_tokens = tuple(self._rules.get("source_body_region_tokens", {}).get(source_key, []))
        try:
            parser = HtmlSignalParser(generic_tokens, source_tokens)
            parser.feed(html_content)
            parser.close()
        except Exception as exc:
            domain = canonical_domain(canonical_url)
            stripped = self._script_style_re.sub(" ", html_content)
            body = clean_whitespace(unescape(self._tag_strip_re.sub(" ", stripped)))
            return ExtractedArticle(
                source_key=source_key,
                canonical_url=canonical_url,
                site_domain=domain,
                body_text=body,
                site_name=domain,
                word_count=len(self._word_re.findall(body)),
                metadata={"extract_error": clean_whitespace(str(exc))},
                extractor_version=f"{IngestionDefaults.ExtractorVersion}_fallback",
            )

        jsonld = self._extract_jsonld_signals(html_content)

        title = self._meta_lookup(parser.meta_map, self._rules.get("title_meta_keys", [])) or jsonld.title
        if not title:
            candidates = self._clean_text_list(parser.title_chunks + parser.heading_chunks[:1])
            title = candidates[0] if candidates else ""

        description = (
            self._meta_lookup(parser.meta_map, self._rules.get("description_meta_keys", []))
            or jsonld.description
        )
        parsed_keywords: List[str] = []
        for kw_val in self._meta_values(parser.meta_values_map, self._rules.get("keywords_meta_keys", [])):
            parsed_keywords.extend(self._split_keywords(kw_val))
        parsed_keywords.extend(jsonld.keywords)
        keywords = self._clean_text_list(parsed_keywords)

        author = self._meta_lookup(parser.meta_map, self._rules.get("author_meta_keys", [])) or jsonld.author
        if not author:
            author_candidates = self._clean_text_list(parser.author_chunks)
            author = author_candidates[0] if author_candidates else ""

        published_candidates: List[str] = []
        if meta_pub := self._meta_lookup(parser.meta_map, self._rules.get("published_meta_keys", [])):
            published_candidates.append(meta_pub)
        if jsonld.published_at:
            published_candidates.append(jsonld.published_at)
        published_candidates.extend(parser.time_values)
        published_clean = self._clean_text_list(published_candidates)
        published_raw = self._pick_published_candidate(published_clean)
        published_iso = self.parse_published_timestamp(published_raw, canonical_url) or published_raw

        body_text, body_source, candidate_lengths = self._select_body_text(
            source_key,
            canonical_url,
            jsonld.body_text,
            " ".join(self._clean_text_list(parser.body_chunks)),
            " ".join(self._clean_text_list(parser.fallback_body_chunks)),
            html_content,
        )
        other_text = " ".join(self._clean_text_list(parser.heading_chunks + parser.other_chunks))
        if not description:
            description = self._build_fallback_description(body_text, other_text)

        image_url = self._meta_lookup(parser.meta_map, self._rules.get("image_meta_keys", [])) or jsonld.image_url
        language = (
            (parser.html_lang or self._meta_lookup(parser.meta_map, self._rules.get("lang_meta_keys", [])) or jsonld.language)
            .replace("_", "-")
            .lower()
        )
        domain = canonical_domain(canonical_url)
        raw_site_name = (
            self._meta_lookup(parser.meta_map, self._rules.get("site_name_meta_keys", []))
            or jsonld.site_name
            or jsonld.publisher_name
        )
        site_name = domain if domain else clean_whitespace(raw_site_name)
        section = (
            self._meta_lookup(parser.meta_map, self._rules.get("section_meta_keys", []))
            or jsonld.section
            or self._section_from_url(canonical_url)
        )

        metadata: Dict[str, Any] = {
            "body_source": body_source,
            "body_candidate_lengths": candidate_lengths,
            "meta_tag_count": len(parser.meta_map),
        }
        if raw_site_name:
            metadata["site_name_raw"] = clean_whitespace(raw_site_name)
        if jsonld.types:
            metadata["jsonld_types"] = jsonld.types

        return ExtractedArticle(
            source_key=source_key,
            canonical_url=canonical_url,
            site_domain=domain,
            title=clean_whitespace(title),
            description=clean_whitespace(description),
            keywords=keywords,
            body_text=clean_whitespace(body_text),
            other_text=clean_whitespace(other_text),
            author=clean_whitespace(author),
            published_at=published_iso,
            published_at_raw=published_raw,
            image_url=clean_whitespace(image_url),
            language=clean_whitespace(language),
            site_name=clean_whitespace(site_name),
            section=clean_whitespace(section),
            word_count=len(self._word_re.findall(body_text)),
            metadata=metadata,
        )
