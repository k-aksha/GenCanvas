"""Builds catalog.json (A2UI 1.0) and SOURCES.md. Edit components here, then rerun.

Usage: python build_catalog.py <path to A2UI basic catalog.json>
The basic catalog supplies the shared functions (required, email, formatString...).
"""
import json, sys
from pathlib import Path

HERE = Path(__file__).parent
ID = "https://local.a2ui/catalogs/core/v0.1/catalog.json"  # an identifier, not a live URL
CT = "common_types.json#/$defs/"
ref = lambda n, d: {"$ref": CT + n, "description": d}
s = lambda d: ref("DynamicString", d)
num = lambda d: ref("DynamicNumber", d)
boo = lambda d: ref("DynamicBoolean", d)
kids = lambda d: ref("ChildList", d)
act = lambda d: ref("Action", d)
enum = lambda d, *v: {"type": "string", "enum": list(v), "default": v[0], "description": d}
TONE = ("neutral", "info", "success", "warning", "danger")
opts = {"type": "array", "description": "Choices.", "items": {"type": "object", "additionalProperties": False,
        "required": ["label", "value"], "properties": {"label": s("Shown text."), "value": {"type": "string"}}}}
# Arrays may be literal or bound to a data path, so data can change without a rewrite.
live = lambda schema, d: {"description": d, "anyOf": [schema, {"$ref": CT + "DataBinding"}]}
strs = lambda d: live({"type": "array", "items": {"type": "string"}}, d)
status = s("State of the data: loading, ready, empty or error. Bind to a data path. Omit when the data is written inline.")

