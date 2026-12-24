# Add documents

## What you can add

PDF, Markdown and plain text files, and photos (JPG or PNG), up to 50 MB each. Add as many as you like at once. They are read one at a time, in the background.

## Photos and scans

A photo, or a scanned page inside a PDF, is read on your computer. Nothing is sent anywhere. A Mac uses Apple's own reader. Windows uses the answering model if it can see pictures, and another reader if it cannot.

- Flat, well-lit, printed pages read best. Faint or speckled scans read badly.
- Handwriting is often misread, about one word in four on the pages tried on a Mac. Check names and figures against the page.
- Tables in a photo or scan are read as text only, so no chart is drawn from them.
- iPhone HEIC photos must be saved as JPG first.

A PDF locked with a password must be saved without it first.

## Add and remove

- Open **Add documents** from the ring, or press Alt and A (Option and A on a Mac). Then press Enter to choose files, or drop them on the page.
- The percentage follows the pages checked for tables and the passages indexed.
- You can ask questions while files are being read. A question goes ahead of the file and waits about a second at most for it, so the file takes longer when many questions are asked.
- Until a new version of a document is ready, answers use the earlier one.
- Files still waiting when the server stops must be added again.
- Adding a file with the same name replaces the earlier one. If the new file cannot be read, the earlier one stays.

**Remove** takes a document out of search, tables and metrics at once, so no new answer can use it. The file itself is kept for 30 days under **Recently removed** on the Knowledge base page.

- **Put back** reads the file again, like a new one. If a newer document has the same name, remove that one first.
- **Delete now** deletes the kept file for good, along with the daily backups, so no copy stays in them.

## Backups

While the app is running, it copies your documents and saved answers once a day into `data/backups`, and keeps the last seven. An app with nothing in it is not backed up, so an empty day never pushes out a good copy.

The backups are on the same disk as the app. They help after a mistake, not after a broken or stolen computer, so copy the `data` folder somewhere else as well.

To go back to a day, stop the app, open the `server` folder and run this with the date you want:

```bash
uv run python -m gencanvas.keep 2026-12-23
```

What was there before is moved to a folder beside it, not deleted. Leave the date out to see which days you have.

A single answer or document you remove can stay in the backups for up to seven copies. **Clear** and **Delete now** delete the backups at once, and a new one is made from what is left.

## Clear the history

**Clear**, beside History, deletes every saved question and answer after asking you to confirm. This cannot be undone: the daily backups are deleted too. Your documents stay. The counts in the metrics stay too, without the wording of the questions.

## Find things

The Knowledge base page filters by type and searches inside every file, with the page number of each match.

## How tables are read

Tables with ruled lines are read cell by cell and saved, so charts use the printed figures. A table without lines may be missed. A table that runs over several pages is joined into one. A figure left out, such as "n/a", shows as a gap in the chart. The page shows how many tables were found in each file, so check that number for an important report.
