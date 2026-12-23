"""Every call to a language model goes through here.

Local models run in Ollama. Online ones ("Bring your model") are built but switched off: they work only when the
server starts with GENCANVAS_ONLINE=1. They have been tested against stand-ins, not yet with a real key.
Before switching them on for everyone: decide where keys are kept (now: in memory, forgotten on restart), and change
"Your files never leave it" in app/src/main.tsx, which is only true for local models.
"""
from __future__ import annotations

import json
import os
import shutil
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

LIMIT = 6_000_000_000  # what the whole product should fit in


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    url: str
    key: str = field(default="", repr=False)  # never printed, logged or sent back to the page


def _get(url: str, body: dict | None = None, timeout: float = 5, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _ollama_body(model: Model, system: str, user: str, schema: dict, limit: int) -> dict:
    return {"model": model.name, "stream": False, "think": False, "keep_alive": "10m", "format": schema,
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": limit},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}


def _ollama(model: Model, system: str, user: str, schema: dict, limit: int) -> str:
    return _get(f"{model.url}/api/chat", _ollama_body(model, system, user, schema, limit), timeout=180)["message"]["content"]


def _ollama_until(model: Model, system: str, user: str, schema: dict, limit: int, enough) -> dict:
    """The same call, read as it is written. Leaving early closes the connection, and Ollama then stops writing."""
    body = {**_ollama_body(model, system, user, schema, limit), "stream": True}
    req = urllib.request.Request(f"{model.url}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    text = ""
    with urllib.request.urlopen(req, timeout=180) as r:
        for line in r:
            piece = json.loads(line)
            if "error" in piece:
                raise OSError(piece["error"])
            text += piece.get("message", {}).get("content", "")
            if (done := enough(text)) is not None:
                return done
    return json.loads(text)


def _strict(schema: dict) -> dict:
    """The same form with only what every online provider accepts: a type on every field, closed objects, no length limits."""
    out = {k: v for k, v in schema.items() if k != "maxItems"}
    if "enum" in out:
        out["enum"] = list(dict.fromkeys(out["enum"]))
        out.setdefault("type", "integer" if all(isinstance(v, int) for v in out["enum"]) else "string")
    if "items" in out:
        out["items"] = _strict(out["items"])
    if "properties" in out:
        out |= {"properties": {k: _strict(v) for k, v in out["properties"].items()}, "additionalProperties": False}
    return out


def _headers(provider: str, key: str) -> dict:
    return {"x-api-key": key, "anthropic-version": "2026-10-21"} if provider == "anthropic" else {"Authorization": f"Bearer {key}"}


def _anthropic(model: Model, system: str, user: str, schema: dict, limit: int) -> str:
    body = {"model": model.name, "max_tokens": max(4096, limit * 4), "system": system, "messages": [{"role": "user", "content": user}],
            "output_config": {"format": {"type": "json_schema", "schema": _strict(schema)}}}
    reply = _get(f"{model.url}/messages", body, 180, _headers("anthropic", model.key))
    return next((b["text"] for b in reversed(reply.get("content", [])) if b.get("type") == "text"), "")


def _openai_style(model: Model, system: str, user: str, schema: dict, limit: int) -> str:
    body = {"model": model.name, "max_completion_tokens": max(4096, limit * 4), "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": _strict(schema)}}}
    return _get(f"{model.url}/chat/completions", body, 180, _headers(model.provider, model.key))["choices"][0]["message"].get("content") or ""


PROVIDERS = {"ollama": _ollama, "anthropic": _anthropic, "openai": _openai_style, "google": _openai_style}
ONLINE = {
    "anthropic": ("Anthropic", "https://api.anthropic.com/v1"),
    "openai": ("OpenAI", "https://api.openai.com/v1"),
    "google": ("Google", "https://generativelanguage.googleapis.com/v1beta/openai"),
}


def _explain(e: OSError, company: str) -> str:
    code = getattr(e, "code", None)
    if code in (400, 401, 403):
        return f"{company} did not accept this key."
    return f"{company} is busy or the account is out of credit. Try again later." if code in (429, 529) else f"Could not reach {company}."


def fill_form(model: Model, system: str, user: str, schema: dict, limit: int, enough=None) -> dict:
    """The model's reply as JSON that follows the schema. Raises json.JSONDecodeError if it was cut off.

    `enough(text so far)` may return the finished form early, when the rest would not be used. Local models only.
    """
    if enough and model.provider == "ollama":
        return _ollama_until(model, system, user, schema, limit, enough)
    return json.loads(PROVIDERS[model.provider](model, system, user, schema, limit))


def is_online(entry: dict) -> bool:
    """Ollama lists its cloud models beside the local ones, but they run on its servers."""
    tag = entry["name"].rsplit(":", 1)[-1]
    return bool(entry.get("remote_host") or entry.get("remote_model")) or tag == "cloud" or tag.endswith("-cloud") or entry.get("size", 0) < 1_000_000


def _full(name: str) -> str:
    return name if ":" in name else f"{name}:latest"


def ollama_on_disk() -> bool:
    """Whether Ollama is installed. The Mac app only adds its command once it has been opened, so the app itself counts too."""
    apps = [Path("/Applications/Ollama.app"), Path.home() / "Applications/Ollama.app"]
    if windows := os.environ.get("LOCALAPPDATA"):
        apps.append(Path(windows) / "Programs/Ollama/ollama.exe")
    return shutil.which("ollama") is not None or any(a.exists() for a in apps)


class Models:
    """Which model answers, and what is installed and loaded."""

    def __init__(self, url: str, name: str, embedder: str, saved: str | None = None, save=lambda name: None, fetch=_get, online: bool | None = None,
                 check=None, recall=lambda key: None, remember=lambda key, value: None):
        self.primary = _full(name)
        self.check, self.recall, self.remember = check or self.can_fill_forms, recall, remember
        self.online_ready = os.environ.get("GENCANVAS_ONLINE") == "1" if online is None else online
        self.url, self.embedder, self.save, self.fetch = url.rstrip("/"), embedder, save, fetch
        self.current = self.local = Model("ollama", saved or name, self.url)

    def _installed(self) -> list[dict]:
        out = []
        for m in self.fetch(f"{self.url}/api/tags")["models"]:
            can = self.fetch(f"{self.url}/api/show", {"model": m["name"]}).get("capabilities", [])
            d = m.get("details", {})
            out.append({"name": m["name"], "size": m["size"], "parameters": d.get("parameter_size") or None, "precision": d.get("quantization_level") or None,
                        "online": is_online(m), "answers": "completion" in can, "digest": m.get("digest", "")})
        return out

    def setup(self, on_disk=ollama_on_disk) -> dict:
        """What still has to be installed or opened before a question can be answered."""
        needed = [(self.embedder, "finds the right passages")]
        if self.current.provider == "ollama":
            needed.append((self.current.name, "writes the answers"))
        try:
            there = {m["name"] for m in self.fetch(f"{self.url}/api/tags")["models"]}
        except OSError:
            return {"ollama": "stopped" if on_disk() else "missing", "ready": False, "models": [{"name": n, "job": job, "here": None} for n, job in needed]}
        models = [{"name": n, "job": job, "here": _full(n) in there} for n, job in needed]
        return {"ollama": "running", "ready": all(m["here"] for m in models), "models": models}

    def report(self) -> dict:
        base = {"current": self.current.name, "embedder": self.embedder, "limit": LIMIT,
                "online": {"available": self.online_ready, "providers": [{"id": k, "name": n} for k, (n, _) in ONLINE.items()],
                           "connected": None if self.current.provider == "ollama" else {"provider": self.current.provider, "model": self.current.name}}}
        try:
            version = self.fetch(f"{self.url}/api/version")["version"]
            installed = self._installed()
            loaded = {m["name"] for m in self.fetch(f"{self.url}/api/ps")["models"]}
        except OSError:
            return {**base, "running": False, "version": None, "models": [], "hidden": [], "checking": False, "search_model": None}
        search = next((m for m in installed if m["name"] == _full(self.embedder)), None)
        beside = search["size"] if search else 0
        models, hidden, checking = [], [], False
        for m in installed:
            if not m["answers"]:
                continue
            mine = m["name"] == self.primary
            m = {**m, "primary": mine, "loaded": m["name"] in loaded, "chosen": self.current.provider == "ollama" and m["name"] == _full(self.current.name), "fits": m["size"] + beside <= LIMIT}
            known = True if mine else self.recall(self._key(m))
            why = ("Runs on the internet" if m["online"] else f"Needs more than the {LIMIT / 1e9:.0f} GB memory limit" if not m["fits"]
                   else "Failed the answering test" if known in (False, "no") else None)
            if m["chosen"] or not (why or known is None):
                models.append(m)
            elif why:
                hidden.append({"name": m["name"], "why": why})
            else:
                checking = True
        return {**base, "running": True, "version": version, "models": sorted(models, key=lambda m: (not m["primary"], m["size"])), "hidden": hidden, "checking": checking,
                "search_model": {**search, "loaded": search["name"] in loaded} if search else None}

    def choose(self, name: str) -> Model:
        """Switches the answering model. Returns the one used before. Raises ValueError with a message for the user."""
        found = next((m for m in self._installed() if m["name"] == _full(name)), None)
        if not found or not found["answers"]:
            raise ValueError("That model is not installed, or it cannot answer questions.")
        if found["online"]:
            raise ValueError("That model runs on the internet, so your documents would leave this computer. Online models are not supported yet.")
        wanted = Model("ollama", found["name"], self.url)
        if found["name"] != self.primary and not self.suits(found):
            raise ValueError(f"{found['name']} failed the answering test. The model was not changed.")
        before, self.current = self.current, wanted
        self.local = wanted
        self.save(found["name"])
        return before

    def _company(self, provider: str) -> tuple[str, str]:
        if not self.online_ready:
            raise PermissionError("Bringing your own model is coming soon.")
        if provider not in ONLINE:
            raise ValueError("That provider is not supported.")
        return ONLINE[provider]

    def online_models(self, provider: str, key: str) -> list[str]:
        """What this key may use, newest first where the provider says so."""
        company, url = self._company(provider)
        try:
            found = self.fetch(f"{url}/models", None, 15, _headers(provider, key))["data"]
        except OSError as e:
            raise ValueError(_explain(e, company)) from None
        return [m["id"].removeprefix("models/") for m in found]

    def connect(self, provider: str, name: str, key: str) -> Model:
        """Answers with an online model from now on. Returns the one used before. The key stays in memory only."""
        company, url = self._company(provider)
        wanted = Model(provider, name, url, key)
        try:
            colour = fill_form(wanted, "Answer the question.", "What colour is a clear sky?", {"type": "object", "properties": {"colour": {"enum": ["red", "blue"]}}, "required": ["colour"]}, 30)
        except OSError as e:
            raise ValueError(_explain(e, company)) from None
        except (ValueError, KeyError, IndexError):
            colour = {}
        if colour.get("colour") not in ("red", "blue"):
            raise ValueError(f"{name} cannot fill in the fixed form this app needs. The model was not changed.")
        before, self.current = self.current, wanted
        return before

    def disconnect(self) -> None:
        self.current = self.local

    @staticmethod
    def _key(m: dict) -> str:
        return f"model_check:{m['name']}:{m['digest']}"  # an updated model has a new digest, so it is tested again

    def suits(self, m: dict) -> bool:
        """Whether the model can plan this app's answers. Tested once for each version of a model."""
        known = self.recall(self._key(m))
        if known is None:
            known = "yes" if self.check(Model("ollama", m["name"], self.url)) else "no"
            self.remember(self._key(m), known)
        return known == "yes"

    def check_new(self) -> None:
        """Tests installed models that have not been tested. Skips those that would never be offered."""
        installed = self._installed()
        beside = next((m["size"] for m in installed if m["name"] == _full(self.embedder)), 0)
        for m in installed:
            if m["answers"] and not m["online"] and m["name"] != self.primary and m["size"] + beside <= LIMIT and self.recall(self._key(m)) is None:
                self.suits(m)
                if m["name"] != _full(self.current.name):
                    self.unload(Model("ollama", m["name"], self.url))

    def can_fill_forms(self, model: Model) -> bool:
        """Some models run in a way that ignores or refuses a required reply format. One tiny question finds out."""
        schema = {"type": "object", "properties": {"colour": {"enum": ["red", "blue"]}}, "required": ["colour"]}
        body = {"model": model.name, "stream": False, "think": False, "keep_alive": "10m", "format": schema, "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 30},
                "messages": [{"role": "user", "content": "What colour is a clear sky?"}]}
        try:
            return json.loads(self.fetch(f"{model.url}/api/chat", body, timeout=120)["message"]["content"]).get("colour") in ("red", "blue")
        except (urllib.error.HTTPError, ValueError, KeyError, AttributeError):
            return False

    def unload(self, model: Model) -> None:
        """Frees the memory of a model that is no longer used."""
        if model.provider != "ollama":
            return
        self.fetch(f"{model.url}/api/generate", {"model": model.name, "keep_alive": 0}, timeout=30)
