# healthcare-workforce-analytics

Transparent, rule-based and statistical workforce analytics for healthcare and
home care organizations. Ten small command-line tools turn ordinary scheduling
exports (shifts, visits, a staff roster, a pulse survey) into indicators of
staffing efficiency, workload balance, and early signs of burnout and turnover
risk.

The tools are meant as decision support for managers and schedulers. Every
score is a documented formula or a yes/no rule that can be checked by hand;
there is no fitted or trained model anywhere in the project.

Author: Jahanara Akther

## The tools

| Tool | What it does |
| --- | --- |
| `tools/staffing_efficiency.py` | Productive hours versus paid hours (utilization) and visits per caregiver day, by team, staff member, week or month. |
| `tools/workload_balance.py` | Distribution of weekly hours across staff: Gini coefficient and max/median ratio, per team and overall. |
| `tools/burnout_risk.py` | Schedule-based burnout indicators (consecutive days, weeks over 48 hours, short rest, overtime share) and an additive 0-100 score with documented weights. |
| `tools/burnout_survey.py` | Scores a Likert pulse survey into subscale means per team and flags teams above a threshold. |
| `tools/absenteeism.py` | Absence rate and call-out rate by team and month. |
| `tools/turnover_risk.py` | Rule-based turnover-risk flags from tenure, schedule instability, recent call-outs and hours volatility. |
| `tools/schedule_stability.py` | Week-to-week change in assigned hours and in the set of clients per caregiver. |
| `tools/continuity_of_care.py` | Continuity of care index: share of a client's visits delivered by their most frequent caregiver. |
| `tools/shift_recommender.py` | Ranks available caregivers for an open shift by rest time, weekly hours remaining and prior visits to the client, and prints the reasons. |
| `tools/workforce_report.py` | Combines the indicators into one Markdown or JSON summary report. |

`tools/common.py` is a shared helper module (CSV loading, validation, output).

## Requirements

Python 3.9 or later. Standard library only; there is nothing to install.

## Quick start

Run the commands from the repository root.

```
python generate_sample_data.py

python tools/staffing_efficiency.py --shifts sample_data/shifts.csv
python tools/workload_balance.py --shifts sample_data/shifts.csv
python tools/burnout_risk.py --shifts sample_data/shifts.csv
python tools/burnout_survey.py --questionnaire sample_data/questionnaire.json --responses sample_data/survey_responses.csv
python tools/absenteeism.py --shifts sample_data/shifts.csv
python tools/turnover_risk.py --staff sample_data/staff.csv --shifts sample_data/shifts.csv
python tools/schedule_stability.py --shifts sample_data/shifts.csv --visits sample_data/visits.csv
python tools/continuity_of_care.py --visits sample_data/visits.csv
python tools/shift_recommender.py --staff sample_data/staff.csv --shifts sample_data/shifts.csv --visits sample_data/visits.csv --date 2026-02-14 --start 09:00 --end 15:00 --client C003 --team North
python tools/workforce_report.py --staff sample_data/staff.csv --shifts sample_data/shifts.csv --visits sample_data/visits.csv --responses sample_data/survey_responses.csv --questionnaire sample_data/questionnaire.json --output report.md
```

Common options:

- `--help` describes every argument and its default threshold.
- `--format` selects `csv` (default) or `json`. The recommender also has
  `text` (default) and the report uses `markdown` (default) or `json`.
- `--output FILE` writes to a file instead of standard output.
- JSON output has two keys: `summary` (parameters, totals, flagged items) and
  `rows` (the same records as the CSV).
- Invalid input (missing file, missing column, bad date or number) prints a
  message starting with `error:` to standard error and exits with status 2.

Run the tests:

```
python -m unittest discover -s tests
```

## Input file formats

All files are UTF-8 CSV with a header row. Dates are `YYYY-MM-DD`, times are
24-hour `HH:MM`. Weeks run Monday to Sunday. Extra columns are ignored.

**shifts CSV** - one row per scheduled shift.

| Column | Meaning |
| --- | --- |
| `shift_id` | Identifier of the shift |
| `staff_id` | Caregiver identifier |
| `team` | Team or branch |
| `date` | Date the shift starts |
| `start_time`, `end_time` | Start and end; an end not later than the start means the next day |
| `scheduled_hours` | Hours assigned on the schedule |
| `paid_hours` | Hours actually paid (0 if not worked) |
| `productive_hours` | Paid hours spent in direct care (visit time) |
| `visits` | Number of visits delivered in the shift |
| `status` | `worked`, `call_out` (cancelled by the caregiver at short notice), `absent` (other absence) or `scheduled` (future shift) |

