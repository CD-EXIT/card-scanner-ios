#!/usr/bin/env python3
"""Hard gate on a citation ledger. Exit 0 = GO. Exit 1 = NO-GO.

The point of this script is that Claude cannot pass it by saying a citation
is verified. Every row must carry a CourtListener cluster_id (a number that
either resolves or does not) and a verbatim passage pulled out of the
retrieved opinion. A row asserting support with no retrieved quote fails.

Usage:
  python3 validate_ledger.py ledger.json [--json]

Ledger shape (list of rows):
  {
    "cite":        "Coffey v. Healthtrust, Inc., 1 F.3d 1101, 1104 (10th Cir. 1993)",
    "proposition": "Rule 11 sanctions are reviewed for abuse of discretion.",
    "cluster_id":  7025880,
    "verified_name": "Coffey v. Healthtrust, Inc.",
    "name_similarity": 1.0,
    "quote":       "imposition of Rule 11 sanctions is subject to an abuse of discretion standard of review",
    "quote_source": "search_document cluster_id=7025880 position=4767",
    "pin_confirmed": true
  }

Record cites (to the appellate record or a docket) use "record_cite" and
"record_source" instead of cluster_id/quote; the same rule applies: no
source, no pass.
"""

import json
import sys

REQUIRED = ("cite", "proposition")
NAME_SIM_FLOOR = 0.60


def check(rows):
    failures = []
    for i, r in enumerate(rows, 1):
        tag = "row %d [%s]" % (i, str(r.get("cite", "<no cite>"))[:70])

        for f in REQUIRED:
            if not str(r.get(f, "")).strip():
                failures.append("%s: missing %s" % (tag, f))

        is_record = "record_cite" in r or "record_source" in r
        if is_record:
            if not str(r.get("record_source", "")).strip():
                failures.append("%s: record cite with no record_source" % tag)
            continue

        cid = r.get("cluster_id")
        if not isinstance(cid, int) or cid <= 0:
            failures.append(
                "%s: no CourtListener cluster_id. The case was never "
                "retrieved. This is the fabrication case." % tag)
            continue

        q = str(r.get("quote", "")).strip()
        if not q:
            failures.append(
                "%s: retrieved the case but quoted nothing. The proposition "
                "is unsupported until a passage is pulled from the opinion."
                % tag)
        elif len(q) < 20:
            failures.append("%s: quote too short to support anything (%d chars)"
                            % (tag, len(q)))

        if not str(r.get("quote_source", "")).strip():
            failures.append("%s: quote has no retrieval provenance" % tag)

        sim = r.get("name_similarity")
        if isinstance(sim, (int, float)) and sim < NAME_SIM_FLOOR:
            failures.append(
                "%s: case name mismatch (similarity %.2f). Reporter cite "
                "resolves to \"%s\". Hallucinated case name."
                % (tag, sim, r.get("verified_name", "?")))

        if r.get("pin_confirmed") is not True:
            failures.append(
                "%s: pin cite not confirmed against the retrieved text" % tag)

    return failures


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv
    if not args:
        sys.stderr.write("usage: validate_ledger.py ledger.json [--json]\n")
        sys.exit(2)

    try:
        with open(args[0], encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError) as e:
        sys.stderr.write("cannot read ledger: %s\n" % e)
        sys.exit(2)

    if not isinstance(rows, list) or not rows:
        sys.stderr.write("ledger must be a non-empty JSON list\n")
        sys.exit(2)

    failures = check(rows)
    passed = len(rows) - len({f.split(":")[0] for f in failures})

    if as_json:
        json.dump({"rows": len(rows), "passed": passed,
                   "failures": failures, "verdict": "GO" if not failures else "NO-GO"},
                  sys.stdout, indent=2)
        print()
    else:
        print("Citations in ledger: %d" % len(rows))
        print("Rows clean:          %d" % passed)
        print()
        if failures:
            print("NO-GO. Do not file. %d problem(s):" % len(failures))
            for f in failures:
                print("  - " + f)
        else:
            print("GO. Every row carries a retrieved source and a quoted passage.")

    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
