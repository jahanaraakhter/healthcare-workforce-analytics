"""Absenteeism and call-out rate by team and month.

What it does
------------
Counts scheduled shifts that were not worked and reports the rates for every
team and calendar month, plus an "ALL" row per month.

Rules
-----
* Shifts that were due are rows with status worked, call_out or absent. Rows
  with status "scheduled" (future shifts) are ignored.
* call_out = shift cancelled by the caregiver at short notice.
  absent   = any other absence from a scheduled shift.
* absence_rate  = (call_outs + other_absences) / shifts_due
* call_out_rate = call_outs / shifts_due
* hours_lost    = scheduled_hours of the shifts that were not worked
* A row is flagged "high_absence" when absence_rate >= --flag-rate (default 0.10).

Input columns (shifts CSV)
--------------------------
shift_id, staff_id, team, date, start_time, end_time, scheduled_hours,
paid_hours, productive_hours, visits, status
"""

import argparse
from collections import defaultdict

import common

COLUMNS = ["month", "team", "shifts_due", "worked", "call_outs", "other_absences",
           "absence_rate", "call_out_rate", "hours_lost", "flag"]


def _row(month, team, items, flag_rate):
    call_outs = sum(1 for s in items if s["status"] == "call_out")
    absent = sum(1 for s in items if s["status"] == "absent")
    rate = (call_outs + absent) / len(items)
    return {
        "month": month, "team": team, "shifts_due": len(items),
        "worked": len(items) - call_outs - absent,
        "call_outs": call_outs, "other_absences": absent,
        "absence_rate": common.rnd(rate, 3),
        "call_out_rate": common.rnd(call_outs / len(items), 3),
        "hours_lost": common.rnd(sum(s["scheduled_hours"] for s in items
                                     if s["status"] != "worked")),
        "flag": "high_absence" if rate >= flag_rate else "",
    }


def compute(shifts, flag_rate=0.10):
    due = [s for s in shifts if s["status"] in ("worked", "call_out", "absent")]
    if not due:
        raise common.InputError("no shifts with status worked, call_out or absent found")
    groups = defaultdict(list)
    for shift in due:
        month = shift["date"].strftime("%Y-%m")
        groups[(month, shift["team"])].append(shift)
        groups[(month, "ALL")].append(shift)
    ordered = sorted(groups, key=lambda k: (k[0], k[1] == "ALL", k[1]))
    rows = [_row(month, team, groups[(month, team)], flag_rate) for month, team in ordered]
    overall = _row("whole_period", "ALL", due, flag_rate)
    summary = {
        "flag_rate": flag_rate, "overall": overall,
        "flagged": [{"month": r["month"], "team": r["team"]} for r in rows
                    if r["flag"] and r["team"] != "ALL"],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Absenteeism and call-out rate by team and month.")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--flag-rate", type=float, default=0.10,
                        help="flag team-months with an absence rate at or above this (default: 0.10)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    if not 0 <= args.flag_rate <= 1:
        raise common.InputError("--flag-rate must be between 0 and 1")
    rows, summary = compute(common.load_shifts(args.shifts), args.flag_rate)
    common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
