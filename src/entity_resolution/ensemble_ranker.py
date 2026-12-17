"""Five-signal candidate entity-pair ranking via Reciprocal Rank Fusion and dynamic thresholding."""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from common.text import normalize_alnum
from entity_resolution.canonical_resolver import CanonicalEntityResolver
from entity_resolution.models import (
    EnsembleRankingReport,
    EntityResolutionDefaults,
    RankedPair,
    SignalScores,
    ThresholdSummary,
)


class EntityResolutionEnsembleRanker:
    """
    Block and rank candidate entity pairs with 5 similarity signals fused via RRF (Thesis Ch. 5.7).

    Arguments
    ---------
    resolver: Optional[CanonicalEntityResolver]
        Canonical resolver providing normalization, alias dictionary, and scoped-role rules.
    role_rules_path: Optional[Path]
        Optional path to role_rules.json containing benchmark pair definitions.
    """

    def __init__(
        self,
        resolver: Optional[CanonicalEntityResolver] = None,
        role_rules_path: Optional[Path] = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent
        r_path = role_rules_path if role_rules_path is not None else base_dir / "config" / "role_rules.json"
        self._resolver = resolver if resolver is not None else CanonicalEntityResolver(role_rules_path=r_path)
        self._role_rules: Dict[str, Any] = json.loads(r_path.read_text(encoding="utf-8"))
        self._initial_stopwords: Set[str] = set(self._role_rules.get("initial_stopwords", []))

    def _linear_percentile(self, sorted_vals: List[float], pct: float) -> float:
        if not sorted_vals:
            return 0.0

        pos = (len(sorted_vals) - 1) * (pct / 100.0)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        if lo == hi:
            return float(sorted_vals[lo])

        return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo))

    def _compute_initials(self, norm_name: str) -> Tuple[str, str]:
        parts = norm_name.split()
        if len(parts) < 2:
            return "", ""

        full_init = "".join(p[0] for p in parts if p)
        filtered = [p for p in parts if p not in self._initial_stopwords]
        filtered_init = "".join(p[0] for p in filtered if p) if len(filtered) >= 2 else ""

        return full_init, filtered_init

    def _is_acronym_match(
        self,
        norm_a: str,
        norm_b: str,
        init_a: Tuple[str, str],
        init_b: Tuple[str, str],
    ) -> bool:
        comp_a = norm_a.replace(" ", "")
        comp_b = norm_b.replace(" ", "")
        if len(comp_a) >= 2 and comp_a in {init_b[0], init_b[1]} and comp_a != "":
            return True

        return len(comp_b) >= 2 and comp_b in {init_a[0], init_a[1]} and comp_b != ""

    def _assign_avg_ranks(self, scores: List[float]) -> List[float]:
        m = len(scores)
        order = sorted(range(m), key=lambda idx: -scores[idx])
        ranks = [0.0] * m
        i = 0
        while i < m:
            j = i + 1
            val = scores[order[i]]
            while j < m and scores[order[j]] == val:
                j += 1
            avg_rank = (i + 1 + j) / 2.0
            for u in range(i, j):
                ranks[order[u]] = avg_rank
            i = j

        return ranks

    def _bm25_directional(
        self,
        docs: List[List[str]],
        tfs: List[Counter[str]],
        idf: Dict[str, float],
        avgdl: float,
        qi: int,
        di: int,
    ) -> float:
        dl = len(docs[di])
        if dl == 0:
            return 0.0

        k1 = EntityResolutionDefaults.Bm25K1
        b = EntityResolutionDefaults.Bm25B
        denom_const = k1 * (1.0 - b + b * dl / avgdl)
        tf_d = tfs[di]
        score = 0.0
        for tok in tfs[qi]:
            if tf := tf_d.get(tok):
                score += idf[tok] * (tf * (k1 + 1.0)) / (tf + denom_const)

        return score

    def rank_candidates(
        self,
        articles: List[Dict[str, Any]],
        graphs_by_doc: Dict[str, Dict[str, Any]],
        top_n: int = 25,
    ) -> EnsembleRankingReport:
        """
        Build label inventory, block candidates, evaluate 5 signals, and compute RRF rankings.

        Arguments
        ---------
        articles: List[Dict[str, Any]]
            Article metadata records containing raw_document_id, source_key, and analysis_text.
        graphs_by_doc: Dict[str, Dict[str, Any]]
            Original article-local knowledge graph dictionaries.
        top_n: int
            Maximum number of top-ranked candidate pairs included in top_ranked_pairs.

        Returns
        -------
            EnsembleRankingReport containing blocking stats, RRF rankings, and threshold summaries.
        """
        full_names = self._resolver.collect_verified_full_names(list(graphs_by_doc.values()))
        lookup = self._resolver.get_lookup()
        allowed_types = set(EntityResolutionDefaults.EntityTypes)

        inventory: Dict[Tuple[str, str], Dict[str, Any]] = {}
        context_links: Set[Tuple[Tuple[str, str], Tuple[str, str]]] = set()

        for row in articles:
            doc_id = str(row["raw_document_id"])
            src = str(row.get("source_key", "") or "")
            text = str(row.get("analysis_text", "") or "")
            nodes = (graphs_by_doc.get(doc_id) or {}).get("nodes", []) or []
            all_node_keys = [
                (str(n.get("node_type", "")), str(n.get("canonical_name", "")))
                for n in nodes
                if n.get("canonical_name")
            ]

            for node in nodes:
                etype = str(node.get("node_type", "") or "")
                if etype not in allowed_types:
                    continue
                name = str(node.get("canonical_name", "") or "")
                key = (etype, name)
                if (rec := inventory.get(key)) is None:
                    rec = {
                        "type": etype,
                        "name": name,
                        "norm_name": normalize_alnum(name),
                        "is_scoped_role": self._resolver.is_scoped_role(name),
                        "mention_surfaces": set(),
                        "source_keys": Counter(),
                        "neighbors": Counter(),
                    }
                    inventory[key] = rec

                rec["source_keys"][src] += 1
                for mention in node.get("mentions", []) or []:
                    if surf := (mention.get("surface_text") or mention.get("text")):
                        rec["mention_surfaces"].add(str(surf))
                for nt, nn in all_node_keys:
                    if (nt, nn) != key:
                        rec["neighbors"][(nt, nn)] += 1

                if etype == "PERSON" and (etype, rec["norm_name"]) not in lookup:
                    if tgt := self._resolver.contextual_target(name, nodes, text, full_names):
                        tkey = ("PERSON", tgt)
                        context_links.add((key, tkey))
                        context_links.add((tkey, key))

        keys = sorted(inventory.keys())
        idx_of = {k: i for i, k in enumerate(keys)}

        benchmark_categories: Dict[Tuple[Tuple[str, str], Tuple[str, str]], str] = {}
        for spec in self._role_rules.get("benchmark_pairs", []):
            etype, la, lb, category = str(spec[0]), str(spec[1]), str(spec[2]), str(spec[3])
            ka, kb = (etype, la), (etype, lb)
            if ka in inventory and kb in inventory:
                ordered = (ka, kb) if ka < kb else (kb, ka)
                benchmark_categories[ordered] = category

        char_docs = [
            f"{inventory[k]['norm_name']} {' '.join(sorted({normalize_alnum(s) for s in inventory[k]['mention_surfaces'] if normalize_alnum(s)}))}".strip()
            for k in keys
        ]
        x_char = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit_transform(char_docs)
        sim_char = np.clip((x_char @ x_char.T).toarray(), 0.0, 1.0)

        ctx_docs: List[str] = []
        for k in keys:
            rec = inventory[k]
            toks: List[str] = []
            for (nt, nn), cnt in sorted(rec["neighbors"].items()):
                if clean_nn := normalize_alnum(nn).replace(" ", "_"):
                    toks.extend([f"nbr:{nt}:{clean_nn}"] * cnt)
            for src, cnt in sorted(rec["source_keys"].items()):
                toks.extend([f"src:{src}"] * cnt)
            ctx_docs.append(" ".join(toks) if toks else "empty_ctx")
        x_ctx = TfidfVectorizer(token_pattern=r"[^\s]+", lowercase=False).fit_transform(ctx_docs)
        sim_ctx = np.clip((x_ctx @ x_ctx.T).toarray(), 0.0, 1.0)

        bm_docs: List[List[str]] = []
        for k in keys:
            rec = inventory[k]
            tokens = rec["norm_name"].split()
            for surf in sorted({normalize_alnum(s) for s in rec["mention_surfaces"] if normalize_alnum(s)}):
                tokens.extend(surf.split())
            bm_docs.append(tokens)
        avgdl = sum(len(d) for d in bm_docs) / max(1, len(bm_docs))
        df: Counter[str] = Counter()
        tfs: List[Counter[str]] = []
        for doc in bm_docs:
            tf = Counter(doc)
            tfs.append(tf)
            for tok in tf:
                df[tok] += 1
        idf = {tok: math.log((len(bm_docs) - freq + 0.5) / (freq + 0.5) + 1.0) for tok, freq in df.items()}

        active_by_type: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        for k in keys:
            if not inventory[k]["is_scoped_role"]:
                active_by_type[k[0]].append(k)

        candidates: List[Tuple[Tuple[str, str], Tuple[str, str], float, List[str]]] = []
        reason_counts: Counter[str] = Counter()
        total_active_pairs = 0

        for _, tkeys in sorted(active_by_type.items()):
            n = len(tkeys)
            total_active_pairs += n * (n - 1) // 2
            norms = [inventory[k]["norm_name"] for k in tkeys]
            tok_sets = [{w for w in nk.split() if len(w) >= 2} for nk in norms]
            tri_sets = [{nk[i : i + 3] for i in range(max(0, len(nk) - 2))} for nk in norms]
            inits = [self._compute_initials(nk) for nk in norms]

            for i in range(n):
                for j in range(i + 1, n):
                    ni, nj = norms[i], norms[j]
                    if not ni or not nj:
                        continue
                    ka, kb = tkeys[i], tkeys[j]
                    seq = SequenceMatcher(None, ni, nj).ratio()
                    reasons: List[str] = []
                    if tok_sets[i] & tok_sets[j]:
                        reasons.append("shared_token")
                    if tri_sets[i] & tri_sets[j]:
                        reasons.append("char_3gram")
                    if self._is_acronym_match(ni, nj, inits[i], inits[j]):
                        reasons.append("acronym_initial")
                    if seq >= EntityResolutionDefaults.SequenceBlockingThreshold:
                        reasons.append("seq_ge_045")
                    ordered = (ka, kb) if ka < kb else (kb, ka)
                    if ordered in benchmark_categories:
                        reasons.append("benchmark_member")
                    if reasons:
                        for reason in reasons:
                            reason_counts[reason] += 1
                        candidates.append((ka, kb, seq, reasons))

        m = len(candidates)
        fuzzy_scores: List[float] = []
        char_scores: List[float] = []
        sym_bm25_raw: List[float] = []
        ctx_scores: List[float] = []
        rule_scores: List[float] = []
        rule_reasons: List[str] = []

        for ka, kb, seq, _ in candidates:
            ia, ib = idx_of[ka], idx_of[kb]
            na, nb = inventory[ka]["norm_name"], inventory[kb]["norm_name"]
            etype = ka[0]
            fuzzy_scores.append(float(seq))
            char_scores.append(float(sim_char[ia, ib]))
            ctx_scores.append(float(sim_ctx[ia, ib]))
            sym_bm25_raw.append(
                0.5
                * (
                    self._bm25_directional(bm_docs, tfs, idf, avgdl, ia, ib)
                    + self._bm25_directional(bm_docs, tfs, idf, avgdl, ib, ia)
                )
            )

            ta, tb = lookup.get((etype, na)), lookup.get((etype, nb))
            if ta and tb and ta == tb:
                rule_scores.append(1.0)
                rule_reasons.append("seed_alias_target")
            elif (ka, kb) in context_links:
                rule_scores.append(0.85)
                rule_reasons.append("article_context_anchor")
            else:
                acro = self._is_acronym_match(na, nb, self._compute_initials(na), self._compute_initials(nb))
                pa, pb = na.split(), nb.split()
                surname_hit = etype == "PERSON" and (
                    (len(pa) == 1 and len(pa[0]) >= 3 and pa[0] in pb)
                    or (len(pb) == 1 and len(pb[0]) >= 3 and pb[0] in pa)
                )
                if acro or surname_hit:
                    rule_scores.append(0.60)
                    rule_reasons.append("acronym_or_surname_containment")
                else:
                    rule_scores.append(0.0)
                    rule_reasons.append("none")

        pos_bm = sorted(v for v in sym_bm25_raw if v > 0.0)
        bm25_scale = self._linear_percentile(pos_bm, 50.0) if pos_bm else 1.0
        bm25_scores = [1.0 - math.exp(-v / max(bm25_scale, 1e-9)) if v > 0.0 else 0.0 for v in sym_bm25_raw]

        method_scores: Dict[str, List[float]] = {
            "fuzzy_seq": fuzzy_scores,
            "char_tfidf": char_scores,
            "bm25_token": bm25_scores,
            "context_cooc": ctx_scores,
            "rule_signal": rule_scores,
        }
        method_ranks = {name: self._assign_avg_ranks(vals) for name, vals in method_scores.items()}
        rrf_k = EntityResolutionDefaults.RrfK
        rrf_raw = [sum(1.0 / (rrf_k + method_ranks[name][i]) for name in method_scores) for i in range(m)]
        min_rrf = min(rrf_raw) if rrf_raw else 0.0
        max_rrf = max(rrf_raw) if rrf_raw else 0.0
        rrf_norm = [
            (val - min_rrf) / (max_rrf - min_rrf) if max_rrf > min_rrf else 0.0 for val in rrf_raw
        ]

        overall_order = sorted(range(m), key=lambda i: (-rrf_norm[i], candidates[i][0], candidates[i][1]))
        ranked_models: List[RankedPair] = []
        for pos, idx in enumerate(overall_order, 1):
            ka, kb, _, reasons = candidates[idx]
            ordered = (ka, kb) if ka < kb else (kb, ka)
            ranked_models.append(
                RankedPair(
                    overall_rank=pos,
                    entity_type=ka[0],
                    label_a=ka[1],
                    label_b=kb[1],
                    rrf_raw=round(rrf_raw[idx], 6),
                    rrf_norm=round(rrf_norm[idx], 6),
                    blocking_reasons=reasons,
                    rule_reason=rule_reasons[idx],
                    signals=SignalScores(
                        fuzzy_seq=round(fuzzy_scores[idx], 4),
                        char_tfidf=round(char_scores[idx], 4),
                        bm25_token=round(bm25_scores[idx], 4),
                        context_cooc=round(ctx_scores[idx], 4),
                        rule_signal=round(rule_scores[idx], 4),
                    ),
                    benchmark_category=benchmark_categories.get(ordered, ""),
                )
            )

        sorted_rrf = sorted(rrf_norm)
        p50 = self._linear_percentile(sorted_rrf, 50.0)
        good_vals = sorted(v for v in rrf_norm if v > p50)
        p05 = self._linear_percentile(good_vals, 5.0)
        dyn_kept = [pair for pair in ranked_models if pair.rrf_norm > p50 and pair.rrf_norm >= p05]
        fixed_kept = [pair for pair in ranked_models if pair.rrf_norm >= EntityResolutionDefaults.FixedScoreThreshold]

        threshold_summary = ThresholdSummary(
            p50_median=round(p50, 6),
            p05_above_median=round(p05, 6),
            dynamic_retained_count=len(dyn_kept),
            fixed_070_retained_count=len(fixed_kept),
            dynamic_true_aliases_retained=sum(
                1 for p in dyn_kept if p.benchmark_category == "known_true_alias"
            ),
            dynamic_distinct_retained=sum(
                1 for p in dyn_kept if p.benchmark_category == "known_distinct"
            ),
            fixed_true_aliases_retained=sum(
                1 for p in fixed_kept if p.benchmark_category == "known_true_alias"
            ),
            fixed_distinct_retained=sum(
                1 for p in fixed_kept if p.benchmark_category == "known_distinct"
            ),
        )

        return EnsembleRankingReport(
            distinct_labels=len(keys),
            total_same_type_active_pairs=total_active_pairs,
            candidate_pool_size=m,
            blocking_reason_counts=dict(sorted(reason_counts.items())),
            thresholds=threshold_summary,
            top_ranked_pairs=ranked_models[:top_n],
            benchmark_rankings=[p for p in ranked_models if p.benchmark_category],
        )
