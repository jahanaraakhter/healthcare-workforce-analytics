"""Burnout risk indicators from the shift record, with a transparent additive score.

What it does
------------
For each staff member, measures four schedule-based strain indicators from
worked shifts and adds them into a 0-100 screening score.

Indicators
----------
* max_consecutive_days : longest run of calendar days with a worked shift
* weeks_over_limit     : weeks with more than --weekly-limit paid hours (default 48)
* short_rest_count     : gaps between the end of one worked shift and the start
                         of the next that are shorter than --min-rest hours
                         (default 11)
* overtime_share       : paid hours above --overtime-threshold per week
                         (default 40), divided by all paid hours

Score (four components, 25 points each, summed)
-----------------------------------------------
  consecutive days : 25 * min(1, (max_consecutive_days - 5) / 5)   [0 below 6 days]
  long weeks       : 25 * (weeks_over_limit / weeks_worked)
  short rest       : 25 * min(1, (short_rest_count / shift_gaps) / 0.25)
  overtime         : 25 * min(1, overtime_share / 0.20)

Each component reaches its full 25 points at, respectively: 10 consecutive
days, every week over the limit, one in four gaps being short, and 20 percent
of paid hours being overtime. The weights are equal by choice, not derived
from outcome data.

Level: "high" at 50 or more, "moderate" at 25 or more, otherwise "low"
(change with --high and --moderate).

Input columns (shifts CSV)
--------------------------
shift_id, staff_id, team, date, start_time, end_time, scheduled_hours,
paid_hours, productive_hours, visits, status
"""

import argparse
from collections import defaultdict
from datetime import timedelta

import common

WEIGHT = 25.0             # points available per component
CONSECUTIVE_FREE = 5      # consecutive days that score nothing
CONSECUTIVE_SPAN = 5      # days beyond that to reach full points
SHORT_REST_FULL = 0.25    # share of short gaps that earns full points
OVERTIME_FULL = 0.20      # overtime share that earns full points

COLUMNS = ["staff_id", "team", "shifts_worked", "weeks_worked", "max_consecutive_days",
           "weeks_over_limit", "short_rest_count", "overtime_share", "pts_consecutive",
           "pts_long_weeks", "pts_short_rest", "pts_overtime", "risk_score", "risk_level",
           "reasons"]


def longest_run(days):
    """Longest run of consecutive calendar days in a collection of dates."""
    best = run = 0
    previous = None
    for day in sorted(set(days)):
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        best = max(best, run)
        previous = day
    return best


def score_staff(staff_id, shifts, weekly_limit, min_rest, overtime_threshold, high, moderate):
    shifts = sorted(shifts, key=lambda s: s["start"])
    weekly = defaultdict(float)
    for shift in shifts:
        weekly[shift["week"]] += shift["paid_hours"]
    total_paid = sum(weekly.values())
    consecutive = longest_run(s["date"] for s in shifts)
    over_limit = sum(1 for h in weekly.values() if h > weekly_limit)
    gaps = [(b["start"] - a["end"]).total_seconds() / 3600 for a, b in zip(shifts, shifts[1:])]
    short_rest = sum(1 for g in gaps if g < min_rest)
    overtime = sum(max(0.0, h - overtime_threshold) for h in weekly.values())
    overtime_share = overtime / total_paid if total_paid else 0.0

    pts_consecutive = WEIGHT * common.clamp((consecutive - CONSECUTIVE_FREE) / CONSECUTIVE_SPAN)
    pts_weeks = WEIGHT * over_limit / len(weekly)
    pts_rest = WEIGHT * common.clamp((short_rest / len(gaps)) / SHORT_REST_FULL) if gaps else 0.0
    pts_overtime = WEIGHT * common.clamp(overtime_share / OVERTIME_FULL)
    score = pts_consecutive + pts_weeks + pts_rest + pts_overtime

    reasons = []
    if pts_consecutive:
        reasons.append(f"{consecutive} consecutive days worked")
    if over_limit:
        reasons.append(f"{over_limit} of {len(weekly)} weeks over {weekly_limit:g} h")
    if short_rest:
        reasons.append(f"{short_rest} rest gap(s) under {min_rest:g} h")
    if overtime_share:
        reasons.append(f"overtime is {overtime_share:.0%} of paid hours")
    level = "high" if score >= high else "moderate" if score >= moderate else "low"
    return {
        "staff_id": staff_id, "team": shifts[0]["team"], "shifts_worked": len(shifts),
        "weeks_worked": len(weekly), "max_consecutive_days": consecutive,
        "weeks_over_limit": over_limit, "short_rest_count": short_rest,
        "overtime_share": common.rnd(overtime_share, 3),
        "pts_consecutive": common.rnd(pts_consecutive, 1),
        "pts_long_weeks": common.rnd(pts_weeks, 1),
        "pts_short_rest": common.rnd(pts_rest, 1),
        "pts_overtime": common.rnd(pts_overtime, 1),
        "risk_score": common.rnd(score, 1), "risk_level": level,
        "reasons": "; ".join(reasons),
    }


def compute(shifts, weekly_limit=48.0, min_rest=11.0, overtime_threshold=40.0,
            high=50.0, moderate=25.0):
    by_staff = defaultdict(list)
    for shift in shifts:
        if shift["status"] == "worked":
            by_staff[shift["staff_id"]].append(shift)
    if not by_staff:
        raise common.InputError("no shifts with status 'worked' found")
    rows = [score_staff(staff_id, items, weekly_limit, min_rest, overtime_threshold,
                        high, moderate) for staff_id, items in by_staff.items()]
    rows.sort(key=lambda r: (-r["risk_score"], r["staff_id"]))
    summary = {
        "weekly_limit_hours": weekly_limit, "min_rest_hours": min_rest,
        "overtime_threshold_hours": overtime_threshold,
        "points_per_component": WEIGHT,
        "level_thresholds": {"high": high, "moderate": moderate},
        "staff_scored": len(rows),
        "counts": {level: sum(1 for r in rows if r["risk_level"] == level)
                   for level in ("high", "moderate", "low")},
        "high_risk_staff": [r["staff_id"] for r in rows if r["risk_level"] == "high"],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Schedule-based burnout risk indicators with an additive 0-100 score.")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--weekly-limit", type=float, default=48.0,
                        help="paid hours per week counted as a long week (default: 48)")
    parser.add_argument("--min-rest", type=float, default=11.0,
                        help="rest hours between shifts below which a gap is short (default: 11)")
    parser.add_argument("--overtime-threshold", type=float, default=40.0,
                        help="weekly paid hours above which hours are overtime (default: 40)")
    parser.add_argument("--high", type=float, default=50.0,
                        help="score at or above which the level is high (default: 50)")
    parser.add_argument("--moderate", type=float, default=25.0,
                        help="score at or above which the level is moderate (default: 25)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    if args.moderate > args.high:
        raise common.InputError("--moderate must not be greater than --high")
    rows, summary = compute(common.load_shifts(args.shifts), args.weekly_limit, args.min_rest,
                            args.overtime_threshold, args.high, args.moderate)
    common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
