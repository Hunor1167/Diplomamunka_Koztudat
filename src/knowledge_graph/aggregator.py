"""Multi-article graph aggregation, weighted degree, connected components, and unified graph building."""

from collections import Counter, defaultdict, deque
from typing import Any, Dict, List, Set, Tuple

from common.text import fold_diacritics
from knowledge_graph.models import (
    EntityType,
    KgAggregateReport,
    UnifiedGraph,
    UnifiedGraphEdge,
    UnifiedGraphNode,
)


class KnowledgeGraphAggregator:
    """Aggregate cleaned per-article graphs into unified multi-article network views and statistics."""

    def _largest_connected_component(self, adjacency: Dict[str, Set[str]]) -> int:
        visited: Set[str] = set()
        largest = 0
        for start in adjacency:
            if start in visited:
                continue
            size = 0
            queue: deque[str] = deque([start])
            visited.add(start)
            while queue:
                curr = queue.popleft()
                size += 1
                for nxt in adjacency[curr]:
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append(nxt)
            if size > largest:
                largest = size

        return largest

    def build_unified_graph(
        self,
        article_graphs: List[Tuple[Dict[str, Any], Dict[str, Any]]],
    ) -> Tuple[UnifiedGraph, KgAggregateReport]:
        """
        Merge per-article graphs into one global UnifiedGraph and compute Thesis Ch. 5.5 stats.

        Arguments
        ---------
        article_graphs: List[Tuple[Dict[str, Any], Dict[str, Any]]]
            Sequence of (article_metadata, kg_parsed_dict) pairs.

        Returns
        -------
            Tuple of UnifiedGraph and KgAggregateReport network metrics.
        """
        canonical_nodes: Dict[str, UnifiedGraphNode] = {}
        node_article_refs: Dict[str, Set[str]] = defaultdict(set)
        doc_nodes: List[UnifiedGraphNode] = []
        claim_nodes: List[UnifiedGraphNode] = []
        literal_nodes: Dict[str, UnifiedGraphNode] = {}
        edges: List[UnifiedGraphEdge] = []

        weighted_degree: Counter[str] = Counter()
        predicate_counts: Counter[str] = Counter()
        triple_counts: Counter[Tuple[str, str, str]] = Counter()
        adjacency: Dict[str, Set[str]] = defaultdict(set)
        total_local_nodes = 0
        total_claims = 0
        total_relations = 0

        for meta, parsed in article_graphs:
            doc_id = str(meta["raw_document_id"])
            source_key = str(meta.get("source_key", ""))
            canonical_url = str(meta.get("canonical_url", ""))
            global_doc_id = f"doc::{doc_id}"

            doc_nodes.append(
                UnifiedGraphNode(
                    id=global_doc_id,
                    label=source_key or doc_id,
                    title=canonical_url or doc_id,
                    node_type=EntityType.DOCUMENT.value,
                    raw_document_id=doc_id,
                    source_key=source_key,
                    canonical_url=canonical_url,
                )
            )

            local_to_global: Dict[str, str] = {}
            nodes = parsed.get("nodes", []) or []
            claims = parsed.get("claims", []) or []
            relations = parsed.get("relations", []) or []
            total_local_nodes += len(nodes)
            total_claims += len(claims)
            total_relations += len(relations)

            for node in nodes:
                node_type = str(node.get("node_type", "") or "")
                canonical_name = str(node.get("canonical_name", "") or "")
                global_id = f"{node_type}::{fold_diacritics(canonical_name).strip()}"
                if global_id not in canonical_nodes:
                    canonical_nodes[global_id] = UnifiedGraphNode(
                        id=global_id,
                        label=canonical_name,
                        title=f"{node_type}: {canonical_name}",
                        node_type=node_type,
                        node_subtype=str(node.get("node_subtype", "") or ""),
                    )

                local_to_global[str(node.get("id", ""))] = global_id
                node_article_refs[global_id].add(doc_id)
                existing_examples = canonical_nodes[global_id].mention_examples
                for mention in (node.get("mentions", []) or [])[:2]:
                    if (m_text := str(mention.get("text", "") or "")) and len(existing_examples) < 4:
                        if m_text not in existing_examples:
                            existing_examples.append(m_text)

            for claim in claims:
                global_claim_id = f"claim::{doc_id}::{claim.get('id')}"
                speaker_global = local_to_global.get(str(claim.get("speaker_node_id", "") or ""), "")
                claim_text = str(claim.get("text", "") or "")
                claim_nodes.append(
                    UnifiedGraphNode(
                        id=global_claim_id,
                        label=str(claim.get("id", "")),
                        title=claim_text,
                        node_type=EntityType.CLAIM.value,
                        raw_document_id=doc_id,
                        claim_text=claim_text,
                    )
                )
                edges.append(
                    UnifiedGraphEdge(
                        id=f"edge::{global_doc_id}::{global_claim_id}",
                        source=global_doc_id,
                        target=global_claim_id,
                        label="HAS_CLAIM",
                        title=claim_text,
                        edge_type="HAS_CLAIM",
                        raw_document_id=doc_id,
                    )
                )
                if speaker_global:
                    edges.append(
                        UnifiedGraphEdge(
                            id=f"edge::{global_claim_id}::{speaker_global}::SPOKEN_BY",
                            source=global_claim_id,
                            target=speaker_global,
                            label="SPOKEN_BY",
                            title=claim_text,
                            edge_type="SPOKEN_BY",
                            raw_document_id=doc_id,
                        )
                    )

            for relation in relations:
                source_global = local_to_global.get(str(relation.get("subject_node_id", "") or ""), "")
                if not source_global:
                    continue

                object_global = local_to_global.get(str(relation.get("object_node_id", "") or ""), "")
                object_literal = str(relation.get("object_literal", "") or "")
                target_id = object_global
                if not target_id and object_literal:
                    target_id = f"literal::{fold_diacritics(object_literal).strip()}"
                    if target_id not in literal_nodes:
                        literal_nodes[target_id] = UnifiedGraphNode(
                            id=target_id,
                            label=object_literal,
                            title=object_literal,
                            node_type=EntityType.LITERAL.value,
                        )
                if not target_id:
                    continue

                pred_code = str(relation.get("predicate_code", "") or "OTHER")
                pred_text = str(relation.get("predicate_text", "") or "")
                claim_ref = str(relation.get("claim_id", "") or "")
                global_claim_id = f"claim::{doc_id}::{claim_ref}" if claim_ref else ""

                predicate_counts[pred_code] += 1
                weighted_degree[source_global] += 1
                weighted_degree[target_id] += 1
                adjacency[source_global].add(target_id)
                adjacency[target_id].add(source_global)

                source_label = canonical_nodes[source_global].label
                target_label = (
                    canonical_nodes[target_id].label
                    if target_id in canonical_nodes
                    else literal_nodes[target_id].label
                )
                triple_counts[(source_label, pred_code, target_label)] += 1

                edges.append(
                    UnifiedGraphEdge(
                        id=f"rel::{doc_id}::{relation.get('id')}",
                        source=source_global,
                        target=target_id,
                        label=pred_code,
                        title=str(relation.get("relation_note", "") or pred_text),
                        edge_type="RELATION",
                        raw_document_id=doc_id,
                        predicate_code=pred_code,
                        predicate_text=pred_text,
                        claim_id=global_claim_id,
                    )
                )
                if global_claim_id:
                    edges.append(
                        UnifiedGraphEdge(
                            id=f"edge::{global_claim_id}::supports::{relation.get('id')}",
                            source=global_claim_id,
                            target=target_id,
                            label="SUPPORTS_REL",
                            title=pred_code,
                            edge_type="SUPPORTS_REL",
                            raw_document_id=doc_id,
                        )
                    )

        for gid, node in canonical_nodes.items():
            node.article_count = len(node_article_refs[gid])

        all_nodes: List[UnifiedGraphNode] = (
            doc_nodes + list(canonical_nodes.values()) + claim_nodes + list(literal_nodes.values())
        )
        unified = UnifiedGraph(
            meta={
                "article_count": len(doc_nodes),
                "canonical_entity_count": len(canonical_nodes),
                "claim_count": len(claim_nodes),
                "literal_count": len(literal_nodes),
                "edge_count": len(edges),
            },
            nodes=all_nodes,
            edges=edges,
        )

        top_degree = [
            {
                "node_id": nid,
                "label": canonical_nodes[nid].label if nid in canonical_nodes else literal_nodes[nid].label,
                "node_type": canonical_nodes[nid].node_type if nid in canonical_nodes else EntityType.LITERAL.value,
                "weighted_degree": deg,
            }
            for nid, deg in weighted_degree.most_common(20)
        ]

        report = KgAggregateReport(
            article_count=len(article_graphs),
            total_nodes=total_local_nodes,
            total_claims=total_claims,
            total_relations=total_relations,
            connected_entity_count=len(adjacency),
            largest_connected_component_size=self._largest_connected_component(adjacency),
            top_weighted_degree=top_degree,
            top_predicates=[{"predicate_code": p, "count": c} for p, c in predicate_counts.most_common(25)],
            top_relation_triples=[
                {"subject": s, "predicate_code": p, "object": o, "count": c}
                for (s, p, o), c in triple_counts.most_common(25)
            ],
        )

        return unified, report
