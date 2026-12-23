"""Catches an answer the sources may not support. Code raises the doubt; the model gets one more try, with the doubt stated.

It never refuses on wording alone: people and documents use different words for the same thing. The answer is held back
only if the model then cannot copy a passage or cell that states it.
"""
from __future__ import annotations

import json
import re

from . import ask
from .count import plain
from .models import fill_form
from .harness import _MOST, words

_KIND = re.compile(r"\b(which|whose) (\w+)", re.I)
_WEEKDAY = re.compile(r"(mon|tues|wednes|thurs|fri|satur|sun)days?$", re.I)
_NAME = re.compile(r"\b[A-Z]{1,3}-?\d+\b|(?<=[a-z,:] )[A-Z][a-z]{2,}(?: [A-Z][a-z]+)*|^[A-Z][\w-]+(?=:)")

ASK_AGAIN = """Check one answer before it is shown.
Question: {question}
Problem: {problem}
quote: copy the exact words or table row from above that state the answer to this question. Leave it empty if nothing above states it. A fact about something else is not an answer.
stated: true only if the quote answers this question."""
FORM = {"type": "object", "properties": {"quote": {"type": "string"}, "stated": {"type": "boolean"}}, "required": ["quote", "stated"]}


PROVE = """Check one answer before it is shown.
Question: {question}
Answer: {answer}
Problem: a quick check did not see the answer above. It may be there in other words, or it may be missing.
wanted: in a few words, the exact thing the question asks for.
quote: copy the words or table row from above that the answer rests on.
gives: what the quote states, in a few words.
stated: true if the quote gives the thing wanted, even in other words, or is a rule that settles this case. false if it is about something else, for example a different time, person, price or place."""
PROOF = {"type": "object", "properties": {"wanted": {"type": "string"}, "quote": {"type": "string"}, "gives": {"type": "string"}, "stated": {"type": "boolean"}}, "required": ["wanted", "quote", "gives", "stated"]}


FIND = """Check whether the passages and tables above answer this question: {question}
Examples of the difference:
- The text says "The cafe shuts at six". Asked "When does the cafe shut?": six. Asked "When does the cafe open?": not stated.
- A row says "Roof | £900 | 3 days". Asked "What did the roof cost?": £900. Asked "Who mended the roof?": not stated.
- The text says "Under-fives travel free". Asked "Does my baby need a fare?": no, under-fives travel free.
asked: the exact thing asked for, in a few words, such as "the name of the driver" or "the opening time".
short: that exact thing, copied from above, or "not stated" if the text above only says something related."""
FOUND = {"type": "object", "properties": {"asked": {"type": "string"}, "short": {"type": "string"}}, "required": ["asked", "short"]}
_NOTHING = re.compile(r"\bnot (stated|specified|given|mentioned|provided)\b|^\W*$", re.I)
_AMOUNT = re.compile(r"\bhow (much|many|long|old|big|far|heavy|deep|tall|wide|high)\b|\bwhat (does|do|did|is|was) .*\b(cost|price|fee)\b", re.I)
_NUMBER = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|(twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|half|quarter|third|an?|single|couple|dozen|once|twice|no|none|nothing|never|free|zero|unlimited|until)\b", re.I)
_OPEN = re.compile(r"\b(who|whom|whose|which|what|where|when|how)\b", re.I)


def find(model, question: str, hits: list, tables: list) -> str | None:
    """The bare answer as the sources give it, "" if they do not state it, None if the model's reply was cut off."""
    try:
        r = fill_form(model, ask.RULES, f"{ask.sources_text(hits, tables)}\n\n{FIND.format(question=question)}", FOUND, 160)
    except json.JSONDecodeError:
        return None  # a long reply is a list or an explanation, not a missing answer
    return "" if _NOTHING.search(r["short"]) else r["short"].strip()


def missing(question: str, short: str) -> str | None:
    """Why a bare answer does not answer the question, or None. A related fact gives itself away by its form."""
    if not short:
        return "the sources do not state what was asked"
    if _AMOUNT.search(question) and not _NUMBER.search(short):
        return "the question asks for an amount, and the closest text gives none"
    if _OPEN.search(question) and not re.search(r"\bor\b", question, re.I) and not _NUMBER.search(short) and words(short) and words(short) <= words(question):
        return "the closest text only repeats the question"
    return None


def closest(answer: str, hits: list, tables: list) -> tuple | None:
    """The sentence a held-back answer came from, and its passage. None when it came from a table."""
    for s in ask.support(answer, hits, limit=1):
        quote = s["match"].strip()
        if len(quote.split()) > 3 and not any(_copied(quote, ask._describe(t)) or plain(t.title) in plain(quote) for t in tables):
            return quote, next(h for h in hits if _copied(quote, h.text))
    return None


def doubt(p: dict, question: str, hits: list, tables: list) -> str | None:
    """The exact problem with an answer, or None."""
    if not p["found"]:
        return None
    sources = ask.sources_text(hits, tables)
    have = words(sources)
    # A rule for weekdays covers Tuesday without naming it.
    lost = [n for n in dict.fromkeys(_NAME.findall(question)) if not _WEEKDAY.match(n) and plain(n) not in plain(sources) and not words(n) <= have]
    if lost:
        return f"{', '.join(lost)} is not named anywhere above."
    t = next((x for x in tables if x.id == p["table"]), None)
    if p["view"] == "Metric" and (kind := _KIND.search(question)):
        w = next(iter(words(kind[2])), "")
        if len(w) > 3 and not any(h.startswith(w[:5]) for h in have):
            return f"the word {kind[2]} does not appear above."
    if p["view"] != "Metric":
        return None
    if t is None:
        return "no table was chosen, but the answer claims a single figure."
    if p["row"] and p["row"] not in t.labels:
        return f"{p['row']} is not in table {t.id}."
    if p["row"] and len(t.rows) > 1 and not _MOST.search(question) and not ask._TOTAL.match(p["row"]):
        row = next(r for r in t.rows if r[0][0] == p["row"])
        if not words(" ".join(c[0] for c in row)) & words(question):
            return f"the answer uses the row {p['row']} of table {t.id}, which the question does not name."
    return None


def stands(model, problem: str, question: str, hits: list, tables: list) -> bool:
    """One more try with the problem stated. The quote must really be in the sources."""
    sources = ask.sources_text(hits, tables)
    try:
        r = fill_form(model, ask.RULES, f"{sources}\n\n{ASK_AGAIN.format(question=question, problem=problem)}", FORM, 160)
    except json.JSONDecodeError:
        return True  # cut off: this check is helpful, not essential
    return bool(r["stated"] and _copied(r["quote"], sources))


def _copied(quote: str, source: str) -> bool:
    squash = lambda s: " ".join(re.findall(r"[a-z0-9.%]+", plain(s)))
    return len(squash(quote)) > 2 and squash(quote) in squash(source)


def prove(model, question: str, answer: str, hits: list, tables: list) -> tuple[bool, tuple | None]:
    """For an answer that the quick check before it called missing: (does it stand, the closest text and its passage).

    The quick check is often wrong when a question uses other words than the document, so it is not the last word.
    """
    sources = ask.sources_text(hits, tables)
    r = fill_form(model, ask.RULES, f"{sources}\n\n{PROVE.format(question=question, answer=answer)}", PROOF, 260)
    quote = " ".join(r["quote"].split())
    if not _copied(quote, sources):
        return False, None
    hit = next((h for h in hits if _copied(quote, h.text)), None)
    return r["stated"], (quote, hit) if hit and len(quote.split()) > 3 and not any(_copied(quote, ask._describe(t)) for t in tables) else None
