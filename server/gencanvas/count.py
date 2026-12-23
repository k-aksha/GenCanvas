"""Counts how often a word appears. The model only sees a few passages, so it cannot count; this reads every page."""
from __future__ import annotations

import re
import unicodedata

_ASKS = re.compile(r"\bhow (many times?|often)\b|\bnumber of (times|mentions|occurrences)\b|\bcount\b.*\b(words?|mentions?|times|occurrences)\b"
                   r"|\bmention\w*\b.*\bmost\b", re.I)
_QUOTED = re.compile(r"[\"“‘']([^\"”’']{1,60})[\"”’']")
_END = r"(?=\s+(?:is|are|was|were|has|have|been|being|gets?|appears?|appeared|appearing|occurs?|occurred|mentioned|used|written|the most|most|in|on|across|per|throughout|within|come|comes|shows?)\b|\s*[?.!,]|\s*$)"
_NAMED = [
    re.compile(r"\b(?:words?|terms?|names?|phrases?)\s+(?!is\b|are\b|appears?\b|mentioned\b)(.{1,60}?)" + _END, re.I),
    re.compile(r"\b(?:mentions?|mentioning|occurrences|mentions)\s+(?:of\s+)?(?!in\b|is\b|are\b)(.{1,60}?)" + _END, re.I),
    re.compile(r"\btimes?\s+(?:(?:is|are|was|were|does|do|did|has|have)\s+)?(.{1,60}?)\s+(?:is |are |was |were |been )?(?:mentioned|appears?|appeared|occurs?|used|written|comes? up)\b", re.I),
    re.compile(r"\boften\s+(?:is|are|was|were|does|do|did)\s+(.{1,60}?)\s+(?:mentioned|appear|occur|used|come up)\b", re.I),
]


def plain(s: str) -> str:
    """'Allāh’s' -> "allah's", so spelling marks do not hide a match."""
    s = unicodedata.normalize("NFKD", s.replace("’", "'").replace("‘", "'"))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def term(question: str) -> str | None:
    """The word to count, or None when this is not a counting question."""
    if not _ASKS.search(question):
        return None
    if m := _QUOTED.search(question):
        return m[1].strip()
    for pattern in _NAMED:
        if m := pattern.search(question):
            found = re.sub(r"^(the|a|an)\s+(word|term|name|phrase)\s+|^the\s+", "", m[1].strip(" \"'“”‘’"), flags=re.I).strip()
            if found:
                return found
    return None


def find(query: str, pages: list[tuple[int | None, str]], around: int = 90) -> dict | None:
    """How often a phrase occurs (from the start of a word, so it works while typing) and the first place it does."""
    words = plain(query).split()
    if not words:
        return None
    pattern = re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, words)))
    total, first = 0, None
    for page, text in pages:
        n = len(pattern.findall(plain(text)))
        total += n
        if n and first is None:
            text = " ".join(text.split())
            at = [i for i, c in enumerate(text) for _ in plain(c)]  # plain text can be shorter or longer than the original
            m = pattern.search("".join(plain(c) for c in text))
            if m:
                a, b = at[m.start()], at[m.end() - 1] + 1
                first = {"page": page, "before": text[max(0, a - around):a], "match": text[a:b], "after": text[b:b + around]}
    return {"count": total, **(first or {})} if total else None


def occurrences(word: str, text: str) -> int:
    body = r"\s+".join(re.escape(w) for w in plain(word).split())
    return len(re.findall(rf"(?<!\w){body}(?!\w)", plain(text)))
