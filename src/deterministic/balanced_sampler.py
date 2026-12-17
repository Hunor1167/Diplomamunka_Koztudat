"""Stratified political subset sampler balancing sources, months, and keyword floors."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
import hashlib
import math
from typing import Dict, List, Optional, Tuple

from deterministic.models import (
    BalancedSampleReport,
    DeterministicDefaults,
    PoliticalMatchResult,
    SamplingCandidate,
    SamplingState,
)


class BalancedPoliticalSampler:
    """
    Select a balanced political subset enforcing per-keyword floors and sqrt-weighted quotas.

    Arguments
    ---------
    target_size: int
        Maximum number of articles to select.
    keyword_floor: int
        Minimum quota requested for each active political keyword.
    """

    def __init__(
        self,
        target_size: int = DeterministicDefaults.DefaultTargetSampleSize,
        keyword_floor: int = DeterministicDefaults.DefaultKeywordFloor,
    ) -> None:
        self._target_size = target_size
        self._keyword_floor = keyword_floor

    def _stable_fraction(self, value: str) -> float:
        digest = hashlib.sha1(value.encode("utf-8")).hexdigest()

        return int(digest[:12], 16) / float(16**12 - 1)

    def _parse_datetime(self, raw_value: str) -> Optional[datetime]:
        if not raw_value:
            return None

        try:
            dt = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        except ValueError:
            return None

        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)

    def _month_key(self, value: Optional[datetime]) -> str:
        return "unknown" if value is None else value.astimezone(UTC).strftime("%Y-%m")

    def _sqrt_targets(self, pool_counts: Counter[str], target_size: int) -> Dict[str, int]:
        if not pool_counts:
            return {}

        weighted = {key: math.sqrt(count) for key, count in pool_counts.items() if count > 0}
        weight_sum = sum(weighted.values())
        if weight_sum <= 0:
            return {key: 0 for key in pool_counts}

        return {
            key: max(1, round(target_size * (weight / weight_sum)))
            for key, weight in weighted.items()
        }

    def _candidate_score(
        self,
        candidate: SamplingCandidate,
        state: SamplingState,
        source_targets: Dict[str, int],
        month_targets: Dict[str, int],
        group_targets: Dict[str, int],
    ) -> Tuple[float, float, float, float, float]:
        source_target = max(source_targets.get(candidate.source_key, 1), 1)
        month_target = max(month_targets.get(candidate.month_key, 1), 1)
        source_need = max(0.0, (source_target - state.source_counts.get(candidate.source_key, 0)) / source_target)
        month_need = max(0.0, (month_target - state.month_counts.get(candidate.month_key, 0)) / month_target)

        group_need = 0.0
        if candidate.group_keys:
            group_scores = [
                max(0.0, (max(group_targets.get(group, 1), 1) - state.group_counts.get(group, 0)) / max(group_targets.get(group, 1), 1))
                for group in candidate.group_keys
            ]
            group_need = max(group_scores)

        overlap_bonus = min(candidate.overlap_count, 8) / 8.0

        return (source_need, month_need, group_need, overlap_bonus, -candidate.stable_tie_break)

    def _select_best(
        self,
        candidates: List[SamplingCandidate],
        state: SamplingState,
        source_targets: Dict[str, int],
        month_targets: Dict[str, int],
        group_targets: Dict[str, int],
    ) -> Optional[SamplingCandidate]:
        best: Optional[SamplingCandidate] = None
        best_score: Optional[Tuple[float, float, float, float, float]] = None
        for candidate in candidates:
            if candidate.raw_document_id in state.selected_ids:
                continue
            score = self._candidate_score(candidate, state, source_targets, month_targets, group_targets)
            if best_score is None or score > best_score:
                best_score = score
                best = candidate

        return best

    def _take_candidate(self, candidate: SamplingCandidate, state: SamplingState) -> None:
        state.selected_ids.add(candidate.raw_document_id)
        state.selected.append(candidate)
        state.source_counts[candidate.source_key] = state.source_counts.get(candidate.source_key, 0) + 1
        state.month_counts[candidate.month_key] = state.month_counts.get(candidate.month_key, 0) + 1
        for group in candidate.group_keys:
            state.group_counts[group] = state.group_counts.get(group, 0) + 1
        for keyword_key in candidate.keyword_keys:
            state.keyword_counts[keyword_key] = state.keyword_counts.get(keyword_key, 0) + 1

    def build_candidates(self, matches: List[PoliticalMatchResult]) -> List[SamplingCandidate]:
        """
        Convert positive PoliticalMatchResult entries into SamplingCandidate records.

        Arguments
        ---------
        matches: List[PoliticalMatchResult]
            Political classification results.

        Returns
        -------
            List of SamplingCandidate instances with keyword hit metadata.
        """
        candidates: List[SamplingCandidate] = []
        for item in matches:
            if not item.political_subset_label:
                continue
            keyword_keys = [
                f"{group}:{keyword}"
                for group, keywords in item.group_hits.items()
                for keyword in keywords
            ]
            if not keyword_keys:
                continue

            pub_dt = self._parse_datetime(item.published_at)
            candidates.append(
                SamplingCandidate(
                    raw_document_id=item.raw_document_id,
                    source_key=item.source_key,
                    canonical_url=item.canonical_url,
                    published_at=pub_dt,
                    month_key=self._month_key(pub_dt),
                    hits=item.group_hits,
                    keyword_keys=sorted(set(keyword_keys)),
                    group_keys=sorted(item.group_hits.keys()),
                    overlap_count=len(set(keyword_keys)),
                    stable_tie_break=self._stable_fraction(item.raw_document_id),
                )
            )

        return candidates

    def sample(
        self,
        candidates: List[SamplingCandidate],
        target_size: Optional[int] = None,
        keyword_floor: Optional[int] = None,
    ) -> BalancedSampleReport:
        """
        Execute keyword-floor and sqrt-balanced stratified selection over political candidates.

        Arguments
        ---------
        candidates: List[SamplingCandidate]
            Eligible political candidates.
        target_size: Optional[int]
            Override for maximum selected sample count.
        keyword_floor: Optional[int]
            Override for per-keyword minimum coverage quota.

        Returns
        -------
            BalancedSampleReport containing selected IDs and balance distributions.
        """
        eff_target = target_size if target_size is not None else self._target_size
        eff_floor = keyword_floor if keyword_floor is not None else self._keyword_floor
        state = SamplingState()

        keyword_index: Dict[str, List[SamplingCandidate]] = defaultdict(list)
        for candidate in candidates:
            for keyword_key in candidate.keyword_keys:
                keyword_index[keyword_key].append(candidate)

        source_targets = self._sqrt_targets(Counter(c.source_key for c in candidates), eff_target)
        month_targets = self._sqrt_targets(Counter(c.month_key for c in candidates), eff_target)
        group_targets = self._sqrt_targets(
            Counter(group for c in candidates for group in c.group_keys), eff_target
        )

        active_keywords = sorted(
            ((key, bucket) for key, bucket in keyword_index.items() if bucket),
            key=lambda item: (len(item[1]), item[0]),
        )
        for keyword_key, bucket in active_keywords:
            quota = min(eff_floor, len(bucket))
            while state.keyword_counts.get(keyword_key, 0) < quota and len(state.selected) < eff_target:
                chosen = self._select_best(bucket, state, source_targets, month_targets, group_targets)
                if chosen is None:
                    break
                self._take_candidate(chosen, state)

        remaining_pool = [c for c in candidates if c.raw_document_id not in state.selected_ids]
        while len(state.selected) < eff_target:
            chosen = self._select_best(remaining_pool, state, source_targets, month_targets, group_targets)
            if chosen is None:
                break
            self._take_candidate(chosen, state)

        return BalancedSampleReport(
            target_size=eff_target,
            selected_size=len(state.selected),
            active_keyword_count=len(active_keywords),
            keyword_floor=eff_floor,
            source_counts=dict(state.source_counts),
            month_counts=dict(state.month_counts),
            group_counts=dict(state.group_counts),
            selected_document_ids=[c.raw_document_id for c in state.selected],
        )
