# GenCanvas

Ask questions about your own documents and get answers as charts, tables and text. Everything runs on one computer.

See it on [the GenCanvas page](https://k-aksha.github.io/GenCanvas/). It is made for one person on their own computer. It has no logins, so it only listens on this computer: do not open it to a network.

## Set up

You need [Ollama](https://ollama.com), [uv](https://docs.astral.sh/uv/) and [Node](https://nodejs.org) 20.19 or later. Then, on a Mac or Linux:

```bash
git clone https://github.com/k-aksha/GenCanvas.git
cd GenCanvas
./gencanvas
```

It lists what it has to download (about 4 GB, mostly the models), asks first, builds the page and opens http://localhost:8790. The same command starts it every time after. `./gencanvas --check` only reports what is missing. It has been tried on a Mac, not yet on Linux. On Windows, follow [the steps by hand](docs/start.md).

A sample report from an invented company is in `server/sample/`. Uploads and answers are kept in `data/`, which git ignores.

## How a question is answered

1. **Split.** If a question asks for separate things ("compare sales and tell me the leave policy"), the model splits it, up to three parts.
2. **Choose sources.** Passages come from RagPipeline, the search in `server/gencanvas/rag_pipeline`, figures from the tables saved to SQLite at upload. "How many times is X mentioned" is counted by code on every page.
3. **Search.** The parts are searched side by side.
4. **Judge.** The model says whether the evidence covers the question.
5. **Search again.** If it does not, one more search runs with other words. If the answer is still missing, the app says so instead of guessing.
6. **Write.** The model picks a table, a kind of view and a few sentences. Code turns that into A2UI. **Every charted number is read from SQLite, never written by the model**, and a sentence with a figure that is not in the sources is removed.

The model is never offered three views: code uses a heatmap for a crowded grid, a radar for scores and a gauge for a figure with a target (`suited` and `gauge` in `ask.py`).

Between the plan and the drawing, code checks the plan (`pipeline.py`). `shape.py` works out which views the table can show honestly, `harness.py` corrects the view, columns and rows, `columns.py` asks which column of figures the question is about, `doubt.py` has the model prove a doubtful answer by copying the words behind it, and `extras.py` adds Progress and Tabs. Every change leaves a note.

Google's A2UI validator checks the message and the app draws it. Each answer shows its source, the passages, and "How this was answered". It does not look for contradictions between sources, and it never searches the web.

## Reading documents

Photos (JPG, PNG) and scanned PDF pages are read on your computer (`rag_pipeline/ocr.py`): a Mac uses Apple's own reader, Windows uses the Gemma model when it has its vision file, and otherwise RapidOCR does it. Handwriting is often misread, and tables in pictures are read as text, not charted.

Files are read one at a time in the background. The percentage follows pages checked for tables and passages indexed. Questions go ahead of a file being read, so they wait about a second at most. Files still waiting when the server stops must be added again.

## The page

The canvas is empty until you ask something. Everything else is in a ring menu (`app/src/ring.tsx`), opened by pointing at the orb or with Alt. The orb (`app/src/orb.tsx`) is the logo too: it moves with your voice, turns while an answer is made, and lies down when Ollama or a model is missing. All the keys are in [Get started](docs/start.md).

Talking (`app/src/voice.ts`) uses only speech recognition that the browser runs on the computer, never the kind that sends sound away. `app/src/commands.ts` tells "open the metrics" from a question about metrics.

## Components

The Components page, at `/?components` and not in the menu, lists the 32 components in `catalog/catalog.json` and draws live examples of each. All 32 work. Answers do not use them all yet: `compose` in `ask.py` still decides which ones an answer gets.

The examples are the JSON files in [`catalog/examples/`](catalog/examples/README.md). Their README lists the rules and the actions a button may use. To add a component, see [Build on it](docs/build.md).

Pictures must have a local address and a description. The app never loads one from the internet. A button whose action the app does not know is switched off and says so.

## Settings

Open it from the ring, or with Alt and S.

- **Dark mode** follows the device until someone flips the switch, and is saved per browser.
- **Answering model:** lists only installed local models that fit in memory and pass a two-question test on this app's own form (`can_answer` in `ask.py`). Each version is tested once. The primary model (`GENCANVAS_MODEL`) comes first.
- **Bring your model** (coming soon): a provider, an API key and a model from that provider's own list. It is built but greyed out, and the server refuses it unless started with `GENCANVAS_ONLINE=1`. It has only been tested against stand-ins, not with a real key. Keys are held in memory and forgotten on restart. With it on, text from documents leaves the computer.

All model calls go through `server/gencanvas/models.py`.

## Agents

An MCP server at `/mcp/` lets agents read the knowledge base: `server/gencanvas/mcp_server.py` (six read-only tools, independent of this app's storage) and `agents.py` (keys, document lists, the log). It is off until someone switches it on in Settings. See [Connect an agent](docs/agents.md) and [Build on it](docs/build.md).

## Docs

The user guides are the Markdown files in [`docs/`](docs/start.md). The Docs page in the app shows the same files, so edit them there and rebuild the app. The tests run the code in `build.md`.

## Metrics

Two pages, Parsing and Generated UI, with totals and a log, kept in `data/board.db`. The expected levels are starting values in `server/gencanvas/metrics.py` (`EXPECTED`). Removing a document or answer also removes its name or question from the log.

## Check it

- `cd server && uv run pytest`: fast tests with a stand-in for the model
- `cd app && npm test`: what counts as a spoken command, and key names on each system (needs Node 22.6 or later)
- `cd server && uv run python sample/try_model.py`: 23 questions to the real model, a little over a minute

## Good to know

- `zod` is pinned to 3.25.76 in `app/package.json`. `@a2ui/web_core` 0.19.0 asks for zod 4 but reads zod 3 internals, so with zod 4 nested components silently do not appear. Remove the pin once that is fixed.
- Vite stays on version 6 because version 8 needs Node 22.12.

## Licence

GenCanvas is under the [Apache License 2.0](LICENSE). The packages and models it uses keep their own licences.
