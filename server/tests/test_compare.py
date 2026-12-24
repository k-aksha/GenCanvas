"""Comparing two documents. The promise, written before the code: each side is researched on its own, the two are shown
side by side, a figure appears only under the document that states it, and other questions behave as before."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from gencanvas import compare
from gencanvas.api import create_app
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.service import Service


@pytest.mark.parametrize("question, expected", [
    ("Compare the Acme contract and the Bolt contract", ("the Acme contract", "the Bolt contract", "")),
    ("compare Acme with Bolt on payment terms?", ("Acme", "Bolt", "payment terms")),
    ("What is the difference between the Acme lease and the Bolt lease?", ("the Acme lease", "the Bolt lease", "")),
    ("Acme vs Bolt", ("Acme", "Bolt", "")),
    ("Compare sales by region", None),
    ("When does the Acme contract end?", None),
    ("What are the terms and conditions?", None),
])
def test_which_questions_are_comparisons_of_two_things(question, expected):
    assert compare.sides(question) == expected


def test_a_figure_stays_only_under_the_document_that_states_it():
    rows = [{"aspect": "Notice period", "first": "30 days", "second": "30 days"}, {"aspect": "Fee", "first": "$900", "second": "$750"}]
    got = compare.checked(rows, "Notice is 30 days. The fee is $900.", "Notice is 60 days. The fee is $750.")
    assert got == [["Notice period", "30 days", "Not found"], ["Fee", "$900", "$750"]]


def test_a_row_with_nothing_on_either_side_is_dropped():
    assert compare.checked([{"aspect": "Parking", "first": "", "second": "Not found"}], "a", "b") == []


class Model:
    """Stands in for the model: records what each side was given, and answers with a fixed table."""

    def __init__(self):
        self.seen = None

    def split(self, question):
        return [question]

    def judge(self, question, hits, tables):
        return None

    def compare(self, topic, first, first_text, second, second_text):
        self.seen = (first_text, second_text)
        return [{"aspect": "Monthly fee", "first": "$900", "second": "$750"}]


def plain(question, hits, tables):
    return {"found": True, "view": "Text", "title": "t", "answer": "An ordinary answer.", "table": None, "columns": [], "rows": []}


@pytest.fixture
def site(tmp_path):
    model = Model()
    svc = Service(replace(Config.from_env(), home=tmp_path / "rag"), HashEmbedder())
    client = TestClient(create_app(tmp_path / "data", svc, lambda m, q, h, t: plain(q, h, t), helper=model))
    for name, text in [("Acme contract.txt", "Acme contract. The monthly fee is $900."), ("Bolt contract.txt", "Bolt contract. The monthly fee is $750.")]:
        assert client.post("/api/documents", files={"file": (name, text.encode())}).status_code == 200
    client.model = model
    return client


def table(reply):
    components = reply["messages"][0]["createSurface"]["components"]
    found = [c for c in components if c["component"] == "Table"]
    return found[0] if found else None


def test_two_documents_are_researched_apart_and_shown_side_by_side(site):
    reply = site.post("/api/ask", json={"question": "Compare the Acme contract and the Bolt contract"}).json()
    first, second = site.model.seen
    assert "$900" in first and "$750" not in first
    assert "$750" in second and "$900" not in second
    assert table(reply)["columns"] == ["", "Acme contract", "Bolt contract"]
    assert reply["messages"][0]["createSurface"]["dataModel"]["rows"] == [["Monthly fee", "$900", "$750"]]


def test_an_ordinary_question_is_answered_as_before(site):
    reply = site.post("/api/ask", json={"question": "What is the monthly fee in the Acme contract?"}).json()
    assert site.model.seen is None and table(reply) is None


def test_a_row_is_not_named_after_one_side():
    rows = [["Maple deposit", "a", "b"], ["Cedar pets", "a", "b"], ["Lease length", "a", "b"]]
    assert [r[0] for r in compare.unnamed(rows, ("Maple lease", "Cedar lease"))] == ["Deposit", "Pets", "Lease length"]
