# Build on it

## Write your own agent

This connects, searches and prints what it finds. Install the client with `pip install "mcp>=2"`, and put your key in an environment variable named `GENCANVAS_KEY`.

```python
import asyncio
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = os.environ.get("GENCANVAS_URL", "http://localhost:8790/mcp/")


async def main():
    headers = {"Authorization": f"Bearer {os.environ['GENCANVAS_KEY']}"}
    async with httpx.AsyncClient(headers=headers, timeout=120) as http:
        async with streamable_http_client(URL, http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                found = await session.call_tool("search", {"query": "annual leave"})
                print(found.content[0].text)


asyncio.run(main())
```

## Serve something other than GenCanvas's documents

The MCP server does not depend on GenCanvas's storage. It talks to a library with six methods, so you can put it in front of a wiki, a database or a shared drive. Save this in the `server` folder as `notes.py`:

```python
import uvicorn
from gencanvas import mcp_server

NOTES = {1: ("welcome.txt", "The office opens at nine.")}


class Notes:
    def documents(self, only):
        return [{"id": i, "name": name} for i, (name, _) in NOTES.items()]

    def search(self, query, limit, document_id, only):
        words = query.lower().split()
        return [{"passage_id": i, "document": name, "snippet": text} for i, (name, text) in NOTES.items() if any(w in text.lower() for w in words)][:limit]

    def passage(self, passage_id, only):
        return {"text": NOTES[passage_id][1]} if passage_id in NOTES else None

    def tables(self, document_id, only):
        return []

    def table(self, table_id, only):
        return None

    def ask(self, question, only):
        return {"passages": self.search(question, 3, None, only)}


class Anyone:
    """Lets everyone in. Check the key here, and return None to refuse."""

    def of(self, authorization):
        return {"id": 1, "name": "anyone", "documents": None}

    def log(self, agent, tool, detail, ok, ms):
        print(tool, detail)


server = mcp_server.build(Notes(), Anyone(), "notes")

if __name__ == "__main__":
    uvicorn.run(server.streamable_http_app(), host="127.0.0.1", port=8800)
```

Run it, and connect an agent to `http://localhost:8800/mcp`:

```bash
uv run python notes.py
```

`only` is the set of documents that agent may see, or `None` for all. A real library must respect it in every method.

## Use the web API

The pages use a plain web API, and so can you. The full list is at http://localhost:8790/docs while the server runs. To ask a question:

```bash
curl -s http://localhost:8790/api/ask -H "Content-Type: application/json" -d '{"question": "How many leave days can I carry over?"}'
```

The reply's `messages` are A2UI 1.0, so any A2UI app that knows GenCanvas's catalog can draw them.

## Add a component

1. Describe it in `catalog/catalog.json`. It then appears at http://localhost:8790/?components, a page for developers that is not in the menu.
2. Add its drawing code to `controls` in `app/src/controls.tsx`, or to `built` in `app/src/catalog.tsx` for a chart.
3. Add examples in `catalog/examples/<Name>.json`. The page shows them, and the tests check them. The format is in `catalog/examples/README.md`.

A new button action needs a line in `useAction` (`app/src/actions.tsx`) and one where `surface.tsx` listens for actions. Until then, a button that uses it is switched off.

## Settings for the server

| Variable | What it does | Normally |
|---|---|---|
| `GENCANVAS_PORT` | The port to listen on | `8790` |
| `GENCANVAS_HOSTS` | Other names this computer may be reached by, separated by commas. Requests to any other name are refused | only `localhost` and `127.0.0.1` |
| `GENCANVAS_DATA` | Where documents and answers are kept | `data` in the project |
| `GENCANVAS_MODEL` | The primary answering model | `gemma4-e2b-base` |
| `GENCANVAS_EMBED_MODEL` | The search model. Documents read with another one must be added again | `embeddinggemma` |
| `GENCANVAS_OLLAMA_URL` | Where Ollama runs | `http://127.0.0.1:11434` |

## Run the tests

```bash
cd server && uv run pytest
```
