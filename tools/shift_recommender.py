"""Simple shift recommender: rank available caregivers for one open shift, with reasons.

What it does
------------
Given an open shift (date, start, end, client), lists the caregivers who are
free at that time and ranks them with an explainable 0-100 score. Every
candidate is printed with the reasons behind each part of the score. The
ranking is a suggestion for a scheduler to review, not an assignment.

Rules
-----
Availability: a caregiver is excluded when one of their shifts with status
"worked" or "scheduled" overlaps the open shift. Excluded staff are listed
with the reason.

Score = rest points + hours points + continuity points (maximum 100)

* Rest (0-40). Rest is the shorter of the gap from the previous shift's end to
  the open shift's start and the gap from the open shift's end to the next
  shift's start. Below --min-rest hours (default 11): 0 points. Otherwise
  20 + 20 * min(1, (rest - min_rest) / (24 - min_rest)). No neighbouring
  shift at all: 40 points.
* Weekly hours (0-35). Hours remaining = --weekly-cap (default 40) minus the
  hours already worked or scheduled in the same Monday-Sunday week, minus the
  open shift's length. Negative (the shift would exceed the cap): 0 points.
  Otherwise 15 + 20 * min(1, remaining / 16).
* Continuity (0-25). 25 * min(1, prior visits to this client / 5), counting
  visits dated before the open shift.

Ties are broken by staff_id.

Inputs
------
staff CSV  : staff_id, team, role, hire_date, contracted_weekly_hours
shifts CSV : shift_id, staff_id, team, date, start_time, end_time,
             scheduled_hours, paid_hours, productive_hours, visits, status
visits CSV : visit_id, date, staff_id, client_id, visit_hours
"""

import argparse
from datetime import datetime, timedelta

import common

COLUMNS = ["rank", "staff_id", "team", "score", "rest_points", "hours_points",
           "continuity_points", "rest_hours", "hours_remaining_after_shift",
           "prior_visits_to_client", "reasons"]
REST_MAX, HOURS_MAX, CONTINUITY_MAX = 40.0, 35.0, 25.0
FULL_REST_HOURS = 24.0
FULL_REMAINING_HOURS = 16.0
FULL_PRIOR_VISITS = 5


def _hours(delta):
    return delta.total_seconds() / 3600


def compute(staff, shifts, visits, open_start, open_end, client_id, team=None,
            weekly_cap=40.0, min_rest=11.0):
    length = _hours(open_end - open_start)
    week = common.week_start(open_start.date())
    candidates, excluded = [], []
    for person in staff:
        if team and person["team"] != team:
            continue
        committed = [s for s in shifts if s["staff_id"] == person["staff_id"]
                     and s["status"] in ("worked", "scheduled")]
        clash = [s for s in committed if s["start"] < open_end and s["end"] > open_start]
        if clash:
            excluded.append({"staff_id": person["staff_id"], "team": person["team"],
                             "reason": f"already on shift {clash[0]['shift_id']} "
                                       f"({clash[0]['start']:%Y-%m-%d %H:%M}-{clash[0]['end']:%H:%M})"})
            continue

        before = [_hours(open_start - s["end"]) for s in committed if s["end"] <= open_start]
        after = [_hours(s["start"] - open_end) for s in committed if s["start"] >= open_end]
        gaps = ([min(before)] if before else []) + ([min(after)] if after else [])
        rest = min(gaps) if gaps else None
        if rest is None:
            rest_points = REST_MAX
            rest_reason = "rest: no neighbouring shifts on record"
        elif rest < min_rest:
            rest_points = 0.0
            rest_reason = f"rest: only {rest:.1f} h to the nearest shift, below the {min_rest:g} h minimum"
        else:
            span = max(FULL_REST_HOURS - min_rest, 1e-9)
            rest_points = 20 + 20 * common.clamp((rest - min_rest) / span)
            rest_reason = f"rest: {rest:.1f} h to the nearest shift"

        week_hours = sum(s["paid_hours"] if s["status"] == "worked" else s["scheduled_hours"]
                         for s in committed if s["week"] == week)
        remaining = weekly_cap - week_hours - length
        if remaining < 0:
            hours_points = 0.0
            hours_reason = (f"hours: {week_hours:.1f} h already this week, this shift would exceed "
                            f"the {weekly_cap:g} h cap by {-remaining:.1f} h")
        else:
            hours_points = 15 + 20 * common.clamp(remaining / FULL_REMAINING_HOURS)
            hours_reason = (f"hours: {week_hours:.1f} h already this week, {remaining:.1f} h "
                            f"would remain under the {weekly_cap:g} h cap")

        prior = sum(1 for v in visits if v["staff_id"] == person["staff_id"]
                    and v["client_id"] == client_id and v["date"] < open_start.date())
        continuity_points = CONTINUITY_MAX * common.clamp(prior / FULL_PRIOR_VISITS)
        continuity_reason = (f"continuity: {prior} prior visit(s) to {client_id}" if prior
                             else f"continuity: no prior visits to {client_id}")

        candidates.append({
            "rank": 0, "staff_id": person["staff_id"], "team": person["team"],
            "score": common.rnd(rest_points + hours_points + continuity_points, 1),
            "rest_points": common.rnd(rest_points, 1), "hours_points": common.rnd(hours_points, 1),
            "continuity_points": common.rnd(continuity_points, 1),
            "rest_hours": common.rnd(rest, 1),
            "hours_remaining_after_shift": common.rnd(remaining, 1),
            "prior_visits_to_client": prior,
            "reasons": "; ".join([rest_reason, hours_reason, continuity_reason]),
        })
    candidates.sort(key=lambda c: (-c["score"], c["staff_id"]))
    for rank, candidate in enumerate(candidates, start=1):
        candidate["rank"] = rank
    summary = {
        "open_shift": {"start": open_start.isoformat(timespec="minutes"),
                       "end": open_end.isoformat(timespec="minutes"),
                       "hours": common.rnd(length), "client_id": client_id, "team": team},
        "weekly_cap_hours": weekly_cap, "min_rest_hours": min_rest,
        "max_points": {"rest": REST_MAX, "hours": HOURS_MAX, "continuity": CONTINUITY_MAX},
        "candidates": len(candidates), "excluded": excluded,
    }
    return candidates, summary


