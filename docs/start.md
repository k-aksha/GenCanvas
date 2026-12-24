# Get started

GenCanvas answers questions about your documents with charts, tables and text. Everything runs on one computer: the app, the search and the model.

## What you need

- A Mac, Linux or Windows computer with about 6 GB of free memory. It has only been tried on a Mac so far.
- [Ollama](https://ollama.com), which runs the models
- [uv](https://docs.astral.sh/uv/), which runs the server
- [Node](https://nodejs.org) 20.19 or later, which builds the pages

## Set up and start

On a Mac or Linux, from the project folder:

```bash
./gencanvas
```

The first time, it lists what it has to download, about 4 GB, and asks before it starts. Then it builds the page and opens it. If a program is missing, it says which one and where to get it. If a download breaks off, run the same command again and it goes on from there.

Use the same command every time after that. It takes a second or two. Leave the terminal open while you use GenCanvas, and press Control and C there to stop.

To see what is missing without changing anything:

```bash
./gencanvas --check
```

The first time needs about 8 GB of free space. About 4 GB stays in use.

## Try it

1. Press **Add documents** and choose a file. An invented company's report is in `server/sample/`.
2. Wait for the percentage to finish.
3. Ask "How did revenue change month by month in 2025?"

The first time you open GenCanvas in a browser, four short steps show how it works, followed by a tour if you want one. The first lists what GenCanvas needs on this computer, and says whether you have to install Ollama. To see them again, choose **Getting started** at the top right of the canvas.

## Find your way

The canvas starts empty. Everything else is in a ring around the orb in the middle. Point at the orb, click it, or tap Alt (Option on a Mac).

| Press | To |
|---|---|
| Any letter, on the canvas | Start typing a question |
| Alt | Open or close the ring |
| Alt, held | Open the ring, point at a piece and let go to choose it |
| Alt and N | Start a new question |
| Alt and A | Add documents |
| Alt and K | Open the knowledge base |
| Alt and H | Open the history |
| Alt and M | Open the metrics |
| Alt and D | Open these guides |
| Alt and S | Open the settings |
| Alt and G | See the introduction again |
| Left and right arrow, on the canvas | Move between saved answers |
| Space, on the canvas | Talk, or stop listening |
| Esc | Close a page, or clear the canvas |

While the ring is open, the letter alone is enough.

## Talk to it

Press Space and say your question, or say what to open: "open canvas" for the ring, "open add documents", "show my history", "close". Talking cannot delete anything.

Your voice stays on this computer. That needs a browser that can turn speech into text by itself, such as Chrome 139 or later on a computer. It may first ask to download its English speech pack. In other browsers talking is switched off, because they would send the sound to a company.

## Set it up by hand

Use this on Windows, or to see each step. It does the same as the command above.

The search model:

```bash
ollama pull embeddinggemma
```

The answering model is Gemma 4 E2B. Download [Google's 4-bit file](https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf), then make a file named `Modelfile` next to it. Use the name of the file you downloaded:

```text
FROM ./your-download.gguf
TEMPLATE {{ .Prompt }}
RENDERER gemma4
PARSER gemma4
```

**On Windows, to read photos and handwriting with Gemma:** from the same page, also download `gemma-4-E2B-it-mmproj.gguf` (about 1 GB), and add it as a second line under the first:

```text
FROM ./gemma-4-E2B-it-mmproj.gguf
```

Without it, pictures are read by a simpler reader that manages handwriting poorly.

Then give it the name GenCanvas looks for:

```bash
ollama create gemma4-e2b-base -f Modelfile
```

From the project folder, build the pages once:

```bash
cd app && npm install && npm run build
```

Then, from the project folder again, start the server:

```bash
cd server && uv run python -m gencanvas.api
```

Open http://localhost:8790. Leave the terminal open while you use it, and press Control and C there to stop.

Next: [Add documents](documents.md) or [Connect an agent](agents.md).
