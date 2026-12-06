"""Burnout pulse survey scorer: subscale means per team, with threshold flags.

What it does
------------
Scores an anonymous Likert pulse survey against a questionnaire definition and
reports, for each team, the mean of every subscale and which subscales are at
or above a threshold.

The questionnaire shipped in sample_data/questionnaire.json is ILLUSTRATIVE
ONLY. It is not a validated psychometric instrument and its results are not a
measurement of clinical burnout. Replace it with an instrument your
organization is entitled to use.

Rules
-----
* Reverse-worded items are recoded as (scale min + scale max - answer), so a
  higher score always means more strain.
* A respondent's subscale score is the mean of their answered items in that
  subscale; blank answers are skipped.
* A team's subscale score is the mean of its respondents' subscale scores.
* A subscale is flagged when the team mean is >= --threshold (default 3.5).
* Teams with fewer than --min-respondents responses (default 3) are reported
  as "suppressed" with no scores, to protect anonymity.

Inputs
------
questionnaire JSON : {"scale": {"min": 1, "max": 5},
                      "items": [{"id": "q1", "text": "...", "subscale": "...",
                                 "reverse": false}, ...]}
responses CSV      : response_id, team, and one column per item id
"""

import argparse
import json
import statistics
from collections import defaultdict

import common


def load_questionnaire(path):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            definition = json.load(handle)
    except OSError as exc:
        raise common.InputError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise common.InputError(f"{path}: not valid JSON ({exc})")
    try:
        low, high = float(definition["scale"]["min"]), float(definition["scale"]["max"])
        items = [{"id": str(i["id"]), "subscale": str(i["subscale"]),
                  "reverse": bool(i.get("reverse", False))} for i in definition["items"]]
    except (KeyError, TypeError, ValueError):
        raise common.InputError(
            f"{path}: expected 'scale' with min/max and 'items' with id and subscale")
    if not items or low >= high or len({i["id"] for i in items}) != len(items):
        raise common.InputError(f"{path}: needs unique item ids and a scale with min < max")
    return {"min": low, "max": high, "items": items}


def compute(questionnaire, responses, threshold=3.5, min_respondents=3):
    low, high = questionnaire["min"], questionnaire["max"]
    subscales = sorted({i["subscale"] for i in questionnaire["items"]})
    team_scores = defaultdict(lambda: defaultdict(list))
    respondents = defaultdict(int)
    for number, row in enumerate(responses, start=2):
        team = row["team"] or "UNASSIGNED"
        respondents[team] += 1
        answers = defaultdict(list)
        for item in questionnaire["items"]:
            raw = row[item["id"]]
            if raw == "":
                continue
            value = common.parse_number(raw, f"responses line {number}, item {item['id']}")
            if not low <= value <= high:
                raise common.InputError(f"responses line {number}, item {item['id']}: "
                                        f"answer {raw} is outside the scale {low:g}-{high:g}")
            answers[item["subscale"]].append(low + high - value if item["reverse"] else value)
        for subscale, values in answers.items():
            team_scores[team][subscale].append(statistics.mean(values))

    rows = []
    for team in sorted(respondents):
        row = {"team": team, "respondents": respondents[team]}
        if respondents[team] < min_respondents:
            row.update({s: None for s in subscales})
            row.update({"overall_mean": None, "flagged_subscales": "", "flag": "suppressed"})
        else:
            means = {s: statistics.mean(team_scores[team][s])
                     for s in subscales if team_scores[team][s]}
            flagged = [s for s in subscales if means.get(s, low) >= threshold]
            row.update({s: common.rnd(means.get(s)) for s in subscales})
            row.update({
                "overall_mean": common.rnd(statistics.mean(means.values())) if means else None,
                "flagged_subscales": "; ".join(flagged),
                "flag": "above_threshold" if flagged else "",
            })
        rows.append(row)
    summary = {
        "note": "Screening summary of a pulse survey; not a validated instrument.",
        "scale": [low, high], "threshold": threshold, "min_respondents": min_respondents,
        "subscales": subscales, "responses": sum(respondents.values()),
        "flagged_teams": [r["team"] for r in rows if r["flag"] == "above_threshold"],
        "suppressed_teams": [r["team"] for r in rows if r["flag"] == "suppressed"],
    }
    return rows, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Score a Likert pulse survey into team subscale means and flag teams "
                    "at or above a threshold.")
    parser.add_argument("--questionnaire", required=True, help="questionnaire definition (JSON)")
    parser.add_argument("--responses", required=True, help="survey responses CSV file")
    parser.add_argument("--threshold", type=float, default=3.5,
                        help="flag a subscale when the team mean is at or above this (default: 3.5)")
    parser.add_argument("--min-respondents", type=int, default=3,
                        help="suppress teams with fewer responses than this (default: 3)")
    common.add_output_args(parser)
    args = parser.parse_args(argv)
    questionnaire = load_questionnaire(args.questionnaire)
    item_ids = [i["id"] for i in questionnaire["items"]]
    responses = common.read_csv(args.responses, ["team"] + item_ids)
    rows, summary = compute(questionnaire, responses, args.threshold, args.min_respondents)
    columns = ["team", "respondents"] + summary["subscales"] + \
              ["overall_mean", "flagged_subscales", "flag"]
    common.emit(rows, summary, args.format, args.output, columns)


if __name__ == "__main__":
    common.run(main)