# name: (when to use, props in positional order, required, takes checks, equivalents)
# equivalents: shadcn | Ant Design | Material | Apple | OpenUI
C = {
 "Column": ("Stack children vertically. Usual root.", {"children": kids("Child IDs."), "gap": enum("Space between children.", "md", "sm", "lg"), "align": enum("Cross-axis alignment.", "stretch", "start", "center", "end")}, ["children"], 0, "div/flex | Flex | Column | VStack | Stack"),
 "Row": ("Place a few children side by side, e.g. buttons.", {"children": kids("Child IDs."), "gap": enum("Space between children.", "md", "sm", "lg"), "justify": enum("Main-axis alignment.", "start", "center", "end", "spaceBetween")}, ["children"], 0, "div/flex | Space | Row | HStack | Stack"),
 "Grid": ("Equal-width tiles, e.g. metrics or cards.", {"children": kids("Child IDs."), "columns": {"type": "integer", "minimum": 1, "maximum": 4, "default": 2, "description": "Column count on wide screens."}}, ["children"], 0, "div/grid | Row+Col | Layout grid | Grid | Stack"),
 "Card": ("Group related content.", {"children": kids("Child IDs."), "title": s("Card title."), "description": s("Line under the title.")}, ["children"], 0, "card | Card | Card | GroupBox | Card"),
 "Tabs": ("Switch between views of equal rank.", {"tabs": {"type": "array", "minItems": 2, "description": "The tabs.", "items": {"type": "object", "additionalProperties": False, "required": ["title", "child"], "properties": {"title": s("Tab label."), "child": ref("Child", "ID of the tab content.")}}}}, ["tabs"], 0, "tabs | Tabs | Tabs | TabView | Tabs"),
 "Modal": ("Short focused task or confirmation over the page.", {"trigger": ref("Child", "ID of the Button that opens it."), "content": ref("Child", "ID of the content.")}, ["trigger", "content"], 0, "dialog | Modal | Dialog | Sheet | Modal"),
 "Heading": ("Title of a page or section.", {"text": s("Title text."), "level": enum("h1 once per surface, then h2, h3.", "h2", "h1", "h3")}, ["text"], 0, "typography | Typography.Title | Typography | Text (title) | InlineHeader"),
 "Text": ("Body copy.", {"text": s("The text."), "variant": enum("Text style.", "body", "muted", "caption")}, ["text"], 0, "typography | Typography.Text | Typography | Text | TextContent"),
 "Image": ("Show a picture.", {"url": s("Image URL."), "alt": s("Description for screen readers."), "ratio": enum("Shape.", "wide", "square", "portrait")}, ["url", "alt"], 0, "aspect-ratio | Image | none | Image | Image"),
 "Badge": ("Short status or category label.", {"text": s("One or two words."), "tone": enum("Meaning.", *TONE)}, ["text"], 0, "badge | Tag | Chip | none | Tag"),
 "Button": ("Trigger an action.", {"label": s("Starts with a verb."), "action": act("What happens on press."), "variant": enum("One primary per surface; danger only for destructive actions.", "secondary", "primary", "danger", "link")}, ["label", "action"], 1, "button | Button | Button | Button | Button"),
 "TextField": ("Typed input.", {"label": s("Field label."), "value": s("Bound data path."), "type": enum("Kind of input.", "text", "email", "number", "password", "multiline"), "placeholder": s("Example value, not the label.")}, ["label", "value"], 1, "input, textarea | Input | Text field | TextField | Input, TextArea"),
 "Select": ("Choose one of several options.", {"label": s("Field label."), "options": opts, "value": s("Bound data path."), "style": enum("radio up to 4 options, dropdown for more, chips for filters.", "dropdown", "radio", "chips")}, ["label", "options", "value"], 1, "select, radio-group | Select, Radio | Select, Radio | Picker | Select, RadioGroup"),
 "CheckBox": ("Agree, or opt in on a form.", {"label": s("Statement being accepted."), "value": boo("Bound data path.")}, ["label", "value"], 1, "checkbox | Checkbox | Checkbox | Toggle | CheckBoxGroup"),
 "Switch": ("Setting that applies at once.", {"label": s("Setting name."), "value": boo("Bound data path."), "description": s("What it does.")}, ["label", "value"], 0, "switch | Switch | Switch | Toggle | SwitchGroup"),
 "Slider": ("Approximate number in a range.", {"label": s("Field label."), "value": num("Bound data path."), "min": {"type": "number", "description": "Lowest value."}, "max": {"type": "number", "description": "Highest value."}}, ["label", "value", "min", "max"], 1, "slider | Slider | Slider | Slider | Slider"),
 "DatePicker": ("Pick a date or time.", {"label": s("Field label."), "value": s("Bound data path, ISO 8601."), "mode": enum("What to pick.", "date", "time", "datetime")}, ["label", "value"], 1, "date-picker | DatePicker | Date picker | DatePicker | DatePicker"),
 "Metric": ("One headline number.", {"label": s("What is measured."), "value": s("Formatted value with unit."), "change": s("Change, e.g. +5%."), "tone": enum("Is the change good or bad?", *TONE), "trend": live({"type": "array", "items": {"type": "number"}}, "Recent values, drawn as a small line."), "status": status}, ["label", "value"], 0, "card | Statistic | Card | Gauge | MetricIndicator"),
 "Table": ("Compare records across the same fields.", {"columns": strs("Column headings."), "rows": live({"type": "array", "items": {"type": "array", "items": {"type": "string"}}}, "One list of cell strings per row, same length as columns."), "status": status}, ["columns", "rows"], 0, "table | Table | Data table | Table | Table"),
 "ListItem": ("One entry in a list of people, files, orders...", {"title": s("Main text."), "description": s("Second line."), "meta": s("Right-hand text, e.g. price or time."), "action": act("What happens on press.")}, ["title"], 0, "item | List.Item | List item | List row | ListItem"),
 "Progress": ("Completion of a known amount.", {"label": s("What is progressing."), "value": num("0 to 100.")}, ["label", "value"], 0, "progress | Progress | Progress | ProgressView | none"),
 "Alert": ("Message the user must notice.", {"title": s("What happened."), "message": s("What to do about it."), "tone": enum("Severity.", "info", "success", "warning", "danger")}, ["title"], 0, "alert | Alert | none | Alert | Callout"),
 "Steps": ("Ordered stages, e.g. order tracking.", {"items": strs("Stage names in order."), "current": {"type": "integer", "minimum": 0, "description": "Index of the active stage, from 0."}}, ["items", "current"], 0, "none | Steps | Stepper | none | Steps"),
}

