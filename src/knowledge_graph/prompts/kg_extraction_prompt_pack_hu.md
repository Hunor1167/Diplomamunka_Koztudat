# KozTudat KG extraction prompt pack (Hungarian)

Last updated: 2026-04-11

This file captures the current production-oriented KG extraction contract for the politics-first
lane. The goal is not perfect ontology purity. The goal is stable, evidence-grounded extraction
that can be written to Postgres now and exported into Neo4j later.

## Current design summary

- one separate KG extraction call per article
- keep the shared article prefix aligned with the analysis lane for prompt caching
- store document-local graph artifacts first
- do not attempt full cross-document entity resolution in the extractor
- require exact evidence spans for every claim and every relation
- fail closed: if unsupported or ambiguous, omit

The extractor should return three primary artifact groups:

- `nodes`
- `claims`
- `relations`

The JSON should use document-local IDs that later map directly into DB columns:

- `nodes[].id` -> `extracted_nodes.node_local_id`
- `claims[].id` -> `extracted_claims.claim_local_id`
- `relations[].id` -> `extracted_relations.relation_local_id`

Deterministic helper fields such as `normalized_name` and `accent_folded_name` are expected to be
filled in code during persistence, not by the model.

## Shared article prefix

This should stay byte-for-byte identical with the analysis lane if we want the best cache reuse.

```text
Az alábbi cím és szöveg egy magyar hírmedia-portál cikke.

Cím:
{{TITLE}}

Szöveg:
{{CLEANED_TEXT}}

A ### után olvasható a feladatod a cikkel kapcsolatban.
###
```

## Allowed node types

Top-level node types:

- `PERSON`
- `ORGANIZATION`
- `LOCATION`
- `EVENT`
- `ARTIFACT`

Recommended `ORGANIZATION` subtypes:

- `PARTY`
- `COMPANY`
- `GOVERNMENT_BODY`
- `MINISTRY`
- `PARLIAMENTARY_GROUP`
- `NGO`
- `MEDIA_OUTLET`
- `INTERNATIONAL_BODY`
- `LOCAL_GOV_BODY`

Recommended `EVENT` subtypes:

- `ANNOUNCEMENT`
- `VOTE`
- `ELECTION`
- `APPOINTMENT`
- `RESIGNATION`
- `INVESTIGATION`
- `PROTEST`
- `MEETING`
- `FUNDING_DECISION`
- `LEGISLATIVE_STEP`

Recommended `ARTIFACT` subtypes:

- `LAW`
- `BILL`
- `REGULATION`
- `POLICY`
- `PROGRAM`
- `BUDGET`
- `REPORT`
- `CONTRACT`

## Allowed predicates

The model must use only these predicate codes:

- `ANNOUNCES`
- `PROPOSES`
- `APPROVES`
- `REJECTS`
- `SUPPORTS`
- `OPPOSES`
- `CRITICIZES`
- `ACCUSES`
- `CALLS_FOR`
- `INVESTIGATES`
- `APPOINTS`
- `RESIGNS_FROM`
- `LEADS`
- `MEMBER_OF`
- `WORKS_FOR`
- `OWNS`
- `FUNDS`
- `COOPERATES_WITH`
- `MEETS_WITH`
- `VOTES_FOR`
- `VOTES_AGAINST`
- `PARTICIPATES_IN`
- `OCCURS_AT`
- `OCCURS_ON`
- `OTHER`

If `OTHER` is used, `predicate_text` must be filled and the evidence must support it directly.

## Safety rules the extractor must follow

1. Only extract what is explicitly supported by the title or body text.
2. If a relation, node type, or attribution is ambiguous, omit it.
3. Every node must have at least one exact mention span in the article text.
4. Every claim must have at least one exact evidence span.
5. Every relation must have at least one exact evidence span.
6. Every evidence span must be an exact substring of `{{CLEANED_TEXT}}`.
7. Prefer document-local consistency over global guessing.
8. If a full person or organization name appears anywhere in the article, reuse that full name as
   the document-local canonical name for shorter mentions of the same actor.
9. If a role phrase such as `a miniszterelnök`, `az ukrán elnök`, or `a pártelnök` clearly refers
   to an already named actor in the same article, reuse that same node.
10. Do not invent a global full name when the article itself does not support it clearly.
11. Preserve the actual surface mentions in the `mentions` array even when the canonical
   document-local name is fuller.
12. Do not pad the output to hit a target count.
13. Prefer one node per real-world actor within the article.
14. Prefer one claim per salient article-grounded statement, not one claim per sentence.
15. Prefer one relation only when it is actually supported; no "best guess" edges.

## Important modeling rules

### Claim-centric extraction

A claim is the short article-grounded statement from which one or more relations are extracted.

- The `claim.text` field should be a short 1-2 sentence statement that stays faithful to the
  article.
- Prefer exactly 1 sentence when possible.
- Use 2 sentences only if 1 sentence would clearly lose necessary meaning.
- The claim is the primary human-readable explanation of why the relation exists.
- If a relation can be tied to a specific claim, set `claim_id`.
- If a relation cannot be tied cleanly to a claim, the relation must include a short
  `relation_note`.

### Object choice discipline

Do not lazily use an organization as the object when the text really refers to that
organization's proposal, law, regulation, report, or event.

Example:

- weaker extraction:
  - `Orbán Viktor - SUPPORTS - Belügyminisztérium`
- usually better extraction:
  - `Orbán Viktor - SUPPORTS - [a Belügyminisztérium javaslata]`
  - where the object node should usually be `ARTIFACT` or `EVENT`, not the ministry itself

### Literal objects

Use `object_literal` only when the object is truly better represented as a literal value rather
than as a node, for example:

- a concrete date or timestamp
- a short quoted value
- a number or amount

