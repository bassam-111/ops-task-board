"""Smoke tests for the Ops Task Board, using Flask's test client."""

import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app as app_module  # noqa: E402

# Point the app at a scratch copy of the CSV so tests never touch the sample.
shutil.copy(app_module.DATA_FILE, "/tmp/test_tasks.csv")
app_module.DATA_FILE = "/tmp/test_tasks.csv"

client = app_module.app.test_client()


def test_board_loads():
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Ops Task Board" in resp.data
    assert b"Follow up on pending invoice approvals" in resp.data


def test_owner_filter():
    resp = client.get("/?owner=Daniyal")
    assert resp.status_code == 200
    assert b"Reconcile delivery tracker" in resp.data
    assert b"Follow up on pending invoice approvals" not in resp.data


def test_api_returns_json():
    resp = client.get("/api/tasks")
    assert resp.status_code == 200
    data = resp.get_json()
    assert len(data) == 12
    assert all("state" in t for t in data)


def test_add_task():
    resp = client.post(
        "/add",
        data={
            "title": "Test handover note",
            "owner": "Bassam",
            "client": "Test Client",
            "status": "To Do",
            "priority": "Low",
            "due_date": "2026-11-10",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Test handover note" in resp.data


def test_add_rejects_invalid_input():
    bad_forms = [
        {"title": "", "owner": "Bassam", "client": "X", "status": "To Do",
         "priority": "Low", "due_date": "2026-11-10"},
        {"title": "T", "owner": "Bassam", "client": "X", "status": "Weird",
         "priority": "Low", "due_date": "2026-11-10"},
        {"title": "T", "owner": "Bassam", "client": "X", "status": "To Do",
         "priority": "Urgent", "due_date": "2026-11-10"},
        {"title": "T", "owner": "Bassam", "client": "X", "status": "To Do",
         "priority": "Low", "due_date": "2026-02-30"},
        {"title": "T", "owner": "Bassam", "client": "X", "status": "To Do",
         "priority": "Low", "due_date": "not-a-date"},
    ]
    for form in bad_forms:
        resp = client.post("/add", data=form)
        assert resp.status_code == 400, form


def test_concurrent_adds_get_unique_ids():
    import threading
    import csv as _csv
    results = []

    def add_one(n):
        r = client.post("/add", data={
            "title": f"Race task {n}", "owner": "Bassam", "client": "Race",
            "status": "To Do", "priority": "Low", "due_date": "2026-11-10"})
        results.append(r.status_code)

    threads = [threading.Thread(target=add_one, args=(n,)) for n in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [302] * 5, results
    with open("/tmp/test_tasks.csv", newline="", encoding="utf-8") as f:
        ids = [row["id"] for row in _csv.DictReader(f)
               if row["title"].startswith("Race task")]
    assert len(ids) == 5 and len(set(ids)) == 5, ids


def test_task_state_boundaries():
    from datetime import date
    today = date(2026, 11, 5)
    base = {"status": "To Do", "due_date": "2026-11-05"}
    assert app_module.task_state(base, today) == "due-soon"       # due today
    assert app_module.task_state({**base, "due_date": "2026-11-07"}, today) == "due-soon"
    assert app_module.task_state({**base, "due_date": "2026-11-08"}, today) == "on-track"
    assert app_module.task_state({**base, "due_date": "2026-11-04"}, today) == "overdue"
    # Done wins even when the due date has passed.
    assert app_module.task_state(
        {"status": "Done", "due_date": "2026-11-01"}, today) == "done"


def test_status_filter():
    resp = client.get("/?status=Done")
    assert resp.status_code == 200
    assert b"Prepare weekly client status digest" in resp.data
    assert b"Update onboarding checklist for new account" not in resp.data


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All tests passed.")


def test_malformed_stored_row_does_not_500():
    from datetime import date as _date
    assert app_module.task_state({"status": "To Do", "due_date": "bogus"},
                                 _date(2026, 12, 12)) == "overdue"
    assert app_module.task_state({}, _date(2026, 12, 12)) == "overdue"
    assert client.get("/?today=bogus").status_code == 400
    assert client.get("/?today=2026-12-12").status_code == 200