**staff CSV** - `staff_id`, `team`, `role`, `hire_date`, `contracted_weekly_hours`.

**visits CSV** - `visit_id`, `date`, `staff_id`, `client_id`, `visit_hours`.

**survey responses CSV** - `response_id`, `team`, and one column per
questionnaire item (`q1`, `q2`, ...). Responses carry no staff identifier.
Blank answers are allowed.

**questionnaire JSON** - a scale and a list of items:

```json
{
  "scale": {"min": 1, "max": 5},
  "items": [
    {"id": "q1", "text": "...", "subscale": "exhaustion", "reverse": false}
  ]
}
```

The questionnaire in `sample_data/questionnaire.json` is illustrative only. It
was written for the sample data, is not a validated instrument, and should be
replaced by an instrument your organization is entitled to use.

## How each score is computed

All thresholds below are defaults and can be changed on the command line.

**Staffing efficiency.** Worked shifts only.
`utilization = productive_hours / paid_hours`.
`visits_per_caregiver_day = visits / distinct (staff, date) pairs`.
Flag `low_utilization` below 0.75.

**Workload balance.** Paid hours are summed per staff member per week; a
person with no worked shift in a week counts as 0. For each team and for all
staff, per week and for the whole period (mean weekly hours per person):
Gini coefficient `G = sum((2i - n - 1) * x_i) / (n * sum(x))` over hours sorted
ascending (0 means equal hours), and `max / median`. Flag `imbalanced` when
`G >= 0.20` or `max / median >= 1.50`.

**Burnout risk indicators.** Four components of 25 points each, summed to a
0-100 score:

| Component | Measure | Points |
| --- | --- | --- |
| Consecutive days | Longest run of days with a worked shift | `25 * min(1, (days - 5) / 5)`, 0 below 6 days |
| Long weeks | Weeks with more than 48 paid hours | `25 * weeks over / weeks worked` |
| Short rest | Gaps of under 11 hours between consecutive shifts | `25 * min(1, (short gaps / all gaps) / 0.25)` |
| Overtime | Paid hours above 40 per week, as a share of all paid hours | `25 * min(1, share / 0.20)` |

Level is `high` at 50 or more, `moderate` at 25 or more, otherwise `low`. The
four weights are equal by choice; they were not estimated from outcome data.

**Burnout survey.** Reverse-worded items are recoded as `min + max - answer` so
that higher always means more strain. A respondent's subscale score is the
mean of their answered items; a team's subscale score is the mean over its
respondents. A subscale is flagged when the team mean is `>= 3.5`. Teams with
fewer than 3 responses are suppressed.

**Absenteeism.** Shifts due are those with status `worked`, `call_out` or
`absent`. `absence_rate = (call_outs + other absences) / shifts due`,
`call_out_rate = call_outs / shifts due`, `hours_lost` = scheduled hours of
shifts not worked. Flag `high_absence` at an absence rate of 0.10 or more.

**Turnover-risk flags.** Four independent rules:

| Flag | Rule |
| --- | --- |
| `short_tenure` | Fewer than 180 days since `hire_date` |
| `schedule_instability` | 30 percent or more of worked shifts start 2 hours or more away from the person's median start time |
| `recent_call_outs` | 2 or more call-outs in the last 28 days |
| `hours_volatility` | Coefficient of variation of weekly paid hours is 0.25 or more (needs 3 weeks) |

Level is `none` for 0 flags, `watch` for 1, `elevated` for 2 or more. The
reference date defaults to the latest date in the shifts file.

**Schedule stability.** Assigned hours per week are the sum of
`scheduled_hours`. Between consecutive weeks: absolute change in assigned
hours, and client turnover `1 - |A and B| / |A or B|` for the sets of clients
visited. Flag `unstable` when the mean hours change is 6.0 or more, or mean
client turnover is 0.60 or more.

**Continuity of care.** `continuity_index = visits by the most frequent
caregiver / all visits to the client`. Flag `low_continuity` below 0.50 for
clients with at least 3 visits.

**Shift recommender.** Caregivers with an overlapping shift are excluded and
listed. For the rest, score = rest + hours + continuity (maximum 100):

- Rest (0-40): the shorter gap to a neighbouring shift. Under 11 hours gives 0;
  otherwise `20 + 20 * min(1, (rest - 11) / 13)`; no neighbouring shift gives 40.
