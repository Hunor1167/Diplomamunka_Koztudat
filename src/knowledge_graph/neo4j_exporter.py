"""Export unified multi-article knowledge graphs into Neo4j Cypher import scripts."""

import json
import re
from typing import Any, Dict, List, Set

from knowledge_graph.models import EntityType, UnifiedGraph


class Neo4jCypherExporter:
    """Serialize UnifiedGraph nodes and edges into executable Neo4j Cypher statements."""

    def _safe_rel_type(self, value: str) -> str:
        text = re.sub(r"[^A-Za-z0-9_]+", "_", (value or "").strip().upper())
        text = re.sub(r"_+", "_", text).strip("_")

        return text or "RELATED_TO"

    def _safe_label(self, value: str) -> str:
        text = re.sub(r"[^A-Za-z0-9_]+", "", (value or "").title())

        return text or "Node"

    def _cypher_value(self, value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    def _format_props(self, props_map: Dict[str, Any]) -> str:
        clean = {k: v for k, v in props_map.items() if v not in ("", None, [], {})}
        if not clean:
            return "{}"

        parts = [f"{key}: {self._cypher_value(value)}" for key, value in clean.items()]

        return "{ " + ", ".join(parts) + " }"

    def export_cypher(self, graph: UnifiedGraph) -> str:
        """
        Convert a UnifiedGraph into Neo4j Cypher CREATE and MATCH statements.

        Arguments
        ---------
        graph: UnifiedGraph
            Unified multi-article graph model.

        Returns
        -------
            Executable Cypher script string with sample browser queries.
        """
        connected_ids: Set[str] = set()
        for edge in graph.edges:
            if edge.source:
                connected_ids.add(edge.source)
            if edge.target:
                connected_ids.add(edge.target)

        node_map = {node.id: node for node in graph.nodes if node.id in connected_ids}
        lines: List[str] = ["MATCH (n) DETACH DELETE n;", ""]

        for node in node_map.values():
            labels: List[str] = []
            match node.node_type:
                case EntityType.DOCUMENT.value:
                    labels.append(":Document")
                case EntityType.CLAIM.value:
                    labels.append(":Claim")
                case _:
                    labels.append(f":{self._safe_label(node.node_type)}")

            if node.node_subtype:
                labels.append(f":{self._safe_label(node.node_subtype)}")

            if node.node_type == EntityType.DOCUMENT.value:
                detail = node.canonical_url or node.title or node.label
            elif node.node_type == EntityType.CLAIM.value:
                detail = node.claim_text or node.title or node.label
            else:
                detail = node.label

            props = self._format_props(
                {
                    "id": node.id,
                    "name": node.label,
                    "label": node.label,
                    "title": detail,
                    "node_type": node.node_type,
                    "node_subtype": node.node_subtype,
                    "raw_document_id": node.raw_document_id,
                    "source_key": node.source_key,
                    "canonical_url": node.canonical_url,
                    "claim_text": node.claim_text,
                    "article_count": node.article_count,
                    "mention_examples": node.mention_examples,
                }
            )
            lines.append(f"CREATE ({''.join(labels)} {props});")

        lines.append("")

        for edge in graph.edges:
            if edge.source not in node_map or edge.target not in node_map:
                continue
            rel_type = (
                self._safe_rel_type(edge.predicate_code or edge.label or "RELATED_TO")
                if edge.edge_type == "RELATION"
                else self._safe_rel_type(edge.label or edge.edge_type or "RELATED_TO")
            )
            props = self._format_props(
                {
                    "id": edge.id,
                    "edge_type": edge.edge_type,
                    "label": edge.label,
                    "title": edge.title,
                    "raw_document_id": edge.raw_document_id,
                    "predicate_code": edge.predicate_code,
                    "predicate_text": edge.predicate_text,
                    "claim_id": edge.claim_id,
                }
            )
            lines.append(
                f"MATCH (a {{id: {self._cypher_value(edge.source)}}}), "
                f"(b {{id: {self._cypher_value(edge.target)}}}) "
                f"CREATE (a)-[:{rel_type} {props}]->(b);"
            )

        lines.extend(
            [
                "",
                "// Suggested browser query:",
                "// MATCH p=(a)-[r]->(b) WHERE NOT a:Document AND NOT a:Claim AND NOT b:Document AND NOT b:Claim RETURN p",
            ]
        )

        return "\n".join(lines) + "\n"
