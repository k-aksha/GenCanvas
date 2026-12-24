"""The steps around an answer: split the question, search, judge what came back, search again if it is weak.

The small model does two narrow jobs here, each with a fixed form to fill in. Everything else is code.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor

from . import ask as asking
from . import compare
from .models import Model, fill_form

MAX_PARTS = 3
_COMPOUND = re.compile(r"\?.*\w.*\?|;|\b(and|also|plus|then|as well as|versus|vs)\b", re.I | re.S)
_ASKING = re.compile(r"\b(what|who|whom|when|where|why|how|which|does|do|did|is|are|was|were|can|show|list|compare|plot|explain|summari[sz]e|give|tell|count|break)\b", re.I)

SPLIT = """Decide whether a question about documents is really several separate questions.
Split it only when it asks for different things that would be looked up in different places.
Keep it as one when the parts belong in one chart or one explanation: "Show revenue and margin by quarter", "Compare 2024 and 2025", "Who did it and when?" are each one question.
Write each part as a complete question that makes sense alone: replace "it", "they" and "that" with the name.
Use the asker's own words and add nothing."""

JUDGE = """Before planning, judge the passages and tables above against this question: {question}
passages: the numbers, counting from 1, of the passages that help answer it.
covered: yes if the passages or tables state the answer, partly if something asked for is missing, no if they do not say.
search: if not yes, up to six other words an author might have used for what is missing. Otherwise empty."""


def _form(model: Model, system: str, user: str, schema: dict, limit: int) -> dict | None:
    try:
        return fill_form(model, system, user, schema, limit)
    except json.JSONDecodeError:
        return None  # cut off: these steps are helpful, not essential


COMPARE = """You set two documents side by side, using only the text given. Make a separate row for every single fact, such as a price, a period of time, a deadline, a day or a penalty.
"aspect" is a short name for that one fact, two or three words, never a name or address from either document: the same words must fit both sides. "first" is what the First text says about it and "second" what the Second text says about the same thing, a few words each, with figures copied exactly. Never put a whole sentence or document in a cell.
If a text does not say, write "Not found". Never carry a fact from one side to the other."""


class Helper:
    """The model's three extra jobs."""

    def __init__(self, models):
        self.models = models  # looked up each time, because the user can switch models

    def split(self, question: str) -> list[str]:
        # Two things to look up need two question words, so most questions skip this call.
        if not _COMPOUND.search(question) or len(_ASKING.findall(question)) < 2:
            return [question]
        schema = {"type": "object", "properties": {"separate": {"type": "boolean"}, "parts": {"type": "array", "minItems": 1, "maxItems": MAX_PARTS, "items": {"type": "string"}}},
                  "required": ["separate", "parts"]}
        r = _form(self.models.current, SPLIT, f"Question: {question}", schema, 200)
        parts = [p.strip() for p in (r or {}).get("parts", []) if len(p.split()) > 1]
        return parts if r and r["separate"] and len(parts) > 1 else [question]

    def judge(self, question: str, hits: list, tables: list) -> dict | None:
        schema = {"type": "object", "properties": {
            "passages": {"type": "array", "maxItems": 10, "items": {"type": "integer"}},
            "covered": {"enum": ["yes", "partly", "no"]}, "search": {"type": "string"}}, "required": ["passages", "covered", "search"]}
        # Same opening as the plan that follows, so the model does not read the passages twice.
        return _form(self.models.current, asking.RULES, f"{asking.sources_text(hits, tables)}\n\n{JUDGE.format(question=question)}", schema, 120)


    def compare(self, topic: str, first: str, first_text: str, second: str, second_text: str) -> list[dict]:
        cell = {"type": "string", "maxLength": 60}
        schema = {"type": "object", "properties": {"rows": {"type": "array", "maxItems": compare.ROWS, "items": {
            "type": "object", "properties": {"aspect": {"type": "string", "maxLength": 30}, "first": cell, "second": cell}, "required": ["aspect", "first", "second"]}}}, "required": ["rows"]}
        about = f" Compare them on: {topic}." if topic else ""
        r = _form(self.models.current, COMPARE, f"First: {first}\n{first_text}\n\nSecond: {second}\n{second_text}\n\n{about}".strip(), schema, 500)
        return (r or {}).get("rows", [])


class NoHelper:
    def split(self, question):
        return [question]

    def judge(self, question, hits, tables):
        return None

    def compare(self, topic, first, first_text, second, second_text):
        return []


def gather(parts: list[str], search, helper, tables: list, say) -> list[dict]:
    """Evidence for each part: {question, hits, tables, searches, covered}.

    `search(text)` returns the best passages for a text. The searches run side by side; the model takes one part at a time.
    """
    say("Searching your documents" if len(parts) == 1 else f"Searching for {len(parts)} things at once")
    with ThreadPoolExecutor(max_workers=max(1, len(parts))) as pool:
        found = list(pool.map(search, parts))
    out = []
    for i, (question, hits) in enumerate(zip(parts, found), 1):
        of = f" for part {i} of {len(parts)}" if len(parts) > 1 else ""
        near = asking.rank_tables(question, tables, hits)
        searches = [question]
        say(f"Checking the evidence{of}")
        verdict = helper.judge(question, hits, near)
        words = " ".join((verdict or {}).get("search", "").split()[:8])
        if verdict and verdict["covered"] != "yes" and words:
            say(f"Searching again for “{words}”")
            searches.append(words)
            seen = {h.chunk_id for h in hits}
            new = [h for h in search(words) if h.chunk_id not in seen][:4]
            if new:
                useful = [hits[n - 1] for n in dict.fromkeys(verdict["passages"]) if 0 < n <= len(hits)]
                hits = (useful + [h for h in hits if h not in useful])[:5] + new
                near = asking.rank_tables(f"{question} {words}", tables, hits)
                say(f"Checking the new evidence{of}")
                verdict = helper.judge(question, hits, near) or verdict
        out.append({"question": question, "hits": hits, "tables": near, "searches": searches, "covered": (verdict or {}).get("covered")})
    return out
