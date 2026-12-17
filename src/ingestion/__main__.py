"""CLI demonstration for HTML extraction, text normalization, and research quality gating."""

import argparse
from pathlib import Path
from typing import Any, Dict, List

from common.constants import StorageDefaults
from common.models import StageRunSummary
from common.storage import JsonFileStore
from ingestion.extractor import ArticleHtmlExtractor
from ingestion.normalizer import ArticleTextNormalizer
from ingestion.quality_gate import ArticleQualityGate


def run_ingestion_demo(output_dir: Path) -> StageRunSummary:
    """
    Extract, normalize, and quality-gate all bundled HTML documents in sample_data/manifest.json.

    Arguments
    ---------
    output_dir: Path
        Directory where ingested JSON outputs are written.

    Returns
    -------
        StageRunSummary with extraction, normalization, and quality gate counts.
    """
    pkg_dir = Path(__file__).resolve().parent
    sample_dir = pkg_dir / "sample_data"
    store = JsonFileStore()
    manifest: List[Dict[str, Any]] = store.read_json(sample_dir / "manifest.json")

    extractor = ArticleHtmlExtractor()
    normalizer = ArticleTextNormalizer(extractor=extractor)
    gate = ArticleQualityGate()

    results: List[Dict[str, Any]] = []
    ready_count = 0
    rejected_count = 0
    noise_stripped_total = 0

    for item in manifest:
        html_content = (sample_dir / str(item["file"])).read_text(encoding="utf-8")
        extracted = extractor.extract(str(item["source_key"]), str(item["canonical_url"]), html_content)
        normalized = normalizer.normalize(
            str(item["source_key"]),
            str(item["canonical_url"]),
            html_content,
            extracted,
        )
        verdict = gate.evaluate(normalized)
        noise_stripped_total += int(normalized.metadata.get("inline_noise_fragments_removed", 0))
        if verdict.analysis_ready:
            ready_count += 1
        else:
            rejected_count += 1

        results.append(
            {
                "file": item["file"],
                "extracted": extracted.model_dump(),
                "normalized": normalized.model_dump(),
                "quality_gate": verdict.model_dump(),
            }
        )

    out_path = store.write_json(output_dir / "ingested_articles.json", results)

    return StageRunSummary(
        stage="ingestion",
        status="ok",
        metrics={
            "documents_processed": len(results),
            "analysis_ready_count": ready_count,
            "rejected_count": rejected_count,
            "inline_noise_fragments_stripped": noise_stripped_total,
        },
        output_paths={"ingested_json": str(out_path)},
    )


def main() -> None:
    """Parse CLI arguments and run the ingestion stage demonstration."""
    parser = argparse.ArgumentParser(description="Run KozTudat ingestion stage demo.")
    parser.add_argument("--output-dir", default=f"{StorageDefaults.DefaultOutputRoot}/ingestion")
    args = parser.parse_args()

    summary = run_ingestion_demo(Path(args.output_dir))
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