# Charts. One typed component per chart, all sharing labels + series, so the
# model learns one data shape. Equivalents: shadcn (Recharts) | ECharts | Vega-Lite | OpenUI
nums = lambda d: live({"type": "array", "items": {"type": "number"}}, d)
series = live({"type": "array", "minItems": 1, "maxItems": 6,
          "items": {"type": "object", "additionalProperties": False, "required": ["name", "values"],
                    "properties": {"name": {"type": "string", "description": "Legend name."}, "values": live({"type": "array", "items": {"type": ["number", "null"]}}, "One plain number per label, or null where the source gives none.")}}}, "One entry per line, bar group or shape.")
points = live({"type": "array", "minItems": 1, "maxItems": 6,
          "items": {"type": "object", "additionalProperties": False, "required": ["name", "points"],
                    "properties": {"name": {"type": "string", "description": "Legend name."},
                                   "points": {"type": "array", "description": "[x, y] pairs.", "items": {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "number"}}}}}}, "One entry per group.")
title = s("States what the chart shows, with the period.")
unit = {"type": "string", "description": "Unit for every value, e.g. $, %, ms, kg."}
axes = {"xLabel": s("X axis name."), "yLabel": s("Y axis name.")}
CHARTS = {
 "LineChart": ("Change over time, 4 or more points.", {"title": title, "labels": strs("Time labels in order."), "series": series, "variant": enum("area for volume, stackedArea for parts of a total.", "line", "area", "stackedArea"), "unit": unit, **axes}, ["title", "labels", "series"], "LineChart, AreaChart | line | line, area | LineChart, AreaChart"),
 "BarChart": ("Compare categories.", {"title": title, "labels": strs("Category names."), "series": series, "variant": enum("stacked for parts of a total, percent for shares.", "grouped", "stacked", "percent"), "orientation": enum("horizontal for long names or rankings.", "vertical", "horizontal"), "unit": unit, **axes}, ["title", "labels", "series"], "BarChart | bar | bar | BarChart, HorizontalBarChart"),
 "ComboChart": ("An amount and a rate over the same labels.", {"title": title, "labels": strs("Shared labels."), "bars": series, "lines": series, "barUnit": unit, "lineUnit": unit}, ["title", "labels", "bars", "lines"], "ComposedChart | bar + line | layer | none"),
 "PieChart": ("Shares of one whole, 2 to 6 slices.", {"title": title, "labels": strs("Slice names."), "values": nums("One number per slice."), "variant": enum("Shape.", "donut", "pie"), "unit": unit}, ["title", "labels", "values"], "PieChart | pie | arc | PieChart"),
 "ScatterChart": ("Relationship between two numbers.", {"title": title, "series": points, **axes}, ["title", "series", "xLabel", "yLabel"], "ScatterChart | scatter | point | ScatterChart"),
 "Heatmap": ("Intensity across two categories, e.g. day by hour.", {"title": title, "xLabels": strs("Column names."), "yLabels": strs("Row names."), "values": live({"type": "array", "items": {"type": "array", "items": {"type": "number"}}}, "One list per yLabel, one number per xLabel."), "unit": unit}, ["title", "xLabels", "yLabels", "values"], "none | heatmap | rect | none"),
 "RadarChart": ("Compare 1 to 3 things on 4 to 8 scores of the same scale.", {"title": title, "labels": strs("Score names."), "series": series, "max": {"type": "number", "description": "Top of the scale."}}, ["title", "labels", "series", "max"], "RadarChart | radar | none | RadarChart"),
 "FunnelChart": ("Drop-off through ordered stages.", {"title": title, "labels": strs("Stages, first to last."), "values": nums("One number per stage."), "unit": unit}, ["title", "labels", "values"], "FunnelChart | funnel | none | none"),
 "Gauge": ("One value against a limit or target.", {"title": title, "value": num("Current value."), "min": {"type": "number", "default": 0, "description": "Lowest value."}, "max": {"type": "number", "description": "Limit."}, "target": {"type": "number", "description": "Goal marker."}, "unit": unit}, ["title", "value", "max"], "RadialBarChart | gauge | arc | RadialChart"),
}

