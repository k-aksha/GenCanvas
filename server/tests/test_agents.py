"""A real MCP client over HTTP against a running server, with documents the server has never seen before."""
import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.service import Service
from test_app import make_plan, pdf  # noqa: F401

from gencanvas.api import create_app


@pytest.fixture
def site(tmp_path):
    def planner(_m, question, hits, tables):
        t = next((x for x in tables if x.title == "Sales by region"), None)
        return make_plan(table=t.id, series=["2024", "2025"], title="Sales") if t else make_plan(view="Text", answer=hits[0].text[:60])

    app = create_app(tmp_path, Service(replace(Config.from_env(), home=tmp_path / "rag"), HashEmbedder()), planner)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as c:
        yield c
    server.should_exit = True
    thread.join(5)


def talk(site, key, *calls):
    async def main():
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {key}"}, timeout=30) as http:
            async with streamable_http_client(f"{site.base_url}/mcp/".replace("//mcp", "/mcp"), http_client=http) as streams, ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                out = []
                for name, args in calls:
                    r = await s.call_tool(name, args) if name else await s.list_tools()
                    out.append([t.name for t in r.tools] if not name else json.loads(r.content[0].text))
                return out
    return asyncio.run(main())


def add(site, name, text):
    assert site.post("/api/documents", files={"file": (name, text)}).status_code == 200
    return next(d["id"] for d in site.get("/api/documents").json() if d["name"] == name)


def test_closed_until_switched_on_and_only_with_a_key(site):
    key = site.post("/api/agents", json={"name": "Helper"}).json()["key"]
    post = lambda k: site.post("/mcp/", json={}, headers={"Authorization": f"Bearer {k}"}).status_code
    assert post(key) == 403
    site.put("/api/agents", json={"on": True})
    assert post("wrong") == 401 and post(key) not in (401, 403)
    assert key not in site.get("/api/agents").text
    assert site.post("/mcp", json={}, headers={"Authorization": f"Bearer {key}"}).status_code == post(key)  # no last slash


def test_any_upload_is_available_at_once_and_gone_when_removed(site, pdf):
    site.put("/api/agents", json={"on": True})
    key = site.post("/api/agents", json={"name": "Helper"}).json()["key"]
    tools, before = talk(site, key, (None, {}), ("list_documents", {}))
    assert set(tools) == {"list_documents", "search", "read_passage", "list_tables", "read_table", "ask"} and before == {"documents": []}
    bees = add(site, "bees.md", b"# Bees\n\nA hive holds about forty thousand worker bees in summer.")
    add(site, "report.pdf", pdf.read_bytes())
    docs, found, tables = talk(site, key, ("list_documents", {}), ("search", {"query": "worker bees in a hive", "document_id": bees}), ("list_tables", {}))
    assert {d["name"] for d in docs["documents"]} == {"bees.md", "report.pdf"}
    assert found["passages"][0]["document"] == "bees.md" and "/" not in found["passages"][0]["document"]
    sales = next(t for t in tables["tables"] if t["title"] == "Sales by region")
    text, table, answer = talk(site, key, ("read_passage", {"passage_id": found["passages"][0]["passage_id"]}), ("read_table", {"table_id": sales["table_id"]}), ("ask", {"question": "Compare sales by region"}))
    assert "forty thousand" in text["text"] and table["rows"][0] == ["North", "$310,000", "$352,000"]
    assert answer["view"] == "BarChart" and answer["data"]["series"][1]["values"][2] == 402000 and answer["a2ui"][0]["createSurface"]
    assert site.get("/api/board").json() == []  # an agent's questions do not fill the office's history
    site.delete(f"/api/documents/{bees}")
    assert [d["name"] for d in talk(site, key, ("list_documents", {}))[0]["documents"]] == ["report.pdf"]


