"""Deterministic stylometric text metrics engine with HuSpaCy and regex fallback support."""

from collections import Counter, defaultdict
import math
import re
from statistics import median
from typing import Any, Dict, List, Optional, Tuple

import spacy

from common.text import clean_whitespace
from deterministic.models import ArticleTextMetrics, DeterministicDefaults, PortalMetricsSummary


class DeterministicTextMetricsEngine:
    """
    Compute 28 deterministic stylometric and lexical-diversity metrics on Hungarian article text.

    Arguments
    ---------
    use_huspacy: bool
        Whether to attempt loading HuSpaCy / hu_core_news_md before regex tokenization fallback.
    """

    def __init__(self, use_huspacy: bool = True) -> None:
        self._word_re = re.compile(r"\b[\w'-]+\b", flags=re.UNICODE)
        self._sentence_split_re = re.compile(r"(?<=[.!?])\s+")
        self._paragraph_split_re = re.compile(r"\n\s*\n+")
        self._nlp: Optional[Any] = None
        self._backend = "regex_fallback"
        if use_huspacy:
            self._nlp, self._backend = self._try_load_nlp()

    def _try_load_nlp(self) -> Tuple[Optional[Any], str]:
        for loader_name in ("hu_core_news_md", "hu_core_news_lg"):
            try:
                return spacy.load(loader_name, disable=["ner", "lemmatizer"]), f"huspacy:{loader_name}"
            except OSError:
                continue

        try:
            import huspacy

            return huspacy.load("hu_core_news_md"), "huspacy:hu_core_news_md"
        except Exception:
            return None, "regex_fallback"

    def _tokenize_words(self, text: str) -> List[str]:
        return [token.lower() for token in self._word_re.findall(text)]

    def _split_paragraphs(self, text: str) -> List[str]:
        stripped = text.strip()
        if not stripped:
            return []

        paragraphs = [part.strip() for part in self._paragraph_split_re.split(stripped) if part.strip()]
        if len(paragraphs) > 1:
            return paragraphs

        lines = [line.strip() for line in stripped.splitlines() if line.strip()]

        return lines if len(lines) > 1 else [stripped]

    def _split_sentences(self, text: str) -> List[str]:
        stripped = clean_whitespace(text)
        if not stripped:
            return []

        sentences = [part.strip() for part in self._sentence_split_re.split(stripped) if part.strip()]

        return sentences if sentences else [stripped]

    def _count_ngrams(self, tokens: List[str], n: int) -> Tuple[int, int, float]:
        if len(tokens) < n:
            return 0, 0, 0.0

        ngrams = [tuple(tokens[idx : idx + n]) for idx in range(len(tokens) - n + 1)]
        counts = Counter(ngrams)
        total = len(ngrams)
        repeated = sum(count - 1 for count in counts.values() if count > 1)
        top_share = max(counts.values()) / total if total else 0.0

        return repeated, total, top_share

    def _mtld_direction(self, tokens: List[str], threshold: float) -> float:
        if not tokens:
            return 0.0
        if len(tokens) == 1:
            return 1.0

        factors = 0.0
        segment_counts: Counter[str] = Counter()
        segment_tokens = 0
        segment_types = 0

        for token in tokens:
            segment_tokens += 1
            if segment_counts[token] == 0:
                segment_types += 1
            segment_counts[token] += 1

            if segment_tokens > 0 and (segment_types / segment_tokens) <= threshold:
                factors += 1.0
                segment_counts.clear()
                segment_tokens = 0
                segment_types = 0

        if segment_tokens == 0:
            return len(tokens) / factors if factors > 0 else float(len(tokens))

        current_ttr = segment_types / segment_tokens if segment_tokens else 0.0
        partial_factor = (1.0 - current_ttr) / (1.0 - threshold) if threshold < 1.0 else 0.0
        total_factors = factors + max(partial_factor, 0.0)

        return float(len(tokens)) if total_factors <= 0.0 else len(tokens) / total_factors

    def _variance(self, values: List[int]) -> float:
        if len(values) <= 1:
            return 0.0

        mean_val = sum(values) / len(values)

        return sum((value - mean_val) ** 2 for value in values) / len(values)

    def compute_metrics(self, text: str) -> ArticleTextMetrics:
        """
        Compute all 28 deterministic stylometric metrics for an article text string.

        Arguments
        ---------
        text: str
            Cleaned article body text.

        Returns
        -------
            ArticleTextMetrics containing structural, lexical, repetition, and punctuation measures.
        """
        stripped = (text or "").strip()
        char_count = len(stripped)
        paragraphs = self._split_paragraphs(stripped)

        if stripped and self._nlp is not None:
            doc = self._nlp(stripped)
            words = [
                str(tok.text).strip().lower()
                for tok in doc
                if str(tok.text).strip() and self._word_re.fullmatch(str(tok.text).strip())
            ]
            sentences = [
                sent_text
                for sent in getattr(doc, "sents", [])
                if (sent_text := clean_whitespace(str(sent.text)))
            ]
        else:
            words = self._tokenize_words(stripped)
            sentences = self._split_sentences(stripped)

        word_count = len(words)
        sentence_lengths_words = [len(self._tokenize_words(s)) for s in sentences] if sentences else []
        sentence_lengths_chars = [len(s) for s in sentences] if sentences else []

        unique_words = len(set(words))
        token_counts = Counter(words)
        hapax_count = sum(1 for count in token_counts.values() if count == 1)
        rep_bigram_count, bigram_total, top_bigram_share = self._count_ngrams(words, 2)
        rep_trigram_count, trigram_total, top_trigram_share = self._count_ngrams(words, 3)

        quote_char_count = sum(stripped.count(ch) for ch in DeterministicDefaults.QuoteChars)
        long_word_count = sum(1 for tok in words if len(tok) >= DeterministicDefaults.LongWordMinLength)
        mtld_threshold = DeterministicDefaults.MtldThreshold
        mtld = (
            (self._mtld_direction(words, mtld_threshold) + self._mtld_direction(list(reversed(words)), mtld_threshold)) / 2.0
            if words
            else 0.0
        )
        denom_words = word_count or 1

        return ArticleTextMetrics(
            tokenizer_backend=self._backend,
            char_count=char_count,
            word_count=word_count,
            sentence_count=len(sentences) if sentences else (1 if stripped else 0),
            paragraph_count=len(paragraphs),
            avg_sentence_length_words=(word_count / len(sentences)) if sentences else 0.0,
            avg_sentence_length_chars=(char_count / len(sentences)) if sentences else 0.0,
            sentence_length_variance_words=self._variance(sentence_lengths_words),
            sentence_length_variance_chars=self._variance(sentence_lengths_chars),
            avg_word_length=(sum(len(tok) for tok in words) / word_count) if word_count else 0.0,
            unique_word_count=unique_words,
            ttr=(unique_words / word_count) if word_count else 0.0,
            root_ttr=(unique_words / math.sqrt(word_count)) if word_count else 0.0,
            hapax_ratio=(hapax_count / word_count) if word_count else 0.0,
            mtld=mtld,
            repeated_unigram_ratio=((word_count - unique_words) / word_count) if word_count else 0.0,
            repeated_bigram_ratio=(rep_bigram_count / bigram_total) if bigram_total else 0.0,
            repeated_trigram_ratio=(rep_trigram_count / trigram_total) if trigram_total else 0.0,
            top_token_share=(max(token_counts.values()) / word_count) if word_count else 0.0,
            top_bigram_share=top_bigram_share,
            top_trigram_share=top_trigram_share,
            quoted_text_ratio=(quote_char_count / char_count) if char_count else 0.0,
            long_word_ratio=(long_word_count / denom_words) if word_count else 0.0,
            comma_density_per_1k_words=(stripped.count(",") / denom_words) * 1000.0,
            semicolon_density_per_1k_words=(stripped.count(";") / denom_words) * 1000.0,
            colon_density_per_1k_words=(stripped.count(":") / denom_words) * 1000.0,
            quote_density_per_1k_words=(quote_char_count / denom_words) * 1000.0,
            exclamation_density_per_1k_words=(stripped.count("!") / denom_words) * 1000.0,
            question_density_per_1k_words=(stripped.count("?") / denom_words) * 1000.0,
        )

    def summarize_by_portal(
        self,
        records: List[Tuple[str, ArticleTextMetrics]],
    ) -> List[PortalMetricsSummary]:
        """
        Aggregate per-portal median stylometric indicators across analyzed articles.

        Arguments
        ---------
        records: List[Tuple[str, ArticleTextMetrics]]
            Sequence of (source_key, metrics) tuples.

        Returns
        -------
            List of PortalMetricsSummary ordered by descending article count.
        """
        grouped: Dict[str, List[ArticleTextMetrics]] = defaultdict(list)
        for source_key, metric in records:
            grouped[source_key].append(metric)

        summaries = [
            PortalMetricsSummary(
                source_key=source_key,
                article_count=len(items),
                median_word_count=round(float(median(m.word_count for m in items)), 2),
                median_ttr=round(float(median(m.ttr for m in items)), 4),
                median_root_ttr=round(float(median(m.root_ttr for m in items)), 4),
                median_mtld=round(float(median(m.mtld for m in items)), 4),
                median_repeated_bigram_ratio=round(float(median(m.repeated_bigram_ratio for m in items)), 4),
                median_repeated_trigram_ratio=round(float(median(m.repeated_trigram_ratio for m in items)), 4),
            )
            for source_key, items in grouped.items()
        ]
        summaries.sort(key=lambda row: (-row.article_count, row.source_key))

        return summaries