- Weekly hours (0-35): `remaining = 40 - hours already this week - shift
  length`. Negative gives 0; otherwise `15 + 20 * min(1, remaining / 16)`.
- Continuity (0-25): `25 * min(1, prior visits to the client / 5)`.

**Workforce report.** Runs the calculations above with default thresholds and
lists the flagged teams, staff and clients. It adds no scoring of its own.

## Example output

Output of the recommender command from the quick start, run on the included
synthetic data:

```
Open shift: 2026-02-14 09:00 to 2026-02-14 15:00 (6 h), client C003, team North
Scoring: rest 0-40, weekly hours 0-35, continuity 0-25 (cap 40 h/week, minimum rest 11 h)

1. S003 (North)  score 70.2  [rest 27.7 + hours 17.5 + continuity 25.0]
     - rest: 16.0 h to the nearest shift
     - hours: 32.0 h already this week, 2.0 h would remain under the 40 h cap
     - continuity: 13 prior visit(s) to C003
2. S004 (North)  score 55.2  [rest 27.7 + hours 27.5 + continuity 0.0]
     - rest: 16.0 h to the nearest shift
     - hours: 24.0 h already this week, 10.0 h would remain under the 40 h cap
     - continuity: no prior visits to C003
3. S002 (North)  score 49.2  [rest 29.2 + hours 0.0 + continuity 20.0]
     - rest: 17.0 h to the nearest shift
     - hours: 41.5 h already this week, this shift would exceed the 40 h cap by 7.5 h
     - continuity: 4 prior visit(s) to C003

Not available:
  S001 (North): already on shift SH0025 (2026-02-14 07:00-16:00)
```

Output of `python tools/staffing_efficiency.py --shifts sample_data/shifts.csv`:

```
group,caregivers,caregiver_days,paid_hours,productive_hours,utilization,visits,visits_per_caregiver_day,flag
East,4,64,518.0,447.0,0.863,103,1.61,
North,4,69,589.0,499.0,0.847,127,1.84,
South,4,61,532.0,374.75,0.704,114,1.87,low_utilization
```

These numbers describe the synthetic sample only.

## Limitations

- The scores are screening indicators for managers. They are not diagnoses of
  burnout or of any health condition, and they are not validated predictive
  models. No study has tested whether these scores predict burnout or
  turnover.
- They should not be the sole basis for employment decisions such as hiring,
  discipline, scheduling penalties or termination. A flag is a prompt for a
  conversation and a closer look at the schedule.
- Thresholds and weights are documented defaults chosen for readability. They
  are not calibrated to any organization and should be reviewed against local
  policy, contracts and applicable working-time rules before use.
- Schedule data shows only what was recorded. It does not capture travel time
  unless it is in the paid hours, second jobs, caring duties, or the content
  of the work.
- Workload balance compares raw hours, so a team that mixes full-time and
  part-time contracts shows some imbalance by design.
- Small teams and short periods give unstable rates; a single call-out can
  move a team's monthly rate noticeably.
- The shift recommender considers three factors only. It does not check
  qualifications, client preferences, travel distance or legal limits.
- The sample questionnaire is illustrative and is not a validated instrument.

## Data and privacy

All data in `sample_data/` is synthetic. It is produced by
`generate_sample_data.py` from a fixed random seed and contains no patient,
client or employee information; the identifiers (`S001`, `C001`, ...) do not
refer to real people or organizations.

If you run the tools on real data, treat the inputs and outputs as
confidential personnel and care records, keep identifiers pseudonymous where
possible, and follow your organization's privacy and data protection
requirements. The survey scorer suppresses teams with few responses, but small
groups can still be identifiable.

## Project layout

```
README.md
LICENSE
generate_sample_data.py
tools/         ten tool scripts and common.py
sample_data/   staff.csv, shifts.csv, visits.csv, survey_responses.csv, questionnaire.json
tests/         test_tools.py
```

## Related research

- Akther, J. "AI-enabled workforce management: Its impact on employee burnout,
  staffing efficiency, and organizational performance in healthcare," Review of
  Applied Science and Technology, 2025.
- Akther, J. "Impact of artificial intelligence on operational efficiency and
  cost reduction in U.S. healthcare organizations," American Journal of
  Interdisciplinary Studies, 2026.

## License

MIT License. Copyright (c) 2026 Jahanara Akther. See `LICENSE`.
