"""Workforce summary report: combines the indicators into one Markdown or JSON document.

What it does
------------
Runs the calculations of the other tools in this folder with their default
thresholds and assembles the results into a single report for a manager:
headline indicators, then one section per indicator listing the teams, staff
or clients that were flagged.

Sections and their source
-------------------------
* Staffing efficiency (staffing_efficiency.py, by team)
* Workload balance (workload_balance.py, whole period)
* Burnout risk indicators (burnout_risk.py)
* Burnout pulse survey (burnout_survey.py; only with --responses and
  --questionnaire)
* Absenteeism and call-outs (absenteeism.py)
* Turnover-risk flags (turnover_risk.py)
* Schedule stability (schedule_stability.py)
* Continuity of care (continuity_of_care.py)

The scoring rules are those documented in each tool; this script adds none of
its own. The shift recommender is not included because it answers a question
about one specific open shift.

Inputs
------
staff CSV, shifts CSV, visits CSV (required); survey responses CSV and
questionnaire JSON (optional, given together). Column lists are in common.py.
"""

import argparse
import json

import absenteeism
import burnout_risk
import burnout_survey
import common
import continuity_of_care
import schedule_stability
import staffing_efficiency
import turnover_risk
import workload_balance

DISCLAIMER = ("These figures are rule-based screening indicators intended to support a "
              "manager's judgement. They are not diagnoses or validated predictions and "
              "should not be the sole basis for any employment decision.")


def build(staff, shifts, visits, survey=None, as_of=None):
    """Return the report as a dict of sections, each with 'summary' and 'rows'."""
    sections = {}
    for name, (rows, summary) in [
        ("staffing_efficiency", staffing_efficiency.compute(shifts, "team")),
        ("workload_balance", workload_balance.compute(shifts)),
        ("burnout_risk", burnout_risk.compute(shifts)),
        ("absenteeism", absenteeism.compute(shifts)),
        ("turnover_risk", turnover_risk.compute(staff, shifts, as_of)),
        ("schedule_stability", schedule_stability.compute(shifts, visits)),
        ("continuity_of_care", continuity_of_care.compute(visits)),
    ]:
        sections[name] = {"summary": summary, "rows": rows}
    if survey:
        rows, summary = burnout_survey.compute(*survey)
        sections["burnout_survey"] = {"summary": summary, "rows": rows}
    dates = [s["date"] for s in shifts]
    return {
        "title": "Workforce summary report",
        "period": {"from": min(dates).isoformat(), "to": max(dates).isoformat()},
        "staff_in_roster": len(staff),
        "disclaimer": DISCLAIMER,
        "sections": sections,
    }


def _pct(value):
    return "n/a" if value is None else f"{value:.1%}"


def _listing(items):
    return ", ".join(items) if items else "none"