If the object is a law, proposal, regulation, budget, institution, person, place, or event, it
should usually be a node, not a literal.

## Output JSON contract

The extractor should return valid JSON only.

```json
{
  "warnings": [],
  "nodes": [
    {
      "id": "n1",
      "node_type": "PERSON",
      "node_subtype": "",
      "canonical_name": "Orbán Viktor",
      "mentions": [
        {
          "text": "Orbán Viktor",
          "start": 25,
          "end": 38,
          "mention_type": "explicit_full_name"
        },
        {
          "text": "a miniszterelnök",
          "start": 210,
          "end": 225,
          "mention_type": "role_phrase"
        }
      ],
      "confidence_llm": 0.93
    }
  ],
  "claims": [
    {
      "id": "c1",
      "text": "A cikk szerint Magyar Péter azzal vádolta Zelenszkijt, hogy ...",
      "speaker_node_id": "n1",
      "evidence": [
        {
          "text": "Magyar Péter szerint ...",
          "start": 500,
          "end": 575
        }
      ],
      "confidence_llm": 0.84
    }
  ],
  "relations": [
    {
      "id": "r1",
      "claim_id": "c1",
      "subject_node_id": "n1",
      "predicate_code": "ACCUSES",
      "predicate_text": "",
      "object_node_id": "n2",
      "object_literal": "",
      "object_literal_type": "",
      "relation_note": "",
      "evidence": [
        {
          "text": "azzal vádolta",
          "start": 520,
          "end": 534
        }
      ],
      "confidence_llm": 0.83
    }
  ]
}
```

## Production suffix

```text
Feladat: készíts politikai fókuszú, bizonyítékhoz kötött tudásgráf-kivonatot a cikkből.

Csak azokat a csomópontokat, állításokat és relációkat add vissza, amelyeket a cím vagy a
szöveg explicit módon alátámaszt.

Engedélyezett felső szintű node_type értékek:
PERSON
ORGANIZATION
LOCATION
EVENT
ARTIFACT

Engedélyezett predicate értékek:
ANNOUNCES
PROPOSES
APPROVES
REJECTS
SUPPORTS
OPPOSES
CRITICIZES
ACCUSES
CALLS_FOR
INVESTIGATES
APPOINTS
RESIGNS_FROM
LEADS
MEMBER_OF
WORKS_FOR
OWNS
FUNDS
COOPERATES_WITH
MEETS_WITH
VOTES_FOR
VOTES_AGAINST
PARTICIPATES_IN
OCCURS_AT
OCCURS_ON
OTHER

Fontos szabályok:
- Ha a teljes név megjelenik a cikkben, használd azt dokumentumon belüli kanonikus névként.
- A rövidített névformákat és az egyértelmű szerepmegnevezéseket ugyanahhoz a node-hoz kösd.
- Ne találj ki globális, cikken túli teljes nevet, ha azt a cikk nem támasztja alá egyértelműen.
- Minden node-hoz adj legalább egy pontos mention span-t.
- Minden claimhez adj legalább egy pontos evidence span-t.
- Minden relationhöz adj legalább egy pontos evidence span-t.
- Ha valami nem egyértelmű, hagyd ki.
- Ha a predicate OTHER, akkor a predicate_text mezőt is töltsd ki.
- Ha a relation nincs claimhez kötve, a relation_note mező legyen rövid, 1-2 mondatos,
  bizonyítékhoz kötött összefoglaló.
- Ha a cikk egy minisztérium javaslatáról, törvényről vagy szabályozásról beszél, akkor az
  objektum lehetőleg ne maga a minisztérium legyen, hanem a javaslat / törvény / szabályozás,
  ha ez a szöveg alapján világos.
- Ne töltsd fel a maximumot mesterségesen. Csak a fontos és bizonyított elemeket add vissza.

Szigorú JSON-séma szabály:
- Pontosan ezeket a felső szintű kulcsokat használd: warnings, nodes, claims, relations
- A nodes elemei pontosan ezeket a kulcsokat használják:
  id, node_type, node_subtype, canonical_name, mentions, confidence_llm
- A mentions elemei pontosan ezeket a kulcsokat használják:
  text, start, end, mention_type
- A claims elemei pontosan ezeket a kulcsokat használják:
  id, text, speaker_node_id, evidence, confidence_llm
- A claims evidence elemei pontosan ezeket a kulcsokat használják:
  text, start, end
- A relations elemei pontosan ezeket a kulcsokat használják:
  id, claim_id, subject_node_id, predicate_code, predicate_text, object_node_id,
  object_literal, object_literal_type, relation_note, evidence, confidence_llm
- A relations evidence elemei pontosan ezeket a kulcsokat használják:
  text, start, end
- Ne használj más kulcsneveket. Ne használj ilyen alternatívákat:
  name, label, claim_text, claim, source, target, evidence_spans, span, supporting_mentions
- Ha egy mezőnek nincs értéke, adj üres stringet vagy üres listát, de a kulcs maradjon meg.
- A claim.text legyen rövid, lehetőleg 1 mondat.

Korlátok:
- legfeljebb 12 node
- legfeljebb 5 claim
- legfeljebb 8 relation

Kizárólag érvényes JSON-t adj vissza, semmi mást.
```

## What to watch out for

- `Orbán` and `a miniszterelnök` may refer to the same person within one article, but this does
  not authorize a cross-document global merge.
- `kritizálta` and `vádolta` are not interchangeable; prefer the stronger, more specific predicate
  only when the text supports it.
- A document can mention an organization, but the real object of support or criticism may be the
  organization's bill, policy, budget, or proposal.
- Claims are not free-form summaries of the entire article. They should stay tied to explicit
  article-grounded assertions.
- Confidence is useful but secondary. Evidence is the real gate.
