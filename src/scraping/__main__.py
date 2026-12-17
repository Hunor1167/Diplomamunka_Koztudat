"""CLI demonstration for the scraping package using bundled sample feeds, sitemaps, and listings."""

import argparse
from pathlib import Path
from typing import Dict, List

from common.constants import StorageDefaults
from common.models import StageRunSummary
from common.storage import JsonFileStore
from scraping.historical_backfill import HistoricalBackfillDiscoverer
from scraping.listing_scraper import ListingPageScraper
from scraping.models import FeedPollResult, SourceConfig, SourceType
from scraping.raw_store import RawHtmlStore
from scraping.rss_poller import DedupeState, RssFeedPoller
from scraping.source_loader import SourceConfigLoader


def run_scraping_demo(output_dir: Path, live: bool = False) -> StageRunSummary:
    """
    Execute source loading, RSS/Atom polling, listing extraction, backfill discovery, and raw gzip storage.

    Arguments
    ---------
    output_dir: Path
        Directory where scraping demo artifacts and compressed raw HTML are stored.
    live: bool
        Whether to execute an optional live network poll for the first enabled RSS source.

    Returns
    -------
        StageRunSummary capturing source counts, parsed items, and output file paths.
    """
    pkg_dir = Path(__file__).resolve().parent
    sample_dir = pkg_dir / "sample_data"
    store = JsonFileStore()

    loader = SourceConfigLoader()
    sources = loader.load_all()
    enabled_sources = loader.filter_sources(sources, enabled_only=True)

    poller = RssFeedPoller()
    dedupe = DedupeState()
    rss_result = poller.poll_xml_text(
        "telex_rss",
        "https://telex.hu/rss",
        (sample_dir / "sample_rss.xml").read_text(encoding="utf-8"),
        dedupe,
    )
    atom_result = poller.poll_xml_text(
        "portfolio_all_xml",
        "https://www.portfolio.hu/rss/all.xml",
        (sample_dir / "sample_atom.xml").read_text(encoding="utf-8"),
        dedupe,
    )

    listing_scraper = ListingPageScraper()
    hirklikk_source = next(
        (src for src in sources if src.source_key == "hirklikk_listing"),
        SourceConfig(
            source_key="hirklikk_listing",
            display_name="Hirklikk",
            source_type=SourceType.LISTING_SCRAPE,
            parser_profile="generic_listing",
            listing_urls=("https://www.hirklikk.hu/kozelet",),
            allowed_domains=("hirklikk.hu",),
            article_url_exclude_patterns=(r"/tag/",),
        ),
    )
    listing_html = (sample_dir / "sample_listing.html").read_text(encoding="utf-8")
    listing_urls = listing_scraper.extract_candidate_article_urls(
        hirklikk_source,
        "https://www.hirklikk.hu/kozelet",
        listing_html,
    )

    discoverer = HistoricalBackfillDiscoverer()
    backfill_targets = discoverer.load_targets(sources)
    telex_target = next(t for t in backfill_targets if t.source_key == "telex_rss")
    child_sitemaps, _ = discoverer.discover_from_sitemap(
        "https://telex.hu/sitemap.xml",
        (sample_dir / "sample_sitemap_index.xml").read_text(encoding="utf-8"),
        telex_target,
    )
    _, discovered_candidates = discoverer.discover_from_sitemap(
        "https://telex.hu/sitemap-2025-03.xml",
        (sample_dir / "sample_sitemap_urls.xml").read_text(encoding="utf-8"),
        telex_target,
    )
    rel_next = discoverer.extract_rel_next_urls("https://www.hirklikk.hu/kozelet", listing_html)

    raw_store = RawHtmlStore(output_dir / "raw_html")
    stored_sample = raw_store.write_html(
        source_key="hirklikk_listing",
        canonical_url_hash=rss_result.items[0].canonical_url_hash,
        html_content=listing_html,
    )
    roundtrip_ok = raw_store.read_html(stored_sample.relative_path) == listing_html

    live_results: List[Dict[str, object]] = []
    if live and enabled_sources:
        first_rss = next(src for src in enabled_sources if src.source_type == SourceType.RSS)
        live_poll: FeedPollResult = poller.poll_source_once(
            first_rss.source_key, first_rss.feed_url, dedupe, first_rss.http_timeout_sec
        )
        live_results.append(live_poll.model_dump())

    summary_payload = {
        "configured_sources_total": len(sources),
        "enabled_sources_total": len(enabled_sources),
        "backfill_targets_total": len(backfill_targets),
        "rss_poll": rss_result.model_dump(),
        "atom_poll": atom_result.model_dump(),
        "listing_extracted_urls": listing_urls,
        "listing_rel_next_urls": rel_next,
        "backfill_child_sitemaps_after_cutoff": child_sitemaps,
        "backfill_discovered_candidates": [c.model_dump(mode="json") for c in discovered_candidates],
        "stored_raw_file": stored_sample.model_dump(),
        "raw_gzip_roundtrip_ok": roundtrip_ok,
        "live_polls": live_results,
    }
    summary_path = store.write_json(output_dir / "scraping_summary.json", summary_payload)

    return StageRunSummary(
        stage="scraping",
        status="ok",
        metrics={
            "configured_sources": len(sources),
            "enabled_sources": len(enabled_sources),
            "backfill_targets": len(backfill_targets),
            "rss_new_items": rss_result.new_item_count,
            "rss_duplicates_skipped": rss_result.duplicate_item_count,
            "atom_new_items": atom_result.new_item_count,
            "listing_candidate_urls": len(listing_urls),
            "backfill_candidates": len(discovered_candidates),
            "raw_gzip_roundtrip_ok": roundtrip_ok,
        },
        output_paths={"summary_json": str(summary_path)},
    )


def main() -> None:
    """Parse CLI arguments and run the scraping stage demonstration."""
    parser = argparse.ArgumentParser(description="Run KozTudat scraping stage demo.")
    parser.add_argument("--output-dir", default=f"{StorageDefaults.DefaultOutputRoot}/scraping")
    parser.add_argument("--live", action="store_true", help="Also poll one live RSS feed over HTTPS.")
    args = parser.parse_args()

    summary = run_scraping_demo(Path(args.output_dir), live=args.live)
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
