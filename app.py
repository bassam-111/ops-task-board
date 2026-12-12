"""Ops Task Board: a small Flask dashboard for operations task tracking.

Loads tasks from data/tasks.csv, shows counts by status, flags overdue
and due-soon tasks, and lets you filter by owner/status or add a task.
Everything runs locally; no database or external service is needed.
"""

import csv
import fcntl
import os
from datetime import date

from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "tasks.csv")

app = Flask(__name__)

STATUSES = {"To Do", "In Progress", "Done"}
PRIORITIES = {"High", "Medium", "Low"}


def append_task(row):
    """Append one row, allocating its id under an exclusive file lock.

    Re-reading the CSV inside the lock (instead of max(id)+1 from a
    pre-lock read) stops two concurrent /add requests getting the same id.
    """
    with open(DATA_FILE, "a+", newline="", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            existing = list(csv.DictReader(f))
            ids = []
            for t in existing:
                try:
                    ids.append(int(t.get("id") or 0))
                except ValueError:
                    continue
            row["id"] = max(ids, default=0) + 1
            f.seek(0, os.SEEK_END)
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            if f.tell() == 0:
                writer.writeheader()
            writer.writerow({field: row.get(field, "") for field in FIELDS})
            f.flush()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return row


FIELDS = ["id", "title", "owner", "status", "priority", "due_date", "client"]


def load_tasks():
    """Read tasks from CSV; missing file/columns give an empty board.

    Rows are normalised to FIELDS so a malformed row (short row, extra
    columns) cannot crash the board with a KeyError.
    """
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, newline="", encoding="utf-8") as f:
        return [{field: (row.get(field) or "") for field in FIELDS}
                for row in csv.DictReader(f)
                if any((v or "").strip() for v in row.values() if isinstance(v, str))]


def task_state(task, today):
    """Classify a task as overdue / due-soon / on-track / done."""
    if task.get("status") == "Done":
        return "done"
    try:
        due = date.fromisoformat(task.get("due_date") or "")
    except ValueError:
        return "overdue"  # unparseable stored date needs attention, not a 500
    if due < today:
        return "overdue"
    if (due - today).days <= 2:
        return "due-soon"
    return "on-track"


def _today_or_400():
    raw = request.args.get("today")
    try:
        return date.fromisoformat(raw) if raw else date.today()
    except ValueError:
        abort(400, "today must be YYYY-MM-DD")


@app.route("/")
def board():
    """Dashboard page, optionally filtered by ?owner= and ?status=."""
    today = _today_or_400()
    tasks = load_tasks()
    owner_filter = request.args.get("owner", "")
    status_filter = request.args.get("status", "")

    filtered = [
        t
        for t in tasks
        if (not owner_filter or t.get("owner") == owner_filter)
        and (not status_filter or t.get("status") == status_filter)
    ]
    for task in filtered:
        task["state"] = task_state(task, today)

    counts = {
        "total": len(tasks),
        "done": sum(1 for t in tasks if t.get("status") == "Done"),
        "in_progress": sum(1 for t in tasks if t.get("status") == "In Progress"),
        "todo": sum(1 for t in tasks if t.get("status") == "To Do"),
        "overdue": sum(
            1 for t in tasks if task_state(t, today) == "overdue"
        ),
    }
    owners = sorted({t.get("owner") or "" for t in tasks} - {""})
    return render_template(
        "index.html",
        tasks=filtered,
        counts=counts,
        owners=owners,
        owner_filter=owner_filter,
        status_filter=status_filter,
        today=today.isoformat(),
    )


@app.route("/api/tasks")
def api_tasks():
    """JSON view of all tasks, with the same overdue/due-soon flags."""
    today = _today_or_400()
    tasks = load_tasks()
    for task in tasks:
        task["state"] = task_state(task, today)
    return jsonify(tasks)


@app.route("/add", methods=["POST"])
def add_task():
    """Validate the form, then append the task (id allocated under lock)."""
    title = (request.form.get("title") or "").strip()
    owner = (request.form.get("owner") or "").strip()
    client = (request.form.get("client") or "").strip()
    status = request.form.get("status") or ""
    priority = request.form.get("priority") or ""
    due_date = (request.form.get("due_date") or "").strip()
    if not title or not owner or not client:
        abort(400, "Title, owner and client are all required.")
    if status not in STATUSES:
        abort(400, "Status must be To Do, In Progress or Done.")
    if priority not in PRIORITIES:
        abort(400, "Priority must be High, Medium or Low.")
    try:
        date.fromisoformat(due_date)
    except ValueError:
        abort(400, "Due date must be a real date (YYYY-MM-DD).")
    append_task({
        "id": 0,  # replaced inside append_task, under the lock
        "title": title,
        "owner": owner,
        "status": status,
        "priority": priority,
        "due_date": due_date,
        "client": client,
    })
    return redirect(url_for("board"))


if __name__ == "__main__":
    app.run(debug=False)