INSTRUCTIONS = """Build the smallest interface that fully answers the request.

1. Structure: the root is a Column. Start with one h1 Heading. Put related items in a Card. Use Grid for metrics and equal tiles.
2. Actions: at most one primary Button per surface. Put it last. Labels start with a verb ("Save changes", not "OK"). Use danger only when something is deleted or cancelled, and confirm it in a Modal.
3. Forms: every input has a label and its value is bound to a data path. Placeholders are examples, never labels. Add checks to required fields. Ask only for what the request needs. The submit Button's event sends every field.
4. Choices: Select with radio for up to 4 options, dropdown for more. Switch applies at once; CheckBox waits for submit.
5. Data: Metric for one number, Table to compare records, ListItem for simple entries, a chart for a pattern across numbers. Never repeat the same data in two of them.
6. Meaning: never rely on tone alone; the words must say it too. Every Image has alt text.
7. Content: use the facts in the request. Do not invent personal data, prices or links.
8. Charts: pick by the question. Over time: LineChart. Between categories: BarChart. Share of a whole: PieChart. Amount with a rate: ComboChart. Two numbers related: ScatterChart. Day by hour: Heatmap. Stage drop-off: FunnelChart. Against a limit: Gauge. Several scores: RadarChart. With 3 or fewer numbers use Metric, not a chart.
9. Chart data: values are plain numbers in the same order as labels, one per label. Put the unit in unit, never in the values ("$12k" is wrong, 12000 with unit "$" is right). Never invent data; if the request has no numbers, bind to a data path or use clearly labelled sample data.
10. States: when data is live, bind it to a data path and bind status beside it, so the component can show loading, empty and error. For a filter, bind a Select to a path and have its data follow that path. To change data later, update the data path; do not write the component again.
11. Use only the components and properties listed. Never write colours, fonts, sizes, HTML or CSS; the app's design system decides those."""

basic = json.load(open(sys.argv[1]))
ALL = {**C, **{n: (u, {**p, "status": status}, r, 0, e) for n, (u, p, r, e) in CHARTS.items()}}
comps = {}
for name, (use, props, req, checks, _) in ALL.items():
    body = {"type": "object", "properties": {"component": {"const": name}, **props}, "required": ["component", *req]}
    comps[name] = {"type": "object", "description": use, "allOf": [{"$ref": CT + "Checkable"}, body]} if checks else {**body, "description": use}
cat = {"$schema": basic["$schema"], "$id": ID, "protocolVersion": "1.0", "title": "Core UI Catalog",
       "description": "Design-system-neutral components for a small local model.", "catalogId": ID,
       "instructions": INSTRUCTIONS, "components": comps, "functions": basic["functions"],
       "$defs": {"anyComponent": {"oneOf": [{"$ref": f"#/components/{n}"} for n in ALL], "discriminator": {"propertyName": "component"}},
                 "anyFunction": basic["$defs"]["anyFunction"]}}
(HERE / "catalog.json").write_text(json.dumps(cat, indent=2) + "\n")
rows = "\n".join(f"| {n} | {v[0]} | " + " | ".join(x.strip() for x in v[4].split("|")) + " |" for n, v in C.items())
crows = "\n".join(f"| {n} | {v[0]} | " + " | ".join(x.strip() for x in v[3].split("|")) + " |" for n, v in CHARTS.items())
(HERE / "SOURCES.md").write_text(f"""# Where each component comes from

Generated by `build_catalog.py`. The model learns the left-hand names only. The app maps each one to a design system.
The Ant Design, shadcn and OpenUI names were checked against their repos on 22 December 2026. The Material and Apple names are from general knowledge and still need checking.

| Ours | Use | shadcn/ui | Ant Design | Material | Apple | OpenUI |
| --- | --- | --- | --- | --- | --- | --- |
{rows}

## Charts

| Ours | Use | shadcn/ui (Recharts) | ECharts | Vega-Lite | OpenUI |
| --- | --- | --- | --- | --- | --- |
{crows}

Suggested renderer: Apache ECharts, which has a series type for every chart above. Chart names in this table were checked against each repo, except that shadcn/ui is listed by the Recharts component it builds on.

## Licences

shadcn/ui, Ant Design and OpenUI are MIT; Material Web is Apache 2.0. ECharts is Apache 2.0, Recharts is MIT, Vega-Lite is BSD-3-Clause. Apple's guidelines are copyrighted text, so the rules in the catalog are our own wording and no Apple text goes into the training data.
""")
print(len(C), "UI components +", len(CHARTS), "charts")
