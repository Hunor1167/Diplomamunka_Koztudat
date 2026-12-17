"""OpenAI Responses API extractor producing claim-centric article knowledge graphs."""

import json
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib import error, request

from common.text import sanitize_utf8
from knowledge_graph.models import ArticleKgGraph, KnowledgeGraphDefaults


class KgLlmExtractor:
    """
    Extract structured nodes, claims, and relations per article using OpenAI /v1/responses.

    Arguments
    ---------
    model: str
        OpenAI model name used for graph extraction.
    reasoning_effort: str
        Reasoning effort parameter passed to OpenAI Responses API.
    max_output_tokens: int
        Maximum completion tokens per article graph.
    prompt_pack_path: Optional[Path]
        Optional override path to kg_extraction_prompt_pack_hu.md.
    """

    def __init__(
        self,
        model: str = KnowledgeGraphDefaults.ModelName,
        reasoning_effort: str = KnowledgeGraphDefaults.ReasoningEffort,
        max_output_tokens: int = KnowledgeGraphDefaults.MaxOutputTokens,
        prompt_pack_path: Optional[Path] = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent
        path = (
            prompt_pack_path
            if prompt_pack_path is not None
            else base_dir / "prompts" / "kg_extraction_prompt_pack_hu.md"
        )
        markdown = path.read_text(encoding="utf-8")
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._max_output_tokens = max_output_tokens
        self._prefix_template = self._extract_block(markdown, r"##\s+Shared article prefix\s+")
        self._kg_suffix = self._extract_block(markdown, r"##\s+Production suffix\s+")

    def _extract_block(self, text: str, heading_pattern: str) -> str:
        pattern = rf"{heading_pattern}.*?```text\n(.*?)\n```"
        if (match := re.search(pattern, text, flags=re.DOTALL)) is None:
            raise RuntimeError(f"Could not extract KG prompt block for pattern: {heading_pattern}")

        return match.group(1).strip()

    def _sanitize_json_value(self, value: Any) -> Any:
        if isinstance(value, str):
            return sanitize_utf8(value)
        if isinstance(value, list):
            return [self._sanitize_json_value(item) for item in value]
        if isinstance(value, dict):
            return {str(key): self._sanitize_json_value(item) for key, item in value.items()}

        return value

    def _post_responses(self, api_key: str, payload: Dict[str, Any], max_retries: int = 6) -> Dict[str, Any]:
        data = json.dumps(self._sanitize_json_value(payload), ensure_ascii=False).encode("utf-8")
        last_error: Optional[Exception] = None
        for attempt in range(1, max_retries + 1):
            req = request.Request(
                "https://api.openai.com/v1/responses",
                data=data,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                method="POST",
            )
            try:
                with request.urlopen(req, timeout=300) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                last_error = RuntimeError(f"HTTP {exc.code}: {body}")
                if exc.code in {408, 409, 429, 500, 502, 503, 504} and attempt < max_retries:
                    time.sleep(min(45.0, 2.5 * attempt))
                    continue
                raise last_error from exc
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    time.sleep(min(45.0, 2.5 * attempt))
                    continue
                raise

        raise last_error if last_error is not None else RuntimeError("Responses API call failed.")

    def _extract_output_text(self, response_payload: Dict[str, Any]) -> str:
        if isinstance(response_payload.get("output_text"), str) and response_payload.get("output_text"):
            return str(response_payload["output_text"]).strip()

        chunks: List[str] = []
        for item in response_payload.get("output", []) or []:
            for content in item.get("content", []) or []:
                if isinstance((text := content.get("text")), str) and text.strip():
                    chunks.append(text)

        return "\n".join(chunks).strip()

    def build_prompt(self, title: str, body_text: str) -> str:
        """
        Render the complete Hungarian KG extraction prompt for one article.

        Arguments
        ---------
        title: str
            Article headline.
        body_text: str
            Cleaned article body text.

        Returns
        -------
            Rendered user prompt string.
        """
        prefix = self._prefix_template.replace("{{TITLE}}", sanitize_utf8(title).strip()).replace(
            "{{CLEANED_TEXT}}", sanitize_utf8(body_text).strip()
        )

        return f"{prefix}\n{self._kg_suffix}"

    def parse_graph_output(self, raw_text: str) -> Optional[ArticleKgGraph]:
        """
        Parse and validate JSON KG output, returning None when structurally malformed.

        Arguments
        ---------
        raw_text: str
            Model output text expected to contain a JSON object with nodes, claims, and relations.

        Returns
        -------
            Validated ArticleKgGraph, or None when parsing fails.
        """
        if not raw_text:
            return None

        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError:
            return None

        if not isinstance(payload, dict) or not isinstance(payload.get("nodes"), list):
            return None

        return ArticleKgGraph(
            nodes=list(payload.get("nodes") or []),
            claims=list(payload.get("claims") or []),
            relations=list(payload.get("relations") or []),
        )

    def estimate_cost(self, usage: Dict[str, Any]) -> float:
        """
        Estimate USD cost for a single Responses API call including cached prompt tokens.

        Arguments
        ---------
        usage: Dict[str, Any]
            Response usage dictionary.

        Returns
        -------
            Estimated USD cost float.
        """
        input_tokens = int(usage.get("input_tokens", 0) or 0)
        output_tokens = int(usage.get("output_tokens", 0) or 0)
        cached_tokens = int((usage.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0)
        billable_input = max(0, input_tokens - cached_tokens)

        return (
            (billable_input / 1000000.0) * KnowledgeGraphDefaults.InputPricePerMillionUsd
            + (cached_tokens / 1000000.0) * KnowledgeGraphDefaults.CachedInputPricePerMillionUsd
            + (output_tokens / 1000000.0) * KnowledgeGraphDefaults.OutputPricePerMillionUsd
        )

    def extract_live(
        self,
        title: str,
        body_text: str,
        api_key: Optional[str] = None,
    ) -> Tuple[Optional[ArticleKgGraph], Dict[str, Any]]:
        """
        Execute a live OpenAI Responses API extraction call for a single article.

        Arguments
        ---------
        title: str
            Article headline.
        body_text: str
            Cleaned article body text.
        api_key: Optional[str]
            Optional explicit OpenAI API key.

        Returns
        -------
            Tuple of validated ArticleKgGraph (or None on parse error) and raw response metadata.
        """
        resolved_key = (api_key or os.getenv("OPENAI_API_KEY", "")).strip()
        if not resolved_key:
            raise RuntimeError("OPENAI_API_KEY is required for live KG extraction.")

        prompt = self.build_prompt(title, body_text)
        payload: Dict[str, Any] = {
            "model": self._model,
            "reasoning": {"effort": self._reasoning_effort},
            "max_output_tokens": self._max_output_tokens,
            "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}],
        }
        response_payload = self._post_responses(resolved_key, payload)
        output_text = self._extract_output_text(response_payload)
        graph = self.parse_graph_output(output_text)

        return graph, response_payload
