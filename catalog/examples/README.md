# Example interfaces

Complete A2UI 1.0 messages for every component in `../catalog.json`. The Components page (`/?components`, not in the menu) draws them. All the content is invented.

**The format below is fixed.** New examples may be added; fields will not be renamed or removed.

## One file per component: `<Name>.json`

| Field | Meaning |
|---|---|
| `format` | Always `1` |
| `component` | The component the file is about, the same as the file name |
| `use` | What the component is for |
| `avoid` | When to choose something else, and what |
| `examples` | A list, always with at least one of each `kind` |

Each example has:

| Field | Meaning |
|---|---|
| `id` | Unique across all files, and also the `surfaceId` of its messages |
| `kind` | `minimal`: the fewest properties. `typical`: how an answer would use it; the Components page shows this one first. `nested`: inside or around other components. `bound`: driven by the data model, such as lists, two-way fields or data that arrives later |
| `question` | What a person might ask to get this |
| `suits` | The question or content this fits |
| `avoid` | When not to use it |
| `messages` | A list of A2UI messages: one `createSurface`, sometimes followed by `updateDataModel` |

## Rules every message follows

`server/tests/test_examples.py` checks these, along with Google's validator.

1. The root is a `Column` and comes first. Every parent comes before its children, so a page can be drawn while it is being written.
2. Figures for charts, tables, `Metric`, `Progress` and `Gauge` sit in `dataModel` and are referenced with `{"@path": "/…"}`. They are never written inside a component. This includes chart labels and series. Table column headings are written in the component.
3. Every path exists in the data model, and its value has the type the component expects. A chart has one value per label.
4. The value of a form field is always a path, so that it can change.
5. Rules on a field are in `@checks` (with the `@`). Each has a `message`.
6. Only properties listed in the catalog are used. A misspelt one is not caught by Google's validator, but the test catches it.
7. Titles start at `h2`, because the page already has an `h1`. A chart carries its own title, so it has no `Heading` above it.
8. At most one `primary` button per message.
9. A picture has a local address (`/…`) or a `data:image/…` one, and a description in `alt`.

## Lists

`children` is either a list of ids, or `{"componentId": "row", "path": "/items"}`, which repeats the component `row` for each entry of `/items`. Inside the repeated component, a path without a leading slash (`{"@path": "name"}`) reads from that entry, and one with a slash reads from the whole model.

## Actions the app handles

An action is `{"event": {"name": …, "context": {…}}}`. These are all the names the app knows. A button with any other name is shown as unavailable.

| Name | Context | What happens |
|---|---|---|
| `ask` | `question` | Asks it in the chat, as if typed. Use `formatString` to put field values in the question |
| `set_data` | `path`, `value` | Writes the value to the data model, for example to clear a form. `path` is plain text starting with `/` |
| `open_documents` | none | Opens the list of documents |
| `open` | none | On the trigger of a `Modal` |
| `close` | none | Closes the `Modal` it is in |

The app reads documents and nothing else: it cannot save a form, send a message or change a file. So no example has a "Save" or "Send" button. Do not teach a model to write one.

## Left out on purpose

- `TextField` with `type: "password"`: nothing in the app needs a password, and an answer should never ask for one.
- The `openUrl` function: pages do not open internet addresses.
