# Choose a model

Open **Settings** from the ring, or press Alt and S (Option and S on a Mac).

## The answering model

The list shows only models that can do this job. To be listed, a model must:

- be installed in Ollama on this computer
- fit in 6 GB of memory together with the search model
- pass a short test on the form GenCanvas's answers are built from

The one marked **Primary** has been checked on many more questions. It is standard Gemma 4 E2B; it has not been fine-tuned.

## Add another model

Install it with Ollama, then open Settings. The test runs once by itself. Replace the name with the model you want:

```bash
ollama pull model-name
```

If it does not appear, open **installed models are not listed** to see why.

## Change the primary model

Start the server with its name:

```bash
GENCANVAS_MODEL=model-name uv run python -m gencanvas.api
```

## Bring your model

Using an online model with your own API key is built but switched off for now. With an online model, text from your documents would leave this computer.