def test_agent_sees_only_what_is_shared(site, pdf):
    site.put("/api/agents", json={"on": True})
    bees = add(site, "bees.md", b"# Bees\n\nA hive holds about forty thousand worker bees in summer.")
    add(site, "report.pdf", pdf.read_bytes())
    everything = site.post("/api/agents", json={"name": "All"}).json()["key"]
    made = site.post("/api/agents", json={"name": "Bees only", "documents": [bees]}).json()
    leave, sales = talk(site, everything, ("search", {"query": "annual leave days carry over"}), ("list_tables", {}))
    secret = next(p for p in leave["passages"] if p["document"] == "report.pdf")
    other = next(d["id"] for d in site.get("/api/documents").json() if d["name"] == "report.pdf")
    docs, search, narrowed, passage, tables, table, answer = talk(
        site, made["key"], ("list_documents", {}), ("search", {"query": "annual leave days carry over", "limit": 20}), ("search", {"query": "leave", "document_id": other}),
        ("read_passage", {"passage_id": secret["passage_id"]}), ("list_tables", {}), ("read_table", {"table_id": sales["tables"][0]["table_id"]}), ("ask", {"question": "Compare sales by region"}))
    assert [d["name"] for d in docs["documents"]] == ["bees.md"]
    assert {p["document"] for p in search["passages"]} == {"bees.md"} and narrowed == {"passages": []}
    assert "error" in passage and tables == {"tables": []} and "error" in table
    assert "402" not in json.dumps(answer) and "report.pdf" not in json.dumps(answer)
    log = site.get("/api/agents").json()["log"]
    assert log[0]["agent"] == "Bees only" and log[0]["tool"] == "ask" and {r["ok"] for r in log if r["tool"] == "read_passage"} == {0}
    assert site.delete(f"/api/agents/{made['id']}").status_code == 200
    assert site.post("/mcp/", json={}, headers={"Authorization": f"Bearer {made['key']}"}).status_code == 401


def test_a_later_file_with_the_same_name_is_not_shared(site):
    site.put("/api/agents", json={"on": True})
    first = add(site, "plan.md", b"# Plan\n\nThe public plan for spring.")
    key = site.post("/api/agents", json={"name": "Planner", "documents": [first]}).json()["key"]
    site.delete(f"/api/documents/{first}")
    add(site, "plan.md", b"# Plan\n\nA private plan.")
    assert talk(site, key, ("list_documents", {})) == [{"documents": []}]


GUIDE = (Path(__file__).parents[2] / "docs" / "build.md").read_text(encoding="utf-8")
AGENT, LIBRARY = re.findall(r"```python\n(.*?)```", GUIDE, re.S)


def test_the_guides_agent_example_works(site):
    site.put("/api/agents", json={"on": True})
    add(site, "rules.md", b"# Rules\n\nAnnual leave is twenty five days.")
    key = site.post("/api/agents", json={"name": "Example"}).json()["key"]
    ran = subprocess.run([sys.executable, "-c", AGENT], capture_output=True, text=True, timeout=60, env={**os.environ, "GENCANVAS_KEY": key, "GENCANVAS_URL": f"{site.base_url}/mcp/".replace("//mcp", "/mcp")})
    assert "twenty five days" in ran.stdout, ran.stderr


def test_the_guides_library_example_works():
    from mcp import Client

    made = {"__name__": "notes"}
    exec(LIBRARY, made)

    async def main():
        async with Client(made["server"]) as c:
            return json.loads((await c.call_tool("search", {"query": "office"})).content[0].text)
    assert asyncio.run(main())["passages"][0]["document"] == "welcome.txt"


def test_the_guide_names_every_tool(site):
    site.put("/api/agents", json={"on": True})
    key = site.post("/api/agents", json={"name": "Reader"}).json()["key"]
    page = (Path(__file__).parents[2] / "docs" / "agents.md").read_text(encoding="utf-8")
    assert set(re.findall(r"^\| `(\w+)`", page, re.M)) == set(talk(site, key, (None, {}))[0])
