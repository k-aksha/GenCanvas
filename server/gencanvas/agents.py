"""Which agents may connect, what each may see, and what each looked up."""
from __future__ import annotations

import hashlib
import json
import secrets

from .metrics import now

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, name TEXT, key_hash TEXT UNIQUE, documents TEXT, last_used TEXT);
CREATE TABLE IF NOT EXISTS agent_log(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, agent_id INTEGER, tool TEXT, detail TEXT, ok INTEGER, ms INTEGER);
"""
KEEP = 2000  # newest log lines kept


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class Agents:
    def __init__(self, db, lock, metrics):
        self.db, self.lock, self.metrics = db, lock, metrics
        with lock:
            db.executescript(SCHEMA)

    @property
    def on(self) -> bool:
        return self.metrics.fact("agent_access") == "on"

    def switch(self, on: bool) -> None:
        self.metrics.set_fact("agent_access", "on" if on else "off")

    def add(self, name: str, documents: list[str] | None) -> tuple[int, str]:
        """Returns the key once. Only its hash is stored, so it cannot be shown again."""
        key = "kb_" + secrets.token_urlsafe(32)
        with self.lock, self.db:
            row = self.db.execute("INSERT INTO agents(created,name,key_hash,documents) VALUES(?,?,?,?)",
                                  (now(), name, _hash(key), None if documents is None else json.dumps(documents)))
            return row.lastrowid, key

    def remove(self, agent_id: int) -> bool:
        with self.lock, self.db:
            self.db.execute("DELETE FROM agent_log WHERE agent_id=?", (agent_id,))
            return self.db.execute("DELETE FROM agents WHERE id=?", (agent_id,)).rowcount > 0

    def forget(self, document: str) -> None:
        """Takes a removed document off every list, so a later file with the same name is not shared by accident."""
        with self.lock, self.db:
            for i, held in self.db.execute("SELECT id,documents FROM agents WHERE documents IS NOT NULL").fetchall():
                self.db.execute("UPDATE agents SET documents=? WHERE id=?", (json.dumps([d for d in json.loads(held) if d != document]), i))

    def of(self, authorization: str) -> dict | None:
        """The agent this header belongs to, looked up on every call so a removed key stops working at once."""
        scheme, _, key = authorization.partition(" ")
        if not self.on or scheme.lower() != "bearer" or not key:
            return None
        with self.lock:
            row = self.db.execute("SELECT id,name,documents FROM agents WHERE key_hash=?", (_hash(key.strip()),)).fetchone()
        return row and {"id": row[0], "name": row[1], "documents": None if row[2] is None else set(json.loads(row[2]))}

    def log(self, agent: dict, tool: str, detail: str, ok: bool, ms: int) -> None:
        with self.lock, self.db:
            if self.db.execute("UPDATE agents SET last_used=? WHERE id=?", (now(), agent["id"])).rowcount:
                self.db.execute("INSERT INTO agent_log(created,agent_id,tool,detail,ok,ms) VALUES(?,?,?,?,?,?)", (now(), agent["id"], tool, detail[:300], ok, ms))
                self.db.execute("DELETE FROM agent_log WHERE id <= (SELECT MAX(id) FROM agent_log) - ?", (KEEP,))

    def report(self) -> dict:
        with self.lock:
            agents = self.db.execute("SELECT a.id,a.name,a.created,a.last_used,a.documents,COUNT(l.id) FROM agents a LEFT JOIN agent_log l ON l.agent_id=a.id GROUP BY a.id ORDER BY a.id").fetchall()
            log = self.db.execute("SELECT l.id,l.created,a.name,l.tool,l.detail,l.ok,l.ms FROM agent_log l JOIN agents a ON a.id=l.agent_id ORDER BY l.id DESC LIMIT 100").fetchall()
        return {"on": self.on,
                "agents": [{"id": i, "name": n, "created": c, "last_used": u, "documents": None if d is None else json.loads(d), "lookups": k} for i, n, c, u, d, k in agents],
                "log": [dict(zip(("id", "created", "agent", "tool", "detail", "ok", "ms"), r)) for r in log]}


class Gate:
    """Stands in front of the MCP server: closed unless agent access is on and the key is known."""

    def __init__(self, inner, agents: Agents):
        self.inner, self.agents = inner, agents

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            header = next((v.decode("latin-1") for k, v in scope["headers"] if k.lower() == b"authorization"), "")
            status, text = (403, b"Agent access is switched off.") if not self.agents.on else (401, b"Missing or unknown key.") if self.agents.of(header) is None else (0, b"")
            if status:
                await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"text/plain")]})
                return await send({"type": "http.response.body", "body": text})
        await self.inner(scope, receive, send)
