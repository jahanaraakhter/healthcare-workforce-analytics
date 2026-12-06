"""Schedule stability: week-to-week change in assigned hours and clients per caregiver.

What it does
------------
For each caregiver, compares every week with the week before it and reports
how much the assigned hours moved and how much the set of clients changed.

Rules
-----
* Assigned hours for a week = sum of scheduled_hours over all of the
  caregiver's shift rows that week, whatever their status.
* hours change between two weeks = absolute difference in assigned hours.
* client turnover between two weeks = 1 - |A and B| / |A or B|, where A and B
  are the sets of clients visited in each week (0 = same clients, 1 = entirely
  different clients; 0 when both weeks have no visits).
* Weeks run from the caregiver's first week in the shifts file to the last
  week in the file; a week without shifts counts as 0 assigned hours.
* A caregiver is flagged "unstable" when mean_abs_hours_change >= --hours-flag
  (default 6.0) or mean_client_turnover >= --turnover-flag (default 0.60).
  At least two weeks are needed; otherwise the flag is "insufficient_data".

Inputs
------
shifts CSV : shift_id, staff_id, team, date, start_time, end_time,
             scheduled_hours, paid_hours, productive_hours, visits, status
visits CSV : visit_id, date, staff_id, client_id, visit_hours
"""

import argparse
import statistics
from collections import defaultdict

import common

COLUMNS = ["staff_id", "team", "weeks", "mean_assigned_hours", "mean_abs_hours_change",
           "max_abs_hours_change", "mean_clients_per_week", "mean_client_turnover", "flag"]


def compute(shifts, visits, hours_flag=6.0, turnover_flag=0.60):
    last_week = max(s["week"] for s in shifts)
    team_of, first_week = {}, {}
    hours = defaultdict(float)
    for shift in shifts:
        staff_id = shift["staff_id"]
        team_of.setdefault(staff_id, shift["team"])
        first_week[staff_id] = min(first_week.get(staff_id, shift["week"]), shift["week"])
        hours[(staff_id, shift["week"])] += shift["scheduled_hours"]
    clients = defaultdict(set)
    for visit in visits:
        clients[(visit["staff_id"], visit["week"])].add(visit["client_id"])

    rows = []
    for staff_id in sorted(team_of):
        weeks = common.weeks_between(first_week[staff_id], last_week)
        assigned = [hours[(staff_id, w)] for w in weeks]
        sets = [clients[(staff_id, w)] for w in weeks]
        changes = [abs(b - a) for a, b in zip(assigned, assigned[1:])]
        turnover = [1 - len(a & b) / len(a | b) if a | b else 0.0 for a, b in zip(sets, sets[1:])]
        row = {
            "staff_id": staff_id, "team": team_of[staff_id], "weeks": len(weeks),
            "mean_assigned_hours": common.rnd(statistics.mean(assigned)),
            "mean_abs_hours_change": None, "max_abs_hours_change": None,
            "mean_clients_per_week": common.rnd(statistics.mean(len(s) for s in sets)),
            "mean_client_turnover": None, "flag": "insufficient_data",
        }
        if changes:
            mean_change, mean_turnover = statistics.mean(changes), statistics.mean(turnover)
            row.update({
                "mean_abs_hours_change": common.rnd(mean_change),
                "max_abs_hours_change": common.rnd(max(changes)),
                "mean_client_turnover": common.rnd(mean_turnover, 3),
                "flag": "unstable" if mean_change >= hours_flag or mean_turnover >= turnover_flag
                        else "",
            })
        rows.append(row)
    scored = [r for r in rows if r["mean_abs_hours_change"] is not None]
    summary = {
        "hours_flag": hours_flag, "turnover_flag": turnover_flag, "caregivers": len(rows),
        "mean_abs_hours_change": common.rnd(
            statistics.mean(r["mean_abs_hours_change"] for r in scored)) if scored else None,
        "mean_client_turnover": common.rnd(
            statistics.mean(r["mean_client_turnover"] for r in scored), 3) if scored else None,
        "unstable_staff": [r["staff_id"] for r in rows if r["flag"] == "unstable"],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Schedule stability: week-to-week change in assigned hours and clients.")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--visits", required=True, help="visits CSV file")
    parser.add_argument("--hours-flag", type=float, default=6.0,
                        help="flag a mean weekly change in assigned hours at or above this "
                             "(default: 6.0)")
    parser.add_argument("--turnover-flag", type=float, default=0.60,
                        help="flag a mean weekly client turnover at or above this (default: 0.60)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    rows, summary = compute(common.load_shifts(args.shifts), common.load_visits(args.visits),
                            args.hours_flag, args.turnover_flag)
    common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
