// The promise: saying what to open opens it, and a question about the documents is never mistaken for a command.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {command} from './commands.ts';

const opens: [string, string][] = [
  ['Open canvas', 'menu'], ['open GenCanvas.', 'menu'], ['Open the menu, please', 'menu'], ['menu', 'menu'],
  ['Open the add document page', 'add'], ['Add a document', 'add'], ['Okay, add some new files', 'add'], ['Can you open the add documents', 'add'], ['upload', 'add'], ['I want to upload a file', 'add'],
  ['New question', 'new'], ['start over', 'new'], ['Open documents', 'documents'], ['Show me the knowledge base', 'documents'],
  ['Open docs', 'docs'], ['take me to settings', 'settings'], ['Metrics', 'metrics'], ['show metrics', 'metrics'], ['open parsing', 'parsing'], ['open generated UI', 'ui'],
  ['Getting started', 'start'], ['start the tour', 'start'], ['show my history', 'history'], ['um, history', 'history'],
  ['close', 'close'], ['Never mind.', 'close'], ['go back', 'close'], ['stop listening', 'close'],
];
for (const [said, what] of opens) test(`"${said}" opens ${what}`, () => assert.equal(command(said), what));

const questions = [
  'What do the metrics in the report show?', 'Show me the sales by region', 'Show revenue by month', 'How do I add a document to a claim?',
  'What is the history of the company?', 'Which documents mention parking?', 'Open invoices', 'Show open invoices from May', 'When does the canvas order arrive?',
  'How many files were closed in June?', 'List the settings for the pump', 'What does it cost to close the account?', 'Did sales go back up?', 'Add up the invoices', 'Compare the new question scores', '', '   ',
];
for (const said of questions) test(`"${said}" is a question`, () => assert.equal(command(said), undefined));

test('nothing said can delete anything: asking to clear the history only opens it', () => {
  for (const s of ['clear history', 'delete all my history']) assert.equal(command(s), 'history');
  for (const s of ['delete the report', 'remove all documents']) assert.equal(command(s), undefined);
});
