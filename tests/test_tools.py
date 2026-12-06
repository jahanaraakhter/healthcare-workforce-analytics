"""Tests: run every tool on the synthetic sample data and check the output.

Run from the repository root:

    python -m unittest discover -s tests
"""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
DATA = os.path.join(ROOT, "sample_data")
STAFF = os.path.join(DATA, "staff.csv")
SHIFTS = os.path.join(DATA, "shifts.csv")
VISITS = os.path.join(DATA, "visits.csv")
RESPONSES = os.path.join(DATA, "survey_responses.csv")
QUESTIONNAIRE = os.path.join(DATA, "questionnaire.json")

TOOL_NAMES = [
    "staffing_efficiency", "workload_balance", "burnout_risk", "burnout_survey",
    "absenteeism", "turnover_risk", "schedule_stability", "continuity_of_care",
    "shift_recommender", "workforce_report",
]
RECOMMEND = ["--staff", STAFF, "--shifts", SHIFTS, "--visits", VISITS,
             "--date", "2026-02-14", "--start", "09:00", "--end", "15:00", "--client", "C003"]


def run_script(path, *args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, path, *args], capture_output=True, text=True,
                          cwd=ROOT, env=env)


def run_tool(name, *args):
    return run_script(os.path.join(TOOLS, name + ".py"), *args)


