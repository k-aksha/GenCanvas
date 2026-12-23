"""Asks the real local model the sample questions and compares each view with the expected one.

Run from server/: uv run python sample/try_model.py
"""
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from make_sample import build, build_operations

from gencanvas.api import create_app

CASES = [
    ("How did revenue change month by month in 2025?", {"LineChart"}, "Monthly revenue 2025"),
    ("Compare sales by region for 2024 and 2025", {"BarChart"}, "Sales by region"),
    ("What share of our costs goes to each category?", {"PieChart"}, "Operating costs 2025"),
    ("Show revenue and margin by quarter", {"ComboChart"}, "Revenue and margin by quarter"),
    ("Which invoices are overdue?", {"Table"}, "Overdue invoices"),
    ("How much did we spend on rent?", {"Metric", "Text"}, "Operating costs 2025"),
    ("How many leave days can I carry over?", {"Text"}, None),
    ("When does the Bolt contract renew?", {"Text"}, None),
    ("What is our customer churn rate?", {"Text"}, None),
]
# Written after the prompt was settled and never used to adjust it.
HELD_OUT = [
    ("Plot our income over the year", {"LineChart"}, None),
    ("Which region sold the most in 2025?", {"BarChart", "Metric", "Text"}, None),
    ("Break down operating costs", {"PieChart", "BarChart"}, None),
    ("How did margin move from Q1 to Q4?", {"LineChart", "ComboChart"}, None),
    ("List customers who are late paying", {"Table"}, None),
    ("What notice do we give to end the Bolt contract?", {"Text"}, None),
    ("What were total operating costs?", {"Metric", "Text"}, None),
    ("Who is our chief executive?", {"Text"}, None),
]
# Asked with a second document added: heatmap, radar and gauge.
OPERATIONS = [
    ("Compare support calls by day and hour", {"Heatmap"}, None),
    ("Show support calls as a heatmap", {"Heatmap"}, None),
    ("Compare Acme and Bolt on the supplier scores", {"RadarChart"}, None),
    ("What is our on-time delivery rate?", {"Gauge"}, None),
    ("How many orders did we ship in 2025?", {"Gauge", "Text"}, None),
    ("What is the target for on-time delivery?", {"Metric", "Text"}, None),
]

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        pdf = Path(d) / "report.pdf"
        build(pdf)
        c = TestClient(create_app(Path(d) / "data"))
        print(c.post("/api/documents", files={"file": ("report.pdf", pdf.read_bytes())}).json())
        titles = {}
        good = 0
        for q, views, _ in CASES + HELD_OUT + OPERATIONS:
            if q == OPERATIONS[0][0]:
                build_operations(pdf)
                c.post("/api/documents", files={"file": ("operations.pdf", pdf.read_bytes())})
                print("--- second document")
            r = c.post("/api/ask", json={"question": q})
            if r.status_code != 200:
                print("FAIL", q, r.status_code, r.text[:200])
                continue
            a = r.json()
            ok = a["meta"]["view"] in views
            good += ok
            if q == HELD_OUT[0][0]:
                print("--- held out")
            body = a["messages"][0]["createSurface"]
            text = next((x.get("text") or x.get("message") for x in body["components"] if x["id"] == "answer"), "")
            print("ok  " if ok else "MISS", a["meta"]["view"], f"{a['meta']['seconds']}s |", q, "|", text, "|", a["meta"]["notes"], [(s["covered"], s["searches"][1:]) for s in a["meta"].get("steps", [])], str(body["dataModel"])[:110])
        print(f"{good}/{len(CASES + HELD_OUT + OPERATIONS)} expected views")
