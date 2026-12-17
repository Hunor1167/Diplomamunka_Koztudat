"""Cross-article canonical entity resolution preserving original labels and span provenance."""

from collections import Counter
from difflib import SequenceMatcher
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common.text import normalize_alnum, sha256_hex
from entity_resolution.models import (
    AliasConfig,
    CanonicalEntity,
    CanonicalResolutionReport,
    EntityOccurrence,
    EntityResolutionDefaults,
    MentionVerification,
    ResolutionMethod,
    ReviewPair,
)


class CanonicalEntityResolver:
    """
    Assign canonical entity IDs across article-local graphs using alias rules and local context.

    Arguments
    ---------
    aliases_path: Optional[Path]
        Optional path to aliases.json.
    role_rules_path: Optional[Path]
        Optional path to role_rules.json.
    """

    def __init__(
        self,
        aliases_path: Optional[Path] = None,
        role_rules_path: Optional[Path] = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent
        a_path = aliases_path if aliases_path is not None else base_dir / "config" / "aliases.json"
        r_path = role_rules_path if role_rules_path is not None else base_dir / "config" / "role_rules.json"

        self._alias_config = AliasConfig.model_validate(json.loads(a_path.read_text(encoding="utf-8")))
        self._role_rules: Dict[str, Any] = json.loads(r_path.read_text(encoding="utf-8"))
        self._lookup: Dict[Tuple[str, str], str] = self._build_lookup(self._alias_config)
        self._scoped_roles: Set[str] = set(self._role_rules.get("scoped_roles", []))
        self._scoped_prefixes: Tuple[str, ...] = tuple(self._role_rules.get("scoped_prefixes", []))
        self._forbidden_full_tokens: Set[str] = set(self._role_rules.get("forbidden_full_name_tokens", []))
        self._context_excluded_tokens: Set[str] = set(self._role_rules.get("context_excluded_tokens", []))

    def _build_lookup(self, config: AliasConfig) -> Dict[Tuple[str, str], str]:
        lookup: Dict[Tuple[str, str], str] = {}
        for group in config.groups:
            for alias in [group.name, *group.aliases]:
                lookup[(group.type, normalize_alnum(alias))] = group.name

        return lookup

    def _stable_id(self, kind: str, key: str) -> str:
        return f"e_{sha256_hex(f'{kind}|{key}')[:16]}"

    def get_lookup(self) -> Dict[Tuple[str, str], str]:
        """Return the normalized (entity_type, folded_alias) -> canonical_name dictionary."""
        return dict(self._lookup)

    def get_rules_version(self) -> str:
        """Return the version identifier of the loaded alias dictionary."""
        return self._alias_config.version

    def is_scoped_role(self, name: str) -> bool:
        """
        Return whether a label is a generic document-scoped role (for example 'a polgarmester').

        Arguments
        ---------
        name: str
            Entity surface label.

        Returns
        -------
            True when the label must remain isolated per article.
        """
        key = normalize_alnum(name)

        return key in self._scoped_roles or key.startswith(self._scoped_prefixes) or "?" in name

    def collect_verified_full_names(self, graphs: List[Dict[str, Any]]) -> Set[str]:
        """
        Collect clean multi-token PERSON names suitable for article-local surname expansion.

        Arguments
        ---------
        graphs: List[Dict[str, Any]]
            List of article-local kg_parsed dictionaries.

        Returns
        -------
            Set of candidate full personal names.
        """
        full_names: Set[str] = set()
        for graph in graphs:
            for node in graph.get("nodes", []):
                name = str(node.get("canonical_name", "") or "")
                parts = normalize_alnum(name).split()
                if (
                    node.get("node_type") == "PERSON"
                    and 2 <= len(parts) <= 4
                    and name
                    and name[0].isupper()
                    and not (set(parts) & self._forbidden_full_tokens)
                    and "?" not in name
                ):
                    full_names.add(name)

        return full_names

    def contextual_target(
        self,
        name: str,
        nodes: List[Dict[str, Any]],
        article_text: str,
        full_names: Set[str],
    ) -> Optional[str]:
        """
        Expand a short surname or initial when a single compatible full name appears in the article.

        Arguments
        ---------
        name: str
            Short person label to resolve.
        nodes: List[Dict[str, Any]]
            All entity nodes in the same article.
        article_text: str
            Cleaned article body text.
        full_names: Set[str]
            Corpus-wide validated full personal names.

        Returns
        -------
            Unambiguous canonical full name, or None when zero or multiple candidates match.
        """
        key = normalize_alnum(name)
        tokens = key.split()
        if not tokens or len(tokens) > 2 or len(key) < 2:
            return None

        found: Set[str] = set()
        for node in nodes:
            if node.get("node_type") != "PERSON":
                continue
            full = str(node.get("canonical_name", "") or "")
            parts = normalize_alnum(full).split()
            if len(parts) < 2 or normalize_alnum(full) == key:
                continue
            if any(tok in parts for tok in self._context_excluded_tokens):
                continue

            one_tok_match = len(tokens) == 1 and (key in parts or key == "".join(p[0] for p in parts))
            two_tok_match = len(tokens) == 2 and all(t in parts for t in tokens) and len(parts) > 2
            if one_tok_match or two_tok_match:
                found.add(self._lookup.get(("PERSON", normalize_alnum(full)), full))

        folded_text = f" {normalize_alnum(article_text)} "
        for full in full_names:
            parts = normalize_alnum(full).split()
            compatible = len(tokens) == 1 and (key in parts or key == "".join(p[0] for p in parts))
            if compatible and f" {normalize_alnum(full)} " in folded_text:
                found.add(self._lookup.get(("PERSON", normalize_alnum(full)), full))

        return next(iter(found)) if len(found) == 1 else None

    def resolve_node(
        self,
        node: Dict[str, Any],
        article_nodes: List[Dict[str, Any]],
        doc_id: str,
        article_text: str,
        full_names: Set[str],
    ) -> Tuple[str, str, ResolutionMethod]:
        """
        Resolve a single article-local PERSON or ORGANIZATION node to a canonical key and method.

        Arguments
        ---------
        node: Dict[str, Any]
            Article-local KG node dictionary.
        article_nodes: List[Dict[str, Any]]
            All nodes in the containing article.
        doc_id: str
            Containing article raw_document_id.
        article_text: str
            Cleaned article body text.
        full_names: Set[str]
            Validated corpus full personal names.

        Returns
        -------
            Tuple of (canonical_name, canonical_key, ResolutionMethod).
        """
        kind = str(node.get("node_type", "") or "")
        name = str(node.get("canonical_name", "") or "")
        key = normalize_alnum(name)

        if (kind, key) in self._lookup:
            target = self._lookup[(kind, key)]
            method = ResolutionMethod.SEED_ALIAS if name != target else ResolutionMethod.SEED_NAME
            return target, normalize_alnum(target), method

        if kind == "PERSON":
            if (target := self.contextual_target(name, article_nodes, article_text, full_names)) is not None:
                return target, normalize_alnum(target), ResolutionMethod.ARTICLE_CONTEXT

        if self.is_scoped_role(name):
            return name, f"{key}|{doc_id}", ResolutionMethod.UNRESOLVED_ROLE

        return name, key, ResolutionMethod.NAME_MATCH

    def resolve_corpus(
        self,
        articles: List[Dict[str, Any]],
        graphs_by_doc: Dict[str, Dict[str, Any]],
    ) -> CanonicalResolutionReport:
        """
        Execute cross-article canonical entity resolution and review-pair flagging.

        Arguments
        ---------
        articles: List[Dict[str, Any]]
            Article selection metadata containing raw_document_id and analysis_text.
        graphs_by_doc: Dict[str, Dict[str, Any]]
            Mapping from raw_document_id to original article-local kg_parsed dictionary.

        Returns
        -------
            CanonicalResolutionReport with canonical entities, audit invariants, and review pairs.
        """
        full_names = self.collect_verified_full_names(list(graphs_by_doc.values()))
        entities: Dict[str, Dict[str, Any]] = {}
        occurrences: List[EntityOccurrence] = []
        span_checks: Counter[str] = Counter()
        kinds = set(EntityResolutionDefaults.EntityTypes)

        for row in articles:
            doc_id = str(row["raw_document_id"])
            text = str(row.get("analysis_text", "") or "")
            graph = graphs_by_doc.get(doc_id, {})
            nodes = graph.get("nodes", []) or []

            for node in nodes:
                etype = str(node.get("node_type", "") or "")
                if etype not in kinds:
                    continue

                cname, ckey, method = self.resolve_node(node, nodes, doc_id, text, full_names)
                eid = self._stable_id(etype, ckey)
                entity = entities.setdefault(
                    eid,
                    {
                        "id": eid,
                        "name": cname,
                        "type": etype,
                        "occurrences": [],
                        "names": Counter(),
                        "methods": Counter(),
                    },
                )

                verified_mentions: List[MentionVerification] = []
                for mention in node.get("mentions", []) or []:
                    m_text = str(mention.get("text", "") or "")
                    start = mention.get("start")
                    end = mention.get("end")
                    is_ok = (
                        isinstance(start, int)
                        and isinstance(end, int)
                        and 0 <= start <= end <= len(text)
                        and text[start:end] == m_text
                    )
                    span_checks["verified" if is_ok else "unverified"] += 1
                    verified_mentions.append(
                        MentionVerification(
                            text=m_text,
                            start=start if isinstance(start, int) else None,
                            end=end if isinstance(end, int) else None,
                            mention_type=str(mention.get("mention_type", "") or ""),
                            offset_verified=is_ok,
                        )
                    )

                oid = f"{doc_id}::{node.get('id')}"
                occurrences.append(
                    EntityOccurrence(
                        id=oid,
                        article=doc_id,
                        local_id=str(node.get("id", "")),
                        entity=eid,
                        name=str(node.get("canonical_name", "") or ""),
                        type=etype,
                        method=method,
                        mentions=verified_mentions,
                    )
                )
                entity["occurrences"].append(oid)
                entity["names"][str(node.get("canonical_name", "") or "")] += 1
                entity["methods"][method.value] += 1

        by_occ = {occ.id: occ for occ in occurrences}
        entity_models: List[CanonicalEntity] = []
        for raw_ent in entities.values():
            methods_dict = dict(raw_ent["methods"])
            names_counter: Counter[str] = raw_ent["names"]
            display_name = raw_ent["name"]
            if set(methods_dict) == {ResolutionMethod.NAME_MATCH.value} and names_counter:
                display_name = max(names_counter, key=lambda n: names_counter[n])

            entity_models.append(
                CanonicalEntity(
                    id=raw_ent["id"],
                    name=display_name,
                    type=raw_ent["type"],
                    occurrences=list(raw_ent["occurrences"]),
                    articles=sorted({by_occ[oid].article for oid in raw_ent["occurrences"]}),
                    names=dict(names_counter),
                    methods=methods_dict,
                )
            )

        entity_models.sort(key=lambda e: (-len(e.occurrences), e.name))
        flagged_pairs: List[ReviewPair] = []
        for idx, left in enumerate(entity_models):
            for right in entity_models[idx + 1 :]:
                if left.type != right.type or normalize_alnum(left.name) == normalize_alnum(right.name):
                    continue
                if (
                    ResolutionMethod.UNRESOLVED_ROLE.value in left.methods
                    or ResolutionMethod.UNRESOLVED_ROLE.value in right.methods
                ):
                    continue

                ka, kb = normalize_alnum(left.name), normalize_alnum(right.name)
                if len(ka) < 3 or len(kb) < 3:
                    continue

                score = SequenceMatcher(None, ka, kb).ratio()
                contained = (
                    left.type == "PERSON" and len(ka.split()) == 1 and ka in kb.split()
                ) or (left.type == "PERSON" and len(kb.split()) == 1 and kb in ka.split())
                if score >= EntityResolutionDefaults.ReviewCandidateSimilarityThreshold or contained:
                    flagged_pairs.append(
                        ReviewPair(
                            id=f"{left.id}:{right.id}",
                            left=left.id,
                            right=right.id,
                            left_name=left.name,
                            right_name=right.name,
                            score=round(score, 3),
                            reason="Shared surname; context required"
                            if contained
                            else "Similar spelling; identity unverified",
                        )
                    )

        flagged_pairs.sort(key=lambda pair: (-pair.score, pair.id))
        every_mapped_once = sum(len(e.occurrences) for e in entity_models) == len(occurrences)

        return CanonicalResolutionReport(
            rules_version=self._alias_config.version,
            article_count=len(articles),
            occurrence_count=len(occurrences),
            mention_count=sum(len(occ.mentions) for occ in occurrences),
            original_distinct_labels=len({(occ.type, occ.name) for occ in occurrences}),
            canonical_groups=len(entity_models),
            multi_variant_groups=sum(1 for ent in entity_models if len(ent.names) > 1),
            review_candidates=len(flagged_pairs),
            every_occurrence_mapped_once=every_mapped_once,
            span_checks=dict(span_checks),
            method_counts=dict(Counter(occ.method.value for occ in occurrences)),
            entities=entity_models,
            flagged_pairs=flagged_pairs,
        )