class ToolTestCase(unittest.TestCase):
    def run_json(self, name, *args):
        result = run_tool(name, *args, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def run_csv(self, name, *args):
        result = run_tool(name, *args, "--format", "csv")
        self.assertEqual(result.returncode, 0, result.stderr)
        return list(csv.DictReader(io.StringIO(result.stdout)))


class TestSampleData(unittest.TestCase):
    def test_generator_reproduces_shipped_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script(os.path.join(ROOT, "generate_sample_data.py"),
                                "--output-dir", tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            names = sorted(os.listdir(tmp))
            self.assertEqual(names, sorted(os.listdir(DATA)))
            for name in names:
                with open(os.path.join(tmp, name), encoding="utf-8") as new, \
                        open(os.path.join(DATA, name), encoding="utf-8") as shipped:
                    self.assertEqual(new.read(), shipped.read(), name)

    def test_sample_files_are_small(self):
        for path in (STAFF, SHIFTS, VISITS, RESPONSES):
            with open(path, encoding="utf-8") as handle:
                self.assertLess(sum(1 for _ in handle), 500, path)


class TestCommandLine(ToolTestCase):
    def test_exactly_ten_tools(self):
        scripts = sorted(f[:-3] for f in os.listdir(TOOLS)
                         if f.endswith(".py") and f != "common.py")
        self.assertEqual(scripts, sorted(TOOL_NAMES))

    def test_help_for_every_tool(self):
        for name in TOOL_NAMES:
            result = run_tool(name, "--help")
            self.assertEqual(result.returncode, 0, name)
            self.assertIn("usage:", result.stdout)
            self.assertIn("--output", result.stdout)

    def test_missing_file_exits_non_zero(self):
        result = run_tool("staffing_efficiency", "--shifts", os.path.join(DATA, "nope.csv"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("error: cannot read", result.stderr)

    def test_missing_arguments_exit_non_zero(self):
        for name in TOOL_NAMES:
            self.assertNotEqual(run_tool(name).returncode, 0, name)

    def test_bad_content_exits_non_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing_column = os.path.join(tmp, "missing_column.csv")
            with open(missing_column, "w", encoding="utf-8") as handle:
                handle.write("shift_id,staff_id\nSH1,S1\n")
            result = run_tool("burnout_risk", "--shifts", missing_column)
            self.assertEqual(result.returncode, 2)
            self.assertIn("missing required column", result.stderr)

            bad_value = os.path.join(tmp, "bad_value.csv")
            with open(SHIFTS, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
            lines[1] = lines[1].replace("2026-01-19", "19/01/2026")
            with open(bad_value, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
            result = run_tool("absenteeism", "--shifts", bad_value)
            self.assertEqual(result.returncode, 2)
            self.assertIn("invalid date", result.stderr)
            self.assertIn("line 2", result.stderr)

            bad_answer = os.path.join(tmp, "bad_answer.csv")
            with open(RESPONSES, encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            rows[0]["q1"] = "9"
            with open(bad_answer, "w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            result = run_tool("burnout_survey", "--questionnaire", QUESTIONNAIRE,
                              "--responses", bad_answer)
            self.assertEqual(result.returncode, 2)
            self.assertIn("outside the scale", result.stderr)

    def test_output_file_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "out.csv")
            result = run_tool("continuity_of_care", "--visits", VISITS, "--output", target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            with open(target, encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 15)


class TestTools(ToolTestCase):
    def test_staffing_efficiency(self):
        data = self.run_json("staffing_efficiency", "--shifts", SHIFTS)
        self.assertEqual([r["group"] for r in data["rows"]], ["East", "North", "South"])
        for row in data["rows"]:
            self.assertTrue(0 < row["utilization"] <= 1)
            self.assertLessEqual(row["productive_hours"], row["paid_hours"])
            self.assertGreaterEqual(row["visits_per_caregiver_day"], 1)
        self.assertEqual(data["summary"]["flagged_groups"], ["South"])
        overall = data["summary"]["overall"]
        self.assertAlmostEqual(overall["paid_hours"],
                               sum(r["paid_hours"] for r in data["rows"]), places=2)
        by_staff = self.run_csv("staffing_efficiency", "--shifts", SHIFTS, "--by", "staff")
        self.assertEqual(len(by_staff), 12)

    def test_workload_balance(self):
        data = self.run_json("workload_balance", "--shifts", SHIFTS)
        self.assertEqual(len(data["summary"]["weeks"]), 4)
        self.assertEqual(len(data["rows"]), (4 + 1) * 4)
        for row in data["rows"]:
            self.assertTrue(0 <= row["gini"] < 1)
            self.assertLessEqual(row["min_hours"], row["median_hours"])
            self.assertLessEqual(row["median_hours"], row["max_hours"])
        period = {r["team"]: r for r in data["summary"]["whole_period"]}
        self.assertEqual(period["ALL"]["staff_count"], 12)
        self.assertGreater(period["South"]["gini"], period["East"]["gini"])
        self.assertEqual(period["East"]["flag"], "")
        self.assertEqual(period["South"]["flag"], "imbalanced")

    def test_burnout_risk(self):
        data = self.run_json("burnout_risk", "--shifts", SHIFTS)
        rows = {r["staff_id"]: r for r in data["rows"]}
        self.assertEqual(len(rows), 12)
        self.assertEqual(sorted(data["summary"]["high_risk_staff"]), ["S001", "S005"])
        for row in rows.values():
            self.assertTrue(0 <= row["risk_score"] <= 100)
            parts = (row["pts_consecutive"] + row["pts_long_weeks"]
                     + row["pts_short_rest"] + row["pts_overtime"])
            self.assertAlmostEqual(parts, row["risk_score"], delta=0.21)
        self.assertGreaterEqual(rows["S001"]["max_consecutive_days"], 7)
        self.assertGreater(rows["S001"]["weeks_over_limit"], 0)
        self.assertGreater(rows["S001"]["short_rest_count"], 0)
        self.assertEqual(rows["S002"]["risk_level"], "low")
        self.assertEqual(rows["S004"]["reasons"], "")
        scores = [r["risk_score"] for r in data["rows"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        strict = self.run_json("burnout_risk", "--shifts", SHIFTS, "--weekly-limit", "30")
        self.assertGreater(sum(r["weeks_over_limit"] for r in strict["rows"]),
                           sum(r["weeks_over_limit"] for r in data["rows"]))

    def test_burnout_survey(self):
        args = ("--questionnaire", QUESTIONNAIRE, "--responses", RESPONSES)
        data = self.run_json("burnout_survey", *args)
        self.assertEqual(data["summary"]["responses"], 12)
        self.assertEqual(data["summary"]["flagged_teams"], ["South"])
        self.assertEqual(len(data["summary"]["subscales"]), 4)
        south = next(r for r in data["rows"] if r["team"] == "South")
        self.assertIn("exhaustion", south["flagged_subscales"])
        for row in data["rows"]:
            for subscale in data["summary"]["subscales"]:
                self.assertTrue(1 <= row[subscale] <= 5)
        suppressed = self.run_json("burnout_survey", *args, "--min-respondents", "5")
        self.assertEqual(len(suppressed["summary"]["suppressed_teams"]), 3)
        self.assertTrue(all(r["overall_mean"] is None for r in suppressed["rows"]))
        with open(QUESTIONNAIRE, encoding="utf-8") as handle:
            self.assertIn("ILLUSTRATIVE", json.load(handle)["note"])

    def test_absenteeism(self):
        data = self.run_json("absenteeism", "--shifts", SHIFTS)
        self.assertEqual({r["month"] for r in data["rows"]}, {"2026-01", "2026-02"})
        self.assertEqual(len(data["rows"]), 8)
        for row in data["rows"]:
            self.assertEqual(row["shifts_due"],
                             row["worked"] + row["call_outs"] + row["other_absences"])
            self.assertTrue(0 <= row["call_out_rate"] <= row["absence_rate"] <= 1)
        self.assertTrue(data["summary"]["flagged"])
        self.assertTrue(all(f["team"] == "South" for f in data["summary"]["flagged"]))
        with open(SHIFTS, encoding="utf-8") as handle:
            self.assertEqual(data["summary"]["overall"]["shifts_due"],
                             len(list(csv.DictReader(handle))))

    def test_turnover_risk(self):
        data = self.run_json("turnover_risk", "--staff", STAFF, "--shifts", SHIFTS)
        rows = {r["staff_id"]: r for r in data["rows"]}
        self.assertEqual(data["summary"]["as_of"], "2026-02-14")
        self.assertEqual(sorted(data["summary"]["elevated_staff"]), ["S006", "S008"])
        self.assertIn("short_tenure", rows["S006"]["flags"])
        self.assertIn("recent_call_outs", rows["S006"]["flags"])
        self.assertEqual(rows["S010"]["flags"], "short_tenure")
        self.assertEqual(rows["S010"]["level"], "watch")
        self.assertEqual(rows["S009"]["level"], "none")
        for row in rows.values():
            self.assertEqual(row["flag_count"], len([f for f in row["flags"].split("; ") if f]))
        later = self.run_json("turnover_risk", "--staff", STAFF, "--shifts", SHIFTS,
                              "--tenure-days", "30")
        self.assertNotIn("short_tenure", " ".join(r["flags"] for r in later["rows"]))

    def test_schedule_stability(self):
        data = self.run_json("schedule_stability", "--shifts", SHIFTS, "--visits", VISITS)
        rows = {r["staff_id"]: r for r in data["rows"]}
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows["S002"]["mean_abs_hours_change"], 0)
        self.assertGreater(rows["S006"]["mean_abs_hours_change"], 6)
        self.assertIn("S006", data["summary"]["unstable_staff"])
        self.assertIn("S008", data["summary"]["unstable_staff"])
        for row in rows.values():
            self.assertTrue(0 <= row["mean_client_turnover"] <= 1)
            self.assertEqual(row["weeks"], 4)

    def test_continuity_of_care(self):
        data = self.run_json("continuity_of_care", "--visits", VISITS)
        self.assertEqual(data["summary"]["clients"], 15)
        with open(VISITS, encoding="utf-8") as handle:
            self.assertEqual(data["summary"]["visits"], len(list(csv.DictReader(handle))))
        for row in data["rows"]:
            self.assertTrue(0 < row["continuity_index"] <= 1)
            self.assertAlmostEqual(row["continuity_index"],
                                   row["top_caregiver_visits"] / row["visits"], places=3)
            self.assertEqual(row["flag"] == "low_continuity", row["continuity_index"] < 0.5)
        self.assertTrue(data["summary"]["low_continuity_clients"])
        strict = self.run_json("continuity_of_care", "--visits", VISITS, "--threshold", "1.0")
        self.assertGreater(len(strict["summary"]["low_continuity_clients"]),
                           len(data["summary"]["low_continuity_clients"]))

    def test_shift_recommender(self):
        data = self.run_json("shift_recommender", *RECOMMEND)
        rows, summary = data["rows"], data["summary"]
        self.assertEqual(summary["open_shift"]["hours"], 6)
        self.assertEqual(len(rows) + len(summary["excluded"]), 12)
        self.assertGreaterEqual(len(rows), 3)
        self.assertIn("S001", [e["staff_id"] for e in summary["excluded"]])
        self.assertEqual([r["rank"] for r in rows], list(range(1, len(rows) + 1)))
        scores = [r["score"] for r in rows]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(rows[0]["staff_id"], "S003")
        for row in rows:
            self.assertTrue(0 <= row["score"] <= 100)
            self.assertAlmostEqual(row["rest_points"] + row["hours_points"]
                                   + row["continuity_points"], row["score"], delta=0.16)
            for label in ("rest:", "hours:", "continuity:"):
                self.assertIn(label, row["reasons"])

        text = run_tool("shift_recommender", *RECOMMEND, "--team", "North", "--top", "2")
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("1. S003 (North)", text.stdout)
        self.assertIn("- continuity:", text.stdout)
        self.assertIn("Not available:", text.stdout)
        self.assertNotIn("3. ", text.stdout)

        bad = run_tool("shift_recommender", *RECOMMEND[:-6], "--start", "9am",
                       "--end", "15:00", "--client", "C003")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("invalid time", bad.stderr)

    def test_workforce_report(self):
        args = ("--staff", STAFF, "--shifts", SHIFTS, "--visits", VISITS,
                "--responses", RESPONSES, "--questionnaire", QUESTIONNAIRE)
        markdown = run_tool("workforce_report", *args)
        self.assertEqual(markdown.returncode, 0, markdown.stderr)
        for heading in ("# Workforce summary report", "## Headline indicators",
                        "## Staffing efficiency", "## Workload balance",
                        "## Burnout risk indicators", "## Burnout pulse survey",
                        "## Absenteeism and call-outs", "## Turnover-risk flags",
                        "## Schedule stability", "## Continuity of care"):
            self.assertIn(heading, markdown.stdout)
        self.assertIn("sole basis", markdown.stdout)
        self.assertIn("| S001 | North | 100.0 | high |", markdown.stdout)

        report = self.run_json("workforce_report", *args)
        self.assertEqual(report["period"], {"from": "2026-01-19", "to": "2026-02-14"})
        self.assertEqual(len(report["sections"]), 8)
        burnout = self.run_json("burnout_risk", "--shifts", SHIFTS)
        self.assertEqual(report["sections"]["burnout_risk"]["rows"], burnout["rows"])

        without_survey = self.run_json("workforce_report", *args[:6])
        self.assertNotIn("burnout_survey", without_survey["sections"])
        half = run_tool("workforce_report", *args[:8])
        self.assertEqual(half.returncode, 2)
        self.assertIn("must be given together", half.stderr)


if __name__ == "__main__":
    unittest.main()
