"""Cutting text into passages. These are properties that must hold for any document, not copies of what the code returns."""
import random

import pytest
from gencanvas.rag_pipeline.chunk import chunk_blocks
from gencanvas.rag_pipeline.parse import Block

LIMIT, OVERLAP = 220, 40


def numbered(sizes):
    """Paragraphs of the given sizes, in which every word is different."""
    n = iter(range(10**6))
    return ["\u0020".join(f"w{next(n)}" for _ in range(s)) for s in sizes]


def body(c):
    return c.text[len(c.heading) + 1:].split() if c.heading else c.text.split()


rnd = random.Random(7)
SHAPES = {
    "short paragraphs": [30] * 40, "paragraphs just under the limit": [200] * 6, "one enormous paragraph": [3000],
    "enormous between small": [50, 900, 50], "exactly the limit": [220, 220], "one word over": [221], "mixed": [rnd.randint(1, 400) for _ in range(30)],
}


@pytest.fixture(params=SHAPES.values(), ids=SHAPES.keys())
def cut(request):
    paras = numbered(request.param)
    return paras, chunk_blocks([Block("# Terms\n\n" + "\n\n".join(paras), 3)], LIMIT, OVERLAP)


def test_no_word_is_lost_and_the_order_is_kept(cut):
    paras, chunks = cut
    seen = list(dict.fromkeys(w for c in chunks for w in body(c)))
    assert seen == " ".join(paras).split()


def test_no_passage_is_longer_than_the_limit(cut):
    assert max(len(body(c)) for c in cut[1]) <= LIMIT


def test_neighbouring_passages_overlap_so_a_sentence_is_never_cut_off_from_its_start(cut):
    for a, b in zip(cut[1], cut[1][1:]):
        assert body(b)[:OVERLAP] == body(a)[-OVERLAP:]


def test_passages_know_their_page_heading_and_place(cut):
    assert {(c.page, c.heading) for c in cut[1]} == {(3, "Terms")}
    assert [c.ord for c in cut[1]] == list(range(len(cut[1])))


def test_each_passage_carries_the_headings_above_it_and_no_others():
    text = "# Handbook\n\nWelcome.\n\n## Leave\n\nTwenty days.\n\n### Sick leave\n\nCall by nine.\n\n## Travel\n\nBook early.\n\n# Contacts\n\nAsk Priya."
    got = {body(c)[0]: c.heading for c in chunk_blocks([Block(text)], LIMIT, OVERLAP)}
    assert got == {"Welcome.": "Handbook", "Twenty": "Handbook > Leave", "Call": "Handbook > Leave > Sick leave", "Book": "Handbook > Travel", "Ask": "Contacts"}


@pytest.mark.parametrize("text", ["# Office closed on Friday", "# Hours\n\n## Fire exit is behind the lift\n\n## Lunch\n\nAt noon."])
def test_a_heading_with_nothing_under_it_can_still_be_found(text):
    everything = " ".join(c.text for c in chunk_blocks([Block(text)], LIMIT, OVERLAP))
    assert "Friday" in everything or "Fire exit" in everything


def test_text_from_two_pages_never_shares_a_passage():
    chunks = chunk_blocks([Block("Alpha " * 30, 1), Block("Beta " * 30, 2)], LIMIT, OVERLAP)
    assert [(c.page, set(c.text.split())) for c in chunks] == [(1, {"Alpha"}), (2, {"Beta"})]


def test_nothing_in_nothing_out():
    assert chunk_blocks([Block(""), Block("  \n\n ")], LIMIT, OVERLAP) == []
