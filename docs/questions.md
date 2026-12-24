# Ask questions

## What works well

| Ask for | You get |
|---|---|
| A change over time | A line chart |
| A comparison | A bar chart |
| Shares of a total | A pie chart |
| Two measures together | Bars with a line |
| A crowded grid of figures | A heatmap |
| One figure with a target | A gauge |
| A rule or a fact | A short text answer |
| "How many times is X mentioned" | An exact count from every page |

You can ask for up to three separate things in one question.

## How an answer is made

1. The model splits the question if it asks for separate things.
2. Passages come from search. Figures come from the tables saved when the file was added.
3. The model judges whether that evidence covers the question. If it does not, one more search runs with other words.
4. The model picks a table, a kind of view and a few sentences. Code draws the result.

**The model never writes a charted number.** Code reads each one from the saved table. A sentence with a figure that is not in the sources is removed.

## When others are asking too

The model answers one question at a time, in the order they came. While you wait, you see how many questions are ahead of yours.

Ask a question that was asked before and its saved answer comes back at once, marked with its date. This happens only when the wording is the same and no document has been added, replaced or removed since. Capitals, spaces and the question mark do not matter. A different model, or a new version of GenCanvas, also means a new answer.

To have it worked out again, choose **Remove** under the answer and ask once more.

## Check an answer

Open **Show passages** to read the source text, and **How this was answered** to see what was searched. If your documents do not hold the answer, GenCanvas says so.

## What it does not do

- It does not search the web.
- It does not notice when two documents contradict each other.
- It answers in English only.

## Compare two documents

Ask "Compare the Maple lease and the Cedar lease". Each document is searched and read on its own, then the two are set side by side. "Not found" means that side’s passages did not say. It reads the closest passages, not every page, so a long contract may state something the table misses.
