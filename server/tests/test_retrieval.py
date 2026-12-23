"""Does the real search model find the right passage? The questions avoid the passages' own words where they can.

Needs Ollama with embeddinggemma. The bar was set before the first run: the right passage must be in the first three.
"""
import json
import urllib.request
from dataclasses import replace

import pytest
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.service import Service

PASSAGES = {
    "leave": "Staff may bring forward five unused holiday days into the next year. They lapse on 31 March.",
    "sick": "If you are ill, telephone your manager before nine. A doctor's certificate is needed after seven days.",
    "parental": "New mothers and fathers receive eighteen weeks away on full pay after a birth or adoption.",
    "remote": "Employees can work from home on Mondays and Fridays if their team lead agrees.",
    "expenses": "Meals on business trips are reimbursed up to 35 pounds a day. Keep every receipt.",
    "mileage": "Driving your own car for work is repaid at 45 pence for each mile.",
    "password": "Change your login secret every ninety days and never share it with colleagues.",
    "laptop": "Report a lost or stolen computer to the help desk within one hour so it can be wiped.",
    "fire": "When the alarm sounds, leave by the nearest stairs and gather at the oak tree. Do not use the lift.",
    "visitors": "Guests must sign in at reception and wear a badge at all times.",
    "acme": "The agreement with Acme can be ended by giving ninety days written notice.",
    "bolt": "The agreement with Bolt can be ended by giving thirty days written notice.",
    "latefee": "Customers who settle an invoice after the due date are charged two percent a month.",
    "refund": "Goods can be sent back within fourteen days for the full purchase price.",
    "warranty": "Faulty pumps are repaired free of charge for three years from delivery.",
    "harvest": "The wheat was cut two weeks early because of the dry summer.",
    "bees": "The hives produced less honey after the lime trees were felled.",
    "bread": "Let the dough rest overnight in a cool place, then bake it for forty minutes.",
    "bridge": "The old crossing was washed away by the flood of 1894 and rebuilt in iron.",
    "caliph": "The assembly in Ankara abolished the caliphate in March 1924 and sent the last holder into exile.",
}
QUESTIONS = [
    ("How much vacation can I carry over?", "leave"), ("What do I do when I'm not feeling well?", "sick"), ("How long can a dad take off with a new baby?", "parental"),
    ("Which days may I stay at home and work?", "remote"), ("What is the food allowance when travelling?", "expenses"), ("Do I get petrol money for using my own vehicle?", "mileage"),
    ("How often should I update my passcode?", "password"), ("Someone took my notebook PC, who do I tell?", "laptop"), ("Where do we meet in an evacuation?", "fire"),
    ("What are the rules for people who come to see us?", "visitors"), ("How do we cancel the Acme contract?", "acme"), ("How do we cancel the Bolt contract?", "bolt"),
    ("What happens if a client pays late?", "latefee"), ("Can a buyer return something?", "refund"), ("Is a broken pump covered?", "warranty"),
    ("Why did the crop come in ahead of time?", "harvest"), ("What made the honey yield drop?", "bees"), ("How long does the loaf go in the oven?", "bread"),
    ("What destroyed the first bridge?", "bridge"), ("When did the office of caliph come to an end?", "caliph"),
]


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    cfg = Config.from_env()
    try:
        with urllib.request.urlopen(f"{cfg.ollama_url}/api/tags", timeout=2) as r:
            if not any(m["name"].startswith(cfg.embed_model) for m in json.load(r)["models"]):
                pytest.skip("the search model is not installed")
    except OSError:
        pytest.skip("Ollama is not running")
    d = tmp_path_factory.mktemp("library")
    files = []
    for name, text in PASSAGES.items():
        files.append(d / f"{name}.txt")
        files[-1].write_text(text)
    svc = Service(replace(cfg, home=d / "rag"))
    assert svc.ingest("docs", files).failed == []
    return svc


@pytest.mark.parametrize("question,want", QUESTIONS, ids=[w for _, w in QUESTIONS])
def test_the_right_passage_is_in_the_first_three(library, question, want):
    assert want in [h.title for h in library.search("docs", question, k=3)]


@pytest.mark.parametrize("name", ["acme", "bolt"])
def test_two_near_identical_contracts_are_told_apart(library, name):
    assert library.search("docs", f"What notice does {name.title()} need?", k=1)[0].title == name
