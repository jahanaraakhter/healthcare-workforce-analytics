"""Continuity of care index: share of a client's visits made by their most frequent caregiver.

What it does
------------
For each client, counts visits per caregiver and reports how concentrated the
care is on one familiar person.

Rules
-----
* continuity_index = visits by the most frequent caregiver / all visits
  (1.0 = always the same caregiver). Ties for most frequent caregiver are
  resolved by staff_id order.
* distinct_caregivers = number of different caregivers who visited the client.
* A client is flagged "low_continuity" when continuity_index < --threshold
  (default 0.50). Clients with fewer than --min-visits visits (default 3) are
  marked "insufficient_visits" and are not flagged.
* The summary gives the plain mean of the index over clients with enough
  visits, and a visit-weighted value (all top-caregiver visits / all visits).

Input columns (visits CSV)
--------------------------
visit_id, date, staff_id, client_id, visit_hours
"""

import argparse
import statistics
from collections import Counter, defaultdict

import common

COLUMNS = ["client_id", "visits", "distinct_caregivers", "top_caregiver",
           "top_caregiver_visits", "continuity_index", "flag"]


def compute(visits, threshold=0.50, min_visits=3):
    per_client = defaultdict(Counter)
    for visit in visits:
        per_client[visit["client_id"]][visit["staff_id"]] += 1
    rows = []
    for client_id in sorted(per_client):
        counts = per_client[client_id]
        total = sum(counts.values())
        top, top_visits = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        index = top_visits / total
        if total < min_visits:
            flag = "insufficient_visits"
        else:
            flag = "low_continuity" if index < threshold else ""
        rows.append({
            "client_id": client_id, "visits": total, "distinct_caregivers": len(counts),
            "top_caregiver": top, "top_caregiver_visits": top_visits,
            "continuity_index": common.rnd(index, 3), "flag": flag,
        })
    rows.sort(key=lambda r: (r["continuity_index"], r["client_id"]))
    enough = [r for r in rows if r["flag"] != "insufficient_visits"]
    all_visits = sum(r["visits"] for r in rows)
    summary = {
        "threshold": threshold, "min_visits": min_visits, "clients": len(rows),
        "visits": all_visits,
        "mean_continuity_index": common.rnd(
            statistics.mean(r["continuity_index"] for r in enough), 3) if enough else None,
        "visit_weighted_index": common.rnd(
            sum(r["top_caregiver_visits"] for r in rows) / all_visits, 3),
        "low_continuity_clients": [r["client_id"] for r in rows if r["flag"] == "low_continuity"],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Continuity of care index per client: share of visits delivered by the "
                    "most frequent caregiver.")
    parser.add_argument("--visits", required=True, help="visits CSV file")
    parser.add_argument("--threshold", type=float, default=0.50,
                        help="flag clients whose index is below this (default: 0.50)")
    parser.add_argument("--min-visits", type=int, default=3,
                        help="do not flag clients with fewer visits than this (default: 3)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    if not 0 <= args.threshold <= 1:
        raise common.InputError("--threshold must be between 0 and 1")
    rows, summary = compute(common.load_visits(args.visits), args.threshold, args.min_visits)
    common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
