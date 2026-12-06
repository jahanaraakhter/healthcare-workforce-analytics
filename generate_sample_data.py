"""Generate the synthetic sample data used by the tools and the tests.

Everything written by this script is made up by a seeded random number
generator. No row describes a real employee, client or organization. Running
the script again reproduces exactly the same files.

Files written to sample_data/ (or --output-dir):
  staff.csv, shifts.csv, visits.csv, survey_responses.csv, questionnaire.json

The roster is deliberately seeded with a few contrasting patterns (two
caregivers with long weeks and short rest, two recent hires with irregular
schedules, one team with more call-outs and higher survey scores) so that
every tool has something to report.
"""

import argparse
import csv
import json
import os
import random
from datetime import date, timedelta

SEED = 20260119
START = date(2026, 1, 19)  # a Monday
WEEKS = 4

# staff_id, team, role, hire_date, contracted_weekly_hours, schedule profile
STAFF = [
    ("S001", "North", "Home Health Aide", "2021-03-15", 40, "overloaded"),
    ("S002", "North", "Certified Nursing Assistant", "2019-08-01", 40, "regular"),
    ("S003", "North", "Home Health Aide", "2023-05-22", 32, "regular4"),
    ("S004", "North", "Licensed Practical Nurse", "2022-11-07", 24, "parttime"),
    ("S005", "South", "Home Health Aide", "2020-02-10", 40, "overloaded"),
    ("S006", "South", "Home Health Aide", "2025-11-03", 40, "unstable"),
    ("S007", "South", "Certified Nursing Assistant", "2024-06-17", 40, "regular"),
    ("S008", "South", "Licensed Practical Nurse", "2025-12-01", 32, "unstable"),
    ("S009", "East", "Home Health Aide", "2018-04-09", 40, "regular"),
    ("S010", "East", "Certified Nursing Assistant", "2025-10-20", 32, "regular4"),
    ("S011", "East", "Home Health Aide", "2022-01-31", 40, "regular"),
    ("S012", "East", "Licensed Practical Nurse", "2023-09-11", 24, "parttime"),
]
TEAM_CLIENTS = {
    "North": ["C001", "C002", "C003", "C004", "C005"],
    "South": ["C006", "C007", "C008", "C009", "C010"],
    "East": ["C011", "C012", "C013", "C014", "C015"],
}
# Probability that a visit goes to one of the caregiver's own regular clients.
OWN_CLIENT_PROBABILITY = {"North": 0.85, "South": 0.40, "East": 0.85}
# Share of paid time spent in direct care (low, high) by team.
PRODUCTIVE_RANGE = {"North": (0.78, 0.92), "South": (0.62, 0.78), "East": (0.78, 0.92)}
# (staff_id, week index, n-th shift of that week) -> status that is forced.
FORCED_STATUS = {
    ("S006", 2, 1): "call_out", ("S006", 3, 0): "call_out",
    ("S007", 1, 1): "call_out", ("S008", 1, 0): "absent", ("S008", 3, 0): "call_out",
    ("S003", 2, 2): "absent",
}

QUESTIONNAIRE = {
    "title": "Illustrative workload and strain pulse survey",
    "note": ("ILLUSTRATIVE ONLY. These items were written for this sample data set. They are "
             "not a validated psychometric instrument and must not be used to assess "
             "individuals or to diagnose burnout."),
    "scale": {"min": 1, "max": 5,
              "labels": {"1": "Strongly disagree", "2": "Disagree", "3": "Neither",
                         "4": "Agree", "5": "Strongly agree"}},
    "items": [
        {"id": "q1", "subscale": "exhaustion", "reverse": False,
         "text": "At the end of a shift I feel physically worn out."},
        {"id": "q2", "subscale": "exhaustion", "reverse": False,
         "text": "I feel tired before my working day even starts."},
        {"id": "q3", "subscale": "exhaustion", "reverse": False,
         "text": "I need more time than I used to in order to recover after work."},
        {"id": "q4", "subscale": "disengagement", "reverse": False,
         "text": "I find it harder to stay interested in my work than I used to."},
        {"id": "q5", "subscale": "disengagement", "reverse": False,
         "text": "I go through my visits mechanically, without much thought."},
        {"id": "q6", "subscale": "disengagement", "reverse": False,
         "text": "I have been thinking about leaving this job."},
        {"id": "q7", "subscale": "workload_pressure", "reverse": False,
         "text": "My schedule does not leave enough time between visits."},
        {"id": "q8", "subscale": "workload_pressure", "reverse": False,
         "text": "I am regularly asked to pick up extra shifts at short notice."},
        {"id": "q9", "subscale": "workload_pressure", "reverse": False,
         "text": "I have more clients than I can care for properly."},
        {"id": "q10", "subscale": "lack_of_support", "reverse": True,
         "text": "My supervisor listens when I raise a scheduling concern."},
        {"id": "q11", "subscale": "lack_of_support", "reverse": True,
         "text": "I can get help quickly when a visit becomes difficult."},
        {"id": "q12", "subscale": "lack_of_support", "reverse": True,
         "text": "My schedule is shared early enough for me to plan my week."},
    ],
}
# Mean strain level per team and subscale used to draw the survey answers.
SURVEY_LEVELS = {
    "North": {"exhaustion": 2.7, "disengagement": 2.2, "workload_pressure": 2.9,
              "lack_of_support": 2.2},
    "South": {"exhaustion": 4.0, "disengagement": 3.2, "workload_pressure": 4.2,
              "lack_of_support": 3.3},
    "East": {"exhaustion": 2.3, "disengagement": 2.0, "workload_pressure": 2.5,
             "lack_of_support": 2.1},
}
RESPONSES_PER_TEAM = 4


