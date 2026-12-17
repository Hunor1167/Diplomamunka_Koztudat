"""End-to-end KozTudat pipeline orchestrator running all seven thesis stages on bundled sample data."""

import argparse
from pathlib import Path
from typing import Dict, List

from common.constants import StorageDefaults
from common.models import StageRunSummary
from common.storage import JsonFileStore
from deterministic.__main__ import run_deterministic_demo
from entity_resolution.__main__ import run_entity_resolution_demo
from ingestion.__main__ import run_ingestion_demo
from knowledge_graph.__main__ import run_knowledge_graph_demo
from llm_analysis.__main__ import run_llm_analysis_demo
from scraping.__main__ import run_scraping_demo
from topic_modeling.__main__ import run_topic_modeling_demo


def run_all_stages(output_root: Path, live: bool = False) -> List[StageRunSummary]:
    """
    Execute every thesis pipeline stage sequentially and write a consolidated run report.

    Arguments
    ---------
    output_root: Path
        Root output directory under which each stage writes its artifacts.
    live: bool
        When True, enable optional live network or OpenAI API calls in supported stages.

    Returns
    -------
        Ordered list of StageRunSummary objects across all seven stages.
    """
    summaries: List[StageRunSummary] = [
        run_scraping_demo(output_root / "scraping", live=live),
        run_ingestion_demo(output_root / "ingestion"),
        run_deterministic_demo(output_root / "deterministic"),
        run_topic_modeling_demo(output_root / "topic_modeling", live_embeddings=live),
        run_llm_analysis_demo(output_root / "llm_analysis", live=live),
        run_knowledge_graph_demo(output_root / "knowledge_graph", live=live),
        run_entity_resolution_demo(output_root / "entity_resolution"),
    ]

    store = JsonFileStore()
    payload: Dict[str, object] = {
        "pipeline_status": "ok",
        "stages": [summary.model_dump() for summary in summaries],
    }
    store.write_json(output_root / "pipeline_summary.json", payload)

    return summaries


def main() -> None:
    """Parse CLI arguments and run the complete KozTudat pipeline demonstration."""
    parser = argparse.ArgumentParser(description="Run full end-to-end KozTudat thesis pipeline.")
    parser.add_argument("--output-dir", default=StorageDefaults.DefaultOutputRoot)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Enable live HTTP/OpenAI API calls (requires OPENAI_API_KEY).",
    )
    args = parser.parse_args()

    summaries = run_all_stages(Path(args.output_dir), live=args.live)
    for summary in summaries:
        print(f"[{summary.stage}] status={summary.status} metrics={summary.metrics}")


if __name__ == "__main__":
    main()
