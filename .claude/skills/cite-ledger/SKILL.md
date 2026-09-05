---
name: cite-ledger
description: Build a citation ledger for a draft filing in which every row carries a retrieved source, then gate the filing on it. Use before any motion, brief, petition, or response goes out, and whenever a draft's citations must be confirmed rather than trusted. Each row needs a CourtListener cluster ID and a verbatim passage pulled from the retrieved opinion; a row asserting support with no retrieved quote fails. Produces a GO or NO-GO from a script, not from Claude's judgment. Does not check prose style or formatting.
---

# Cite Ledger

A citation is verified when a document was retrieved and read. Not when it
looks right. This skill exists because "I checked the citations" is a claim
a model can make without having checked anything, and the resulting filing
is the one that gets denied.

## The rule

No row in the ledger may claim support without a retrieval behind it.
The validator enforces this mechanically. Claude cannot argue past it.

## Procedure

1. **Extract.** Run `CourtListener:extract_citations` over the draft text
   to get every citation occurrence, including id., supra, and short cites.

2. **Resolve.** Run `CourtListener:analyze_citations` over the same text.
   Record for each cite: the cluster ID, the canonical case name, the date,
   and any case-name mismatch warning. A reporter cite that resolves to a
   different case name than the draft asserts is a hallucinated case name.
   Treat it as such regardless of how confident the draft sounds.

3. **Confirm the proposition.** For each cite, run
   `CourtListener:search_document` against its cluster ID for the language
   the draft attributes to the case. Copy the returned passage verbatim into
   the row. If nothing comes back, the proposition is unsupported. Say so.
   Do not paraphrase the case from memory to fill the gap.

4. **Confirm the pin.** Read the surrounding text with
   `CourtListener:read_document` and confirm the quoted passage sits at the
   page the pin cite names. Star pagination in the opinion text gives the
   reporter page. Set `pin_confirmed` only when it is actually confirmed.

5. **Record cites.** A cite to the appellate record or a docket uses
   `record_cite` and `record_source` instead of a cluster ID. Same rule: the
   source is the document, not recollection.

6. **Gate.**

   ```
   python3 scripts/validate_ledger.py ledger.json
   ```

   Exit 0 is GO. Exit 1 is NO-GO with the failing rows named. Run the script.
   Never assert its verdict without running it.

## Row shape

```json
{
  "cite": "Coffey v. Healthtrust, Inc., 1 F.3d 1101, 1104 (10th Cir. 1993)",
  "proposition": "Rule 11 sanctions are reviewed for abuse of discretion.",
  "cluster_id": 7025880,
  "verified_name": "Coffey v. Healthtrust, Inc.",
  "name_similarity": 1.0,
  "quote": "imposition of Rule 11 sanctions is subject to an abuse of discretion standard of review",
  "quote_source": "search_document cluster_id=7025880 position=4767",
  "pin_confirmed": true
}
```

## What the validator rejects

- No cluster ID. The case was never retrieved.
- A cluster ID with no quote. The case exists; the proposition is unsupported.
- A quote under 20 characters, or a quote with no retrieval provenance.
- Case-name similarity below 0.60 against the resolved name.
- `pin_confirmed` anything other than true.

## Coverage limits

CourtListener holds federal courts and state appellate opinions. Colorado
district court orders, county court records, and the appellate record in a
specific case are not in it. Those rows use `record_source` pointing at the
actual document. A cite that cannot be retrieved anywhere is reported as
unretrievable, never as verified.

Statutory citations are not covered by this pipeline. Check them against
the current code; a case construing a statute may predate a renumbering.

## Scope

Citations and record support only. Prose, voice, caption, and formatting
belong to other skills.