def plan_week(rng, profile, week):
    """Return a list of (weekday offset, start hour, scheduled hours, paid hours)."""
    if profile == "regular":
        return [(d, 8.0, 8.0, 8.0 + rng.choice([0, 0, 0, 0.5])) for d in range(5)]
    if profile == "regular4":
        return [(d, 9.0, 8.0, 8.0) for d in (0, 1, 3, 4)]
    if profile == "parttime":
        return [(d, 9.0, 8.0, 8.0) for d in (0, 2, 4)]
    if profile == "overloaded":
        days = list(range(7)) if week == 1 else list(range(6))
        return [(d, 13.0 if d in (1, 4) else 7.0, 8.0, rng.choice([9.0, 9.5, 10.0]))
                for d in days]
    days = sorted(rng.sample(range(6), rng.choice([2, 3, 4, 5])))
    plan = []
    for d in days:
        hours = rng.choice([6.0, 8.0, 10.0])
        plan.append((d, rng.choice([6.0, 9.0, 13.0, 15.0]), hours, hours))
    return plan


def clock(hours):
    total = int(round(hours * 60)) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def build(seed=SEED):
    rng = random.Random(seed)
    own_clients = {}
    for team, clients in TEAM_CLIENTS.items():
        members = [s[0] for s in STAFF if s[1] == team]
        for index, client in enumerate(clients):
            own_clients.setdefault(members[index % len(members)], []).append(client)

    shifts, visits = [], []
    for staff_id, team, _role, _hire, _contracted, profile in STAFF:
        for week in range(WEEKS):
            monday = START + timedelta(weeks=week)
            for ordinal, (offset, start, scheduled, paid) in enumerate(
                    plan_week(rng, profile, week)):
                day = monday + timedelta(days=offset)
                draw = rng.random()
                status = FORCED_STATUS.get((staff_id, week, ordinal))
                if status is None:
                    status = "worked"
                    if profile != "overloaded":
                        status = "call_out" if draw < 0.02 else "absent" if draw < 0.04 else "worked"
                row = {"shift_id": f"SH{len(shifts) + 1:04d}", "staff_id": staff_id, "team": team,
                       "date": day.isoformat(), "start_time": clock(start)}
                if status != "worked":
                    row.update({"end_time": clock(start + scheduled),
                                "scheduled_hours": f"{scheduled:.2f}", "paid_hours": "0.00",
                                "productive_hours": "0.00", "visits": 0, "status": status})
                    shifts.append(row)
                    continue

                low, high = PRODUCTIVE_RANGE[team]
                productive = round(paid * rng.uniform(low, high) * 4) / 4
                count = rng.choice([2, 3]) if profile == "overloaded" else rng.choice([1, 2])
                chosen = []
                for _ in range(count):
                    own = [c for c in own_clients.get(staff_id, []) if c not in chosen]
                    others = [c for c in TEAM_CLIENTS[team] if c not in chosen]
                    use_own = own and rng.random() < OWN_CLIENT_PROBABILITY[team]
                    chosen.append(rng.choice(own if use_own else others))
                share = int(productive / count * 4) / 4
                for index, client in enumerate(chosen):
                    hours = share if index < count - 1 else productive - share * (count - 1)
                    visits.append({"visit_id": f"V{len(visits) + 1:04d}", "date": day.isoformat(),
                                   "staff_id": staff_id, "client_id": client,
                                   "visit_hours": f"{hours:.2f}"})
                row.update({"end_time": clock(start + paid),
                            "scheduled_hours": f"{scheduled:.2f}", "paid_hours": f"{paid:.2f}",
                            "productive_hours": f"{productive:.2f}", "visits": count,
                            "status": "worked"})
                shifts.append(row)

    staff = [{"staff_id": s[0], "team": s[1], "role": s[2], "hire_date": s[3],
              "contracted_weekly_hours": s[4]} for s in STAFF]

    responses = []
    for team, levels in SURVEY_LEVELS.items():
        for _ in range(RESPONSES_PER_TEAM):
            row = {"response_id": f"R{len(responses) + 1:03d}", "team": team}
            for item in QUESTIONNAIRE["items"]:
                strain = max(1, min(5, round(rng.gauss(levels[item["subscale"]], 0.7))))
                row[item["id"]] = 6 - strain if item["reverse"] else strain
            responses.append(row)
    responses[5]["q8"] = ""  # one skipped answer, to show how blanks are handled
    return staff, shifts, visits, responses


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    default_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_data")
    parser = argparse.ArgumentParser(description="Write the synthetic sample data files.")
    parser.add_argument("--output-dir", default=default_dir,
                        help="directory to write to (default: sample_data next to this script)")
    args = parser.parse_args()
    os.makedirs(args.output_dir, exist_ok=True)
    staff, shifts, visits, responses = build()
    for name, rows in [("staff.csv", staff), ("shifts.csv", shifts), ("visits.csv", visits),
                       ("survey_responses.csv", responses)]:
        write_csv(os.path.join(args.output_dir, name), rows)
        print(f"wrote {name}: {len(rows)} rows")
    with open(os.path.join(args.output_dir, "questionnaire.json"), "w", encoding="utf-8",
              newline="\n") as handle:
        json.dump(QUESTIONNAIRE, handle, indent=2)
        handle.write("\n")
    print(f"wrote questionnaire.json: {len(QUESTIONNAIRE['items'])} items")


if __name__ == "__main__":
    main()
