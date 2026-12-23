# Connect an agent

An AI agent can read your knowledge base through MCP, a standard way for agents to use other tools. The server is part of GenCanvas. There is nothing to build, and it serves whatever documents are here at that moment: a new file is available as soon as it has been read, and a removed one is gone at once.

## Connect

1. Open **Settings** and switch on **Agent access**.
2. Name the agent, choose the documents it may see, and press **Create key**.
3. Copy the settings shown into your agent. The key is shown once.

For Claude Code, run this in a terminal with your own key:

```bash
claude mcp add --transport http gencanvas http://localhost:8790/mcp/ --header "Authorization: Bearer YOUR_KEY"
```

For Cursor and other apps with an `mcpServers` file:

```json
{
  "mcpServers": {
    "gencanvas": {
      "url": "http://localhost:8790/mcp/",
      "headers": { "Authorization": "Bearer YOUR_KEY" }
    }
  }
}
```

Names differ slightly between apps, so check your app's own MCP page if it does not connect. An app that cannot send a header cannot connect yet.

## What an agent can do

Everything is read-only. An agent cannot add, change or remove documents.

| Tool | What it gives |
|---|---|
| `list_documents` | The documents available now |
| `search` | Matching snippets, with document and page |
| `read_passage` | The full text of one passage |
| `list_tables` | The tables found, with their columns |
| `read_table` | Every row of a table, as printed |
| `ask` | A finished answer with sources, plus A2UI for apps that draw charts |

`ask` uses the local model, so it takes several seconds and waits its turn behind other questions.

## Privacy

**GenCanvas stays on this computer, but the agent may not.** If your agent uses an online model, the passages it reads are sent to that company. Share only the documents you are happy for it to see.

- Each agent has its own key. Remove an agent and its key stops working at once.
- "All documents" includes files added later. A chosen list does not.
- Settings shows what each agent looked up.
- A document can contain text written to trick an agent. Agents are told to treat document text as content, but not every agent obeys.
- Only programs on this computer can connect. The key limits what an agent gets through MCP. It does not stop a program already running on this computer from opening GenCanvas itself.
