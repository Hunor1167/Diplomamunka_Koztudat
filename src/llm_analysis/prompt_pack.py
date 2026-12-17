"""Prompt pack parser extracting the shared cacheable prefix and 10 dimension suffixes."""

from pathlib import Path
import re
from typing import Dict, List, Optional

from common.text import sanitize_utf8
from llm_analysis.models import AnalysisDimension


class AnalysisPromptPack:
    """
    Parse article_analysis_prompt_pack_hu.md into cacheable shared prefix and dimension suffixes.

    Arguments
    ---------
    prompt_pack_path: Optional[Path]
        Optional override path to article_analysis_prompt_pack_hu.md.
    """

    def __init__(self, prompt_pack_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        path = (
            prompt_pack_path
            if prompt_pack_path is not None
            else base_dir / "prompts" / "article_analysis_prompt_pack_hu.md"
        )
        markdown = path.read_text(encoding="utf-8")
        headings: Dict[AnalysisDimension, str] = {
            AnalysisDimension.SUBJECTIVITY: "Subjectivity",
            AnalysisDimension.HEADLINE_SENSATIONALISM: "Headline sensationalism",
            AnalysisDimension.BODY_SENSATIONALISM: "Body sensationalism",
            AnalysisDimension.AROUSAL: "Arousal",
            AnalysisDimension.ABSTRACTION_LEVEL: "Abstraction level",
            AnalysisDimension.PERSONALIZATION: "Personalization",
            AnalysisDimension.ANTI_ELITISM: "Anti-elitism",
            AnalysisDimension.ENEMY_CONSTRUCTION: "Enemy construction",
            AnalysisDimension.POSITIVE_TONE: "Positive tone",
            AnalysisDimension.NEGATIVE_TONE: "Negative tone",
        }
        self._prefix_template = self._extract_block(markdown, r"##\s+Shared article prefix\s+")
        self._interpretation_rule = self._extract_block(
            markdown,
            r"Recommended shared interpretation rule to append immediately after the shared article prefix.*?",
        )
        self._suffixes: Dict[AnalysisDimension, str] = {
            dim: self._extract_block(
                markdown,
                rf"##\s+\d+\.\s+{re.escape(heading)}\s+.*?###\s+Production suffix\s+",
            )
            for dim, heading in headings.items()
        }

    def _extract_block(self, text: str, heading_pattern: str) -> str:
        pattern = rf"{heading_pattern}.*?```text\n(.*?)\n```"
        if (match := re.search(pattern, text, flags=re.DOTALL)) is None:
            raise RuntimeError(f"Could not extract prompt block for pattern: {heading_pattern}")

        return match.group(1).strip()

    def build_shared_prefix(self, title: str, body_text: str) -> str:
        """
        Render the byte-identical shared prefix placed before every dimension suffix.

        Arguments
        ---------
        title: str
            Anonymized article headline.
        body_text: str
            Anonymized cleaned article body text.

        Returns
        -------
            Rendered shared prompt prefix suitable for OpenAI prompt caching.
        """
        rendered = self._prefix_template.replace("{{TITLE}}", sanitize_utf8(title).strip()).replace(
            "{{CLEANED_TEXT}}", sanitize_utf8(body_text).strip()
        )

        return f"{rendered}\n{self._interpretation_rule}\n"

    def build_prompt(self, dimension: AnalysisDimension, title: str, body_text: str) -> str:
        """
        Assemble the full prompt for one analysis dimension on one article.

        Arguments
        ---------
        dimension: AnalysisDimension
            Target rhetorical dimension.
        title: str
            Anonymized article headline.
        body_text: str
            Anonymized cleaned article body text.

        Returns
        -------
            Complete prompt string ready for chat completion.
        """
        return self.build_shared_prefix(title, body_text) + self._suffixes[dimension]

    def dimensions(self) -> List[AnalysisDimension]:
        """Return the ordered list of all 10 configured analysis dimensions."""
        return list(self._suffixes.keys())