def render_markdown(report):
    s = report["sections"]
    eff, wb = s["staffing_efficiency"]["summary"], s["workload_balance"]["summary"]
    br, ab = s["burnout_risk"]["summary"], s["absenteeism"]["summary"]
    tr, ss = s["turnover_risk"]["summary"], s["schedule_stability"]["summary"]
    cc = s["continuity_of_care"]["summary"]
    all_staff = next(r for r in wb["whole_period"] if r["team"] == "ALL")

    headline = [
        ("Utilization (productive / paid hours)", _pct(eff["overall"]["utilization"])),
        ("Visits per caregiver day", eff["overall"]["visits_per_caregiver_day"]),
        ("Gini coefficient of mean weekly hours, all staff", all_staff["gini"]),
        ("Max / median weekly hours, all staff", all_staff["max_median_ratio"]),
        ("Staff at high burnout risk score", f"{br['counts']['high']} of {br['staff_scored']}"),
        ("Absence rate", _pct(ab["overall"]["absence_rate"])),
        ("Call-out rate", _pct(ab["overall"]["call_out_rate"])),
        ("Staff with elevated turnover-risk flags",
         f"{tr['counts']['elevated']} of {tr['staff_assessed']}"),
        ("Caregivers with unstable schedules", f"{len(ss['unstable_staff'])} of {ss['caregivers']}"),
        ("Mean continuity of care index", cc["mean_continuity_index"]),
    ]
    out = [f"# {report['title']}", "",
           f"Period: {report['period']['from']} to {report['period']['to']}. "
           f"Staff in roster: {report['staff_in_roster']}.", "",
           f"> {report['disclaimer']}", "",
           "## Headline indicators", "",
           common.md_table([{"Indicator": k, "Value": v} for k, v in headline],
                           ["Indicator", "Value"]), ""]

    def section(title, note, rows, columns):
        out.extend([f"## {title}", "", note, ""])
        if rows:
            out.extend([common.md_table(rows, columns), ""])

    section("Staffing efficiency",
            f"Teams below {eff['min_utilization']:.0%} utilization: "
            f"{_listing(eff['flagged_groups'])}.",
            s["staffing_efficiency"]["rows"],
            ["group", "paid_hours", "productive_hours", "utilization",
             "visits_per_caregiver_day", "flag"])
    section("Workload balance",
            f"Teams flagged as imbalanced over the whole period: "
            f"{_listing(wb['flagged_teams_whole_period'])}.",
            wb["whole_period"],
            ["team", "staff_count", "mean_hours", "median_hours", "max_hours", "gini",
             "max_median_ratio", "flag"])
    section("Burnout risk indicators",
            f"High: {br['counts']['high']}, moderate: {br['counts']['moderate']}, "
            f"low: {br['counts']['low']}. Staff at moderate or high level are listed.",
            [r for r in s["burnout_risk"]["rows"] if r["risk_level"] != "low"],
            ["staff_id", "team", "risk_score", "risk_level", "reasons"])
    if "burnout_survey" in s:
        survey = s["burnout_survey"]["summary"]
        section("Burnout pulse survey",
                f"{survey['responses']} responses. Teams with a subscale mean at or above "
                f"{survey['threshold']:g}: {_listing(survey['flagged_teams'])}. "
                f"{survey['note']}",
                s["burnout_survey"]["rows"],
                ["team", "respondents"] + survey["subscales"] + ["flagged_subscales"])
    section("Absenteeism and call-outs",
            f"Team-months at or above a {ab['flag_rate']:.0%} absence rate: "
            f"{_listing([f['team'] + ' ' + f['month'] for f in ab['flagged']])}.",
            s["absenteeism"]["rows"],
            ["month", "team", "shifts_due", "call_outs", "other_absences", "absence_rate",
             "call_out_rate", "flag"])
    section("Turnover-risk flags",
            f"As of {tr['as_of']}. Elevated: {tr['counts']['elevated']}, "
            f"watch: {tr['counts']['watch']}, none: {tr['counts']['none']}. "
            f"Staff with at least one flag are listed.",
            [r for r in s["turnover_risk"]["rows"] if r["flag_count"]],
            ["staff_id", "team", "tenure_days", "level", "flags"])
    section("Schedule stability",
            f"Mean week-to-week change in assigned hours: {ss['mean_abs_hours_change']} h. "
            f"Mean client turnover: {ss['mean_client_turnover']}. "
            f"Caregivers flagged as unstable are listed.",
            [r for r in s["schedule_stability"]["rows"] if r["flag"] == "unstable"],
            ["staff_id", "team", "mean_assigned_hours", "mean_abs_hours_change",
             "mean_client_turnover"])
    section("Continuity of care",
            f"{cc['clients']} clients, {cc['visits']} visits. Clients with an index below "
            f"{cc['threshold']:g} are listed.",
            [r for r in s["continuity_of_care"]["rows"] if r["flag"] == "low_continuity"],
            ["client_id", "visits", "distinct_caregivers", "top_caregiver", "continuity_index"])
    return "\n".join(out).rstrip() + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Combine the workforce indicators into one Markdown or JSON report.")
    parser.add_argument("--staff", required=True, help="staff CSV file")
    parser.add_argument("--shifts", required=True, help="shifts CSV file")
    parser.add_argument("--visits", required=True, help="visits CSV file")
    parser.add_argument("--responses", help="survey responses CSV file (optional)")
    parser.add_argument("--questionnaire", help="questionnaire JSON (required with --responses)")
    parser.add_argument("--as-of", metavar="YYYY-MM-DD",
                        help="reference date for tenure and recent call-outs "
                             "(default: latest date in the shifts file)")
    common.add_output_args(parser, formats=("markdown", "json"), default="markdown")
    args = parser.parse_args(argv)
    if bool(args.responses) != bool(args.questionnaire):
        raise common.InputError("--responses and --questionnaire must be given together")
    survey = None
    if args.responses:
        questionnaire = burnout_survey.load_questionnaire(args.questionnaire)
        responses = common.read_csv(args.responses,
                                    ["team"] + [i["id"] for i in questionnaire["items"]])
        survey = (questionnaire, responses)
    as_of = common.parse_date(args.as_of, "--as-of") if args.as_of else None
    report = build(common.load_staff(args.staff), common.load_shifts(args.shifts),
                   common.load_visits(args.visits), survey, as_of)
    if args.format == "json":
        common.write_text(json.dumps(report, indent=2) + "\n", args.output)
    else:
        common.write_text(render_markdown(report), args.output)


if __name__ == "__main__":
    common.run(main)
