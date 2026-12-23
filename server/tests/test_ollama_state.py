"""The promise: someone without Ollama is told to install it, someone who has it is never told to install it again,
and "ready" is said only when Ollama and both models are really there."""
import pytest

from gencanvas.models import Models


def state(names=None, installed=True, saved=None):
    """names=None: Ollama does not answer."""
    def fetch(url, body=None, **_):
        if names is None:
            raise ConnectionRefusedError
        assert url.endswith("/api/tags")
        return {"models": [{"name": n} for n in names]}
    return Models("http://127.0.0.1:11434", "gemma4-e2b-base", "embeddinggemma", saved=saved, fetch=fetch).setup(on_disk=lambda: installed)


BOTH = ["gemma4-e2b-base:latest", "embeddinggemma:latest"]
def here(s): return {m["name"]: m["here"] for m in s["models"]}


def test_not_on_the_computer():
    s = state(installed=False)
    assert (s["ollama"], s["ready"]) == ("missing", False)


def test_installed_but_not_open_is_not_called_missing():
    s = state(installed=True)
    assert (s["ollama"], s["ready"]) == ("stopped", False)


@pytest.mark.parametrize("installed", [True, False])
def test_without_ollama_nothing_is_claimed_about_the_models(installed):
    assert here(state(installed=installed)) == {"embeddinggemma": None, "gemma4-e2b-base": None}


def test_one_that_answers_is_there_even_if_its_program_cannot_be_found():
    s = state(BOTH, installed=False)
    assert (s["ollama"], s["ready"]) == ("running", True) and here(s) == {"embeddinggemma": True, "gemma4-e2b-base": True}


@pytest.mark.parametrize("names,missing", [([], ["embeddinggemma", "gemma4-e2b-base"]), (BOTH[:1], ["embeddinggemma"]), (BOTH[1:], ["gemma4-e2b-base"]),
                                           (["embeddinggemma:latest", "gemma4-e2b-base-old:latest"], ["gemma4-e2b-base"])])
def test_each_model_is_named_as_there_or_missing(names, missing):
    s = state(names)
    assert s["ollama"] == "running" and s["ready"] is False and here(s) == {n: n not in missing for n in ("embeddinggemma", "gemma4-e2b-base")}


def test_the_model_someone_chose_is_the_one_that_counts():
    assert state(["embeddinggemma:latest", "other:4b"], saved="other:4b")["ready"] is True
    assert here(state(BOTH, saved="other:4b")) == {"embeddinggemma": True, "other:4b": False}