def render_text(rows, summary):
    shift = summary["open_shift"]
    lines = [f"Open shift: {shift['start'].replace('T', ' ')} to {shift['end'].replace('T', ' ')} "
             f"({shift['hours']:g} h), client {shift['client_id']}"
             + (f", team {shift['team']}" if shift["team"] else ""),
             f"Scoring: rest 0-40, weekly hours 0-35, continuity 0-25 "
             f"(cap {summary['weekly_cap_hours']:g} h/week, minimum rest "
             f"{summary['min_rest_hours']:g} h)", ""]
    if not rows:
        lines.append("No available caregivers.")
    for row in rows:
        lines.append(f"{row['rank']}. {row['staff_id']} ({row['team']})  score {row['score']:.1f}"
                     f"  [rest {row['rest_points']:.1f} + hours {row['hours_points']:.1f}"
                     f" + continuity {row['continuity_points']:.1f}]")
        lines.extend(f"     - {reason}" for reason in row["reasons"].split("; "))
    if summary["excluded"]:
        lines += ["", "Not available:"]
        lines.extend(f"  {e['staff_id']} ({e['team']}): {e['reason']}" for e in summary["excluded"])
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Rank available caregivers for an open shift by rest time, weekly hours "
                    "remaining and prior visits to the client, with printed reasons.")
    parser.add_argument("--staff", required=True, help="staff CSV file")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--visits", required=True, help="visits CSV file")
    parser.add_argument("--date", required=True, metavar="YYYY-MM-DD", help="date of the open shift")
    parser.add_argument("--start", required=True, metavar="HH:MM", help="start time of the open shift")
    parser.add_argument("--end", required=True, metavar="HH:MM",
                        help="end time; a time not later than the start means the next day")
    parser.add_argument("--client", required=True, help="client_id for the open shift")
    parser.add_argument("--team", help="only consider caregivers from this team")
    parser.add_argument("--weekly-cap", type=float, default=40.0,
                        help="weekly hours cap used for hours remaining (default: 40)")
    parser.add_argument("--min-rest", type=float, default=11.0,
                        help="minimum rest in hours between shifts (default: 11)")
    parser.add_argument("--top", type=int, default=0,
                        help="show only the best N candidates (default: all)")
    common.add_output_args(parser, formats=("text", "csv", "json"), default="text")
    args = parser.parse_args(argv)

    day = common.parse_date(args.date, "--date")
    open_start = datetime.combine(day, common.parse_time(args.start, "--start"))
    open_end = datetime.combine(day, common.parse_time(args.end, "--end"))
    if open_end <= open_start:
        open_end += timedelta(days=1)
    if args.weekly_cap <= 0 or args.min_rest < 0 or args.top < 0:
        raise common.InputError("--weekly-cap must be positive; --min-rest and --top not negative")
    staff = common.load_staff(args.staff)
    if args.team and args.team not in {p["team"] for p in staff}:
        raise common.InputError(f"--team '{args.team}' does not appear in {args.staff}")
    rows, summary = compute(staff, common.load_shifts(args.shifts), common.load_visits(args.visits),
                            open_start, open_end, args.client, args.team,
                            args.weekly_cap, args.min_rest)
    if args.top:
        rows = rows[:args.top]
    if args.format == "text":
        common.write_text(render_text(rows, summary), args.output)
    else:
        common.emit(rows, summary, args.format, args.output, COLUMNS)


if __name__ == "__main__":
    common.run(main)
