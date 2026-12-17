"""Token budgeting, batch JSONL preparation, and OpenAI embedding client."""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from openai import OpenAI
import tiktoken

from common.models import ArticleDocument
from common.text import clean_whitespace
from topic_modeling.models import EmbeddingFieldBudget, TopicModelingDefaults


class EmbeddingPipeline:
    """
    Measure token budgets, prepare embedding inputs, and query OpenAI embeddings.

    Arguments
    ---------
    model: str
        OpenAI embedding model identifier.
    dimensions: int
        Target embedding vector dimensionality.
    """

    def __init__(
        self,
        model: str = TopicModelingDefaults.EmbeddingModel,
        dimensions: int = TopicModelingDefaults.EmbeddingDimensions,
    ) -> None:
        self._model = model
        self._dimensions = dimensions
        try:
            self._encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            self._encoding = tiktoken.get_encoding("cl100k_base")

    def build_embedding_input(self, title: str, body_text: str) -> str:
        """
        Combine normalized title and cleaned body text for embedding requests.

        Arguments
        ---------
        title: str
            Article headline.
        body_text: str
            Cleaned article body text.

        Returns
        -------
            Formatted input string joining title and body with a blank line.
        """
        parts = [part for part in (clean_whitespace(title), (body_text or "").strip()) if part]

        return "\n\n".join(parts)

    def count_tokens(self, text: str) -> int:
        """
        Count tokenizer tokens for a given string.

        Arguments
        ---------
        text: str
            Input text string.

        Returns
        -------
            Number of tokens under the configured tiktoken encoding.
        """
        if not text:
            return 0

        return len(self._encoding.encode(text, disallowed_special=()))

    def compute_field_budget(self, articles: List[ArticleDocument]) -> EmbeddingFieldBudget:
        """
        Compute character counts, token counts, and Batch API cost estimates across fields.

        Arguments
        ---------
        articles: List[ArticleDocument]
            Input article corpus.

        Returns
        -------
            EmbeddingFieldBudget summarizing title, description, and body sizes.
        """
        title_chars = sum(len(a.title) for a in articles)
        title_tokens = sum(self.count_tokens(a.title) for a in articles)
        desc_chars = sum(len(a.description) for a in articles)
        desc_tokens = sum(self.count_tokens(a.description) for a in articles)
        body_chars = sum(len(a.analysis_text) for a in articles)
        body_tokens = sum(self.count_tokens(a.analysis_text) for a in articles)
        est_cost = ((title_tokens + body_tokens) / 1000000.0) * TopicModelingDefaults.BatchPricePer1MTokensUsd

        return EmbeddingFieldBudget(
            article_count=len(articles),
            title_chars=title_chars,
            title_tokens=title_tokens,
            description_chars=desc_chars,
            description_tokens=desc_tokens,
            cleaned_body_chars=body_chars,
            cleaned_body_tokens=body_tokens,
            estimated_batch_cost_usd=round(est_cost, 6),
        )

    def write_batch_jsonl(self, articles: List[ArticleDocument], output_path: Path) -> Path:
        """
        Write an OpenAI Batch API JSONL input file for text-embedding-3-small.

        Arguments
        ---------
        articles: List[ArticleDocument]
            Articles to serialize as embedding batch requests.
        output_path: Path
            Destination JSONL path.

        Returns
        -------
            Path to the written JSONL file.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        lines: List[str] = []
        for article in articles:
            input_text = self.build_embedding_input(article.title, article.analysis_text)
            payload: Dict[str, Any] = {
                "custom_id": f"{article.raw_document_id}:chunk-0000",
                "method": "POST",
                "url": "/v1/embeddings",
                "body": {
                    "model": self._model,
                    "input": input_text,
                    "dimensions": self._dimensions,
                },
            }
            lines.append(json.dumps(payload, ensure_ascii=False))

        output_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

        return output_path

    def embed_live(
        self,
        articles: List[ArticleDocument],
        api_key: Optional[str] = None,
        batch_size: int = 32,
    ) -> np.ndarray:
        """
        Generate float32 embeddings via the OpenAI Embeddings API.

        Arguments
        ---------
        articles: List[ArticleDocument]
            Articles to embed.
        api_key: Optional[str]
            Optional explicit OpenAI API key; falls back to OPENAI_API_KEY env var.
        batch_size: int
            Number of texts sent per embeddings API call.

        Returns
        -------
            2D float32 numpy array of shape (len(articles), dimensions).
        """
        resolved_key = (api_key or os.getenv("OPENAI_API_KEY", "")).strip()
        if not resolved_key:
            raise RuntimeError("OPENAI_API_KEY is required for live embedding generation.")

        client = OpenAI(api_key=resolved_key)
        vectors: List[List[float]] = []
        texts = [self.build_embedding_input(a.title, a.analysis_text) for a in articles]

        for start in range(0, len(texts), batch_size):
            chunk = texts[start : start + batch_size]
            response = client.embeddings.create(
                model=self._model,
                input=chunk,
                dimensions=self._dimensions,
            )
            vectors.extend(item.embedding for item in response.data)

        return np.asarray(vectors, dtype=np.float32)
