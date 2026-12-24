# Fix a problem

## Cannot reach the server

The server has stopped. Start it again from the project folder:

```bash
./gencanvas
```

If it says the address is already in use, GenCanvas is already running or another program has port 8790. Use another port:

```bash
GENCANVAS_PORT=8795 ./gencanvas
```

## Ollama is not running

The canvas says which of these it is:

- **Install Ollama first:** it is not on this computer. Get it from [ollama.com](https://ollama.com/download) and open it once.
- **Open Ollama:** you have it already, so there is nothing to download. Open its app, or start GenCanvas with `./gencanvas`, which starts Ollama too.
- **Add the missing model:** Ollama is fine, but a model is not there. Run `./gencanvas` again, or follow [the steps by hand](start.md).

The page goes on by itself once it is solved.

## An answer is wrong or missing

- Open **Show passages** and see whether the right text was found.
- Use words that appear in the document.
- For figures, open **Knowledge base** and check that the table was found.
- Text from a photo or a scan can be misread. Open **Show passages** and compare it with the page.

## Answers are slow

The first answer after a break is slower because the model has to load. It leaves memory after ten idle minutes.

## An agent cannot connect

| It says | What to do |
|---|---|
| 403 or "switched off" | Switch on Agent access in Settings |
| 401 or "unknown key" | Create a new key, and check that `Bearer ` comes before it |
| 404, 405 or 307 | Make the address end in `/mcp/` |
| Connection refused | Start GenCanvas, and check the port |

If the agent connects but finds nothing, check which documents its key can see.

## See what is happening

**Metrics**, in the ring, lists every file read and every answer made, with the reason for any failure.
