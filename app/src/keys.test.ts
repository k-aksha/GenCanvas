// The promise: every key is called what it is called on the system the page is opened on.
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import {test} from 'node:test';
import {isApple, keysIn} from './keys.ts';

const systems: [string, Parameters<typeof isApple>[0], boolean][] = [
  ['Chrome on a Mac', {platform: 'MacIntel', userAgentData: {platform: 'macOS'}}, true],
  ['Safari on a Mac', {platform: 'MacIntel'}, true],
  ['an iPad', {platform: 'iPad'}, true],
  ['Chrome on Windows', {platform: 'Win32', userAgentData: {platform: 'Windows'}}, false],
  ['Firefox on Windows', {platform: 'Win32'}, false],
  ['Linux', {platform: 'Linux x86_64'}, false],
  ['Chrome OS', {platform: 'Linux x86_64', userAgentData: {platform: 'Chrome OS'}}, false],
  ['a browser that hides its platform', {platform: '', userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'}, true],
  ['a browser that says nothing', {}, false],
];
for (const [name, nav, apple] of systems) test(`${name} ${apple ? 'has Option' : 'has Alt'}`, () => assert.equal(isApple(nav), apple));

const guides = new URL('../../docs/', import.meta.url);
for (const file of readdirSync(guides).filter(f => f.endsWith('.md'))) test(`${file} names only the keys of the reader's system`, () => {
  const text = readFileSync(new URL(file, guides), 'utf8');
  assert.doesNotMatch(keysIn(text, true), /\bAlt\b|Option[^.|\n]*on a Mac/);
  assert.doesNotMatch(keysIn(text, false), /\bOption\b/);
});
test('other words are left alone', () => assert.equal(keysIn('Alternatively, enter a name. Optional.', true), 'Alternatively, enter a name. Optional.'));
