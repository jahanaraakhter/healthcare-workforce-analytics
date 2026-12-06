"""Workload balance: how evenly weekly paid hours are spread across staff.

What it does
------------
Sums paid hours per staff member per week (Monday to Sunday) and describes the
distribution within each team and across all staff, week by week and for the
whole period (using each person's mean weekly hours).

Rules
-----
* Only rows with status "worked" contribute hours. A staff member who appears
  in the file but worked nothing in a given week counts as 0 hours that week.
* gini = Gini coefficient of the hours (0 = everyone works the same hours,
  values towards 1 = hours concentrated on few people).
* max_median_ratio = highest hours / median hours.
* A row is flagged "imbalanced" when gini >= --gini-flag (default 0.20) or
  max_median_ratio >= --ratio-flag (default 1.50).
* Raw hours are compared. A team that mixes full-time and part-time contracts
  will show some imbalance by design; read the result with the contracts in mind.

Input columns (shifts CSV)
--------------------------
shift_id, staff_id, team, date, start_time, end_time, scheduled_hours,
paid_hours, productive_hours, visits, status
"""

import argparse
import statistics
from collections import defaultdict

import common

COLUMNS = ["period", "team", "staff_count", "mean_hours", "median_hours", "min_hours",
           "max_hours", "gini", "max_median_ratio", "flag"]


def _describe(period, team, values, gini_flag, ratio_flag):
    median = statistics.median(values)
    gini = common.gini(values)
    ratio = max(values) / median if median else None
    flagged = gini >= gini_flag or (ratio is not None and ratio >= ratio_flag)
    return {
        "period": period, "team": team, "staff_count": len(values),
        "mean_hours": common.rnd(statistics.mean(values)),
        "median_hours": common.rnd(median),
        "min_hours": common.rnd(min(values)), "max_hours": common.rnd(max(values)),
        "gini": common.rnd(gini, 3), "max_median_ratio": common.rnd(ratio),
        "flag": "imbalanced" if flagged else "",
    }


def weekly_hours(shifts):
    """Return (staff -> team, sorted weeks, (staff, week) -> paid hours worked)."""
    team_of = {}
    hours = defaultdict(float)
    for shift in shifts:
        team_of.setdefault(shift["staff_id"], shift["team"])
        if shift["status"] == "worked":
            hours[(shift["staff_id"], shift["week"])] += shift["paid_hours"]
    weeks = common.weeks_between(min(s["week"] for s in shifts), max(s["week"] for s in shifts))
    return team_of, weeks, hours


def compute(shifts, gini_flag=0.20, ratio_flag=1.50):
    team_of, weeks, hours = weekly_hours(shifts)
    teams = sorted(set(team_of.values()))
    scopes = [(team, sorted(s for s in team_of if team_of[s] == team)) for team in teams]
    scopes.append(("ALL", sorted(team_of)))
    rows = []
    for week in weeks:
        for team, members in scopes:
            values = [hours[(m, week)] for m in members]
            rows.append(_describe(week.isoformat(), team, values, gini_flag, ratio_flag))
    period_rows = []
    for team, members in scopes:
        values = [sum(hours[(m, w)] for w in weeks) / len(weeks) for m in members]
        period_rows.append(_describe("whole_period", team, values, gini_flag, ratio_flag))
    rows.extend(period_rows)
    summary = {
        "weeks": [w.isoformat() for w in weeks],
        "gini_flag": gini_flag, "ratio_flag": ratio_flag,
        "whole_period": period_rows,
        "flagged_teams_whole_period": [r["team"] for r in period_rows
                                       if r["flag"] and r["team"] != "ALL"],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Workload balance: Gini coefficient and max/median ratio of weekly hours.")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--gini-flag", type=float, default=0.20,
                        help="flag when the Gini coefficient is at or above this (default: 0.20)")
    parser.add_argument("--ratio-flag", type=float, default=1.50,
                        help="flag when max/median hours is at or above this (default: 1.50)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    rows, summary = compute(common.load_shifts(args.shifts), args.gini_flag, args.ratio_flag)
    common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
