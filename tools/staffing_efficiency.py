"""Staffing efficiency: productive hours versus paid hours, and visits per caregiver day.

What it does
------------
Groups worked shifts by team, staff member, week or month and reports how much
of the paid time was spent in direct care, and how many visits were delivered
per caregiver day.

Rules
-----
* Only rows with status "worked" are counted.
* utilization = productive_hours / paid_hours
* caregiver_days = number of distinct (staff_id, date) pairs with a worked shift
* visits_per_caregiver_day = visits / caregiver_days
* A group is flagged "low_utilization" when utilization is below
  --min-utilization (default 0.75).

Input columns (shifts CSV)
--------------------------
shift_id, staff_id, team, date, start_time, end_time, scheduled_hours,
paid_hours, productive_hours, visits, status
"""

import argparse
from collections import defaultdict

import common

COLUMNS = ["group", "caregivers", "caregiver_days", "paid_hours", "productive_hours",
           "utilization", "visits", "visits_per_caregiver_day", "flag"]
GROUPERS = {
    "team": lambda s: s["team"],
    "staff": lambda s: s["staff_id"],
    "week": lambda s: s["week"].isoformat(),
    "month": lambda s: s["date"].strftime("%Y-%m"),
}


def _summarise(label, items, min_utilization):
    paid = sum(s["paid_hours"] for s in items)
    productive = sum(s["productive_hours"] for s in items)
    visits = sum(s["visits"] for s in items)
    days = len({(s["staff_id"], s["date"]) for s in items})
    utilization = productive / paid if paid else None
    return {
        "group": label,
        "caregivers": len({s["staff_id"] for s in items}),
        "caregiver_days": days,
        "paid_hours": common.rnd(paid),
        "productive_hours": common.rnd(productive),
        "utilization": common.rnd(utilization, 3),
        "visits": visits,
        "visits_per_caregiver_day": common.rnd(visits / days if days else None),
        "flag": "low_utilization" if utilization is not None and utilization < min_utilization
                else "",
    }


def compute(shifts, by="team", min_utilization=0.75):
    worked = [s for s in shifts if s["status"] == "worked"]
    if not worked:
        raise common.InputError("no shifts with status 'worked' found")
    groups = defaultdict(list)
    for shift in worked:
        groups[GROUPERS[by](shift)].append(shift)
    rows = [_summarise(key, groups[key], min_utilization) for key in sorted(groups)]
    summary = {
        "grouped_by": by,
        "min_utilization": min_utilization,
        "overall": _summarise("ALL", worked, min_utilization),
        "flagged_groups": [r["group"] for r in rows if r["flag"]],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Staffing efficiency: productive vs. paid hours and visits per caregiver day.")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--by", choices=sorted(GROUPERS), default="team",
                        help="grouping level (default: team)")
    parser.add_argument("--min-utilization", type=float, default=0.75,
                        help="flag groups whose productive/paid ratio is below this (default: 0.75)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    if not 0 <= args.min_utilization <= 1:
        raise common.InputError("--min-utilization must be between 0 and 1")
    rows, summary = compute(common.load_shifts(args.shifts), args.by, args.min_utilization)
    common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
