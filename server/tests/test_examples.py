"""Every message in catalog/examples must pass Google's validator and the rules in catalog/examples/README.md.

Google's validator lets through a misspelt property and a path to data that is not there, so both are checked here.
"""
import copy
import json
import re

import pytest
from a2ui.utils.renderer_state import validate_payload
from jsonschema import Draft202012Validator

from gencanvas.ask import CATALOG, CATALOG_ID, CATALOG_PATH

COMPONENTS = json.loads(CATALOG_PATH.read_text())["components"]
FOLDER = CATALOG_PATH.parent / "examples"
FILES = {f.stem: json.loads(f.read_text()) for f in sorted(FOLDER.glob("*.json"))}
EXAMPLES = [pytest.param(name, e, id=e["id"]) for name, f in FILES.items() for e in f["examples"]]
KINDS = ["minimal", "typical", "nested", "bound"]
ACTIONS = {"ask": {"question"}, "set_data": {"path", "value"}, "open_documents": set(), "open": set(), "close": set()}
FIELDS = {"TextField", "Select", "CheckBox", "Switch", "Slider", "DatePicker"}
# Figures, which must be read from the data model.
FIGURES = {"labels", "series", "values", "bars", "lines", "xLabels", "yLabels", "rows", "trend"}
TYPES = {"DynamicString": (str, int, float), "DynamicNumber": (int, float), "DynamicBoolean": (bool,)}


def properties(name: str) -> dict:
    parts = [COMPONENTS[name], *COMPONENTS[name].get("allOf", [])]
    out = {k: v for part in parts for k, v in part.get("properties", {}).items()}
    return {**out, "@checks": {}} if "allOf" in COMPONENTS[name] else out


def children(c: dict) -> list[str]:
    kids = c.get("children", [])
    return [*(kids if isinstance(kids, list) else [kids["componentId"]]), *(t["child"] for t in c.get("tabs", [])), *(c[k] for k in ("trigger", "content") if k in c)]


def walk(value):
    yield value
    for v in value.values() if isinstance(value, dict) else value if isinstance(value, list) else []:
        yield from walk(v)


def bindings(value) -> list[str]:
    """The paths a property reads, including those inside a formatString."""
    out = [v["@path"] for v in walk(value) if isinstance(v, dict) and "@path" in v]
    for v in walk(value):
        if isinstance(v, dict) and v.get("@call") == "formatString":
            for inner in re.findall(r"\$\{([^}]*)\}", v["args"]["value"]):
                out += re.findall(r"value:\$\{([\w/]+)", inner + "}") if "(" in inner else [inner]
    return out


MISSING = object()


def read(data, path: str, scope: str):
    at = data
    for part in (path if path.startswith("/") else f"{scope}/{path}").strip("/").split("/"):
        if isinstance(at, list) and part.isdigit() and int(part) < len(at):
            at = at[int(part)]
        elif isinstance(at, dict) and part in at:
            at = at[part]
        else:
            return MISSING
    return at


def scopes(by_id: dict, data: dict) -> list[tuple[dict, str]]:
    """Every component with each place in the data it is drawn for."""
    out, todo = [], [("root", "")]
    while todo:
        id_, scope = todo.pop()
        c = by_id[id_]
        out.append((c, scope))
        kids = c.get("children")
        if isinstance(kids, dict):
            items = read(data, kids["path"], scope)
            assert isinstance(items, list), f"{id_}: {kids['path']} is not a list"
            base = kids["path"] if kids["path"].startswith("/") else f"{scope}/{kids['path']}"
            todo += [(kids["componentId"], f"{base}/{i}") for i in range(len(items))]
        else:
            todo += [(k, scope) for k in children(c)]
    return out


def states(messages: list) -> list[dict]:
    """The data model after each message."""
    data = copy.deepcopy(messages[0]["createSurface"]["dataModel"])
    out = [copy.deepcopy(data)]
    for m in messages[1:]:
        *parents, last = m["updateDataModel"]["path"].strip("/").split("/")
        at = data
        for part in parents:
            at = at[part]
        at[last] = m["updateDataModel"]["value"]
        out.append(copy.deepcopy(data))
    return out


