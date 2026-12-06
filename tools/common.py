"""Shared helpers for the workforce analytics tools.

Contains CSV loading with column validation, typed parsing of the shift,
staff and visit files, a Gini coefficient, and output writers. Every tool
imports this module; it has no command-line interface of its own.

Input files
-----------
shifts CSV : shift_id, staff_id, team, date (YYYY-MM-DD), start_time (HH:MM),
             end_time (HH:MM), scheduled_hours, paid_hours, productive_hours,
             visits, status (worked | call_out | absent | scheduled)
staff CSV  : staff_id, team, role, hire_date (YYYY-MM-DD),
             contracted_weekly_hours
visits CSV : visit_id, date (YYYY-MM-DD), staff_id, client_id, visit_hours

An end_time that is not later than start_time is read as ending on the next
calendar day. Weeks run Monday to Sunday.
"""

import csv
import io
import json
import sys
from datetime import date, datetime, timedelta

STATUSES = ("worked", "call_out", "absent", "scheduled")
SHIFT_COLUMNS = ["shift_id", "staff_id", "team", "date", "start_time", "end_time",
                 "scheduled_hours", "paid_hours", "productive_hours", "visits", "status"]
STAFF_COLUMNS = ["staff_id", "team", "role", "hire_date", "contracted_weekly_hours"]
VISIT_COLUMNS = ["visit_id", "date", "staff_id", "client_id", "visit_hours"]


class InputError(Exception):
    """Raised for unreadable or invalid input; reported and turned into exit code 2."""


def read_csv(path, required):
    """Read a CSV file into a list of dicts and check that required columns exist."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise InputError(f"{path}: file is empty")
            missing = [c for c in required if c not in reader.fieldnames]
            if missing:
                raise InputError(f"{path}: missing required column(s): {', '.join(missing)}")
            rows = [{k: (v or "").strip() for k, v in row.items() if k is not None}
                    for row in reader]
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except (csv.Error, UnicodeDecodeError) as exc:
        raise InputError(f"{path}: not a readable CSV file ({exc})")
    if not rows:
        raise InputError(f"{path}: no data rows")
    return rows


def parse_date(value, where="date"):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise InputError(f"{where}: invalid date '{value}' (expected YYYY-MM-DD)")


def parse_time(value, where="time"):
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (ValueError, TypeError):
        raise InputError(f"{where}: invalid time '{value}' (expected HH:MM)")


def parse_number(value, where="value"):
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise InputError(f"{where}: invalid number '{value}'")
    if number != number or number < 0 or number == float("inf"):
        raise InputError(f"{where}: number must be finite and not negative, got '{value}'")
    return number


def week_start(day):
    """Monday of the week containing the given date."""
    return day - timedelta(days=day.weekday())


def load_shifts(path):
    """Load and validate the shifts file; adds start/end datetimes and week."""
    shifts = []
    for line, row in enumerate(read_csv(path, SHIFT_COLUMNS), start=2):
        where = f"{path} line {line}"
        day = parse_date(row["date"], where)
        start = datetime.combine(day, parse_time(row["start_time"], where))
        end = datetime.combine(day, parse_time(row["end_time"], where))
        if end <= start:
            end += timedelta(days=1)
        status = row["status"].lower()
        if status not in STATUSES:
            raise InputError(f"{where}: status '{row['status']}' must be one of "
                             f"{', '.join(STATUSES)}")
        if not row["staff_id"]:
            raise InputError(f"{where}: staff_id is blank")
        shifts.append({
            "shift_id": row["shift_id"], "staff_id": row["staff_id"],
            "team": row["team"] or "UNASSIGNED", "date": day, "week": week_start(day),
            "start": start, "end": end, "status": status,
            "scheduled_hours": parse_number(row["scheduled_hours"], where),
            "paid_hours": parse_number(row["paid_hours"], where),
            "productive_hours": parse_number(row["productive_hours"], where),
            "visits": int(parse_number(row["visits"], where)),
        })
    return shifts


def load_staff(path):
    staff = []
    seen = set()
    for line, row in enumerate(read_csv(path, STAFF_COLUMNS), start=2):
        where = f"{path} line {line}"
        if not row["staff_id"] or row["staff_id"] in seen:
            raise InputError(f"{where}: staff_id is blank or duplicated")
        seen.add(row["staff_id"])
        staff.append({
            "staff_id": row["staff_id"], "team": row["team"] or "UNASSIGNED",
            "role": row["role"], "hire_date": parse_date(row["hire_date"], where),
            "contracted_weekly_hours": parse_number(row["contracted_weekly_hours"], where),
        })
    return staff


def load_visits(path):
    visits = []
    for line, row in enumerate(read_csv(path, VISIT_COLUMNS), start=2):
        where = f"{path} line {line}"
        if not row["staff_id"] or not row["client_id"]:
            raise InputError(f"{where}: staff_id and client_id are required")
        day = parse_date(row["date"], where)
        visits.append({
            "visit_id": row["visit_id"], "date": day, "week": week_start(day),
            "staff_id": row["staff_id"], "client_id": row["client_id"],
            "visit_hours": parse_number(row["visit_hours"], where),
        })
    return visits


def weeks_between(first, last):
    """All week-start dates from first to last inclusive."""
    weeks = []
    while first <= last:
        weeks.append(first)
        first += timedelta(days=7)
    return weeks


def gini(values):
    """Gini coefficient of non-negative values: 0 is perfectly equal, towards 1 is unequal."""
    ordered = sorted(values)
    total = sum(ordered)
    n = len(ordered)
    if n == 0 or total == 0:
        return 0.0
    weighted = sum((2 * i - n - 1) * x for i, x in enumerate(ordered, start=1))
    return weighted / (n * total)


def rnd(value, digits=2):
    return None if value is None else round(value, digits)


def clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def md_table(rows, columns):
    """Render rows as a Markdown table restricted to the given columns."""
    lines = ["| " + " | ".join(columns) + " |", "|" + "|".join(" --- " for _ in columns) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(_cell(row.get(c))) for c in columns) + " |")
    return "\n".join(lines)


def write_text(text, output=None):
    if not output:
        sys.stdout.write(text)
        return
    try:
        with open(output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except OSError as exc:
        raise InputError(f"cannot write {output}: {exc.strerror or exc}")


def emit(rows, summary, fmt, output=None, columns=None):
    """Write rows as CSV, or rows plus summary as JSON, to a file or stdout."""
    if fmt == "json":
        text = json.dumps({"summary": summary, "rows": rows}, indent=2, default=_cell) + "\n"
    else:
        columns = columns or (list(rows[0].keys()) if rows else [])
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore",
                                lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: _cell(row.get(c)) for c in columns})
        text = buffer.getvalue()
    write_text(text, output)


def add_output_args(parser, formats=("csv", "json"), default="csv"):
    parser.add_argument("--format", choices=formats, default=default,
                        help=f"output format (default: {default})")
    parser.add_argument("--output", metavar="FILE",
                        help="write the result to FILE instead of standard output")


def run(main):
    """Run a tool's main(); print input errors to stderr and exit with status 2."""
    try:
        main()
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
