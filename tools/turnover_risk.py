"""Turnover-risk flags: four transparent rules per staff member.

What it does
------------
Applies four yes/no rules to each staff member and reports which ones fired.
There is no fitted model; a flag only says that a documented condition is met.

Rules
-----
* short_tenure         : days from hire_date to the as-of date < --tenure-days
                         (default 180)
* schedule_instability : share of worked shifts starting 2 hours or more away
                         from the person's median start time >= --irregular-share
                         (default 0.30)
* recent_call_outs     : call-outs in the --recent-days days up to the as-of
                         date (default 28) >= --call-outs (default 2)
* hours_volatility     : coefficient of variation (population standard
                         deviation / mean) of weekly paid hours >= --volatility
                         (default 0.25); needs at least 3 weeks of data

Weekly hours run from the person's first week in the file to the last week in
the file; a week with no worked shift counts as 0 hours.

Level: 0 flags = "none", 1 flag = "watch", 2 or more = "elevated".
The as-of date defaults to the latest date in the shifts file.

Inputs
------
staff CSV  : staff_id, team, role, hire_date, contracted_weekly_hours
shifts CSV : shift_id, staff_id, team, date, start_time, end_time,
             scheduled_hours, paid_hours, productive_hours, visits, status
"""

import argparse
import statistics
from collections import defaultdict
from datetime import timedelta

import common

COLUMNS = ["staff_id", "team", "tenure_days", "irregular_start_share", "recent_call_outs",
           "weekly_hours_cv", "flag_count", "level", "flags"]
START_DEVIATION_MINUTES = 120


def compute(staff, shifts, as_of=None, tenure_days=180, irregular_share=0.30,
            call_outs=2, recent_days=28, volatility=0.25):
    as_of = as_of or max(s["date"] for s in shifts)
    last_week = max(s["week"] for s in shifts)
    by_staff = defaultdict(list)
    for shift in shifts:
        if shift["date"] <= as_of:
            by_staff[shift["staff_id"]].append(shift)
    window_start = as_of - timedelta(days=recent_days - 1)

    rows = []
    for person in staff:
        items = by_staff.get(person["staff_id"], [])
        worked = [s for s in items if s["status"] == "worked"]
        tenure = (as_of - person["hire_date"]).days
        flags = []
        if 0 <= tenure < tenure_days:
            flags.append("short_tenure")

        irregular = None
        if worked:
            minutes = [s["start"].hour * 60 + s["start"].minute for s in worked]
            median = statistics.median(minutes)
            irregular = sum(1 for m in minutes
                            if abs(m - median) >= START_DEVIATION_MINUTES) / len(minutes)
            if irregular >= irregular_share:
                flags.append("schedule_instability")

        recent = sum(1 for s in items
                     if s["status"] == "call_out" and window_start <= s["date"] <= as_of)
        if recent >= call_outs:
            flags.append("recent_call_outs")

        cv = None
        if items:
            weeks = common.weeks_between(min(s["week"] for s in items), last_week)
            hours = [sum(s["paid_hours"] for s in worked if s["week"] == w) for w in weeks]
            mean = statistics.mean(hours)
            if len(hours) >= 3 and mean > 0:
                cv = statistics.pstdev(hours) / mean
                if cv >= volatility:
                    flags.append("hours_volatility")

        rows.append({
            "staff_id": person["staff_id"], "team": person["team"], "tenure_days": tenure,
            "irregular_start_share": common.rnd(irregular, 3), "recent_call_outs": recent,
            "weekly_hours_cv": common.rnd(cv, 3), "flag_count": len(flags),
            "level": "elevated" if len(flags) >= 2 else "watch" if flags else "none",
            "flags": "; ".join(flags),
        })
    rows.sort(key=lambda r: (-r["flag_count"], r["staff_id"]))
    summary = {
        "as_of": as_of.isoformat(),
        "rules": {"tenure_days": tenure_days, "irregular_share": irregular_share,
                  "call_outs": call_outs, "recent_days": recent_days, "volatility": volatility},
        "staff_assessed": len(rows),
        "counts": {level: sum(1 for r in rows if r["level"] == level)
                   for level in ("elevated", "watch", "none")},
        "elevated_staff": [r["staff_id"] for r in rows if r["level"] == "elevated"],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Rule-based turnover-risk flags from tenure, schedule instability, "
                    "recent call-outs and hours volatility.")
    parser.add_argument("--staff", required=True, help="staff CSV file")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--as-of", metavar="YYYY-MM-DD",
                        help="reference date (default: latest date in the shifts file)")
    parser.add_argument("--tenure-days", type=int, default=180,
                        help="tenure below this many days is flagged (default: 180)")
    parser.add_argument("--irregular-share", type=float, default=0.30,
                        help="share of irregular start times that is flagged (default: 0.30)")
    parser.add_argument("--call-outs", type=int, default=2,
                        help="recent call-outs at or above this are flagged (default: 2)")
    parser.add_argument("--recent-days", type=int, default=28,
                        help="length of the recent call-out window in days (default: 28)")
    parser.add_argument("--volatility", type=float, default=0.25,
                        help="weekly-hours coefficient of variation that is flagged (default: 0.25)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    if args.recent_days < 1:
        raise common.InputError("--recent-days must be at least 1")
    as_of = common.parse_date(args.as_of, "--as-of") if args.as_of else None
    rows, summary = compute(common.load_staff(args.staff), common.load_shifts(args.shifts), as_of,
                            args.tenure_days, args.irregular_share, args.call_outs,
                            args.recent_days, args.volatility)
    common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