def test_there_is_a_file_for_every_component():
    assert set(FILES) == set(COMPONENTS)
    for name, f in FILES.items():
        assert set(f) == {"format", "component", "use", "avoid", "examples"} and f["format"] == 1 and f["component"] == name
        assert set(KINDS) == {e["kind"] for e in f["examples"]}, name
    ids = [p.values[1]["id"] for p in EXAMPLES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("name, example", EXAMPLES)
def test_example(name, example):
    assert set(example) == {"id", "kind", "question", "suits", "avoid", "messages"} and all(example.values())
    messages = example["messages"]
    validate_payload([CATALOG], messages)
    body = messages[0]["createSurface"]
    assert body["surfaceId"] == example["id"] and body["catalogId"] == CATALOG_ID
    assert all(set(m) == {"version", "updateDataModel"} and m["updateDataModel"]["surfaceId"] == example["id"] for m in messages[1:])

    comps = body["components"]
    by_id = {c["id"]: c for c in comps}
    order = [c["id"] for c in comps]
    assert len(order) == len(set(order)) and order[0] == "root" and by_id["root"]["component"] == "Column"
    assert name in {c["component"] for c in comps}
    assert sum(c.get("variant") == "primary" for c in comps) <= 1
    for c in comps:
        kind = c["component"]
        allowed = properties(kind)
        assert set(c) - {"id", "component", "@accessibility"} <= set(allowed), c
        assert all(order.index(c["id"]) < order.index(k) for k in children(c)), f"{c['id']} comes after its child"
        assert all(set(c[k]) == {"@path"} for k in FIGURES & set(c)), c
        if kind in {"Metric", "Progress", "Gauge"} | FIELDS:
            assert set(c["value"]) == {"@path"}, c
        assert all(rule.get("message") for rule in c.get("@checks", [])), c
        assert c.get("level") != "h1"
        if kind == "Modal":
            assert by_id[c["trigger"]]["component"] == "Button" and by_id[c["trigger"]]["action"] == {"event": {"name": "open"}}
        if "action" in c:
            event = c["action"]["event"]
            context = event.get("context", {})
            assert set(context) == ACTIONS[event["name"]], c
            if event["name"] == "set_data":
                assert all(read(d, context["path"], "") is not MISSING for d in states(messages)), c
        assert c.get("type") != "password" and '"openUrl"' not in json.dumps(c)

    for data in states(messages):
        for c, scope in scopes(by_id, data):
            allowed = properties(c["component"])
            status = read(data, c["status"]["@path"], scope) if isinstance(c.get("status"), dict) else "ready"
            assert status in {"loading", "ready", "empty", "error"}, c
            for path in bindings({k: v for k, v in c.items() if k != "children"}):
                assert read(data, path, scope) is not MISSING, f"{c['id']}: no data at {path}"
            for key, value in c.items():
                if not isinstance(value, dict) or set(value) != {"@path"}:
                    continue
                found = read(data, value["@path"], scope)
                expected = allowed[key]
                if "$ref" in expected:
                    types = TYPES[expected["$ref"].rsplit("/", 1)[1]]
                    assert isinstance(found, types) and (bool in types or not isinstance(found, bool)), f"{c['id']}.{key} is {found!r}"
                elif status == "ready":
                    schema = json.loads(json.dumps(expected["anyOf"][0]).replace('"$ref": "common_types.json#/$defs/DataBinding"', '"not": {}'))
                    Draft202012Validator(schema).validate(found)
            if status == "ready":
                _figures_line_up(c, {k: read(data, v["@path"], scope) for k, v in c.items() if isinstance(v, dict) and set(v) == {"@path"}})
            if c["component"] == "Image":
                url, alt = (read(data, c[k]["@path"], scope) if isinstance(c[k], dict) else c[k] for k in ("url", "alt"))
                assert alt.strip()
                assert url.startswith("data:image/") or (CATALOG_PATH.parents[1] / "app" / "public" / url.lstrip("/")).is_file(), url


def _figures_line_up(c: dict, found: dict) -> None:
    if "labels" in found:
        size = len(found["labels"])
        assert size
        for key in ("series", "bars", "lines"):
            assert all(len(s["values"]) == size for s in found.get(key, [])), c
        assert len(found.get("values", found["labels"])) == size, c
    if "xLabels" in found:
        assert len(found["values"]) == len(found["yLabels"]) and all(len(row) == len(found["xLabels"]) for row in found["values"]), c
    if "rows" in found:
        assert found["rows"] and all(len(row) == len(c["columns"]) for row in found["rows"]), c
    if c["component"] == "PieChart":
        assert 2 <= len(found["labels"]) <= 6, c
    if c["component"] == "RadarChart":
        assert all(0 <= v <= c["max"] for s in found["series"] for v in s["values"]), c
