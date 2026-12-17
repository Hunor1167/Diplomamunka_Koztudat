"""Conservative V2 alias normalization, within-article entity collapse, and relation deduplication."""

from copy import deepcopy
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common.text import normalize_alnum


class ConservativeGraphCleaner:
    """
    Apply V2 normalization and deduplication over article-local knowledge graphs (Thesis Ch. 5.4).

    Arguments
    ---------
    aliases_path: Optional[Path]
        Optional path to v2_aliases.json configuration.
    """

    def __init__(self, aliases_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        path = aliases_path if aliases_path is not None else base_dir / "config" / "v2_aliases.json"
        raw: Dict[str, Dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
        self._person_aliases: Dict[str, str] = {
            normalize_alnum(k): v for k, v in (raw.get("person_aliases") or {}).items()
        }
        self._org_aliases: Dict[str, str] = {
            normalize_alnum(k): v for k, v in (raw.get("organization_aliases") or {}).items()
        }
        self._loc_aliases: Dict[str, str] = {
            normalize_alnum(k): v for k, v in (raw.get("location_aliases") or {}).items()
        }

    def _dedupe_mentions(self, mentions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen = set()
        merged: List[Dict[str, Any]] = []
        for mention in mentions:
            key = (
                mention.get("text", ""),
                mention.get("start"),
                mention.get("end"),
                mention.get("mention_type", ""),
            )
            if key not in seen:
                seen.add(key)
                merged.append(mention)

        merged.sort(key=lambda item: (item.get("start") or 10**9, item.get("end") or 10**9, str(item.get("text", ""))))

        return merged

    def _resolve_person_within_article(
        self,
        name: str,
        person_nodes: List[Dict[str, Any]],
    ) -> Tuple[str, str]:
        key = normalize_alnum(name)
        if key in self._person_aliases:
            return self._person_aliases[key], "person_alias_dict"

        parts = key.split()
        if len(parts) != 1:
            return name, ""

        token = parts[0]
        matches = [
            cand_name
            for candidate in person_nodes
            if (cand_name := str(candidate.get("canonical_name", "") or ""))
            and len((cand_parts := normalize_alnum(cand_name).split())) >= 2
            and token in cand_parts
        ]
        unique = sorted(set(matches))
        if len(unique) == 1:
            return unique[0], "person_unique_token_match"

        return name, ""

    def _resolve_name(
        self,
        node_type: str,
        name: str,
        person_nodes: List[Dict[str, Any]],
    ) -> Tuple[str, str]:
        key = normalize_alnum(name)
        match node_type:
            case "PERSON":
                return self._resolve_person_within_article(name, person_nodes)
            case "ORGANIZATION":
                if key in self._org_aliases:
                    return self._org_aliases[key], "organization_alias_dict"
                return name, ""
            case "LOCATION":
                if key in self._loc_aliases:
                    return self._loc_aliases[key], "location_spelling_normalize"
                return name, ""
            case _:
                return name, ""

    def _relation_signature(self, relation: Dict[str, Any]) -> Tuple[str, str, str, str, str]:
        return (
            str(relation.get("subject_node_id", "") or ""),
            str(relation.get("predicate_code", "") or ""),
            str(relation.get("object_node_id", "") or ""),
            str(relation.get("object_literal", "") or ""),
            str(relation.get("claim_id", "") or ""),
        )

    def clean_article_graph(self, parsed: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, int]]:
        """
        Normalize entity aliases, collapse duplicate within-article nodes, and dedupe relations.

        Arguments
        ---------
        parsed: Dict[str, Any]
            Original article-local kg_parsed dictionary.

        Returns
        -------
            Tuple of cleaned V2 graph dictionary and per-article collapse statistics.
        """
        nodes = deepcopy(parsed.get("nodes", []) or [])
        claims = deepcopy(parsed.get("claims", []) or [])
        relations = deepcopy(parsed.get("relations", []) or [])
        person_nodes = [n for n in nodes if str(n.get("node_type", "") or "") == "PERSON"]

        survivor_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
        old_to_new_id: Dict[str, str] = {}
        merged_nodes: List[Dict[str, Any]] = []
        renamed_count = 0
        collapsed_count = 0

        for node in nodes:
            old_id = str(node.get("id", "") or "")
            node_type = str(node.get("node_type", "") or "")
            original_name = str(node.get("canonical_name", "") or "")
            resolved_name, rule = self._resolve_name(node_type, original_name, person_nodes)
            if rule and resolved_name != original_name:
                renamed_count += 1
            node["canonical_name"] = resolved_name

            key = (node_type, normalize_alnum(resolved_name))
            if key not in survivor_by_key:
                survivor = deepcopy(node)
                survivor["merged_from_node_ids"] = [old_id]
                survivor["merged_from_names"] = [original_name]
                survivor_by_key[key] = survivor
                merged_nodes.append(survivor)
                old_to_new_id[old_id] = str(survivor.get("id", "") or "")
            else:
                survivor = survivor_by_key[key]
                old_to_new_id[old_id] = str(survivor.get("id", "") or "")
                survivor["mentions"] = self._dedupe_mentions(
                    (survivor.get("mentions", []) or []) + (node.get("mentions", []) or [])
                )
                survivor["confidence_llm"] = max(
                    float(survivor.get("confidence_llm", 0.0) or 0.0),
                    float(node.get("confidence_llm", 0.0) or 0.0),
                )
                if original_name not in survivor["merged_from_names"]:
                    survivor["merged_from_names"].append(original_name)
                if old_id not in survivor["merged_from_node_ids"]:
                    survivor["merged_from_node_ids"].append(old_id)
                collapsed_count += 1

        for claim in claims:
            if (speaker := str(claim.get("speaker_node_id", "") or "")) in old_to_new_id:
                claim["speaker_node_id"] = old_to_new_id[speaker]

        deduped_relations: List[Dict[str, Any]] = []
        seen_signatures: Dict[Tuple[str, str, str, str, str], Dict[str, Any]] = {}
        relations_deduped = 0

        for relation in relations:
            if (subj := str(relation.get("subject_node_id", "") or "")) in old_to_new_id:
                relation["subject_node_id"] = old_to_new_id[subj]
            if (obj := str(relation.get("object_node_id", "") or "")) in old_to_new_id:
                relation["object_node_id"] = old_to_new_id[obj]

            if relation.get("subject_node_id") and relation.get("subject_node_id") == relation.get("object_node_id"):
                continue

            sig = self._relation_signature(relation)
            if sig not in seen_signatures:
                surv_rel = deepcopy(relation)
                seen_signatures[sig] = surv_rel
                deduped_relations.append(surv_rel)
            else:
                relations_deduped += 1

        resolved = deepcopy(parsed)
        resolved["nodes"] = merged_nodes
        resolved["claims"] = claims
        resolved["relations"] = deduped_relations

        return resolved, {
            "input_nodes": len(nodes),
            "output_nodes": len(merged_nodes),
            "nodes_renamed": renamed_count,
            "nodes_collapsed": collapsed_count,
            "input_relations": len(relations),
            "output_relations": len(deduped_relations),
            "relations_deduped": relations_deduped,
        }
