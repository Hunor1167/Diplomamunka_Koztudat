"""OpenAI chat completion scorer with top-logprob label selection and prompt-caching cost accounting."""

import json
import os
import time
from typing import Any, Dict, List, Optional
from urllib import error, request

from common.text import sanitize_utf8
from llm_analysis.models import (
    AnalysisDimension,
    CostSummary,
    DimensionScoreResult,
    LlmAnalysisDefaults,
    LogprobCandidate,
    ScoreLabel,
)
from llm_analysis.prompt_pack import AnalysisPromptPack


class LlmArticleScorer:
    """
    Score articles via OpenAI v1/chat/completions and decode discrete labels from top_logprobs.

    Arguments
    ---------
    model: str
        OpenAI model name used for scoring.
    max_completion_tokens: int
        Output token cap per dimension call.
    prompt_pack: Optional[AnalysisPromptPack]
        Optional pre-loaded AnalysisPromptPack.
    """

    def __init__(
        self,
        model: str = LlmAnalysisDefaults.ModelName,
        max_completion_tokens: int = LlmAnalysisDefaults.MaxCompletionTokens,
        prompt_pack: Optional[AnalysisPromptPack] = None,
    ) -> None:
        self._model = model
        self._max_completion_tokens = max_completion_tokens
        self._prompt_pack = prompt_pack if prompt_pack is not None else AnalysisPromptPack()
        self._allowed_values = {label.value for label in ScoreLabel}

    def _sanitize_json_value(self, value: Any) -> Any:
        if isinstance(value, str):
            return sanitize_utf8(value)
        if isinstance(value, list):
            return [self._sanitize_json_value(item) for item in value]
        if isinstance(value, dict):
            return {str(key): self._sanitize_json_value(item) for key, item in value.items()}

        return value

    def _normalize_candidate(self, token: str) -> Optional[ScoreLabel]:
        stripped = token.strip()
        if stripped in self._allowed_values:
            return ScoreLabel(stripped)

        return None

    def _post_chat_completion(self, api_key: str, payload: Dict[str, Any], max_retries: int = 5) -> Dict[str, Any]:
        data = json.dumps(self._sanitize_json_value(payload), ensure_ascii=False).encode("utf-8")
        last_error: Optional[Exception] = None
        for attempt in range(1, max_retries + 1):
            req = request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=data,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                method="POST",
            )
            try:
                with request.urlopen(req, timeout=180) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                last_error = RuntimeError(f"HTTP {exc.code}: {body}")
                if exc.code in {408, 409, 429, 500, 502, 503, 504} and attempt < max_retries:
                    time.sleep(min(30.0, 2.0 * attempt))
                    continue
                raise last_error from exc
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    time.sleep(min(30.0, 2.0 * attempt))
                    continue
                raise

        raise last_error if last_error is not None else RuntimeError("Chat completion failed.")

    def build_payload(self, prompt: str) -> Dict[str, Any]:
        """
        Build a deterministic temperature=0, top_p=1, logprobs=True request payload.

        Arguments
        ---------
        prompt: str
            Rendered prompt text for one dimension.

        Returns
        -------
            JSON-serializable OpenAI chat completions request dictionary.
        """
        return {
            "model": self._model,
            "temperature": 0,
            "top_p": 1,
            "logprobs": True,
            "top_logprobs": LlmAnalysisDefaults.TopLogprobs,
            "max_completion_tokens": self._max_completion_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }

    def decode_response(
        self,
        dimension: AnalysisDimension,
        response_payload: Dict[str, Any],
    ) -> DimensionScoreResult:
        """
        Decode the highest-probability valid score label from an OpenAI chat completion payload.

        Arguments
        ---------
        dimension: AnalysisDimension
            Dimension evaluated in this API response.
        response_payload: Dict[str, Any]
            Raw OpenAI /v1/chat/completions JSON response.

        Returns
        -------
            DimensionScoreResult with selected label, logprob candidates, and token usage.
        """
        choice = response_payload["choices"][0]
        emitted = str(choice["message"]["content"]).strip()
        emitted_norm = self._normalize_candidate(emitted)
        emitted_label = emitted_norm.value if emitted_norm is not None else emitted

        logprob_entries = ((choice.get("logprobs") or {}).get("content")) or []
        candidates: List[LogprobCandidate] = []
        if logprob_entries:
            first = logprob_entries[0]
            for cand in first.get("top_logprobs", []):
                tok = str(cand.get("token", "") or "")
                if (norm_label := self._normalize_candidate(tok)) is None:
                    continue
                candidates.append(
                    LogprobCandidate(token=tok, normalized=norm_label, logprob=float(cand["logprob"]))
                )

            emitted_tok = str(first.get("token", "") or "")
            emitted_lp = first.get("logprob")
            if (norm_tok := self._normalize_candidate(emitted_tok)) is not None and emitted_lp is not None:
                if not any(item.normalized == norm_tok for item in candidates):
                    candidates.append(
                        LogprobCandidate(token=emitted_tok, normalized=norm_tok, logprob=float(emitted_lp))
                    )

        if not candidates:
            if emitted_norm is None:
                raise RuntimeError(f"No valid label candidates found in emitted response: {emitted!r}")
            return DimensionScoreResult(
                analysis_key=dimension,
                selected_label=emitted_norm,
                emitted_label=emitted_label,
                selected_from_top_logprobs=False,
                model=str(response_payload.get("model", "")),
                usage=dict(response_payload.get("usage") or {}),
            )

        best = max(candidates, key=lambda item: item.logprob)

        return DimensionScoreResult(
            analysis_key=dimension,
            selected_label=best.normalized,
            emitted_label=emitted_label,
            selected_from_top_logprobs=(best.normalized.value != emitted_label),
            selected_logprob=best.logprob,
            top_candidates=candidates,
            model=str(response_payload.get("model", "")),
            usage=dict(response_payload.get("usage") or {}),
        )

    def score_article_live(
        self,
        title: str,
        body_text: str,
        api_key: Optional[str] = None,
        sleep_seconds: float = 0.1,
    ) -> Dict[str, DimensionScoreResult]:
        """
        Score all 10 rhetorical dimensions on one article using live OpenAI API calls.

        Arguments
        ---------
        title: str
            Anonymized article headline.
        body_text: str
            Anonymized cleaned article body.
        api_key: Optional[str]
            Optional explicit OpenAI API key.
        sleep_seconds: float
            Delay between sequential calls.

        Returns
        -------
            Dictionary mapping dimension string to DimensionScoreResult.
        """
        resolved_key = (api_key or os.getenv("OPENAI_API_KEY", "")).strip()
        if not resolved_key:
            raise RuntimeError("OPENAI_API_KEY is required for live LLM scoring.")

        results: Dict[str, DimensionScoreResult] = {}
        for dimension in self._prompt_pack.dimensions():
            prompt = self._prompt_pack.build_prompt(dimension, title, body_text)
            raw_resp = self._post_chat_completion(resolved_key, self.build_payload(prompt))
            results[dimension.value] = self.decode_response(dimension, raw_resp)
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)

        return results

    def estimate_cost_summary(
        self,
        prompt_tokens: int,
        cached_prompt_tokens: int,
        output_tokens: int,
    ) -> CostSummary:
        """
        Compute actual cached cost and uncached counterfactual savings.

        Arguments
        ---------
        prompt_tokens: int
            Total prompt tokens billed across all requests.
        cached_prompt_tokens: int
            Prompt tokens hitting the discounted prompt cache.
        output_tokens: int
            Total completion tokens generated.

        Returns
        -------
            CostSummary with cached cost, counterfactual uncached cost, and savings percentage.
        """
        uncached_tokens = max(0, prompt_tokens - cached_prompt_tokens)
        actual_cost = (
            (uncached_tokens * LlmAnalysisDefaults.InputPricePerMillionUsd / 1000000.0)
            + (cached_prompt_tokens * LlmAnalysisDefaults.CachedInputPricePerMillionUsd / 1000000.0)
            + (output_tokens * LlmAnalysisDefaults.OutputPricePerMillionUsd / 1000000.0)
        )
        uncached_cost = (
            (prompt_tokens * LlmAnalysisDefaults.InputPricePerMillionUsd / 1000000.0)
            + (output_tokens * LlmAnalysisDefaults.OutputPricePerMillionUsd / 1000000.0)
        )
        savings = max(0.0, uncached_cost - actual_cost)
        savings_pct = (savings / uncached_cost * 100.0) if uncached_cost > 0 else 0.0

        return CostSummary(
            prompt_tokens=prompt_tokens,
            cached_prompt_tokens=cached_prompt_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=round(actual_cost, 6),
            uncached_cost_usd=round(uncached_cost, 6),
            cache_savings_usd=round(savings, 6),
            cache_savings_pct=round(savings_pct, 2),
        )
