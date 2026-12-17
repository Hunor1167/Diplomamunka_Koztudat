"""Recursive YAML loader and filter for configured news sources."""

from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import yaml

from scraping.models import SourceConfig, SourceType


class SourceConfigLoader:
    """
    Load and filter news source configurations from hierarchical YAML files.

    Arguments
    ---------
    default_config_path: Path
        Path to the root sources YAML file.
    """

    def __init__(self, default_config_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        self._default_config_path = (
            default_config_path if default_config_path is not None else base_dir / "config" / "sources.yaml"
        )

    def _read_yaml_mapping(self, path: Path) -> Dict[str, Any]:
        content = yaml.safe_load(path.read_text(encoding="utf-8"))
        if content is None:
            return {}
        if not isinstance(content, dict):
            raise ValueError(f"Expected mapping YAML at {path}")

        return content

    def _parse_source(self, item: Dict[str, Any], path: Path) -> SourceConfig:
        required_fields = ("source_key", "display_name", "source_type", "parser_profile")
        missing = [field for field in required_fields if not item.get(field)]
        if missing:
            raise ValueError(f"Missing required fields ({', '.join(missing)}) in {path}")

        source_type = SourceType(str(item["source_type"]))
        feed_url = str(item.get("feed_url", ""))
        listing_urls_raw = item.get("listing_urls") or []
        if not isinstance(listing_urls_raw, list):
            raise ValueError(f"`listing_urls` must be a list in {path}")
        listing_urls = tuple(str(url) for url in listing_urls_raw if str(url).strip())

        if source_type == SourceType.RSS and not feed_url:
            raise ValueError(f"Missing required field feed_url for rss source in {path}")
        if source_type == SourceType.LISTING_SCRAPE and not listing_urls and not feed_url:
            raise ValueError(f"Missing listing_urls for listing_scrape source in {path}")

        allowed_domains = tuple(
            str(domain).strip().lower() for domain in (item.get("allowed_domains") or []) if domain
        )
        include_patterns = tuple(
            str(pattern) for pattern in (item.get("article_url_include_patterns") or []) if pattern
        )
        exclude_patterns = tuple(
            str(pattern) for pattern in (item.get("article_url_exclude_patterns") or []) if pattern
        )

        return SourceConfig(
            source_key=str(item["source_key"]),
            display_name=str(item["display_name"]),
            source_type=source_type,
            parser_profile=str(item["parser_profile"]),
            feed_url=feed_url,
            listing_urls=listing_urls,
            allowed_domains=allowed_domains,
            article_url_include_patterns=include_patterns,
            article_url_exclude_patterns=exclude_patterns,
            max_listing_links=int(item.get("max_listing_links", 60)),
            max_articles_per_poll=int(item.get("max_articles_per_poll", 10)),
            request_min_interval_sec=float(item.get("request_min_interval_sec", 5.0)),
            store_raw_html=bool(item.get("store_raw_html", False)),
            enabled=bool(item.get("enabled", True)),
            poll_interval_sec=int(item.get("poll_interval_sec", 600)),
            http_timeout_sec=int(item.get("http_timeout_sec", 20)),
            dedupe_strategy=str(item.get("dedupe_strategy", "guid_preferred")),
            notes=str(item.get("notes", "")),
        )

    def _load_recursive(
        self,
        path: Path,
        visited: Set[Path],
        seen_keys: Set[str],
        sources: List[SourceConfig],
    ) -> None:
        resolved = path.resolve()
        if resolved in visited:
            return
        visited.add(resolved)

        doc = self._read_yaml_mapping(resolved)
        includes = doc.get("includes") or []
        if not isinstance(includes, list):
            raise ValueError(f"`includes` must be a list in {resolved}")

        for include in includes:
            self._load_recursive((resolved.parent / str(include)).resolve(), visited, seen_keys, sources)

        items = doc.get("sources") or []
        if not isinstance(items, list):
            raise ValueError(f"`sources` must be a list in {resolved}")

        for raw_item in items:
            if not isinstance(raw_item, dict):
                raise ValueError(f"Each source entry must be a mapping in {resolved}")
            source = self._parse_source(raw_item, resolved)
            if source.source_key in seen_keys:
                raise ValueError(f"Duplicate source_key '{source.source_key}' in {resolved}")
            seen_keys.add(source.source_key)
            sources.append(source)

    def load_all(self, config_path: Optional[Path] = None) -> List[SourceConfig]:
        """
        Load all source configurations recursively from YAML.

        Arguments
        ---------
        config_path: Optional[Path]
            Root YAML file path, defaulting to the bundled sources.yaml.

        Returns
        -------
            Ordered list of validated SourceConfig objects.
        """
        target = config_path if config_path is not None else self._default_config_path
        sources: List[SourceConfig] = []

        self._load_recursive(target, set(), set(), sources)

        return sources

    def filter_sources(
        self,
        sources: List[SourceConfig],
        parser_profile: Optional[str] = None,
        parser_profiles: Optional[Set[str]] = None,
        enabled_only: bool = True,
    ) -> List[SourceConfig]:
        """
        Filter source configurations by parser profile and enabled status.

        Arguments
        ---------
        sources: List[SourceConfig]
            Source configurations to filter.
        parser_profile: Optional[str]
            Single parser profile to retain.
        parser_profiles: Optional[Set[str]]
            Set of parser profiles to retain.
        enabled_only: bool
            Whether disabled sources are excluded.

        Returns
        -------
            Filtered list of SourceConfig entries.
        """
        if parser_profile is not None and parser_profiles is not None:
            raise ValueError("Provide either parser_profile or parser_profiles, not both")

        selected = sources
        if parser_profiles is not None:
            selected = [source for source in selected if source.parser_profile in parser_profiles]
        elif parser_profile is not None:
            selected = [source for source in selected if source.parser_profile == parser_profile]
        if enabled_only:
            selected = [source for source in selected if source.enabled]

        return selected
